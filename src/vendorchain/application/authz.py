from __future__ import annotations

from vendorchain.application.errors import ForbiddenError, NotFoundError
from vendorchain.application.ports import MembershipRepo, OrgRepo
from vendorchain.domain.entities import Membership, Organization
from vendorchain.domain.enums import Role, WRITE_ROLES


def require_membership(
    memberships: MembershipRepo,
    org_id: str,
    user_id: str,
) -> Membership:
    m = memberships.get(org_id, user_id)
    if not m:
        raise ForbiddenError("not a member of this organization")
    return m


def require_roles(
    memberships: MembershipRepo,
    org_id: str,
    user_id: str,
    allowed: set[Role] | frozenset[Role],
) -> Membership:
    m = require_membership(memberships, org_id, user_id)
    if m.role not in allowed:
        raise ForbiddenError(f"role {m.role.value} not permitted")
    return m


def require_write(memberships: MembershipRepo, org_id: str, user_id: str) -> Membership:
    return require_roles(memberships, org_id, user_id, WRITE_ROLES)


def require_owner(memberships: MembershipRepo, org_id: str, user_id: str) -> Membership:
    return require_roles(memberships, org_id, user_id, frozenset({Role.OWNER}))


def require_org(orgs: OrgRepo, org_id: str) -> Organization:
    org = orgs.get_by_id(org_id)
    if not org:
        raise NotFoundError("organization not found")
    return org
