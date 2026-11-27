from __future__ import annotations

from dataclasses import dataclass

import networkx as nx

from vendorchain.domain.entities import (
    ORG_SINK_ID,
    PathStep,
    RiskPath,
    TrustEdge,
    VendorInstance,
    VendorScore,
)
from vendorchain.domain.scoring import DimensionScores, ScoringModel


@dataclass
class ScoredNode:
    vendor: VendorInstance
    dims: DimensionScores


class ChainPropagator:
    """Iterative attenuated trust-flow with cycle-safe fixed-point iteration."""

    def __init__(self, model: ScoringModel) -> None:
        self.model = model
        cfg = model.chain_config
        self.damping = float(cfg.get("damping", 0.85))
        self.max_iterations = int(cfg.get("max_iterations", 32))
        self.epsilon = float(cfg.get("epsilon", 1e-4))
        self.path_cutoff = float(cfg.get("path_attenuation_cutoff", 0.02))
        self.top_k = int(cfg.get("top_k_paths", 3))
        self.max_depth = int(cfg.get("max_path_depth", 6))

    def build_graph(
        self,
        vendors: list[VendorInstance],
        edges: list[TrustEdge],
    ) -> nx.DiGraph:
        g = nx.DiGraph()
        g.add_node(ORG_SINK_ID, kind="org")
        for v in vendors:
            g.add_node(v.id, kind="vendor", name=v.name)
        for e in edges:
            if e.from_vendor_id not in g:
                continue
            target = e.to_vendor_id if e.to_vendor_id is not None else ORG_SINK_ID
            if target not in g:
                continue
            g.add_edge(
                e.from_vendor_id,
                target,
                strength=float(e.strength),
                edge_id=e.id,
                attack_path_tag=e.attack_path_tag.value if e.attack_path_tag else None,
            )
        return g

    def propagate(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
    ) -> dict[str, float]:
        """Return influx[vendor_id] (ORG sink ignored in return)."""
        vendors = [s.vendor for s in scored.values()]
        g = self.build_graph(vendors, edges)

        # Seed influx: a vendor's own weakness can radiate outbound
        influx = {n: 0.0 for n in g.nodes}
        for vid, sn in scored.items():
            # Intrinsic pressure available to push downstream
            influx[vid] = sn.dims.weakness * sn.dims.access * 0.5

        for _ in range(self.max_iterations):
            nxt = {n: 0.0 for n in g.nodes}
            # Keep a fraction of intrinsic seed each round for vendors
            for vid, sn in scored.items():
                nxt[vid] = sn.dims.weakness * sn.dims.access * 0.15

            delta = 0.0
            for u, v, data in g.edges(data=True):
                strength = float(data.get("strength", 0.5))
                u_weak = scored[u].dims.weakness if u in scored else 1.0
                flow = influx[u] * strength * u_weak * self.damping
                # Take max over predecessors (worst inbound path pressure)
                if flow > nxt[v]:
                    # blend max with additive pressure
                    nxt[v] = max(nxt[v], flow) if nxt[v] == 0 else max(nxt[v], 0.6 * nxt[v] + 0.4 * flow)
            for n in g.nodes:
                delta = max(delta, abs(nxt[n] - influx[n]))
            influx = nxt
            if delta < self.epsilon:
                break

        # Clamp vendor influx into [0,1]; drop ORG
        return {vid: min(1.0, influx.get(vid, 0.0)) for vid in scored}

    def top_paths_to_org(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
        vendor_id: str,
    ) -> list[RiskPath]:
        vendors = [s.vendor for s in scored.values()]
        g = self.build_graph(vendors, edges)
        if vendor_id not in g or ORG_SINK_ID not in g:
            return []

        name_of = {vid: sn.vendor.name for vid, sn in scored.items()}
        name_of[ORG_SINK_ID] = "ORG"

        found: list[RiskPath] = []

        def dfs(node: str, path: list[str], atten: float, visited: set[str]) -> None:
            if len(found) >= self.top_k * 4:  # gather then trim
                return
            if atten < self.path_cutoff:
                return
            if len(path) > self.max_depth:
                return
            if node == ORG_SINK_ID:
                steps = [PathStep(vendor_id=n, vendor_name=name_of.get(n, n)) for n in path]
                found.append(RiskPath(nodes=steps, attenuation=atten))
                return
            for _, nxt, data in g.out_edges(node, data=True):
                if nxt in visited and nxt != ORG_SINK_ID:
                    continue
                strength = float(data.get("strength", 0.5))
                weak = scored[node].dims.weakness if node in scored else 1.0
                new_atten = atten * strength * weak * self.damping
                dfs(nxt, path + [nxt], new_atten, visited | {nxt})

        dfs(vendor_id, [vendor_id], 1.0, {vendor_id})
        found.sort(key=lambda p: p.attenuation, reverse=True)
        # Dedupe by node id sequence
        uniq: list[RiskPath] = []
        seen: set[tuple[str, ...]] = set()
        for p in found:
            key = tuple(s.vendor_id for s in p.nodes)
            if key in seen:
                continue
            seen.add(key)
            uniq.append(p)
            if len(uniq) >= self.top_k:
                break
        return uniq

    def build_scores(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
        concentration_ids: set[str] | None = None,
    ) -> list[VendorScore]:
        influx_map = self.propagate(scored, edges)
        concentration_ids = concentration_ids or set()
        results: list[VendorScore] = []
        for vid, sn in scored.items():
            influx = influx_map.get(vid, 0.0)
            chain_risk = self.model.combine_chain(
                sn.dims.standalone_risk, influx, sn.dims.damage
            )
            paths = self.top_paths_to_org(scored, edges, vid)
            results.append(
                VendorScore(
                    vendor_id=vid,
                    vendor_name=sn.vendor.name,
                    access=sn.dims.access,
                    weakness=sn.dims.weakness,
                    damage=sn.dims.damage,
                    standalone_risk=sn.dims.standalone_risk,
                    chain_risk=chain_risk,
                    chain_influx=influx,
                    confidence=sn.dims.confidence,
                    top_paths=paths,
                    unverified=sn.vendor.unverified or sn.vendor.catalog_vendor_id is None,
                    concentration_flag=vid in concentration_ids,
                )
            )
        results.sort(key=lambda s: s.chain_risk, reverse=True)
        return results
