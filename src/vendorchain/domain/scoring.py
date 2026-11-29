from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml

from vendorchain.domain.entities import CatalogVendor, Organization, VendorInstance
from vendorchain.domain.enums import AccessLevel, ControlType, DataClass, MfaSupport, RoleCategory


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def weighted_geometric_mean(values: list[float], weights: list[float], eps: float = 1e-9) -> float:
    """Geometric mean; a near-zero dimension collapses risk honestly."""
    if len(values) != len(weights):
        raise ValueError("values and weights length mismatch")
    if any(w < 0 for w in weights):
        raise ValueError("weights must be non-negative")
    total_w = sum(weights)
    if total_w <= 0:
        raise ValueError("weights must sum > 0")
    # If any value is ~0, risk ~0
    if any(v <= eps for v in values):
        return 0.0
    log_sum = 0.0
    import math

    for v, w in zip(values, weights, strict=True):
        log_sum += (w / total_w) * math.log(max(v, eps))
    return _clamp(math.exp(log_sum))


@dataclass(frozen=True)
class DimensionScores:
    access: float
    weakness: float
    damage: float
    confidence: float
    standalone_risk: float


class ScoringModel(Protocol):
    version: str

    def score_vendor(
        self,
        vendor: VendorInstance,
        org: Organization,
        catalog: CatalogVendor | None,
    ) -> DimensionScores: ...

    def combine_chain(self, standalone: float, influx: float, damage: float) -> float: ...

    def chain_score(self, access: float, likelihood: float, damage: float) -> float: ...

    @property
    def chain_config(self) -> dict[str, Any]: ...

    @property
    def recommendation_config(self) -> dict[str, Any]: ...


class ScoringModelV1:
    """Versioned scoring strategy loaded from YAML."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._cfg = config
        self.version = str(config.get("version", "v1"))

    @classmethod
    def from_yaml(cls, path: Path) -> ScoringModelV1:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"invalid scoring model at {path}")
        return cls(data)

    @property
    def chain_config(self) -> dict[str, Any]:
        return dict(self._cfg.get("chain", {}))

    @property
    def recommendation_config(self) -> dict[str, Any]:
        return dict(self._cfg.get("recommendations", {}))

    def _access(self, vendor: VendorInstance) -> float:
        al = self._cfg["access_level"].get(vendor.access_level.value, 0.3)
        rc = self._cfg["role_category"].get(vendor.role_category.value, 0.4)
        if not vendor.data_classes:
            dc = 0.2
        else:
            dc = max(self._cfg["data_class"].get(d.value, 0.2) for d in vendor.data_classes)
        # Access depth: privilege × role sensitivity × data sensitivity
        raw = 0.45 * al + 0.3 * rc + 0.25 * dc
        # Compensating controls that reduce effective access
        reduction = 0.0
        for c in vendor.controls:
            if c in (ControlType.LEAST_PRIVILEGE, ControlType.IP_ALLOWLIST, ControlType.NETWORK_SEGMENTATION):
                reduction += float(self._cfg["controls"].get(c.value, 0.0))
        return _clamp(raw * (1.0 - min(0.7, reduction)))

    def _weakness(self, vendor: VendorInstance, catalog: CatalogVendor | None) -> float:
        if catalog is None or vendor.unverified:
            base = 0.55 + float(self._cfg.get("unknown_vendor_penalty", 0.35)) * 0.5
            conf_adj = 0.0
        else:
            base = 0.35
            # Breaches push weakness up
            for b in catalog.breach_history:
                base += float(self._cfg.get("breach_weight", 0.12)) * float(b.severity)
            # Certs reduce a bit
            if catalog.certs:
                base -= float(self._cfg.get("cert_bonus", 0.08)) * min(1.0, len(catalog.certs) / 2)
            # MFA posture
            base += float(self._cfg["mfa_support"].get(catalog.mfa_support.value, 0.0))
            conf_adj = 0.0

        # Controls that reduce exploit likelihood
        for c in vendor.controls:
            if c in (ControlType.MFA_ENFORCED, ControlType.MONITORING):
                base -= float(self._cfg["controls"].get(c.value, 0.0))

        return _clamp(base + conf_adj)

    def _damage(self, vendor: VendorInstance, org: Organization) -> float:
        if not vendor.data_classes:
            data_blast = 0.25
        else:
            data_blast = max(self._cfg["data_class"].get(d.value, 0.2) for d in vendor.data_classes)
        # Customer-facing data increases blast radius
        customer_boost = 0.15 if DataClass.CUSTOMER in vendor.data_classes else 0.0
        # Remote admin / IT roles amplify org damage if compromised
        role_boost = 0.1 if vendor.role_category in (RoleCategory.IT_SUPPORT, RoleCategory.CLOUD) else 0.0
        if vendor.access_level == AccessLevel.REMOTE_ADMIN:
            role_boost += 0.15
        crit = _clamp(org.data_criticality)
        return _clamp(0.4 * data_blast + 0.35 * crit + 0.15 * customer_boost + 0.1 * role_boost + role_boost * 0.0)

    def _confidence(self, vendor: VendorInstance, catalog: CatalogVendor | None) -> float:
        if catalog is None or vendor.unverified:
            return float(self._cfg.get("unknown_confidence", 0.25))
        return _clamp(catalog.confidence)

    def score_vendor(
        self,
        vendor: VendorInstance,
        org: Organization,
        catalog: CatalogVendor | None,
    ) -> DimensionScores:
        access = self._access(vendor)
        weakness = self._weakness(vendor, catalog)
        damage = self._damage(vendor, org)
        w = self._cfg["weights"]
        standalone = weighted_geometric_mean(
            [access, weakness, damage],
            [float(w["access"]), float(w["weakness"]), float(w["damage"])],
        )
        return DimensionScores(
            access=access,
            weakness=weakness,
            damage=damage,
            confidence=self._confidence(vendor, catalog),
            standalone_risk=standalone,
        )

    def combine_chain(self, standalone: float, influx: float, damage: float) -> float:
        """Deprecated (pre-fix blend); kept for API compatibility, no longer used."""
        return _clamp(standalone + (1.0 - standalone) * influx * (0.5 + 0.5 * damage))

    def chain_score(self, access: float, likelihood: float, damage: float) -> float:
        """Chain-aware risk: the standalone formula applied to chain inputs.

        likelihood = weakness raised by compromise inherited through inbound trust;
        damage = own damage raised to the worst damage reachable through outbound
        trust. With no edges this equals standalone risk exactly.
        """
        w = self._cfg["weights"]
        return weighted_geometric_mean(
            [access, likelihood, damage],
            [float(w["access"]), float(w["weakness"]), float(w["damage"])],
        )


def default_model_path() -> Path:
    # repo data/scoring_models/v1.yaml relative to package
    here = Path(__file__).resolve()
    candidates = [
        here.parents[3] / "data" / "scoring_models" / "v1.yaml",  # src/vendorchain/domain -> repo
        Path.cwd() / "data" / "scoring_models" / "v1.yaml",
    ]
    for p in candidates:
        if p.is_file():
            return p
    raise FileNotFoundError("scoring model v1.yaml not found")


def load_scoring_model(version: str = "v1") -> ScoringModelV1:
    if version != "v1":
        raise ValueError(f"unsupported scoring model version: {version}")
    return ScoringModelV1.from_yaml(default_model_path())
