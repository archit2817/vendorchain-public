from __future__ import annotations

from vendorchain.domain.chain import ChainPropagator, ScoredNode
from vendorchain.domain.entities import Organization, TrustEdge, VendorInstance
from vendorchain.domain.enums import AccessLevel, AttackPathTag, DataClass, RoleCategory
from vendorchain.domain.policies import RecommendationPolicy
from vendorchain.domain.scoring import load_scoring_model


def _score_all(model, org, vendors, catalogs=None):
    catalogs = catalogs or {}
    return {
        v.id: ScoredNode(vendor=v, dims=model.score_vendor(v, org, catalogs.get(v.id)))
        for v in vendors
    }


def test_chain_raises_entry_vendor_and_receiver() -> None:
    """HVAC -> POS -> ORG: HVAC gains reach (lateral), POS inherits likelihood."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="TargetLike", slug="target", data_criticality=0.9)
    hvac = VendorInstance(
        org_id=org.id,
        name="HVAC Co",
        role_category=RoleCategory.HVAC,
        access_level=AccessLevel.REMOTE_ADMIN,
        data_classes=[DataClass.CREDENTIALS],
        unverified=True,
    )
    pos = VendorInstance(
        org_id=org.id,
        name="POS Network",
        role_category=RoleCategory.PAYMENTS,
        access_level=AccessLevel.ADMIN,
        data_classes=[DataClass.FINANCIAL, DataClass.CUSTOMER],
    )
    harmless = VendorInstance(
        org_id=org.id,
        name="Menu Printer",
        role_category=RoleCategory.OTHER,
        access_level=AccessLevel.READ,
        data_classes=[DataClass.PUBLIC],
    )
    vendors = [hvac, pos, harmless]
    scored = _score_all(model, org, vendors)

    alone = prop.build_scores(scored, edges=[], org_damage=org.data_criticality)
    alone_rank = {s.vendor_name: i for i, s in enumerate(sorted(alone, key=lambda x: x.standalone_risk, reverse=True))}

    edges = [
        TrustEdge(
            org_id=org.id,
            from_vendor_id=hvac.id,
            to_vendor_id=pos.id,
            strength=0.9,
            attack_path_tag=AttackPathTag.REMOTE_ACCESS,
        ),
        TrustEdge(
            org_id=org.id,
            from_vendor_id=pos.id,
            to_vendor_id=None,
            strength=1.0,
            attack_path_tag=AttackPathTag.STOLEN_LOGIN,
        ),
    ]
    chained = prop.build_scores(scored, edges=edges, org_damage=org.data_criticality)
    chain_rank = {s.vendor_name: i for i, s in enumerate(chained)}

    by_name = {s.vendor_name: s for s in chained}
    hvac, pos_s, printer = by_name["HVAC Co"], by_name["POS Network"], by_name["Menu Printer"]
    # Entry vendor: what it can reach through POS raises its damage and risk.
    assert hvac.chain_reach > 0
    assert hvac.chain_risk > hvac.standalone_risk
    # Receiver: compromise inherited from HVAC raises its likelihood and risk.
    assert pos_s.chain_influx > 0
    assert pos_s.chain_risk > pos_s.standalone_risk
    # A vendor with no edges is unaffected, and the chain view never ranks the
    # HVAC vendor below an unconnected low-risk vendor.
    assert printer.chain_risk == printer.standalone_risk
    assert chain_rank["HVAC Co"] < chain_rank["Menu Printer"]
    assert alone_rank["HVAC Co"] <= len(chained)
    assert hvac.top_paths, "expected explainability paths"


def test_cycle_does_not_explode() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.5)
    a = VendorInstance(
        org_id=org.id, name="A", role_category=RoleCategory.CLOUD,
        access_level=AccessLevel.WRITE, data_classes=[DataClass.INTERNAL],
    )
    b = VendorInstance(
        org_id=org.id, name="B", role_category=RoleCategory.EMAIL,
        access_level=AccessLevel.WRITE, data_classes=[DataClass.INTERNAL],
    )
    scored = _score_all(model, org, [a, b])
    edges = [
        TrustEdge(org_id=org.id, from_vendor_id=a.id, to_vendor_id=b.id, strength=0.9),
        TrustEdge(org_id=org.id, from_vendor_id=b.id, to_vendor_id=a.id, strength=0.9),
        TrustEdge(org_id=org.id, from_vendor_id=a.id, to_vendor_id=None, strength=0.5),
    ]
    scores = prop.build_scores(scored, edges=edges)
    for s in scores:
        assert 0.0 <= s.chain_risk <= 1.0
        assert 0.0 <= s.chain_influx <= 1.0


def test_recommendation_policy_flags_remote_admin() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    policy = RecommendationPolicy(model)
    org = Organization(name="O", slug="o", data_criticality=0.5)
    v = VendorInstance(
        org_id=org.id,
        name="MSP",
        role_category=RoleCategory.IT_SUPPORT,
        access_level=AccessLevel.REMOTE_ADMIN,
        data_classes=[DataClass.CREDENTIALS],
        unverified=True,
    )
    scored = _score_all(model, org, [v])
    scores = prop.build_scores(scored, edges=[
        TrustEdge(org_id=org.id, from_vendor_id=v.id, to_vendor_id=None, strength=0.8),
    ])
    recs = policy.recommend(scores, {v.id: v})
    assert recs[0].action.value in {"limit", "remove"}


# --- Chain propagation regression tests (fix: edges must change scores) -------

def _vendor(org, name, role=RoleCategory.OTHER, access=AccessLevel.WRITE,
            data=(DataClass.INTERNAL,), unverified=False):
    return VendorInstance(org_id=org.id, name=name, role_category=role,
                          access_level=access, data_classes=list(data), unverified=unverified)


def test_no_edges_chain_equals_standalone_exactly() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.8)
    vendors = [_vendor(org, "A"), _vendor(org, "B", access=AccessLevel.ADMIN, unverified=True)]
    for s in prop.build_scores(_score_all(model, org, vendors), edges=[], org_damage=0.8):
        assert s.chain_risk == s.standalone_risk
        assert s.chain_influx == 0.0 and s.chain_reach == 0.0


def test_removing_edges_changes_scores() -> None:
    """Guards the original bug: trust edges had no effect on any score."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.9)
    msp = _vendor(org, "MSP", RoleCategory.IT_SUPPORT, AccessLevel.REMOTE_ADMIN,
                  (DataClass.CREDENTIALS,), unverified=True)
    payroll = _vendor(org, "Payroll", RoleCategory.PAYROLL, AccessLevel.WRITE, (DataClass.PII,))
    scored = _score_all(model, org, [msp, payroll])
    edges = [TrustEdge(org_id=org.id, from_vendor_id=msp.id, to_vendor_id=payroll.id, strength=0.8)]
    with_edges = {s.vendor_name: s.chain_risk for s in prop.build_scores(scored, edges, org_damage=0.9)}
    without = {s.vendor_name: s.chain_risk for s in prop.build_scores(scored, [], org_damage=0.9)}
    assert with_edges["Payroll"] > without["Payroll"] + 0.01


