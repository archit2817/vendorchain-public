from __future__ import annotations

import pytest

from vendorchain.application.fixture_loader import create_org_from_fixture
from vendorchain.domain.enums import AccessLevel, ControlType
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'assess.db'}"
    reset_engine()
    bootstrap_app(url)
    session = get_session_factory(url)()
    c = build_container(session)
    yield c
    c.close()
    reset_engine()


def test_target_fixture_flags_hvac_in_chain(app) -> None:
    user = app.auth.register("demo@example.com", "password12345")
    org_id = create_org_from_fixture(
        actor_id=user.id,
        fixture_name="target_2013.json",
        org_svc=app.orgs,
        vendors_svc=app.vendors,
        catalog=app.catalog,
        as_example=False,
    )
    run = app.assessments.run_baseline(user.id, org_id)
    top = run.scores[0]
    assert "HVAC" in top.vendor_name or "Fazio" in top.vendor_name
    alone_order = sorted(run.scores, key=lambda s: s.standalone_risk, reverse=True)
    # Chain view should surface HVAC at least as high as standalone relative to harmless portal
    hvac = next(s for s in run.scores if "Fazio" in s.vendor_name or "HVAC" in s.vendor_name)
    portal = next(s for s in run.scores if "Supplier" in s.vendor_name)
    assert hvac.chain_risk >= portal.chain_risk
    assert hvac.top_paths
    assert alone_order


def test_what_if_reduces_msp_risk(app) -> None:
    user = app.auth.register("rest@example.com", "password12345")
    org_id = create_org_from_fixture(
        actor_id=user.id,
        fixture_name="restaurant.json",
        org_svc=app.orgs,
        vendors_svc=app.vendors,
        catalog=app.catalog,
        as_example=False,
    )
    baseline = app.assessments.run_baseline(user.id, org_id)
    msp = next(s for s in baseline.scores if "MSP" in s.vendor_name)
    patched = app.scenarios.run_what_if(
        user.id,
        org_id,
        label="limit MSP remote admin",
        parent_run_id=baseline.id,
        reduce_access={msp.vendor_id: AccessLevel.READ},
        add_controls={msp.vendor_id: [ControlType.MFA_ENFORCED, ControlType.IP_ALLOWLIST]},
    )
    msp2 = next(s for s in patched.scores if s.vendor_id == msp.vendor_id)
    assert msp2.chain_risk <= msp.chain_risk
    assert patched.kind.value == "what_if"
