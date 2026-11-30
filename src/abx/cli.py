"""``abx`` command line: setup, deploy, eval, cost, and the pack tooling.

Each subcommand is one job task in the Asset Bundle and one step in the README.
Exit codes: 0 success, 1 the eval gate failed, 2 any other error (bad input,
deploy or query failure, unexpected exception). The installed ``abx`` entry point
is :func:`run`, which turns the code into the process exit status; a Databricks
wheel task fails only on a non-zero exit or an exception, not on a return value.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

from abx.config import Settings, load_settings
from abx.packs import DEFAULT_PACK, REPO_ROOT, Pack, PackError, load_pack

if TYPE_CHECKING:
    from abx.genie.spec import CompiledSpace
    from abx.semantic.ontology import Ontology

log = logging.getLogger("abx")

DEFAULT_PYPROJECT = REPO_ROOT / "pyproject.toml"
DEFAULT_OUT = REPO_ROOT / "reports"
PATH_KINDS = ("schema", "volume", "knowledge", "reports")


def build_parser() -> argparse.ArgumentParser:
    """Argument parser; kept separate so tests can exercise it."""
    parser = argparse.ArgumentParser(prog="abx", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument(
        "--pack",
        default=os.environ.get("ABX_PACK", DEFAULT_PACK),
        help="content pack under packs/ (default: $ABX_PACK or %(default)s)",
    )
    parser.add_argument(
        "--packs-dir",
        type=Path,
        default=None,
        help="folder holding the packs; wheel tasks pass ${workspace.file_path}/packs",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="ABX_KEY=VALUE",
        help="override a setting for this run; the Asset Bundle passes variables this way",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_setup = sub.add_parser("setup", help="create schema and volume, upload the corpus")
    p_setup.add_argument("--corpus", type=Path, default=None, help="default: the pack's corpus")

    sub.add_parser("deploy", help="create or reuse the Knowledge Assistant and wait for ACTIVE")

    p_eval = sub.add_parser("eval", help="run the MLflow evaluation and apply the gate")
    p_eval.add_argument("--seed", type=Path, default=None, help="default: the pack's seed")
    p_eval.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    p_eval.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p_eval.add_argument("--no-volume", action="store_true", help="skip mirroring to the volume")

    p_cost = sub.add_parser("cost", help="query system tables and refresh the report")
    p_cost.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    p_cost.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p_cost.add_argument("--no-volume", action="store_true")

    p_validate = sub.add_parser("validate", help="validate the seed and corpus offline")
    p_validate.add_argument("--seed", type=Path, default=None)
    p_validate.add_argument("--corpus", type=Path, default=None)
    p_validate.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)

    p_paths = sub.add_parser("paths", help="print a resolved Unity Catalog path for this pack")
    p_paths.add_argument("kind", choices=PATH_KINDS)

    p_data = sub.add_parser("data", help="generated data: write locally or load into the workspace")
    data_sub = p_data.add_subparsers(dest="data_command", required=True)
    p_gen = data_sub.add_parser(
        "generate", help="regenerate ground_truth.json (and CSVs with --out)"
    )
    p_gen.add_argument("--out", type=Path, default=None, help="also write the table CSVs here")
    data_sub.add_parser("load", help="generate, upload the CSVs and replace the base tables")

    p_sem = sub.add_parser("semantic", help="the ontology as Unity Catalog objects")
    sem_sub = p_sem.add_subparsers(dest="semantic_command", required=True)
    p_comp = sem_sub.add_parser("compile", help="write the compiled SQL to a folder for review")
    p_comp.add_argument("--out", type=Path, required=True)
    sem_sub.add_parser("apply", help="derived tables, tags, foreign keys and metric views")

    p_extract = sub.add_parser("extract", help="PDFs to tables with ai_parse_document + ai_extract")
    ext_sub = p_extract.add_subparsers(dest="extract_command", required=True)
    p_run = ext_sub.add_parser("run", help="parse new PDFs, extract fields, rebuild typed tables")
    p_run.add_argument("--fresh", action="store_true", help="drop the staging tables first")
    p_score = ext_sub.add_parser("score", help="field accuracy against the ground truth (gate)")
    p_score.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    p_score.add_argument("--out", type=Path, default=DEFAULT_OUT)

    p_search = sub.add_parser("search", help="AI Search over the pack's corpus")
    search_sub = p_search.add_subparsers(dest="search_command", required=True)
    search_sub.add_parser("deploy", help="chunk, index and expose policy_search")

    p_kg = sub.add_parser("kg", help="knowledge graph, deduction assessments and UC functions")
    kg_sub = p_kg.add_subparsers(dest="kg_command", required=True)
    kg_sub.add_parser("build", help="build sql/kg tables (after extraction) and sql/functions")

    p_copilot = sub.add_parser("copilot", help="the Agent Bricks copilot in agents/")
    cop_sub = p_copilot.add_subparsers(dest="copilot_command", required=True)
    p_crender = cop_sub.add_parser("render", help="write agent.toml from agent.template.toml")
    p_crender.add_argument("--agent-dir", type=Path, default=REPO_ROOT / "agents" / "nc-copilot")

    p_genie = sub.add_parser("genie", help="the pack's Genie Agent, defined as code")
    genie_sub = p_genie.add_subparsers(dest="genie_command", required=True)
    p_render = genie_sub.add_parser("render", help="print or write the compiled serialized_space")
    p_render.add_argument("--out", type=Path, default=None)
    genie_sub.add_parser("diff", help="differences between git and the workspace copy")
    genie_sub.add_parser("deploy", help="update the Genie Agent with this title, or create it")
    p_bench = genie_sub.add_parser("bench", help="run the benchmarks and apply the Genie gate")
    p_bench.add_argument("--pyproject", type=Path, default=DEFAULT_PYPROJECT)
    p_bench.add_argument("--only", nargs="*", default=None, help="authored benchmark ids")
    p_bench.add_argument("--out", type=Path, default=DEFAULT_OUT)

    return parser


def _compiled_space(pack: Pack, settings: Settings) -> CompiledSpace:
    """Compile genie/commercial_analyst.yaml + benchmarks + ontology for this pack."""
    import yaml

    from abx.genie.spec import AuthoredSpace, Benchmarks, compile_space
    from abx.semantic.compile import Names

    _, _, ont = _pack_inputs(pack)
    genie_dir = pack.path("genie")
    authored = AuthoredSpace.model_validate(
        yaml.safe_load((genie_dir / "commercial_analyst.yaml").read_text(encoding="utf-8"))
    )
    benchmarks = Benchmarks.model_validate(
        yaml.safe_load((genie_dir / "benchmarks.yaml").read_text(encoding="utf-8"))
    )
    return compile_space(authored, benchmarks, ont, Names(settings.catalog, settings.schema_name))


def cmd_genie(args: argparse.Namespace, pack: Pack, settings: Settings) -> int:
    """render, diff, deploy or bench the pack's Genie Agent."""
    import json

    compiled = _compiled_space(pack, settings)
    if args.genie_command == "render":
        text = json.dumps(compiled.space, indent=2, sort_keys=True)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
            log.info("serialized_space written to %s", args.out)
        else:
            print(text)  # noqa: T201 - the command's output is the payload
        return 0
    from databricks.sdk import WorkspaceClient

    from abx.genie import bench, deploy
    from abx.genie.spec import diff_spaces
    from abx.semantic.apply import resolve_warehouse

    w = WorkspaceClient()
    if args.genie_command == "deploy":
        space_id = deploy.deploy_space(w, resolve_warehouse(w, settings), compiled)
        log.info("Genie Agent ready: %s", space_id)
        return 0
    existing = deploy.find_space(w, compiled.title)
    if existing is None or not existing.space_id:
        log.error("no Genie Agent titled %r; run `abx genie deploy` first", compiled.title)
        return 2
    drift = diff_spaces(compiled.space, deploy.remote_space(w, existing.space_id))
    if args.genie_command == "diff":
        for line in drift:
            log.warning("drift %s", line)
        log.info("%d differences", len(drift))
        return 1 if drift else 0
    if drift:
        log.error("the workspace space differs from git (%d paths); deploy first", len(drift))
        return 2
    wanted = None
    if args.only:
        by_authored = {v: k for k, v in compiled.benchmark_ids.items()}
        wanted = [by_authored[i] for i in args.only]
    run = bench.run_benchmarks(w, existing.space_id, wanted)
    ids = compiled.benchmark_ids
    if wanted:
        ids = {k: v for k, v in ids.items() if k in wanted}
    summary = bench.summarize_bench(
        run.eval_run_id or "",
        bench.collect_assessments(w, existing.space_id, run.eval_run_id or ""),
        ids,
    )
    verdict = bench.apply_bench_gate(summary, bench.GenieThresholds.from_pyproject(args.pyproject))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "genie_bench_summary.json").write_text(
        json.dumps(summary.as_dict(), indent=2) + "\n", encoding="utf-8"
    )
    log.info(
        "Genie benchmark accuracy %.2f (%d/%d)", summary.accuracy, summary.good, summary.questions
    )
    for failure in summary.failures:
        log.warning("benchmark %s: %s", *failure)
    for reason in verdict.reasons:
        log.error("gate: %s", reason)
    log.info("Genie gate %s", "PASSED" if verdict.passed else "FAILED")
    return 0 if verdict.passed else 1


