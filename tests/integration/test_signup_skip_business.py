"""Sign-up without a business, then add one later from the app."""
from __future__ import annotations

import pytest
from fastapi import Response

from vendorchain.adapters.web.api import OrgIn, RegisterIn, create_org, me, register
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine


@pytest.fixture()
def app(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    reset_engine()
    bootstrap_app(url)
    session = get_session_factory(url)()
    c = build_container(session)
    yield c
    c.close()
    reset_engine()


def test_register_without_business_creates_no_org(app) -> None:
    out = register(RegisterIn(email="skip@example.com", password="password12345"), Response(), app)
    assert out["ok"] is True
    assert out["org_id"] is None
    user = app.auth.resolve_user(app.auth.login("skip@example.com", "password12345").token)
    assert me(user, app)["orgs"] == []


def test_blank_business_name_is_treated_as_skip(app) -> None:
    out = register(
        RegisterIn(email="blank@example.com", password="password12345", business_name="   "),
        Response(),
        app,
    )
    assert out["org_id"] is None


def test_add_business_later_without_slug(app) -> None:
    register(RegisterIn(email="later@example.com", password="password12345"), Response(), app)
    user = app.auth.resolve_user(app.auth.login("later@example.com", "password12345").token)

    first = create_org(OrgIn(name="Pin Palace", data_criticality=0.85), user, app)
    assert first["slug"] == "pin-palace"
    # Same name again gets a unique short id instead of a "slug taken" error.
    second = create_org(OrgIn(name="Pin Palace", data_criticality=0.35), user, app)
    assert second["slug"] == "pin-palace-1"

    orgs = {o["slug"]: o for o in me(user, app)["orgs"]}
    assert orgs["pin-palace"]["data_criticality"] == 0.85
    assert orgs["pin-palace-1"]["data_criticality"] == 0.35
    assert all(o["role"] == "owner" for o in orgs.values())


def test_register_with_business_still_works(app) -> None:
    out = register(
        RegisterIn(
            email="full@example.com",
            password="password12345",
            business_name="River Bend Bistro",
            industry="restaurant",
            data_criticality=0.6,
        ),
        Response(),
        app,
    )
    assert out["org_id"] is not None
    assert out["org_name"] == "River Bend Bistro"


def test_long_business_name_cut_at_space_still_gets_valid_slug(app) -> None:
    """A name whose 80th slug character is a hyphen must not produce 'xxx-'."""
    out = register(
        RegisterIn(email="long@example.com", password="password12345", business_name="x" * 79 + " y" * 5),
        Response(),
        app,
    )
    assert out["org_id"] is not None
    user = app.auth.resolve_user(app.auth.login("long@example.com", "password12345").token)
    slug = me(user, app)["orgs"][0]["slug"]
    assert slug == "x" * 79
