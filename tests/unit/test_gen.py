"""The generated NovaClean world: deterministic, consistent, and telling its stories."""

from __future__ import annotations

import json
from datetime import date
from functools import cache
from pathlib import Path

import pytest
import yaml

from abx.gen.csvio import ground_truth_json, table_files, to_csv
from abx.gen.world import World, generate
from abx.semantic.ontology import Ontology, load_ontology

ROOT = Path(__file__).resolve().parents[2] / "packs" / "novaclean"


@cache
def _inputs() -> tuple[dict, dict, Ontology]:
    facts = yaml.safe_load((ROOT / "facts.yaml").read_text())
    story = yaml.safe_load((ROOT / "storylines.yaml").read_text())
    return facts, story, load_ontology(ROOT / "ontology.yaml")


@cache
def _world() -> World:
    facts, story, _ = _inputs()
    return generate(facts, story)


def test_generation_is_deterministic():
    facts, story, ont = _inputs()
    a = table_files(generate(facts, story), ont)
    b = table_files(generate(facts, story), ont)
    assert a == b


def test_committed_ground_truth_is_current():
    """Regenerating must reproduce ground_truth.json byte for byte.

    If this fails after an intended change to facts, storylines or the
    generator, regenerate with `abx --pack novaclean data generate` and review
    the diff: it shows exactly which tables and figures moved.
    """
    _, _, ont = _inputs()
    world = _world()
    expected = ground_truth_json(world, table_files(world, ont))
    assert (ROOT / "ground_truth.json").read_text() == expected


def test_primary_keys_are_unique_and_foreign_keys_resolve():
    _, _, ont = _inputs()
    tables = _world().tables
    by_name = dict(ont.entities)
    for ent in ont.entities.values():
        if ent.kind != "base":
            continue
        rows = tables[ent.table]
        keys = [tuple(r[c] for c in ent.primary_key) for r in rows]
        assert len(keys) == len(set(keys)), f"{ent.table}: duplicate primary key"
        for fk in ent.foreign_keys:
            target = by_name[fk.references]
            valid = {tuple(r[c] for c in target.primary_key) for r in tables[target.table]}
            for r in rows:
                value = tuple(r[c] for c in fk.columns)
                if None in value:
                    continue
                assert value in valid, f"{ent.table}.{fk.columns}={value} not in {target.table}"


def test_csv_rejects_undeclared_columns():
    with pytest.raises(ValueError, match="does not declare"):
        to_csv([{"a": 1, "b": 2}], ["a"])
    assert to_csv([{"a": True, "b": None, "c": 1.5}], ["a", "b", "c"]) == b"a,b,c\ntrue,,1.5\n"


def _gap_by_cell(world: World) -> dict[tuple[str, str, str], float]:
    plan = {
        (p["retailer_id"], p["category_id"], p["fiscal_year"]): p
        for p in world.tables["commercial_plan"]
    }
    gaps = {}
    for key, q in world.truth["gtn_quarterly"].items():
        rid, cat, quarter = key.split("|")
        if quarter not in {"2026-Q1", "2026-Q2", "2026-Q3"}:
            continue
        p = plan[(rid, cat, 2026)]
        planned = p["planned_net_revenue_gbp"] / p["planned_gross_sales_gbp"]
        actual = sum(q.values()) / q["GROSS_SALES"]
        gaps[(rid, cat, quarter)] = (planned - actual) * 100
    return gaps


def test_hero_gap_is_in_band_and_the_worst_of_the_year():
    _, story, _ = _inputs()
    hero = story["hero"]
    gaps = _gap_by_cell(_world())
    cell = (hero["retailer"], hero["category"], hero["quarter"])
    low, high = hero["realisation_gap_pts"]
    assert low <= gaps[cell] <= high
    assert max(gaps, key=lambda k: gaps[k]) == cell


