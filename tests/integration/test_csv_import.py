from __future__ import annotations

import pytest

from vendorchain.application.csv_import import import_vendors_csv
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine

CSV = """name,role_category,access_level,data_classes,catalog_slug,can_reach,strength
Toast POS,payments,admin,financial|customer|pii,toast,Your business,1.0
Gusto Payroll,payroll,write,pii|financial,gusto,Your business,0.7
Local IT MSP,it_support,remote_admin,credentials|internal,local-msp,Toast POS|Gusto Payroll|Your business,0.85
CoolAir HVAC Portal,hvac,read,internal,,Local IT MSP,0.4
"""


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'csv.db'}"
    reset_engine()
    bootstrap_app(url)
    session = get_session_factory(url)()
    c = build_container(session)
    yield c
    c.close()
    reset_engine()


def test_csv_import_builds_chain_and_ranking(app) -> None:
    user = app.auth.register("csv@example.com", "password12345")
    org = app.orgs.create_org(
        user.id, "CSV Cafe", "csv-cafe", industry="restaurant", data_criticality=0.6
    )
    result = import_vendors_csv(
        actor_id=user.id,
        org_id=org.id,
        csv_text=CSV,
        vendors_svc=app.vendors,
    )
    assert result.vendors_created == 4
    assert result.edges_created >= 5

    vendors = app.vendors.list_vendors(user.id, org.id)
    edges = app.vendors.list_edges(user.id, org.id)
    assert len(vendors) == 4
    assert len(edges) >= 5

    run = app.assessments.run_baseline(user.id, org.id)
    assert run.scores
    msp = next(s for s in run.scores if "MSP" in s.vendor_name)
    assert msp.chain_risk >= msp.standalone_risk
    assert msp.top_paths
