from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    OWNER = "owner"
    ANALYST = "analyst"
    VIEWER = "viewer"


class AccessLevel(str, Enum):
    NONE = "none"
    READ = "read"
    WRITE = "write"
    ADMIN = "admin"
    REMOTE_ADMIN = "remote_admin"


class RoleCategory(str, Enum):
    BILLING = "billing"
    PAYROLL = "payroll"
    IT_SUPPORT = "it_support"
    EMAIL = "email"
    WEBSITE = "website"
    PAYMENTS = "payments"
    CLOUD = "cloud"
    SECURITY = "security"
    HVAC = "hvac"
    OTHER = "other"


class DataClass(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    PII = "pii"
    FINANCIAL = "financial"
    CREDENTIALS = "credentials"
    CUSTOMER = "customer"


class AttackPathTag(str, Enum):
    STOLEN_LOGIN = "stolen_login"
    REMOTE_ACCESS = "remote_access"
    UPDATE_SUPPLY = "update_supply"
    OAUTH_TOKEN = "oauth_token"
    DATA_AT_REST = "data_at_rest"


class ControlType(str, Enum):
    MFA_ENFORCED = "mfa_enforced"
    IP_ALLOWLIST = "ip_allowlist"
    LEAST_PRIVILEGE = "least_privilege"
    NETWORK_SEGMENTATION = "network_segmentation"
    MONITORING = "monitoring"


class RecommendationAction(str, Enum):
    REMOVE = "remove"
    LIMIT = "limit"
    WATCH = "watch"


class AssessmentKind(str, Enum):
    BASELINE = "baseline"
    WHAT_IF = "what_if"


class MfaSupport(str, Enum):
    UNKNOWN = "unknown"
    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"


# Who may mutate the org vendor graph / run what-if
WRITE_ROLES = frozenset({Role.OWNER, Role.ANALYST})
# Who may manage members
OWNER_ONLY = frozenset({Role.OWNER})
