from __future__ import annotations

from vendorchain.domain.entities import CatalogVendor, Organization, VendorInstance
from vendorchain.domain.enums import AccessLevel, ControlType, DataClass, MfaSupport, RoleCategory
from vendorchain.domain.scoring import load_scoring_model, weighted_geometric_mean


def test_weighted_geometric_mean_collapses_on_zero() -> None:
    assert weighted_geometric_mean([0.0, 0.5, 0.5], [1, 1, 1]) == 0.0


def test_scoring_unknown_vendor_higher_weakness() -> None:
    model = load_scoring_model("v1")
    org = Organization(name="Acme", slug="acme", data_criticality=0.7)
    known = VendorInstance(
        org_id=org.id,
        name="KnownCo",
        role_category=RoleCategory.BILLING,
        access_level=AccessLevel.READ,
        data_classes=[DataClass.FINANCIAL],
        catalog_vendor_id="x",
    )
    unknown = VendorInstance(
        org_id=org.id,
        name="Mystery",
        role_category=RoleCategory.BILLING,
        access_level=AccessLevel.READ,
        data_classes=[DataClass.FINANCIAL],
        unverified=True,
    )
    catalog = CatalogVendor(
        slug="knownco",
        name="KnownCo",
        mfa_support=MfaSupport.REQUIRED,
        certs=["SOC2"],
        confidence=0.9,
    )
    sk = model.score_vendor(known, org, catalog)
    su = model.score_vendor(unknown, org, None)
    assert su.weakness > sk.weakness
    assert su.confidence < sk.confidence


def test_controls_reduce_access() -> None:
    model = load_scoring_model("v1")
    org = Organization(name="Acme", slug="acme", data_criticality=0.5)
    base = VendorInstance(
        org_id=org.id,
        name="IT",
        role_category=RoleCategory.IT_SUPPORT,
        access_level=AccessLevel.REMOTE_ADMIN,
        data_classes=[DataClass.CREDENTIALS],
    )
    limited = VendorInstance(
        org_id=org.id,
        name="IT",
        role_category=RoleCategory.IT_SUPPORT,
        access_level=AccessLevel.REMOTE_ADMIN,
        data_classes=[DataClass.CREDENTIALS],
        controls=[ControlType.LEAST_PRIVILEGE, ControlType.IP_ALLOWLIST, ControlType.MFA_ENFORCED],
    )
    sb = model.score_vendor(base, org, None)
    sl = model.score_vendor(limited, org, None)
    assert sl.access < sb.access
    assert sl.standalone_risk <= sb.standalone_risk


def test_risk_in_unit_interval() -> None:
    model = load_scoring_model("v1")
    org = Organization(name="Acme", slug="acme", data_criticality=1.0)
    v = VendorInstance(
        org_id=org.id,
        name="Cloud",
        role_category=RoleCategory.CLOUD,
        access_level=AccessLevel.ADMIN,
        data_classes=[DataClass.CUSTOMER, DataClass.PII],
    )
    s = model.score_vendor(v, org, None)
    for x in (s.access, s.weakness, s.damage, s.standalone_risk, s.confidence):
        assert 0.0 <= x <= 1.0