def test_fourth_party_weakness_raises_likelihood_with_edge_strength() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.6)
    rmm = _vendor(org, "RMM tool", RoleCategory.IT_SUPPORT, AccessLevel.REMOTE_ADMIN, unverified=True)
    msp = _vendor(org, "MSP", RoleCategory.IT_SUPPORT, AccessLevel.ADMIN)
    scored = _score_all(model, org, [rmm, msp])

    def influx(strength):
        e = [TrustEdge(org_id=org.id, from_vendor_id=rmm.id, to_vendor_id=msp.id, strength=strength)]
        return next(s for s in prop.build_scores(scored, e) if s.vendor_name == "MSP").chain_influx

    assert 0 < influx(0.3) < influx(0.9)


def test_reach_lifts_low_damage_vendor_into_critical_org() -> None:
    """Target pattern: a low-damage contractor with a path into a critical org."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="Retailer", slug="r", data_criticality=0.95)
    hvac = _vendor(org, "HVAC", RoleCategory.HVAC, AccessLevel.READ, (DataClass.INTERNAL,))
    other = _vendor(org, "Analytics", RoleCategory.OTHER, AccessLevel.WRITE, (DataClass.PII,))
    scored = _score_all(model, org, [hvac, other])
    edges = [TrustEdge(org_id=org.id, from_vendor_id=hvac.id, to_vendor_id=None, strength=0.95)]
    s = {x.vendor_name: x for x in prop.build_scores(scored, edges, org_damage=0.95)}
    assert s["HVAC"].chain_reach > 0
    assert s["HVAC"].chain_risk > s["HVAC"].standalone_risk
    assert s["Analytics"].chain_risk == s["Analytics"].standalone_risk


def test_edge_order_does_not_change_scores() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.7)
    a, b, c = (_vendor(org, n, unverified=True) for n in "ABC")
    scored = _score_all(model, org, [a, b, c])
    edges = [
        TrustEdge(org_id=org.id, from_vendor_id=a.id, to_vendor_id=c.id, strength=0.7),
        TrustEdge(org_id=org.id, from_vendor_id=b.id, to_vendor_id=c.id, strength=0.9),
        TrustEdge(org_id=org.id, from_vendor_id=c.id, to_vendor_id=None, strength=0.8),
    ]
    fwd = {s.vendor_name: s.chain_risk for s in prop.build_scores(scored, edges, org_damage=0.7)}
    rev = {s.vendor_name: s.chain_risk for s in prop.build_scores(scored, edges[::-1], org_damage=0.7)}
    assert fwd == rev


def test_chain_never_below_standalone_on_dense_graph() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.5)
    vs = [_vendor(org, f"V{i}", unverified=i % 2 == 0) for i in range(6)]
    scored = _score_all(model, org, vs)
    edges = [TrustEdge(org_id=org.id, from_vendor_id=u.id, to_vendor_id=w.id, strength=0.6)
             for u in vs for w in vs if u is not w]
    for s in prop.build_scores(scored, edges, org_damage=0.5):
        assert s.standalone_risk <= s.chain_risk <= 1.0


def test_cycle_does_not_count_own_weakness_twice() -> None:
    """A <-> B must give A the same likelihood as B -> A alone (B adds nothing new)."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.6)
    a, b = _vendor(org, "A", unverified=True), _vendor(org, "B", unverified=True)
    scored = _score_all(model, org, [a, b])
    one_way = [TrustEdge(org_id=org.id, from_vendor_id=b.id, to_vendor_id=a.id, strength=1.0)]
    both = one_way + [TrustEdge(org_id=org.id, from_vendor_id=a.id, to_vendor_id=b.id, strength=1.0)]
    assert abs(prop.propagate(scored, both)[a.id] - prop.propagate(scored, one_way)[a.id]) < 1e-9


