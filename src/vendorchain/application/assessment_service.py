from __future__ import annotations

from copy import deepcopy

from vendorchain.application.authz import require_membership, require_org, require_write
from vendorchain.application.errors import ValidationError
from vendorchain.application.ports import (
    AssessmentRepo,
    AuditRepo,
    CatalogRepo,
    MembershipRepo,
    OrgRepo,
    UnitOfWork,
    VendorGraphRepo,
)
from vendorchain.domain.chain import ChainPropagator, ScoredNode
from vendorchain.domain.entities import AssessmentRun, AuditEvent, TrustEdge, VendorInstance
from vendorchain.domain.enums import AccessLevel, AssessmentKind, ControlType
from vendorchain.domain.policies import RecommendationPolicy
from vendorchain.domain.scoring import ScoringModel, load_scoring_model


class AssessmentService:
    def __init__(
        self,
        orgs: OrgRepo,
        memberships: MembershipRepo,
        graph: VendorGraphRepo,
        catalog: CatalogRepo,
        assessments: AssessmentRepo,
        audit: AuditRepo,
        uow: UnitOfWork,
        model: ScoringModel | None = None,
    ) -> None:
        self.orgs = orgs
        self.memberships = memberships
        self.graph = graph
        self.catalog = catalog
        self.assessments = assessments
        self.audit = audit
        self.uow = uow
        self.model = model or load_scoring_model("v1")
        self.propagator = ChainPropagator(self.model)
        self.policy = RecommendationPolicy(self.model)

    def _concentration_ids(self, vendors: list[VendorInstance]) -> set[str]:
        by_catalog: dict[str, list[VendorInstance]] = {}
        for v in vendors:
            if not v.catalog_vendor_id:
                continue
            by_catalog.setdefault(v.catalog_vendor_id, []).append(v)
        flagged: set[str] = set()
        high = {AccessLevel.ADMIN, AccessLevel.REMOTE_ADMIN, AccessLevel.WRITE}
        for group in by_catalog.values():
            high_access = [v for v in group if v.access_level in high]
            if len(group) >= 2 and len(high_access) >= 1:
                flagged.update(v.id for v in group)
        return flagged

    def score_graph(
        self,
        org_id: str,
        vendors: list[VendorInstance],
        edges: list[TrustEdge],
    ) -> tuple[list, list]:
        org = require_org(self.orgs, org_id)
        scored: dict[str, ScoredNode] = {}
        for v in vendors:
            cat = self.catalog.get_by_id(v.catalog_vendor_id) if v.catalog_vendor_id else None
            dims = self.model.score_vendor(v, org, cat)
            scored[v.id] = ScoredNode(vendor=v, dims=dims)
        concentration = self._concentration_ids(vendors)
        scores = self.propagator.build_scores(
            scored, edges, concentration_ids=concentration, org_damage=org.data_criticality
        )
        recs = self.policy.recommend(scores, {v.id: v for v in vendors})
        return scores, recs

    def run_baseline(self, actor_id: str, org_id: str) -> AssessmentRun:
        require_write(self.memberships, org_id, actor_id)
        vendors = self.graph.list_vendors(org_id)
        edges = self.graph.list_edges(org_id)
        if not vendors:
            raise ValidationError("add vendors before running an assessment")
        scores, recs = self.score_graph(org_id, vendors, edges)
        run = AssessmentRun(
            org_id=org_id,
            kind=AssessmentKind.BASELINE,
            scoring_model_version=self.model.version,
            created_by=actor_id,
            scores=scores,
            recommendations=recs,
            meta={"vendor_count": len(vendors), "edge_count": len(edges)},
        )
        self.assessments.add(run)
        self.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="assessment.baseline",
                payload={"run_id": run.id},
            )
        )
        self.uow.commit()
        return run

    def list_runs(
        self,
        actor_id: str,
        org_id: str,
        limit: int = 50,
        kind: AssessmentKind | None = None,
    ) -> list[AssessmentRun]:
        require_membership(self.memberships, org_id, actor_id)
        return self.assessments.list_for_org(org_id, limit=limit, kind=kind)

    def latest_baseline(self, actor_id: str, org_id: str) -> AssessmentRun | None:
        """The business's current ranking. What-if runs ("Try a fix") are excluded:
        they are hypothetical and must not replace the real ranking."""
        runs = self.list_runs(actor_id, org_id, limit=1, kind=AssessmentKind.BASELINE)
        return runs[0] if runs else None

    def get_run(self, actor_id: str, org_id: str, run_id: str) -> AssessmentRun | None:
        require_membership(self.memberships, org_id, actor_id)
        return self.assessments.get(org_id, run_id)


class ScenarioService:
    """What-if: clone graph mentally, apply patches, re-score, store as WHAT_IF run."""

    def __init__(self, assessment: AssessmentService) -> None:
        self.assessment = assessment

    def run_what_if(
        self,
        actor_id: str,
        org_id: str,
        *,
        label: str,
        parent_run_id: str | None = None,
        reduce_access: dict[str, AccessLevel] | None = None,
        add_controls: dict[str, list[ControlType]] | None = None,
        remove_edge_ids: list[str] | None = None,
        remove_vendor_ids: list[str] | None = None,
    ) -> AssessmentRun:
        require_write(self.assessment.memberships, org_id, actor_id)
        vendors = deepcopy(self.assessment.graph.list_vendors(org_id))
        edges = deepcopy(self.assessment.graph.list_edges(org_id))

        remove_vendor_ids = set(remove_vendor_ids or [])
        if remove_vendor_ids:
            vendors = [v for v in vendors if v.id not in remove_vendor_ids]
            edges = [
                e
                for e in edges
                if e.from_vendor_id not in remove_vendor_ids
                and e.to_vendor_id not in remove_vendor_ids
            ]

        remove_edge_ids = set(remove_edge_ids or [])
        if remove_edge_ids:
            edges = [e for e in edges if e.id not in remove_edge_ids]

        by_id = {v.id: v for v in vendors}
        for vid, level in (reduce_access or {}).items():
            if vid in by_id:
                by_id[vid].access_level = level

        for vid, controls in (add_controls or {}).items():
            if vid in by_id:
                existing = set(by_id[vid].controls)
                for c in controls:
                    existing.add(c)
                by_id[vid].controls = list(existing)

        scores, recs = self.assessment.score_graph(org_id, vendors, edges)
        run = AssessmentRun(
            org_id=org_id,
            kind=AssessmentKind.WHAT_IF,
            scoring_model_version=self.assessment.model.version,
            created_by=actor_id,
            scores=scores,
            recommendations=recs,
            parent_run_id=parent_run_id,
            scenario_label=label,
            meta={
                "reduce_access": {k: v.value for k, v in (reduce_access or {}).items()},
                "add_controls": {
                    k: [c.value for c in cs] for k, cs in (add_controls or {}).items()
                },
                "remove_edge_ids": list(remove_edge_ids),
                "remove_vendor_ids": list(remove_vendor_ids),
            },
        )
        self.assessment.assessments.add(run)
        self.assessment.audit.add(
            AuditEvent(
                org_id=org_id,
                actor_id=actor_id,
                action="assessment.what_if",
                payload={"run_id": run.id, "label": label},
            )
        )
        self.assessment.uow.commit()
        return run