def _pack_inputs(pack: Pack) -> tuple[dict[str, Any], dict[str, Any], Ontology]:
    """facts, storylines and ontology of a pack that has a [files] table."""
    import yaml

    from abx.semantic.ontology import load_ontology

    files = pack.extra.get("files", {})
    if not files:
        msg = f"pack {pack.name} has no [files] table; it has no generated data"
        raise PackError(msg)
    facts = yaml.safe_load(pack.path(files["facts"]).read_text(encoding="utf-8"))
    story = yaml.safe_load(pack.path(files["storylines"]).read_text(encoding="utf-8"))
    return facts, story, load_ontology(pack.path(files["ontology"]))


def cmd_data(args: argparse.Namespace, pack: Pack, settings: Settings | None) -> int:
    """Generate the pack's world; write it locally or load it into the workspace."""
    from abx.gen.csvio import ground_truth_json, table_files
    from abx.gen.world import generate

    facts, story, ont = _pack_inputs(pack)
    world = generate(facts, story)
    files = table_files(world, ont)
    if args.data_command == "generate":
        truth_path = pack.path(pack.extra["files"]["ground_truth"])
        truth_path.write_text(ground_truth_json(world, files), encoding="utf-8")
        log.info("ground truth written: %s", truth_path)
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            for table, data in files.items():
                (args.out / f"{table}.csv").write_bytes(data)
            log.info("%d CSV files written to %s", len(files), args.out)
        return 0
    from databricks.sdk import WorkspaceClient

    from abx.corpus import ensure_schema_and_volume
    from abx.semantic import apply as sa

    if settings is None:
        msg = "data load needs resolved settings"
        raise PackError(msg)
    w = WorkspaceClient()
    wh = sa.resolve_warehouse(w, settings)
    ensure_schema_and_volume(w, settings)
    paths = sa.upload_tables(w, settings, files)
    sa.load_base_tables(w, wh, ont, sa.names_for(settings), paths)
    log.info("base tables loaded into %s", settings.schema_fqn)
    from abx.extract.run import upload_docs

    upload_docs(w, settings, world.docs)
    return 0


