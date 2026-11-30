import json
from pathlib import Path

import pytest

from abx.seed import (
    SeedRecord,
    build_request,
    kinds_by_question,
    load_seed,
    question_from_inputs,
    to_mlflow_records,
)


def test_repo_seed_is_valid(repo_root: Path):
    records = load_seed(repo_root / "packs" / "halcyon" / "evals" / "seed.jsonl")
    kinds = {r.kind for r in records}
    assert kinds == {"direct", "multi_doc", "out_of_scope"}
    assert len(records) >= 30
    assert len({r.id for r in records}) == len(records)


def test_seed_sources_exist_in_corpus(repo_root: Path):
    corpus = {p.stem for p in (repo_root / "packs" / "halcyon" / "corpus").glob("*.md")}
    for record in load_seed(repo_root / "packs" / "halcyon" / "evals" / "seed.jsonl"):
        missing = set(record.source_docs) - corpus
        assert not missing, f"{record.id} cites unknown docs {missing}"


@pytest.mark.parametrize(
    "row",
    [
        {"id": "x", "kind": "direct", "question": "What is it?"},  # no facts
        {
            "id": "x",
            "kind": "multi_doc",
            "question": "What?",
            "expected_facts": ["a"],
            "source_docs": ["one"],
        },
        {
            "id": "x",
            "kind": "out_of_scope",
            "question": "What?",
            "expected_facts": ["a"],
            "guidelines": ["g"],
        },
        {"id": "x", "kind": "out_of_scope", "question": "What?"},  # no guideline
        {"id": "x", "kind": "weird", "question": "What?"},
    ],
)
def test_invalid_rows_rejected(row):
    with pytest.raises(ValueError):
        SeedRecord.model_validate(row)


def test_duplicate_ids_rejected(tmp_path: Path):
    row = {"id": "a", "kind": "direct", "question": "Question?", "expected_facts": ["f"]}
    path = tmp_path / "seed.jsonl"
    path.write_text("\n".join([json.dumps(row), json.dumps(row)]))
    with pytest.raises(ValueError, match="duplicate id"):
        load_seed(path)


def test_duplicate_questions_rejected(tmp_path: Path):
    """MLflow de-duplicates dataset records on inputs, so a repeated question would vanish."""
    a = {"id": "a", "kind": "direct", "question": "Same?", "expected_facts": ["f"]}
    b = {"id": "b", "kind": "direct", "question": "Same?", "expected_facts": ["g"]}
    path = tmp_path / "seed.jsonl"
    path.write_text("\n".join([json.dumps(a), json.dumps(b)]))
    with pytest.raises(ValueError, match="duplicate question"):
        load_seed(path)


def test_empty_seed_rejected(tmp_path: Path):
    path = tmp_path / "seed.jsonl"
    path.write_text("\n\n")
    with pytest.raises(ValueError, match="empty"):
        load_seed(path)


def test_bad_json_reports_line(tmp_path: Path):
    path = tmp_path / "seed.jsonl"
    path.write_text('{"id": "a"}\nnot json\n')
    with pytest.raises(ValueError, match=":1:"):
        load_seed(path)


def test_request_shapes_round_trip():
    for shape in ("responses", "chat"):
        payload = build_request("How many days?", shape)
        assert question_from_inputs(payload) == "How many days?"
    assert question_from_inputs({"question": "plain"}) == "plain"
    assert question_from_inputs({}) is None
    assert question_from_inputs({"input": "not a list"}) is None


def test_to_mlflow_records_shapes_expectations():
    records = [
        SeedRecord(id="d", kind="direct", question="Direct?", expected_facts=["f1"]),
        SeedRecord(id="o", kind="out_of_scope", question="Scope?", guidelines=["refuse"]),
    ]
    out = to_mlflow_records(records, "responses")
    assert out[0]["inputs"] == {"input": [{"role": "user", "content": "Direct?"}]}
    assert out[0]["expectations"] == {"expected_facts": ["f1"]}
    assert out[0]["tags"] == {"seed_id": "d", "kind": "direct"}
    assert out[1]["expectations"] == {"guidelines": ["refuse"]}
    assert kinds_by_question(records) == {"Direct?": "direct", "Scope?": "out_of_scope"}


def test_seed_hash_tracks_content_and_shape_not_formatting():
    from abx.seed import seed_hash

    a = [SeedRecord(id="d", kind="direct", question="Direct?", expected_facts=["f1"])]
    same = [SeedRecord.model_validate(a[0].model_dump())]
    edited = [SeedRecord(id="d", kind="direct", question="Direct, edited?", expected_facts=["f1"])]
    assert seed_hash(a, "responses") == seed_hash(same, "responses")
    assert len(seed_hash(a, "responses")) == 8
    assert seed_hash(a, "responses") != seed_hash(edited, "responses")
    assert seed_hash(a, "responses") != seed_hash(a, "chat")


def _agent_row(**over):
    row = {
        "id": "n1",
        "kind": "structured",
        "question": "What was MaxiMart laundry net revenue in Q3?",
        "expected_values": {"net_revenue_eur": 1234.5},
        "expected_tools": ["commercial_analyst"],
    }
    row.update(over)
    return row


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"expected_tools": []}, "at least 1 expected tools"),
        ({"expected_values": {}}, "expected fact"),
        ({"kind": "mixed", "expected_facts": ["f"]}, "at least 2 expected tools"),
        ({"kind": "policy", "expected_facts": ["f"]}, "at least 1 source docs"),
        ({"kind": "action", "expected_facts": ["f"]}, "expected action"),
        ({"forbidden_tools": ["commercial_analyst"]}, "both expected and forbidden"),
    ],
)
def test_agent_kind_rules(over, message):
    with pytest.raises(ValueError, match=message):
        SeedRecord.model_validate(_agent_row(**over))


def test_agent_row_expectations_reach_mlflow():
    row = SeedRecord.model_validate(
        _agent_row(
            kind="action",
            expected_facts=["drafts a dispute"],
            expected_tools=["deduction_evidence", "draft_dispute"],
            forbidden_tools=["web_search"],
            action={"tool": "draft_dispute", "args": {"deduction_id": "D-1", "amount_eur": 10.0}},
        )
    )
    exp = to_mlflow_records([row], "responses")[0]["expectations"]
    assert exp["expected_tools"] == ["deduction_evidence", "draft_dispute"]
    assert exp["forbidden_tools"] == ["web_search"]
    assert exp["expected_values"] == {"net_revenue_eur": 1234.5}
    assert exp["expected_action"] == {
        "tool": "draft_dispute",
        "args": {"deduction_id": "D-1", "amount_eur": 10.0},
    }


def test_halcyon_rows_carry_no_agent_expectations(repo_root: Path):
    records = load_seed(repo_root / "packs" / "halcyon" / "evals" / "seed.jsonl")
    keys = {k for rec in to_mlflow_records(records, "responses") for k in rec["expectations"]}
    assert keys == {"expected_facts", "guidelines"}