def test_acyclic_graph_matches_plain_iteration() -> None:
    """The cycle correction must not change scores on graphs without cycles."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.6)
    vs = [_vendor(org, f"V{i}", unverified=i % 2 == 0) for i in range(5)]
    scored = _score_all(model, org, vs)
    edges = [TrustEdge(org_id=org.id, from_vendor_id=vs[i].id, to_vendor_id=vs[j].id, strength=0.7)
             for i in range(5) for j in range(i + 1, 5)]
    g = prop.build_graph(vs, edges)
    plain = prop._noisy_or_fixed_point(g, {k: s.dims.weakness for k, s in scored.items()})
    got = prop.propagate(scored, edges)
    assert all(abs(got[k] - plain[k]) < 1e-9 for k in got)


def test_top_path_is_strongest_route() -> None:
    """Shown path must be the strongest route (product of strengths), as reach uses."""
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="O", slug="o", data_criticality=0.9)
    entry = _vendor(org, "Entry")
    weak_hop = _vendor(org, "WeakHop", unverified=True)
    strong_hop = _vendor(org, "StrongHop")
    scored = _score_all(model, org, [entry, weak_hop, strong_hop])
    edges = [
        TrustEdge(org_id=org.id, from_vendor_id=entry.id, to_vendor_id=None, strength=0.3),
        TrustEdge(org_id=org.id, from_vendor_id=entry.id, to_vendor_id=weak_hop.id, strength=0.5),
        TrustEdge(org_id=org.id, from_vendor_id=weak_hop.id, to_vendor_id=None, strength=0.5),
        TrustEdge(org_id=org.id, from_vendor_id=entry.id, to_vendor_id=strong_hop.id, strength=0.9),
        TrustEdge(org_id=org.id, from_vendor_id=strong_hop.id, to_vendor_id=None, strength=0.9),
    ]
    paths = prop.top_paths_to_org(scored, edges, entry.id)
    assert [s.vendor_name for s in paths[0].nodes] == ["Entry", "StrongHop", "Your business"]
    assert abs(paths[0].attenuation - 0.81) < 1e-9
    assert [p.attenuation for p in paths] == sorted((p.attenuation for p in paths), reverse=True)


def test_influx_thresholds_come_from_config() -> None:
    model = load_scoring_model("v1")
    cfg = model.recommendation_config
    assert cfg["it_inbound_influx"] == 0.2 and cfg["segment_influx"] == 0.15
