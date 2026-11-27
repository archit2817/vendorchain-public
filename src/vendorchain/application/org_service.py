from __future__ import annotations

import re
from datetime import timedelta

from vendorchain.application.authz import require_membership, require_org, require_owner
from vendorchain.application.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from vendorchain.application.ports import (
    AuditRepo,
    InviteRepo,
    MembershipRepo,
    OrgRepo,
    UnitOfWork,
    UserRepo,
)
from vendorchain.domain.entities import AuditEvent, InviteToken, Membership, Organization, utcnow
from vendorchain.domain.enums import Role
from vendorchain.infrastructure.crypto import new_token

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class OrgService:
    def __init__(
        self,
        orgs: OrgRepo,
        memberships: MembershipRepo,
        invites: InviteRepo,
        users: UserRepo,
        audit: AuditRepo,
        uow: UnitOfWork,
    ) -> None:
        self.orgs = orgs
        self.memberships = memberships
        self.invites = invites
        self.users = users
        self.audit = audit
        self.uow = uow

    def create_org(
        self,
        actor_id: str,
        name: str,
        slug: str,
        industry: str = "other",
        data_criticality: float = 0.5,
        size_band: str = "small",
    ) -> Organization:
        name = name.strip()
        slug = slug.strip().lower()
        if not name or len(name) > 200:
            raise ValidationError("invalid org name")
        if not _SLUG_RE.match(slug):
            raise ValidationError("slug must be lowercase alphanumeric with hyphens")
        if self.orgs.get_by_slug(slug):
            raise ConflictError("slug already taken")
        if not 0.0 <= data_criticality <= 1.0:
            raise ValidationError("data_criticality must be in [0,1]")
        org = Organization(
            name=name,
            slug=slug,
            industry=industry,
            data_criticality=data_criticality,
            size_band=size_band,
        )
        self.orgs.add(org)
        self.memberships.add(
            Membership(org_id=org.id, user_id=actor_id, role=Role.OWNER)
        )
        self.audit.add(
            AuditEvent(
                org_id=org.id,
                actor_id=actor_id,
                action="org.create",
                payload={"name": name, "slug": slug},
            )
        )
        self.uow.commit()
        return org

    def list_memberships_for_user(self, user_id: str) -> list[Membership]:
        return self.memberships.list_for_user(user_id)

    def get_org(self, actor_id: str, org_id: str) -> Organization:
        require_membership(self.memberships, org_id, actor_id)
        return require_org(self.orgs, org_id)

    def update_org_profile(
        self,
        actor_id: str,
        org_id: str,
        *,
        name: str | None = None,
        industry: str | None = None,
        data_criticality: float | None = None,
        size_band: str | None = None,
    ) -> Organization:
        require_owner(self.memberships, org_id, actor_id)
        org = require_org(self.orgs, org_id)
        if name is not None:
            org.name = name.strip()
        if industry is not None:
            org.industry = industry
        if data_criticality is not None:
            if not 0.0 <= data_criticality <= 1.0:
                raise ValidationError("data_criticality must be in [0,1]")
            org.data_criticality = data_criticality
        if size_band is not None:
            org.size_band = size_band
        self.orgs.update(org)
        self.audit.add(
            AuditEvent(org_id=org_id, actor_id=actor_id, action="org.update", payload={})
        )
        self.uow.commit()
        return org

    def list_members(self, actor_id: str, org_id: str) -> list[Membership]:
        require_membership(self.memberships, org_id, actor_id)
        return self.memberships.list_for_org(org_id)

    def invite_member(
        self,
        actor_id: str,
        org_id: str,
        email: str,
        role: Role = Role.ANALYST,
        days_valid: int = 14,
    ) -> InviteToken:
        require_owner(self.memberships, org_id, actor_id)
        if role == Role.OWNER:
            raise ValidationError("cannot invite as owner; transfer ownership separately")
        email = email.strip().lower()
        # If user already exists, add membership immediately
        existing = self.users.get_by_email(email)
        if existing:
            if self.memberships.get(org_id, existing.id):
                raise ConflictError("user already a member")
            self.memberships.add(
                Membership(
                    org_id=org_id,
                    user_id=existing.id,
                    role=role,
                    invited_by=actor_id,
                )
            )
            invite = InviteToken(
                org_id=org_id,
                email=email,
                role=role,
                token=new_token(16),
                created_by=actor_id,
                expires_at=utcnow() + timedelta(days=days_valid),
                accepted_at=utcnow(),
            )
            self.invites.add(invite)
            self.audit.add(
                AuditEvent(
                    org_id=org_id,
                    actor_id=actor_id,
                    action="member.add",
                    payload={"email": email, "role": role.value},
                )
            )
            self.uow.commit()
            return invite

        invite = InviteToken(
            org_id=org_id,
            email=email,
            role=role,
            token=new_token(16),
            created_by=actor_id,
            expires_at=utcnow() + timedelta(days=days_valid),
        )
        self.invites.add(invite)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="invite.create",
                payload={"email": email, "role": role.value, "token": invite.token},
            )
        )
        self.uow.commit()
        return invite

    def accept_invite(self, actor_id: str, token: str) -> Membership:
        invite = self.invites.get_by_token(token)
        if not invite or invite.accepted_at is not None:
            raise NotFoundError("invite not found")
        if invite.expires_at.replace(tzinfo=invite.expires_at.tzinfo) < utcnow():
            raise ValidationError("invite expired")
        user = self.users.get_by_id(actor_id)
        if not user or user.email.lower() != invite.email.lower():
            raise ForbiddenError("invite email does not match current user")
        if self.memberships.get(invite.org_id, actor_id):
            raise ConflictError("already a member")
        membership = Membership(
            org_id=invite.org_id,
            user_id=actor_id,
            role=invite.role,
            invited_by=invite.created_by,
        )
        self.memberships.add(membership)
        self.invites.mark_accepted(invite.id, utcnow())
        self.audit.add(
            AuditEvent(
                org_id=invite.org_id,
                actor_id=actor_id,
                action="invite.accept",
                payload={"token": token},
            )
        )
        self.uow.commit()
        return membership

    def set_member_role(
        self, actor_id: str, org_id: str, user_id: str, role: Role
    ) -> Membership:
        require_owner(self.memberships, org_id, actor_id)
        if user_id == actor_id and role != Role.OWNER:
            raise ValidationError("cannot demote yourself")
        updated = self.memberships.update_role(org_id, user_id, role)
        if not updated:
            raise NotFoundError("member not found")
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="member.role",
                payload={"user_id": user_id, "role": role.value},
            )
        )
        self.uow.commit()
        return updated

    def remove_member(self, actor_id: str, org_id: str, user_id: str) -> None:
        require_owner(self.memberships, org_id, actor_id)
        if user_id == actor_id:
            raise ValidationError("cannot remove yourself")
        target = self.memberships.get(org_id, user_id)
        if not target:
            raise NotFoundError("member not found")
        self.memberships.remove(org_id, user_id)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="member.remove",
                payload={"user_id": user_id},
            )
        )
        self.uow.commit()
