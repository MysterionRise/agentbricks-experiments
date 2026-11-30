"""Genie Agent as code: compile, diff, deploy and benchmark gate, all offline."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml
from databricks.sdk.service.dashboards import (
    EvaluationStatusType,
    GenieEvalAssessment,
    GenieEvalResult,
    GenieEvalResultDetails,
    GenieEvalRunResponse,
    GenieListEvalResultsResponse,
    GenieListSpacesResponse,
    GenieSpace,
)

from abx.genie import bench, deploy
from abx.genie.spec import (
    AuthoredSpace,
    Benchmarks,
    canonicalize,
    compile_space,
    diff_spaces,
    stable_id,
)
from abx.poll import PollError
from abx.semantic.compile import Names
from abx.semantic.ontology import load_ontology

ROOT = Path(__file__).resolve().parents[2] / "packs" / "novaclean"
NAMES = Names("abx_demo", "novaclean")
HEX32 = re.compile(r"^[0-9a-f]{32}$")


def _compiled():
    authored = AuthoredSpace.model_validate(
        yaml.safe_load((ROOT / "genie" / "commercial_analyst.yaml").read_text())
    )
    benchmarks = Benchmarks.model_validate(
        yaml.safe_load((ROOT / "genie" / "benchmarks.yaml").read_text())
    )
    return compile_space(authored, benchmarks, load_ontology(ROOT / "ontology.yaml"), NAMES)


def _ids(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "id":
                yield v
            yield from _ids(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _ids(v)


def test_compiled_space_follows_the_api_rules():
    c = _compiled()
    space = c.space
    assert space["version"] == 2
    assert all(HEX32.match(i) for i in _ids(space))
    assert canonicalize(space) == space, "arrays must already be sorted"
    idents = [t["identifier"] for t in space["data_sources"]["tables"]]
    assert "abx_demo.novaclean.gtn_metrics" in idents
    assert "abx_demo.novaclean.deductions" in idents
    assert len(space["instructions"]["text_instructions"]) == 1
    # Placeholders are resolved everywhere.
    assert "{{" not in c.serialized
    assert len(c.benchmark_ids) == len(space["benchmarks"]["questions"]) >= 15


def test_compilation_is_deterministic():
    assert _compiled().serialized == _compiled().serialized


def test_column_configs_come_from_the_ontology():
    space = _compiled().space
    deductions = next(
        t for t in space["data_sources"]["tables"] if t["identifier"].endswith(".deductions")
    )
    reason = next(c for c in deductions["column_configs"] if c["column_name"] == "reason_code")
    assert reason["enable_entity_matching"] is True
    assert "deduction type" in reason["synonyms"]
    amount = next(c for c in deductions["column_configs"] if c["column_name"] == "amount_gbp")
    assert "enable_entity_matching" not in amount


def test_benchmarks_never_leak_into_examples():
    space = _compiled().space
    examples = " ".join(
        "".join(e["question"]) for e in space["instructions"]["example_question_sqls"]
    )
    for q in space["benchmarks"]["questions"]:
        assert q["question"][0] not in examples


def test_unknown_entity_matching_column_raises():
    authored = AuthoredSpace(
        title="t",
        description="d",
        parent_path="/p",
        tables=["deductions"],
        entity_matching={"deductions": ["no_such_column"]},
        text_instruction="x",
    )
    with pytest.raises(ValueError, match="no_such_column"):
        compile_space(
            authored, Benchmarks(questions=[]), load_ontology(ROOT / "ontology.yaml"), NAMES
        )


def test_diff_ignores_order_and_reports_changes():
    space = _compiled().space
    remote = json.loads(json.dumps(space))
    remote["data_sources"]["tables"].reverse()
    assert diff_spaces(space, remote) == []
    remote["instructions"]["text_instructions"][0]["content"] = ["edited in the UI\n"]
    assert any("text_instructions" in d for d in diff_spaces(space, remote))
    del remote["benchmarks"]
    assert any("benchmarks: missing" in d for d in diff_spaces(space, remote))


def test_stable_id_is_hex_and_content_keyed():
    assert HEX32.match(stable_id("a", "b"))
    assert stable_id("a", "b") != stable_id("ab")


def test_deploy_updates_by_title_and_creates_when_absent():
    c = _compiled()
    w = MagicMock()
    w.genie.list_spaces.return_value = GenieListSpacesResponse(
        spaces=[GenieSpace(space_id="s1", title=c.title)]
    )
    assert deploy.deploy_space(w, "wh", c) == "s1"
    w.genie.update_space.assert_called_once()
    assert w.genie.update_space.call_args.kwargs["serialized_space"] == c.serialized
    w = MagicMock()
    w.genie.list_spaces.return_value = GenieListSpacesResponse(spaces=[])
    w.genie.create_space.return_value = GenieSpace(space_id="new", title=c.title)
    assert deploy.deploy_space(w, "wh", c) == "new"
    assert w.genie.create_space.call_args.args == ("wh", c.serialized)


def test_find_space_follows_pages():
    w = MagicMock()
    w.genie.list_spaces.side_effect = [
        GenieListSpacesResponse(
            spaces=[GenieSpace(space_id="a", title="other")], next_page_token="t"
        ),
        GenieListSpacesResponse(spaces=[GenieSpace(space_id="b", title="mine")]),
    ]
    found = deploy.find_space(w, "mine")
    assert found is not None and found.space_id == "b"


def _run(status, done=15):
    return GenieEvalRunResponse(
        eval_run_id="r1", eval_run_status=status, num_done=done, num_questions=15
    )


def test_run_benchmarks_polls_until_done_and_fails_closed():
    w = MagicMock()
    w.genie.genie_create_eval_run.return_value = _run(EvaluationStatusType.RUNNING, 0)
    w.genie.genie_get_eval_run.side_effect = [
        _run(EvaluationStatusType.RUNNING, 7),
        _run(EvaluationStatusType.DONE),
    ]
    run = bench.run_benchmarks(w, "s", sleep=lambda _: None, clock=lambda: 0.0)
    assert run.eval_run_status == EvaluationStatusType.DONE
    w = MagicMock()
    w.genie.genie_create_eval_run.return_value = _run(EvaluationStatusType.RUNNING, 0)
    w.genie.genie_get_eval_run.return_value = _run(EvaluationStatusType.EVALUATION_FAILED)
    with pytest.raises(PollError):
        bench.run_benchmarks(w, "s", sleep=lambda _: None, clock=lambda: 0.0)


def test_collect_assessments_reads_each_result():
    w = MagicMock()
    w.genie.genie_list_eval_results.return_value = GenieListEvalResultsResponse(
        eval_results=[
            GenieEvalResult(space_id="s", result_id="x1", benchmark_question_id="q1"),
            GenieEvalResult(space_id="s", result_id="x2", benchmark_question_id="q2"),
            GenieEvalResult(space_id="s", result_id="x3", benchmark_question_id="q3"),
        ]
    )
    detail = lambda a, manual=None: GenieEvalResultDetails(  # noqa: E731
        result_id="x",
        space_id="s",
        benchmark_question_id="q",
        assessment=a,
        manual_assessment=manual,
    )
    w.genie.genie_get_eval_result_details.side_effect = [
        detail(GenieEvalAssessment.GOOD),
        detail(GenieEvalAssessment.BAD, manual=True),
        detail(None),
    ]
    assert bench.collect_assessments(w, "s", "r") == {"q1": "GOOD", "q2": "BAD", "q3": "MISSING"}


def test_bench_gate_fails_closed():
    ids = {f"s{i}": f"b{i:02d}" for i in range(15)}
    good = {f"s{i}": "GOOD" for i in range(15)}
    t = bench.GenieThresholds(min_benchmark_accuracy=0.8, max_needs_review=1, min_questions=15)
    s = bench.summarize_bench("r", good, ids)
    assert s.accuracy == 1.0 and bench.apply_bench_gate(s, t).passed
    mixed = dict(good, s0="BAD", s1="NEEDS_REVIEW", s2="NEEDS_REVIEW")
    del mixed["s3"]
    s = bench.summarize_bench("r", mixed, ids)
    assert (s.good, s.bad, s.needs_review, s.missing) == (11, 1, 2, ["b03"])
    verdict = bench.apply_bench_gate(s, t)
    assert not verdict.passed
    assert any("without a result" in r for r in verdict.reasons)
    assert any("need review" in r for r in verdict.reasons)
    assert any("accuracy 0.73" in r for r in verdict.reasons)


def test_repo_genie_thresholds_load(repo_root: Path):
    t = bench.GenieThresholds.from_pyproject(repo_root / "pyproject.toml")
    assert 0 < t.min_benchmark_accuracy <= 1
