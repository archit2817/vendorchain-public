from __future__ import annotations

from vendorchain.domain.entities import (
    ORG_DISPLAY_NAME,
    Recommendation,
    VendorInstance,
    VendorScore,
)
from vendorchain.domain.enums import AccessLevel, ControlType, RecommendationAction, RoleCategory
from vendorchain.domain.scoring import ScoringModel

CONTROL_LABELS: dict[str, str] = {
    ControlType.MFA_ENFORCED.value: "Require MFA",
    ControlType.IP_ALLOWLIST.value: "IP allowlist",
    ControlType.LEAST_PRIVILEGE.value: "Least privilege",
    ControlType.NETWORK_SEGMENTATION.value: "Network segmentation",
    ControlType.MONITORING.value: "Extra monitoring",
}

CONTROL_WHY: dict[str, str] = {
    ControlType.MFA_ENFORCED.value: "Stops stolen passwords from becoming a full login.",
    ControlType.IP_ALLOWLIST.value: "Only known office/VPN IPs can reach admin tools.",
    ControlType.LEAST_PRIVILEGE.value: "Shrinks what a hacked account can touch.",
    ControlType.NETWORK_SEGMENTATION.value: "Keeps a breach from hopping across systems.",
    ControlType.MONITORING.value: "Flags odd logins and remote sessions sooner.",
}


class RecommendationPolicy:
    """Rule-based advice: remove | limit | watch — plus concrete control suggestions."""

    def __init__(self, model: ScoringModel) -> None:
        self.cfg = model.recommendation_config

    def recommend(
        self,
        scores: list[VendorScore],
        vendors: dict[str, VendorInstance],
    ) -> list[Recommendation]:
        remove_c = float(self.cfg.get("remove_chain_risk", 0.75))
        limit_c = float(self.cfg.get("limit_chain_risk", 0.45))
        remove_s = float(self.cfg.get("remove_standalone", 0.7))
        limit_s = float(self.cfg.get("limit_standalone", 0.4))
        remote_limit = bool(self.cfg.get("remote_access_limit", True))
        # chain_influx is likelihood inherited through inbound trust (see v1.yaml).
        it_inbound = float(self.cfg.get("it_inbound_influx", 0.2))
        segment_influx = float(self.cfg.get("segment_influx", 0.15))

        out: list[Recommendation] = []
        for s in scores:
            v = vendors.get(s.vendor_id)
            action = RecommendationAction.WATCH
            rationale_parts: list[str] = []
            expected = 0.0
            suggested: list[str] = []
            suggested_access: str | None = None

            if s.chain_risk >= remove_c or s.standalone_risk >= remove_s:
                action = RecommendationAction.REMOVE
                rationale_parts.append(
                    f"Chain risk {s.chain_risk:.2f} / standalone {s.standalone_risk:.2f} exceeds remove threshold."
                )
                expected = min(0.9, s.chain_risk)
            elif s.chain_risk >= limit_c or s.standalone_risk >= limit_s:
                action = RecommendationAction.LIMIT
                rationale_parts.append(
                    f"Elevated risk (chain {s.chain_risk:.2f}); reduce access or add compensating controls."
                )
                expected = min(0.5, s.chain_risk * 0.4)
            else:
                rationale_parts.append("Risk within watch band; monitor and reassess after changes.")

            if v and remote_limit and v.access_level == AccessLevel.REMOTE_ADMIN:
                if action == RecommendationAction.WATCH:
                    action = RecommendationAction.LIMIT
                rationale_parts.append("Remote admin access present — prefer least privilege / IP allowlist.")
                expected = max(expected, 0.25)
                suggested_access = AccessLevel.READ.value

            if v and v.role_category == RoleCategory.IT_SUPPORT and s.chain_influx > it_inbound:
                rationale_parts.append(
                    f"Other vendors' access raises its compromise likelihood by {s.chain_influx:.2f}; "
                    "segment remote tooling."
                )

            if s.unverified:
                rationale_parts.append("Vendor not in curated catalog (unverified) — treat weakness conservatively.")

            if s.concentration_flag:
                rationale_parts.append("Same catalog vendor appears in multiple high-access roles (concentration).")

            if s.top_paths:
                path = " → ".join(p.vendor_name for p in s.top_paths[0].nodes)
                rationale_parts.append(f"Top path into {ORG_DISPLAY_NAME.lower()}: {path}.")

            if v:
                have = {c.value for c in v.controls}
                # Always prefer MFA when risk is elevated or privilege is high
                if (
                    action != RecommendationAction.WATCH
                    or v.access_level in (AccessLevel.ADMIN, AccessLevel.REMOTE_ADMIN, AccessLevel.WRITE)
                ):
                    self._offer(suggested, have, ControlType.MFA_ENFORCED)
                if v.access_level == AccessLevel.REMOTE_ADMIN:
                    self._offer(suggested, have, ControlType.IP_ALLOWLIST)
                    self._offer(suggested, have, ControlType.LEAST_PRIVILEGE)
                    self._offer(suggested, have, ControlType.NETWORK_SEGMENTATION)
                if v.role_category in (RoleCategory.IT_SUPPORT, RoleCategory.CLOUD) or s.chain_influx > segment_influx:
                    self._offer(suggested, have, ControlType.NETWORK_SEGMENTATION)
                    self._offer(suggested, have, ControlType.MONITORING)
                if s.weakness >= 0.5:
                    self._offer(suggested, have, ControlType.MFA_ENFORCED)
                    self._offer(suggested, have, ControlType.MONITORING)
                if action == RecommendationAction.LIMIT and v.access_level in (
                    AccessLevel.ADMIN,
                    AccessLevel.REMOTE_ADMIN,
                ):
                    suggested_access = suggested_access or AccessLevel.WRITE.value
                    self._offer(suggested, have, ControlType.LEAST_PRIVILEGE)

                if suggested:
                    labels = [CONTROL_LABELS.get(c, c) for c in suggested]
                    rationale_parts.append("Try: " + ", ".join(labels) + ".")

            out.append(
                Recommendation(
                    vendor_id=s.vendor_id,
                    vendor_name=s.vendor_name,
                    action=action,
                    rationale=" ".join(rationale_parts),
                    expected_delta=expected,
                    suggested_controls=suggested,
                    suggested_access=suggested_access,
                )
            )
        return out

    @staticmethod
    def _offer(bucket: list[str], have: set[str], control: ControlType) -> None:
        if control.value not in have and control.value not in bucket:
            bucket.append(control.value)
