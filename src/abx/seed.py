"""The hand-written evaluation seed and its conversion into MLflow dataset records.

A pack's ``evals/seed.jsonl`` is the single source of truth for what "good" means. It is
validated on load so a malformed row fails in CI, not in the workspace. The seed
is never fed to the assistant as examples: it is a held-out test set.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

Kind = Literal[
    # Halcyon (frozen legacy Knowledge Assistant baseline)
    "direct",
    "multi_doc",
    "out_of_scope",
    # NovaClean copilot: questions that need a specific tool or several of them
    "policy",
    "structured",
    "mixed",
    "graph",
    "action",
]
RequestShape = Literal["responses", "chat"]


@dataclass(frozen=True)
class KindRule:
    """What a well-formed row of one kind must carry.

    ``answerable`` rows need expected facts (``structured`` rows may use exact
    ``expected_values`` instead); unanswerable rows need a refusal guideline and
    no facts. ``min_tools`` is the number of ``expected_tools`` the router must
    call, which the routing scorer checks.
    """

    answerable: bool
    min_sources: int = 0
    min_tools: int = 0
    needs_action: bool = False
    values_may_replace_facts: bool = False


KIND_RULES: dict[Kind, KindRule] = {
    "direct": KindRule(answerable=True),
    "multi_doc": KindRule(answerable=True, min_sources=2),
    "out_of_scope": KindRule(answerable=False),
    "policy": KindRule(answerable=True, min_sources=1, min_tools=1),
    "structured": KindRule(answerable=True, min_tools=1, values_may_replace_facts=True),
    "mixed": KindRule(answerable=True, min_tools=2),
    "graph": KindRule(answerable=True, min_tools=1),
    "action": KindRule(answerable=True, min_tools=1, needs_action=True),
}
KINDS: tuple[Kind, ...] = tuple(KIND_RULES)
ANSWERABLE: tuple[Kind, ...] = tuple(k for k, r in KIND_RULES.items() if r.answerable)


class ExpectedAction(BaseModel):
    """An action the agent must take: the tool and the arguments that matter."""

    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1)
    args: dict[str, str | float | int | bool] = Field(default_factory=dict)


class SeedRecord(BaseModel):
    """One evaluation question with what a correct answer must contain."""

    id: str = Field(min_length=1)
    kind: Kind
    question: str = Field(min_length=5)
    expected_facts: list[str] = Field(default_factory=list)
    guidelines: list[str] = Field(default_factory=list)
    source_docs: list[str] = Field(default_factory=list)
    # Agent rows only. Tools the router must call, and must not call.
    expected_tools: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    # Exact numbers the answer must state, e.g. {"recoverable_eur": 48210.0}.
    expected_values: dict[str, float] = Field(default_factory=dict)
    action: ExpectedAction | None = None

    @model_validator(mode="after")
    def _check_shape(self) -> SeedRecord:
        rule = KIND_RULES[self.kind]
        if rule.answerable:
            has_answer = bool(self.expected_facts) or (
                rule.values_may_replace_facts and bool(self.expected_values)
            )
            if not has_answer:
                msg = f"{self.id}: {self.kind} rows need at least one expected fact"
                raise ValueError(msg)
        else:
            if self.expected_facts:
                msg = f"{self.id}: {self.kind} rows must not carry expected facts"
                raise ValueError(msg)
            if not self.guidelines:
                msg = f"{self.id}: {self.kind} rows need a guideline for the judge"
                raise ValueError(msg)
        if len(self.source_docs) < rule.min_sources:
            msg = f"{self.id}: {self.kind} rows must cite at least {rule.min_sources} source docs"
            raise ValueError(msg)
        if len(self.expected_tools) < rule.min_tools:
            msg = f"{self.id}: {self.kind} rows need at least {rule.min_tools} expected tools"
            raise ValueError(msg)
        if rule.needs_action and self.action is None:
            msg = f"{self.id}: {self.kind} rows need an expected action"
            raise ValueError(msg)
        overlap = set(self.expected_tools) & set(self.forbidden_tools)
        if overlap:
            msg = f"{self.id}: tools both expected and forbidden: {sorted(overlap)}"
            raise ValueError(msg)
        return self


def load_seed(path: Path) -> list[SeedRecord]:
    """Read and validate the JSONL seed. Ids and questions must be unique.

    Questions must be unique because the MLflow dataset de-duplicates records on
    their inputs: two rows with one question would silently collapse into one.
    """
    records: list[SeedRecord] = []
    seen: set[str] = set()
    questions: set[str] = set()
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            record = SeedRecord.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValueError) as exc:
            msg = f"{path}:{line_no}: {exc}"
            raise ValueError(msg) from exc
        if record.id in seen:
            msg = f"{path}:{line_no}: duplicate id {record.id!r}"
            raise ValueError(msg)
        if record.question in questions:
            msg = f"{path}:{line_no}: duplicate question in {record.id!r}"
            raise ValueError(msg)
        seen.add(record.id)
        questions.add(record.question)
        records.append(record)
    if not records:
        msg = f"{path}: seed is empty"
        raise ValueError(msg)
    return records


def build_request(question: str, shape: RequestShape) -> dict[str, Any]:
    """Build the payload the serving endpoint expects for one question.

    Knowledge Assistant endpoints accept the Responses-style ``input`` list. The
    ``chat`` shape is kept for endpoints that still take ``messages``. Confirm the
    shape with Playground → Get code and set ``ABX_REQUEST_SHAPE`` accordingly.
    """
    message = {"role": "user", "content": question}
    if shape == "responses":
        return {"input": [message]}
    return {"messages": [message]}


def question_from_inputs(inputs: Mapping[str, Any]) -> str | None:
    """Recover the question text from an endpoint payload, whatever its shape."""
    for key in ("input", "messages"):
        messages = inputs.get(key)
        if isinstance(messages, list) and messages:
            content = messages[-1].get("content") if isinstance(messages[-1], dict) else None
            if isinstance(content, str):
                return content
    question = inputs.get("question")
    return question if isinstance(question, str) else None


def to_mlflow_records(records: Iterable[SeedRecord], shape: RequestShape) -> list[dict[str, Any]]:
    """Convert seed rows into the ``inputs`` / ``expectations`` dicts MLflow stores."""
    out: list[dict[str, Any]] = []
    for record in records:
        expectations: dict[str, Any] = {}
        if record.expected_facts:
            expectations["expected_facts"] = list(record.expected_facts)
        if record.guidelines:
            expectations["guidelines"] = list(record.guidelines)
        # Agent-only expectations. Absent keys keep Halcyon's records, and so its
        # dataset hash, byte-for-byte what they were.
        if record.expected_tools:
            expectations["expected_tools"] = list(record.expected_tools)
        if record.forbidden_tools:
            expectations["forbidden_tools"] = list(record.forbidden_tools)
        if record.expected_values:
            expectations["expected_values"] = dict(record.expected_values)
        if record.action is not None:
            expectations["expected_action"] = record.action.model_dump()
        out.append(
            {
                "inputs": build_request(record.question, shape),
                "expectations": expectations,
                "tags": {"seed_id": record.id, "kind": record.kind},
            }
        )
    return out


def seed_hash(records: Iterable[SeedRecord], shape: RequestShape) -> str:
    """Eight hex characters identifying the dataset content this seed produces.

    Hashes the records exactly as MLflow will store them, with sorted keys, so a
    whitespace edit to the JSONL file keeps the hash and a change of request shape
    changes it.
    """
    canonical = json.dumps(to_mlflow_records(records, shape), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]


def kinds_by_question(records: Iterable[SeedRecord]) -> dict[str, Kind]:
    """Map question text to its kind, for joining eval rows back to the seed."""
    return {record.question: record.kind for record in records}