def cmd_copilot(args: argparse.Namespace, settings: Settings) -> int:
    """Render the copilot's agent.toml for this workspace."""
    from databricks.sdk import WorkspaceClient

    from abx.copilot.config import render_agent_toml
    from abx.genie.deploy import find_space

    w = WorkspaceClient()

    def resolve(title: str) -> str | None:
        found = find_space(w, title)
        return found.space_id if found else None

    template = (args.agent_dir / "agent.template.toml").read_text(encoding="utf-8")
    rendered = render_agent_toml(
        template, {"catalog": settings.catalog, "schema": settings.schema_name}, resolve
    )
    (args.agent_dir / "agent.toml").write_text(rendered, encoding="utf-8")
    log.info("agent.toml written to %s", args.agent_dir)
    return 0


def cmd_search(pack: Pack, settings: Settings) -> int:
    """Chunk the corpus, sync the AI Search index and create policy_search."""
    from databricks.sdk import WorkspaceClient

    from abx import search
    from abx.semantic import apply as sa

    _, _, ont = _pack_inputs(pack)
    w = WorkspaceClient()
    wh = sa.resolve_warehouse(w, settings)
    names = sa.names_for(settings)
    n = search.load_chunks(w, wh, settings, ont, names, pack.corpus_dir)
    search.ensure_endpoint(w, settings.search_endpoint)
    index = search.ensure_index(w, settings.search_endpoint, names)
    search.wait_index_ready(w, index, n)
    search.create_search_function(w, wh, names, pack.path("sql/search/policy_search.sql"))
    return 0


