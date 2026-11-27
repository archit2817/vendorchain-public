from __future__ import annotations

import pytest

from vendorchain.application.errors import ForbiddenError
from vendorchain.domain.enums import AccessLevel, DataClass, Role, RoleCategory
from vendorchain.infrastructure.container import bootstrap_app, build_container
from vendorchain.infrastructure.db import get_session_factory, reset_engine


@pytest.fixture()
def db_url(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    reset_engine()
    bootstrap_app(url)
    yield url
    reset_engine()


@pytest.fixture()
def app(db_url):
    session = get_session_factory(db_url)()
    c = build_container(session)
    yield c
    c.close()


def test_register_login_and_org_membership(app) -> None:
    user = app.auth.register("owner@example.com", "password12345")
    session = app.auth.login("owner@example.com", "password12345")
    assert session.user_id == user.id
    resolved = app.auth.resolve_user(session.token)
    assert resolved and resolved.email == "owner@example.com"

    org = app.orgs.create_org(user.id, "Acme", "acme", data_criticality=0.6)
    members = app.orgs.list_members(user.id, org.id)
    assert len(members) == 1
    assert members[0].role == Role.OWNER


def test_tenant_isolation(app) -> None:
    a = app.auth.register("a@example.com", "password12345")
    b = app.auth.register("b@example.com", "password12345")
    org_a = app.orgs.create_org(a.id, "OrgA", "org-a")
    org_b = app.orgs.create_org(b.id, "OrgB", "org-b")

    app.vendors.add_vendor(
        a.id,
        org_a.id,
        name="SecretVendor",
        role_category=RoleCategory.CLOUD,
        access_level=AccessLevel.ADMIN,
        data_classes=[DataClass.PII],
    )

    with pytest.raises(ForbiddenError):
        app.vendors.list_vendors(b.id, org_a.id)

    with pytest.raises(ForbiddenError):
        app.orgs.get_org(a.id, org_b.id)

    # Direct repo-style get via service still gated
    vendors_b = app.vendors.list_vendors(b.id, org_b.id)
    assert vendors_b == []


def test_invite_existing_user(app) -> None:
    owner = app.auth.register("owner2@example.com", "password12345")
    analyst = app.auth.register("analyst@example.com", "password12345")
    org = app.orgs.create_org(owner.id, "Team", "team-x")
    invite = app.orgs.invite_member(owner.id, org.id, "analyst@example.com", Role.ANALYST)
    assert invite.accepted_at is not None
    members = app.orgs.list_members(owner.id, org.id)
    assert {m.user_id for m in members} == {owner.id, analyst.id}


def test_catalog_seeded(app) -> None:
    cats = app.catalog.list_all()
    assert len(cats) >= 20
    assert app.catalog.get_by_slug("fazio-mechanical") is not None
