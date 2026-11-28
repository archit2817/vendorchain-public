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
        """Chain likelihood: probability each vendor is compromised, own or inherited.

        Edge u -> v means u holds trust into v, so a compromise of u can reach v.
        Each vendor starts from its own weakness q_v. Inbound compromise combines by
        noisy-OR:  P_v = 1 - (1 - q_v) * prod_u (1 - P_u * strength_uv * damping).
        Updates use the previous round's values (Jacobi), so the result does not
        depend on edge order; the map is monotone and bounded, so it converges and
        handles cycles. With no inbound edges P_v == q_v.
        """
        vendors = [s.vendor for s in scored.values()]
        g = self.build_graph(vendors, edges)
        own = {vid: sn.dims.weakness for vid, sn in scored.items()}
        p = dict(own)
        for _ in range(self.max_iterations):
            nxt: dict[str, float] = {}
            for vid in scored:
                keep = 1.0 - own[vid]
                for u, _, data in g.in_edges(vid, data=True):
                    if u not in scored:
                        continue
                    keep *= 1.0 - p[u] * float(data.get("strength", 0.5)) * self.damping
                nxt[vid] = 1.0 - keep
            delta = max((abs(nxt[v] - p[v]) for v in scored), default=0.0)
            p = nxt
            if delta < self.epsilon:
                break
        return {vid: min(1.0, max(0.0, val)) for vid, val in p.items()}

    def reach(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
        org_damage: float = 0.0,
    ) -> dict[str, float]:
        """Chain damage: the worst damage a vendor's compromise can reach.

        R_v = max(D_v, max over v -> w of strength_vw * R_w), where an edge into the
        organization itself is worth org_damage (data criticality). No damping:
        damping models compromise spreading between vendors (likelihood), while
        reach asks what an attacker holding this vendor's access can get to.
        Max of values <= 1 scaled by strength <= 1, so it converges on cycles.
        Never below the vendor's own damage; equals it when the vendor has no edges.
        """
        vendors = [s.vendor for s in scored.values()]
        g = self.build_graph(vendors, edges)
        own = {vid: sn.dims.damage for vid, sn in scored.items()}
        r = dict(own)
        for _ in range(self.max_iterations):
            nxt: dict[str, float] = {}
            for vid in scored:
                best = own[vid]
                for _, w, data in g.out_edges(vid, data=True):
                    value = org_damage if w == ORG_SINK_ID else r.get(w, 0.0)
                    best = max(best, value * float(data.get("strength", 0.5)))
                nxt[vid] = best
            delta = max((abs(nxt[v] - r[v]) for v in scored), default=0.0)
            r = nxt
            if delta < self.epsilon:
                break
        return {vid: min(1.0, max(0.0, val)) for vid, val in r.items()}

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
        org_damage: float = 0.0,
    ) -> list[VendorScore]:
        likelihood = self.propagate(scored, edges)
        reach = self.reach(scored, edges, org_damage)
        concentration_ids = concentration_ids or set()
        results: list[VendorScore] = []
        for vid, sn in scored.items():
            chain_likelihood = max(sn.dims.weakness, likelihood.get(vid, sn.dims.weakness))
            chain_damage = max(sn.dims.damage, reach.get(vid, sn.dims.damage))
            chain_risk = self.model.chain_score(sn.dims.access, chain_likelihood, chain_damage)
            # Never report chain risk below standalone (guards float noise).
            chain_risk = max(chain_risk, sn.dims.standalone_risk)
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
                    chain_influx=chain_likelihood - sn.dims.weakness,
                    confidence=sn.dims.confidence,
                    top_paths=paths,
                    unverified=sn.vendor.unverified or sn.vendor.catalog_vendor_id is None,
                    concentration_flag=vid in concentration_ids,
                    chain_reach=chain_damage - sn.dims.damage,
                )
            )
        results.sort(key=lambda s: s.chain_risk, reverse=True)
        return results