def cmd_kg(pack: Pack, settings: Settings) -> int:
    """Build the knowledge-graph tables, then create the UC functions over them."""
    from databricks.sdk import WorkspaceClient

    from abx.semantic import apply as sa

    _, _, ont = _pack_inputs(pack)
    w = WorkspaceClient()
    wh = sa.resolve_warehouse(w, settings)
    names = sa.names_for(settings)
    built = sa.build_derived(w, wh, ont, names, pack.path("sql/kg"))
    functions = sa.create_functions(w, wh, names, pack.path("sql/functions"))
    sa.apply_semantics(w, wh, ont, names)
    log.info("knowledge graph built: %s; functions: %s", built, functions)
    return 0


def cmd_extract(args: argparse.Namespace, pack: Pack, settings: Settings) -> int:
    """Run the extraction pipeline, or score it against the ground truth."""
    import json

    import yaml
    from databricks.sdk import WorkspaceClient

    from abx.extract import run as xr
    from abx.extract import spec as xs
    from abx.semantic import apply as sa

    _, _, ont = _pack_inputs(pack)
    spec = xs.ExtractionSpec.model_validate(
        yaml.safe_load(pack.path("extraction.yaml").read_text(encoding="utf-8"))
    )
    w = WorkspaceClient()
    wh = sa.resolve_warehouse(w, settings)
    names = sa.names_for(settings)
    if args.extract_command == "run":
        xr.run_extraction(w, wh, spec, ont, names, xr.docs_root(settings), fresh=args.fresh)
        return 0
    truth = json.loads(pack.path(pack.extra["files"]["ground_truth"]).read_text(encoding="utf-8"))
    summary = xs.score(spec, truth["documents"], xr.fetch_responses(w, wh, names))
    with args.pyproject.open("rb") as fh:
        import tomllib

        table = tomllib.load(fh)["tool"]["abx"]["gate"]["extraction"]
    reasons = xs.apply_extraction_gate(summary, xs.ExtractionThresholds.model_validate(table))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "extraction_summary.json").write_text(
        json.dumps(summary.as_dict(), indent=2) + "\n", encoding="utf-8"
    )
    log.info(
        "extraction: %d/%d documents, field accuracy %.3f",
        summary.extracted,
        summary.documents,
        summary.field_accuracy,
    )
    for name, (ok, n) in sorted(summary.per_field.items()):
        if ok < n:
            log.warning("field %s: %d/%d", name, ok, n)
    for reason in reasons:
        log.error("gate: %s", reason)
    log.info("extraction gate %s", "FAILED" if reasons else "PASSED")
    return 1 if reasons else 0


def cmd_semantic(args: argparse.Namespace, pack: Pack, settings: Settings) -> int:
    """Compile the ontology to SQL, or apply it to the workspace."""
    from abx.semantic import compile as sc

    _, _, ont = _pack_inputs(pack)
    names = sc.Names(settings.catalog, settings.schema_name)
    if args.semantic_command == "compile":
        from abx.semantic.apply import derived_queries

        args.out.mkdir(parents=True, exist_ok=True)
        tables = [sc.create_table(e, names) for e in ont.entities.values()]
        derived = [
            f"-- {t}\n{q}" for t, q in derived_queries(pack.path("sql/derived"), names).items()
        ]
        parts = {
            "01_tables.sql": tables,
            "02_derived.sql": derived,
            "03_tags.sql": [s for e in ont.entities.values() for s in sc.tag_statements(e, names)],
            "04_foreign_keys.sql": sc.foreign_key_statements(ont, names),
            "05_metric_views.sql": sc.metric_view_statements(ont, names),
        }
        for name, stmts in parts.items():
            (args.out / name).write_text(";\n\n".join(stmts) + ";\n", encoding="utf-8")
        log.info("compiled SQL written to %s", args.out)
        return 0
    from databricks.sdk import WorkspaceClient

    from abx.semantic import apply as sa

    w = WorkspaceClient()
    wh = sa.resolve_warehouse(w, settings)
    sa.build_derived(w, wh, ont, names, pack.path("sql/derived"))
    sa.apply_semantics(w, wh, ont, names)
    return 0


