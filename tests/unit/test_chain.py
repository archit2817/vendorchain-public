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


def test_no_edges_chain_near_standalone() -> None:
    model = load_scoring_model("v1")
    prop = ChainPropagator(model)
    org = Organization(name="R", slug="r", data_criticality=0.5)
    a = VendorInstance(
        org_id=org.id,
        name="A",
        role_category=RoleCategory.WEBSITE,
        access_level=AccessLevel.READ,
        data_classes=[DataClass.PUBLIC],
    )
    scored = _score_all(model, org, [a])
    scores = prop.build_scores(scored, edges=[])
    assert len(scores) == 1
    # Without edges, chain risk should equal standalone (influx ~ intrinsic only, but
    # combine_chain with low influx stays close). Allow small intrinsic seed.
    assert abs(scores[0].chain_risk - scores[0].standalone_risk) < 0.25


def test_hvac_ranks_higher_with_chain_to_pos() -> None:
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

    alone = prop.build_scores(scored, edges=[])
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
    chained = prop.build_scores(scored, edges=edges)
    chain_rank = {s.vendor_name: i for i, s in enumerate(chained)}

    hvac_chain = next(s for s in chained if s.vendor_name == "HVAC Co")
    hvac_alone = next(s for s in alone if s.vendor_name == "HVAC Co")
    assert hvac_chain.chain_risk >= hvac_alone.standalone_risk
    assert chain_rank["HVAC Co"] <= alone_rank["HVAC Co"]
    assert hvac_chain.top_paths, "expected explainability paths"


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
