"""Run a Genie Agent's benchmarks and gate on the result.

``run_benchmarks`` starts ``genie_create_eval_run`` (Chat mode: Genie's answer
SQL is executed and its result set compared with the benchmark's) and polls
until the run finishes. ``summarize_bench`` turns per-question assessments into
an accuracy, failing closed: NEEDS_REVIEW and missing results count against it.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from databricks.sdk.service.dashboards import EvaluationStatusType, GenieEvalAssessment
from pydantic import BaseModel, ConfigDict, Field

from abx.gate import GateVerdict, load_gate_table
from abx.poll import poll_until

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.dashboards import GenieEvalRunResponse

log = logging.getLogger(__name__)

_FAILED = {
    EvaluationStatusType.EVALUATION_FAILED,
    EvaluationStatusType.EVALUATION_TIMEOUT,
    EvaluationStatusType.EVALUATION_CANCELLED,
}


class GenieThresholds(BaseModel):
    """``[tool.abx.gate.genie]``."""

    model_config = ConfigDict(extra="forbid")

    min_benchmark_accuracy: float = Field(ge=0, le=1)
    max_needs_review: int = Field(ge=0)
    min_questions: int = Field(ge=1)

    @classmethod
    def from_pyproject(cls, path: Path) -> GenieThresholds:
        """Load the Genie gate's thresholds."""
        return cls.model_validate(load_gate_table(path, "genie"))


@dataclass(frozen=True)
class BenchSummary:
    """Accuracy of one eval run over the authored benchmarks."""

    run_id: str
    questions: int
    good: int
    bad: int
    needs_review: int
    missing: list[str] = field(default_factory=list)
    failures: list[tuple[str, str]] = field(default_factory=list)  # (benchmark id, assessment)

    @property
    def accuracy(self) -> float:
        """GOOD over all authored questions; NEEDS_REVIEW and missing count as not good."""
        return self.good / self.questions if self.questions else 0.0

    def as_dict(self) -> dict[str, Any]:
        """JSON-friendly form for the report."""
        return {
            "run_id": self.run_id,
            "questions": self.questions,
            "good": self.good,
            "bad": self.bad,
            "needs_review": self.needs_review,
            "accuracy": self.accuracy,
            "missing": self.missing,
            "failures": [list(f) for f in self.failures],
        }


def run_benchmarks(
    w: WorkspaceClient,
    space_id: str,
    question_ids: list[str] | None = None,
    *,
    timeout_s: float = 1800,
    poll_s: float = 15,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> GenieEvalRunResponse:
    """Start an eval run (all questions unless ids are given) and wait for it."""
    run = w.genie.genie_create_eval_run(space_id, benchmark_question_ids=question_ids)
    run_id = run.eval_run_id or ""
    log.info("Genie eval run %s started on %s", run_id, space_id)
    return poll_until(
        lambda: w.genie.genie_get_eval_run(space_id, run_id),
        done=lambda r: r.eval_run_status == EvaluationStatusType.DONE,
        failed=lambda r: str(r.eval_run_status) if r.eval_run_status in _FAILED else None,
        describe=lambda r: f"{r.eval_run_status} {r.num_done}/{r.num_questions}",
        what=f"Genie eval run {run_id}",
        timeout_s=timeout_s,
        poll_s=poll_s,
        sleep=sleep,
        clock=clock,
    )


def collect_assessments(w: WorkspaceClient, space_id: str, run_id: str) -> dict[str, str]:
    """benchmark_question_id -> assessment (GOOD, BAD, NEEDS_REVIEW) for every result."""
    out: dict[str, str] = {}
    token: str | None = None
    while True:
        page = w.genie.genie_list_eval_results(space_id, run_id, page_token=token)
        for result in page.eval_results or []:
            if not result.result_id or not result.benchmark_question_id:
                continue
            details = w.genie.genie_get_eval_result_details(space_id, run_id, result.result_id)
            # `assessment` holds the verdict (after any manual review);
            # `manual_assessment` is only a flag saying a person set it.
            assessment = details.assessment
            out[result.benchmark_question_id] = (
                assessment.value if isinstance(assessment, GenieEvalAssessment) else "MISSING"
            )
        token = page.next_page_token
        if not token:
            return out


def summarize_bench(
    run_id: str, assessments: Mapping[str, str], benchmark_ids: Mapping[str, str]
) -> BenchSummary:
    """Score the run against the authored benchmarks (space id -> authored id)."""
    good = bad = review = 0
    failures: list[tuple[str, str]] = []
    missing: list[str] = []
    for space_id, authored_id in sorted(benchmark_ids.items(), key=lambda kv: kv[1]):
        verdict = assessments.get(space_id)
        if verdict is None:
            missing.append(authored_id)
            continue
        if verdict == "GOOD":
            good += 1
            continue
        if verdict == "NEEDS_REVIEW":
            review += 1
        else:
            bad += 1
        failures.append((authored_id, verdict))
    return BenchSummary(run_id, len(benchmark_ids), good, bad, review, missing, failures)


def apply_bench_gate(summary: BenchSummary, t: GenieThresholds) -> GateVerdict:
    """Fail on low accuracy, too many reviews, too few questions or missing results."""
    reasons = []
    if summary.questions < t.min_questions:
        reasons.append(f"only {summary.questions} benchmarks (min {t.min_questions})")
    if summary.missing:
        reasons.append(f"{len(summary.missing)} benchmarks without a result: {summary.missing[:5]}")
    if summary.accuracy < t.min_benchmark_accuracy:
        reasons.append(
            f"benchmark accuracy {summary.accuracy:.2f} below {t.min_benchmark_accuracy:.2f}"
        )
    if summary.needs_review > t.max_needs_review:
        reasons.append(f"{summary.needs_review} answers need review (max {t.max_needs_review})")
    return GateVerdict(passed=not reasons, reasons=reasons)
