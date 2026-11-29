"""Editing a business's criticality after creation, and the "Your business" label."""
from __future__ import annotations

import pytest
from fastapi import HTTPException, Response
from pydantic import ValidationError

from vendorchain.adapters.web.api import (
    OrgUpdateIn,
    RegisterIn,
    WhatIfIn,
    _run_out,
    list_runs,
    org_summary,
    register,
    update_org,
    what_if,
)
from vendorchain.application.csv_import import import_vendors_csv
from vendorchain.domain.entities import ORG_SINK_ID, PathStep, RiskPath
from vendorchain.domain.enums import AssessmentKind, Role
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine

CSV = """name,role_category,access_level,data_classes,catalog_slug,can_reach,strength
Local IT MSP,it_support,remote_admin,credentials|internal,,Toast POS|Your business,0.85
Toast POS,payments,admin,financial|customer|pii,,Your business,1.0
"""


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    reset_engine()
    bootstrap_app(url)
    c = build_container(get_session_factory(url)())
    yield c
    c.close()
    reset_engine()


def _owner_with_vendors(app, email="owner@example.com"):
    out = register(
        RegisterIn(email=email, password="password12345", business_name="Pin Palace", data_criticality=0.6),
        Response(),
        app,
    )
    user = app.auth.resolve_user(app.auth.login(email, "password12345").token)
    import_vendors_csv(actor_id=user.id, org_id=out["org_id"], csv_text=CSV, vendors_svc=app.vendors)
    app.assessments.run_baseline(user.id, out["org_id"])
    return user, out["org_id"]


def test_owner_can_change_criticality_and_ranking_is_rescored(app) -> None:
    user, org_id = _owner_with_vendors(app)
    before = app.assessments.list_runs(user.id, org_id, limit=1)[0]

    out = update_org(org_id, OrgUpdateIn(data_criticality=0.85), user, app)

    assert out == {"id": org_id, "data_criticality": 0.85, "rescored": True}
    assert org_summary(org_id, user, app)["org"]["data_criticality"] == 0.85
    after = app.assessments.list_runs(user.id, org_id, limit=1)[0]
    assert after.id != before.id
    chain = lambda run: {s.vendor_name: s.chain_risk for s in run.scores}
    assert all(chain(after)[v] > chain(before)[v] for v in chain(before))


def test_no_vendors_saves_without_rescoring(app) -> None:
    out = register(
        RegisterIn(email="empty@example.com", password="password12345", business_name="Empty"),
        Response(),
        app,
    )
    user = app.auth.resolve_user(app.auth.login("empty@example.com", "password12345").token)
    res = update_org(out["org_id"], OrgUpdateIn(data_criticality=0.35), user, app)
    assert res["rescored"] is False
    assert list_runs(out["org_id"], None, user, app) == []


def test_out_of_range_criticality_is_rejected() -> None:
    with pytest.raises(ValidationError):
        OrgUpdateIn(data_criticality=1.5)
    with pytest.raises(ValidationError):
        OrgUpdateIn(data_criticality=-0.1)


def test_non_owner_cannot_change_criticality(app) -> None:
    owner, org_id = _owner_with_vendors(app)
    register(RegisterIn(email="analyst@example.com", password="password12345"), Response(), app)
    app.orgs.invite_member(owner.id, org_id, "analyst@example.com", role=Role.ANALYST)
    analyst = app.auth.resolve_user(app.auth.login("analyst@example.com", "password12345").token)
    with pytest.raises(HTTPException):
        update_org(org_id, OrgUpdateIn(data_criticality=0.35), analyst, app)
    assert org_summary(org_id, owner, app)["org"]["data_criticality"] == 0.6


def test_paths_and_advice_say_your_business(app) -> None:
    user, org_id = _owner_with_vendors(app)
    run = _run_out(app.assessments.list_runs(user.id, org_id, limit=1)[0])
    assert all(s["path"].endswith("Your business") for s in run["scores"])
    assert "ORG" not in " ".join(a["why"] for a in run["advice"])
    assert any("Top path into your business:" in a["why"] for a in run["advice"])


def test_runs_saved_with_old_org_label_are_relabeled(app) -> None:
    user, org_id = _owner_with_vendors(app)
    run = app.assessments.list_runs(user.id, org_id, limit=1)[0]
    s = run.scores[0]
    s.top_paths = [RiskPath(nodes=[PathStep(vendor_id=s.vendor_id, vendor_name=s.vendor_name),
                                   PathStep(vendor_id=ORG_SINK_ID, vendor_name="ORG")], attenuation=1.0)]
    run.recommendations[0].rationale = f"Top path to ORG: {s.vendor_name} → ORG."
    out = _run_out(run)
    assert out["scores"][0]["path"] == f"{s.vendor_name} → Your business"
    assert out["advice"][0]["why"] == f"Top path into your business: {s.vendor_name} → Your business."


def test_try_a_fix_does_not_replace_the_current_ranking(app) -> None:
    """After a what-if, Home and Your ranking must still show the real (baseline) ranking."""
    user, org_id = _owner_with_vendors(app)
    baseline = app.assessments.latest_baseline(user.id, org_id)
    msp = next(s for s in baseline.scores if s.vendor_name == "Local IT MSP")

    fix = what_if(org_id, WhatIfIn(vendor_id=msp.vendor_id, access_level="read",
                                   controls=["mfa_enforced"]), user, app)

    # The what-if is saved and is the newest run overall...
    assert app.assessments.list_runs(user.id, org_id, limit=1)[0].kind == AssessmentKind.WHAT_IF
    # ...but everything that shows "the ranking" still uses the baseline.
    assert app.assessments.latest_baseline(user.id, org_id).id == baseline.id
    shown = list_runs(org_id, AssessmentKind.BASELINE, user, app)
    assert [r["id"] for r in shown] == [baseline.id]
    summary = org_summary(org_id, user, app)
    assert summary["top"]["chain"] == baseline.scores[0].chain_risk
    # The what-if is compared against the baseline, not against an earlier what-if.
    assert app.assessments.get_run(user.id, org_id, fix["id"]).parent_run_id == baseline.id
    # Unfiltered history still lists both.
    assert {r["kind"] for r in list_runs(org_id, None, user, app)} == {"baseline", "what_if"}