def test_hero_deductions_carry_the_story():
    facts, story, _ = _inputs()
    world = _world()
    st = world.truth["stories"]
    truth = world.truth["deductions"]
    ded = {d["deduction_id"]: d for d in world.tables["deductions"]}
    promo = next(
        p for p in world.tables["promotions"] if p["promo_id"] == story["hero"]["promotion"]["id"]
    )
    cap = next(r for r in facts["retailers"] if r["id"] == "MAXI")["agreement"][
        "promo_funding_cap_pct"
    ]
    assert promo["depth_pct"] > facts["policy"]["max_tpr_depth_pct"]
    claim = ded[st["hero_claim_id"]]
    assert claim["promo_id"] == promo["promo_id"] and claim["reason_code"] == "PROMO"
    assert story["hero"]["overclaim"]["claimed_funding_pct"] > cap > promo["agreed_funding_pct"]
    assert truth[st["hero_claim_id"]]["disputable"]
    assert truth[st["duplicate_id"]]["reason"].startswith("duplicate")
    # Northgate fines: every one invalid, the earliest already past its window.
    deliveries = {d["delivery_id"]: d for d in world.tables["deliveries"]}
    closure = story["hero"]["dc_closure"]
    for fid in st["hero_otif_fine_ids"]:
        d = deliveries[ded[fid]["delivery_id"]]
        assert d["dc_id"] == closure["dc"]
        assert closure["start"] <= d["week_start"] <= closure["end"]
        assert not truth[fid]["valid"]
    assert st["hero_expired_ids"], "the story needs at least one fine already out of time"
    assert st["hero_recoverable_gbp"] < st["hero_invalid_gbp"]


def _roi(world: World, promo_id: str) -> float:
    products = {p["sku"]: p for p in world.tables["products"]}
    promo = next(p for p in world.tables["promotions"] if p["promo_id"] == promo_id)
    rows = [r for r in world.tables["pos_weekly"] if r["promo_id"] == promo_id]
    skus = {r["sku"] for r in rows}
    incr = sum(r["units_sold"] - r["baseline_units"] for r in rows)
    end = date.fromisoformat(promo["end_week"])
    dip = sum(
        r["baseline_units"] - r["units_sold"]
        for r in world.tables["pos_weekly"]
        if r["retailer_id"] == promo["retailer_id"]
        and r["sku"] in skus
        and 0 < (date.fromisoformat(r["week_start"]) - end).days <= 28
    )
    margin = sum(products[s]["list_price_gbp"] - products[s]["cogs_gbp"] for s in skus) / len(skus)
    gross = sum(
        r["gross_sales_gbp"] for r in world.tables["sell_in_weekly"] if r["promo_id"] == promo_id
    )
    return (incr - dip) * margin / (gross * promo["agreed_funding_pct"] / 100)


def test_hero_promo_loses_money_and_freshhold_refill_wins():
    _, story, _ = _inputs()
    world = _world()
    hero_roi = _roi(world, story["hero"]["promotion"]["id"])
    fresh = next(c for c in story["controls"] if c["id"] == "freshhold-refill-success")
    fresh_roi = _roi(world, fresh["promotion"]["id"])
    assert hero_roi < 1.0 < fresh_roi
    q3 = [
        p["promo_id"]
        for p in world.tables["promotions"]
        if "2026-07-01" <= p["start_week"] <= "2026-09-30"
    ]
    assert max(q3, key=lambda pid: _roi(world, pid)) == fresh["promotion"]["id"]


def test_control_stories_are_valid_deductions():
    facts, story, _ = _inputs()
    world = _world()
    truth = world.truth["deductions"]
    listing = next(d for d in world.tables["deductions"] if d["reason_code"] == "LISTING_FEE")
    fee = next(r for r in facts["retailers"] if r["id"] == "VALU")["agreement"]["listing_fee_gbp"]
    assert listing["amount_gbp"] == fee * 6 and truth[listing["deduction_id"]]["valid"]
    prim = next(c for c in story["controls"] if c["id"] == "primastore-otif-valid")
    deliveries = {d["delivery_id"]: d for d in world.tables["deliveries"]}
    prim_fines = [
        d
        for d in world.tables["deductions"]
        if d["reason_code"] == "OTIF_FINE"
        and d["retailer_id"] == "PRIM"
        and deliveries[d["delivery_id"]]["week_start"] >= prim["start"]
        and deliveries[d["delivery_id"]]["week_start"] < "2026-09-14"
    ]
    assert len(prim_fines) >= 10
    assert all(truth[d["deduction_id"]]["valid"] for d in prim_fines)


def test_documents_match_their_tables():
    world = _world()
    docs = {d.doc_id: d for d in world.docs}
    assert sum(d.doc_type == "trade_agreement" for d in world.docs) == 4
    for p in world.tables["promotions"]:
        if p["start_week"].startswith("2026"):
            assert docs[p["promo_id"]].fields["agreed_funding_pct"] == p["agreed_funding_pct"]
    for d in world.tables["deductions"]:
        if d["notice_path"]:
            assert docs[d["deduction_id"]].fields["claimed_amount_gbp"] == d["amount_gbp"]
    gt = json.loads((ROOT / "ground_truth.json").read_text())
    assert set(gt["documents"]) == set(docs)
