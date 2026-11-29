from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise

import networkx as nx

from vendorchain.domain.entities import (
    ORG_DISPLAY_NAME,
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

    def _noisy_or_fixed_point(
        self,
        g: nx.DiGraph,
        own: dict[str, float],
        skip: str | None = None,
        fixed: dict[str, float] | None = None,
    ) -> dict[str, float]:
        """Jacobi iteration of P_v = 1 - (1 - q_v) * prod_u (1 - P_u * s_uv * damping).

        ``skip`` removes one vendor from the graph, so nothing can flow through it.
        ``fixed`` holds vendors whose values are already final; they are not updated.
        Updates use the previous round's values, so the result does not depend on
        edge order; the map is monotone and bounded, so it converges.
        """
        fixed = fixed or {}
        nodes = [v for v in own if v != skip and v not in fixed]
        p = {v: own[v] for v in nodes}
        p.update({v: val for v, val in fixed.items() if v != skip})
        for _ in range(self.max_iterations):
            nxt: dict[str, float] = {v: val for v, val in fixed.items() if v != skip}
            for vid in nodes:
                keep = 1.0 - own[vid]
                for u, _, data in g.in_edges(vid, data=True):
                    if u not in p:
                        continue
                    keep *= 1.0 - p[u] * float(data.get("strength", 0.5)) * self.damping
                nxt[vid] = 1.0 - keep
            delta = max((abs(nxt[v] - p[v]) for v in nodes), default=0.0)
            p = nxt
            if delta < self.epsilon:
                break
        return p

    def propagate(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
        g: nx.DiGraph | None = None,
    ) -> dict[str, float]:
        """Chain likelihood: probability each vendor is compromised, own or inherited.

        Edge u -> v means u holds trust into v, so a compromise of u can reach v.
        Each vendor starts from its own weakness q_v and combines inbound compromise
        by noisy-OR:  P_v = 1 - (1 - q_v) * prod_u (1 - P_u * strength_uv * damping).

        Cycles: plain iteration on a cycle A <-> B lets A's own weakness travel to B
        and back, so A would count its own weakness twice. To prevent that, each
        in-neighbour's probability is computed on the graph with v removed (a
        "cavity" estimate), so no path into v can pass through v itself. On graphs
        without cycles this gives exactly the same numbers as plain iteration.
        Limitation: echoes inside other cycles that do not include v are still
        counted once more than an exact computation would.
        """
        if g is None:
            g = self.build_graph([s.vendor for s in scored.values()], edges)
        own = {vid: sn.dims.weakness for vid, sn in scored.items()}

        def combine(vid: str, inbound: dict[str, float]) -> float:
            keep = 1.0 - own[vid]
            for u, _, data in g.in_edges(vid, data=True):
                if u in inbound:
                    keep *= 1.0 - inbound[u] * float(data.get("strength", 0.5)) * self.damping
            return 1.0 - keep

        cond = nx.condensation(g)
        result: dict[str, float] = {}
        # Visit groups of mutually reachable vendors upstream-first, so every vendor
        # outside a cycle combines its in-neighbours' already-corrected values.
        for comp_id in nx.topological_sort(cond):
            members = [n for n in cond.nodes[comp_id]["members"] if n in own]
            if len(members) == 1 and not g.has_edge(members[0], members[0]):
                vid = members[0]
                result[vid] = combine(vid, result)
                continue
            # Only vendors from earlier (upstream) groups are final; members of this
            # group are left out so their values can't carry v's own weakness back.
            finished = dict(result)
            for vid in members:
                cavity = self._noisy_or_fixed_point(g, own, skip=vid, fixed=finished)
                result[vid] = combine(vid, cavity)
        return {vid: min(1.0, max(0.0, val)) for vid, val in result.items()}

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
        g: nx.DiGraph | None = None,
    ) -> list[RiskPath]:
        """Strongest routes from a vendor into the organization, best first.

        A path's attenuation is the product of its edge strengths, the same factor
        that reach (chain damage) applies, so the path shown is the one that drives
        the score. Paths come from Yen's k-shortest simple paths on -log(strength),
        so they arrive in order of decreasing attenuation and none is missed.
        """
        if g is None:
            g = self.build_graph([s.vendor for s in scored.values()], edges)
        if vendor_id not in g or ORG_SINK_ID not in g:
            return []

        # Weight -log(strength) turns "largest product" into "shortest path".
        h = nx.DiGraph()
        h.add_nodes_from(g.nodes)
        for u, v, data in g.edges(data=True):
            strength = float(data.get("strength", 0.5))
            if strength > 0 and u != v:
                h.add_edge(u, v, cost=-math.log(min(1.0, strength)), strength=strength)
        if not nx.has_path(h, vendor_id, ORG_SINK_ID):
            return []

        name_of = {vid: sn.vendor.name for vid, sn in scored.items()}
        name_of[ORG_SINK_ID] = ORG_DISPLAY_NAME
        found: list[RiskPath] = []
        for nodes in nx.shortest_simple_paths(h, vendor_id, ORG_SINK_ID, weight="cost"):
            atten = math.prod(h[a][b]["strength"] for a, b in pairwise(nodes))
            if atten < self.path_cutoff:
                break  # paths arrive strongest first, so the rest are weaker still
            if len(nodes) - 1 > self.max_depth:
                continue
            steps = [PathStep(vendor_id=n, vendor_name=name_of.get(n, n)) for n in nodes]
            found.append(RiskPath(nodes=steps, attenuation=atten))
            if len(found) >= self.top_k:
                break
        return found

    def build_scores(
        self,
        scored: dict[str, ScoredNode],
        edges: list[TrustEdge],
        concentration_ids: set[str] | None = None,
        org_damage: float = 0.0,
    ) -> list[VendorScore]:
        g = self.build_graph([s.vendor for s in scored.values()], edges)
        likelihood = self.propagate(scored, edges, g)
        reach = self.reach(scored, edges, org_damage)
        concentration_ids = concentration_ids or set()
        results: list[VendorScore] = []
        for vid, sn in scored.items():
            chain_likelihood = max(sn.dims.weakness, likelihood.get(vid, sn.dims.weakness))
            chain_damage = max(sn.dims.damage, reach.get(vid, sn.dims.damage))
            chain_risk = self.model.chain_score(sn.dims.access, chain_likelihood, chain_damage)
            # Never report chain risk below standalone (guards float noise).
            chain_risk = max(chain_risk, sn.dims.standalone_risk)
            paths = self.top_paths_to_org(scored, edges, vid, g)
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