def cmd_paths(args: argparse.Namespace, settings: Settings) -> int:
    """Print one resolved path, so scripts and workflows never hard-code names."""
    value = {
        "schema": settings.schema_fqn,
        "volume": settings.volume_path,
        "knowledge": settings.knowledge_path,
        "reports": settings.reports_path,
    }[args.kind]
    print(value)  # noqa: T201 - this command's output is the value itself
    return 0


def cmd_validate(args: argparse.Namespace, pack: Pack) -> int:
    """Offline checks: seed schema, corpus present, thresholds parse, frozen seed intact."""
    from abx.corpus import load_corpus
    from abx.gate import GateThresholds
    from abx.seed import load_seed

    seed_path = args.seed or pack.seed_path
    records = load_seed(seed_path)
    docs = load_corpus(args.corpus or pack.corpus_dir)
    thresholds = GateThresholds.from_pyproject(args.pyproject)
    if pack.frozen and args.seed is None and pack.seed_file_sha8() != pack.seed_sha8:
        log.error(
            "pack %s is frozen but its seed changed (sha8 %s, expected %s)",
            pack.name,
            pack.seed_file_sha8(),
            pack.seed_sha8,
        )
        return 2
    unknown_kinds = sorted({r.kind for r in records} - set(pack.kinds)) if pack.kinds else []
    if unknown_kinds:
        log.error("seed uses kinds the pack does not declare: %s", unknown_kinds)
        return 2
    kinds = {k: sum(1 for r in records if r.kind == k) for k in sorted({r.kind for r in records})}
    log.info("pack %s: %s", pack.name, pack.title)
    log.info("seed ok: %d rows %s", len(records), kinds)
    log.info("corpus ok: %d documents", len(docs))
    log.info("gate ok: %s", thresholds.model_dump())
    if len(records) < thresholds.min_rows_evaluated:
        log.error("seed has fewer rows than min_rows_evaluated")
        return 2
    return 0


def cmd_setup(args: argparse.Namespace, settings: Settings) -> int:
    """Create UC objects and upload the corpus."""
    from databricks.sdk import WorkspaceClient

    from abx.corpus import ensure_schema_and_volume, load_corpus, upload_corpus

    w = WorkspaceClient()
    ensure_schema_and_volume(w, settings)
    uploaded = upload_corpus(w, settings, load_corpus(args.corpus))
    log.info("knowledge folder ready: %s (%d files)", settings.knowledge_path, len(uploaded))
    return 0


def cmd_deploy(settings: Settings) -> int:
    """Create or reuse the assistant and wait until it serves."""
    from databricks.sdk import WorkspaceClient

    from abx.ka import DeployError, deploy

    w = WorkspaceClient()
    try:
        assistant = deploy(w, settings)
    except DeployError as exc:
        log.error("%s", exc)
        return 2
    log.info("assistant ACTIVE: endpoint=%s", assistant.endpoint_name)
    return 0


def cmd_eval(args: argparse.Namespace, settings: Settings) -> int:
    """Evaluate, gate, and write the report. Exit 1 when the gate fails."""
    from databricks.sdk import WorkspaceClient

    from abx.evaluate import DatasetMismatchError, run_evaluation
    from abx.gate import GateThresholds, apply_gate
    from abx.ka import DeployError, resolve_endpoint_name
    from abx.report import render_report, write_local, write_volume
    from abx.seed import load_seed

    records = load_seed(args.seed)
    thresholds = GateThresholds.from_pyproject(args.pyproject)
    w = WorkspaceClient()
    try:
        endpoint = resolve_endpoint_name(w, settings)
    except DeployError as exc:
        log.error("%s", exc)
        return 2

    try:
        summary = run_evaluation(settings, endpoint, records, seed_path=args.seed)
    except DatasetMismatchError as exc:
        log.error("%s", exc)
        return 2
    verdict = apply_gate(summary, thresholds)
    report = render_report(summary, verdict, None, endpoint, settings.eval_dataset_fqn)
    path = write_local(args.out, report, summary)
    if not args.no_volume:
        write_volume(w, settings.reports_path, report, summary)
    log.info("report written: %s", path)
    for reason in verdict.reasons:
        log.error("gate: %s", reason)
    log.info("gate %s", "PASSED" if verdict.passed else "FAILED")
    return 0 if verdict.passed else 1


def cmd_cost(args: argparse.Namespace, settings: Settings) -> int:
    """Refresh the cost section, keeping the last eval section if one exists."""
    from databricks.sdk import WorkspaceClient

    from abx.cost import fetch_cost
    from abx.gate import GateThresholds, apply_gate
    from abx.ka import DeployError, resolve_endpoint_name
    from abx.report import (
        read_summary,
        read_volume_summary,
        render_report,
        write_local,
        write_volume,
    )

    w = WorkspaceClient()
    try:
        endpoint = resolve_endpoint_name(w, settings)
    except DeployError as exc:
        log.error("%s", exc)
        return 2
    cost = fetch_cost(w, settings, endpoint)
    # In a job, --out is a fresh /tmp, so the last eval summary lives in the volume.
    summary = read_summary(args.out)
    if summary is None and not args.no_volume:
        summary = read_volume_summary(w, settings.reports_path)
    verdict = None
    if summary is not None:
        verdict = apply_gate(summary, GateThresholds.from_pyproject(args.pyproject))
    report = render_report(summary, verdict, cost, endpoint, settings.eval_dataset_fqn)
    path = write_local(args.out, report, summary)
    if not args.no_volume:
        write_volume(w, settings.reports_path, report, summary)
    log.info("report written: %s (cost available=%s)", path, cost.available)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        pack = load_pack(args.pack, args.packs_dir)
    except PackError as exc:
        log.error("%s", exc)
        return 2
    if args.command == "setup" and args.corpus is None:
        args.corpus = pack.corpus_dir
    if args.command == "eval" and args.seed is None:
        args.seed = pack.seed_path
    if args.command == "validate":
        return cmd_validate(args, pack)
    if args.command == "data" and args.data_command == "generate":
        return cmd_data(args, pack, None)
    for item in args.set:
        key, sep, value = item.partition("=")
        if not sep or not key.startswith("ABX_"):
            log.error("--set expects ABX_KEY=VALUE, got %r", item)
            return 2
        os.environ[key] = value
    try:
        settings = load_settings(pack)
    except PackError as exc:
        log.error("%s", exc)
        return 2
    if args.command == "paths":
        return cmd_paths(args, settings)
    if args.command == "data":
        return cmd_data(args, pack, settings)
    if args.command == "semantic":
        return cmd_semantic(args, pack, settings)
    if args.command == "genie":
        return cmd_genie(args, pack, settings)
    if args.command == "extract":
        return cmd_extract(args, pack, settings)
    if args.command == "kg":
        return cmd_kg(pack, settings)
    if args.command == "search":
        return cmd_search(pack, settings)
    if args.command == "copilot":
        return cmd_copilot(args, settings)
    if args.command == "setup":
        return cmd_setup(args, settings)
    if args.command == "deploy":
        return cmd_deploy(settings)
    if args.command == "eval":
        return cmd_eval(args, settings)
    if args.command == "cost":
        return cmd_cost(args, settings)
    return 2


def run() -> None:
    """Console entry point: exit with :func:`main`'s code; exceptions exit 2, not 1."""
    try:
        code = main()
    except SystemExit:
        raise
    except Exception:
        log.exception("abx failed with an unexpected error")
        code = 2
    sys.exit(code)


if __name__ == "__main__":
    run()
