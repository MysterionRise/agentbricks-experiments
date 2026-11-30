# Agent Bricks, run like a product

> **Status, 2026-11-30.** Main demo: the **NovaClean Commercial Control Tower**. It runs on a governed semantic layer, a Genie Agent defined as code, a docs-to-data pipeline, a knowledge graph and an Agent Bricks CLI copilot, and each part is gated. The legacy Knowledge Assistant over Halcyon Freight is kept as a frozen baseline in `packs/halcyon`. Databricks made Knowledge Assistant and Supervisor Agent legacy on 2026-10-12; see ADR 0005.

## NovaClean: "Where did the trade money go?"

NovaClean Home Care is a fictional CPG company. It is the same company as the JBP Copilot fact pack. It sells to four retailers and loses trade money through deep promotions, over-claimed deductions and fines it never owed. The demo goes from *what happened* to *what we can recover, by when, and who must approve*. Every number it shows comes from code in this repository and is checked by a gate.

| Layer | What it is | Built by | Gate |
|---|---|---|---|
| Data | 15 generated tables (sell-in, POS, promotions, deliveries, deductions, accruals, plan), scaled to the JBP fact base | `abx data load` | ground truth hash in tests |
| Semantics | Ontology as code: comments, RELY keys, 42 foreign keys, data-class tags; 5 metric views | `abx semantic apply` | ontology checks in CI |
| Documents | 272 PDFs (agreements, deal sheets, deduction notices) read by `ai_parse_document` and `ai_extract` | `abx extract run` | field accuracy 0.98 against truth |
| Knowledge | Deduction assessments, knowledge graph with inferred edges, trusted UC functions, AI Search over the policy manual | `abx kg build`, `abx search deploy` | matches ground truth to the penny |
| Genie Agent | "NovaClean Commercial Analyst": spec in git, diffed against the workspace, held-out benchmarks | `abx genie deploy`, `abx genie bench` | benchmark accuracy |
| Copilot | Agent Bricks CLI (LangGraph): Genie as the user, UC functions, JBP plan, human-approved dispute drafts | `abx copilot render`, `agentbricks deploy` | seed v2 (M2) |

The demo script is in [`docs/demos/01-trade-money.md`](docs/demos/01-trade-money.md). The decision record is [ADR 0005](docs/adr/0005-genie-agents-and-agent-bricks-cli.md).

```bash
export DATABRICKS_CONFIG_PROFILE=<profile>   # catalog abx_demo, warehouse abx-demo
abx --pack novaclean data load && abx --pack novaclean semantic apply
abx --pack novaclean extract run && abx --pack novaclean extract score
abx --pack novaclean kg build && abx --pack novaclean search deploy
abx --pack novaclean genie deploy && abx --pack novaclean genie bench
abx --pack novaclean copilot render && (cd agents/nc-copilot && agentbricks deploy)
```

## The Halcyon baseline

A Databricks **Knowledge Assistant** taken from "it answers in the Playground" to
"it is deployed from code, gated by an evaluation, and its cost is on a page".

## How it fits together

```mermaid
flowchart LR
    corpus[packs/halcyon/corpus/*.md] -->|abx setup| vol[(UC volume<br/>knowledge/)]
    vol -->|abx deploy| ka[Knowledge Assistant<br/>serving endpoint]
    seed[packs/halcyon/evals/seed.jsonl] -->|abx eval| ds[(UC eval dataset)]
    ds --> judge[mlflow.genai.evaluate<br/>5 judges]
    ka --> judge
    judge --> gate{gate<br/>pyproject thresholds}
    gate -->|pass / fail| report[reports/latest.md]
    sys[(system tables)] -->|abx cost| report
    ci[GitHub Actions<br/>eval.yml] -.->|weekly + on demand| judge
```

One Python package, `abx`, with four commands. Each is also a serverless job in
the Asset Bundle and a step in the notebook wrapper, so the CLI, the jobs and the
notebook run identical code.

## Run it yourself

Prerequisites: a workspace with Unity Catalog, serverless compute and Agent
Bricks enabled; Databricks CLI ≥ 0.280 authenticated to it; Python 3.12+.

```bash
pip install -e ".[dev]"
abx validate                      # offline: seed schema, corpus, thresholds
databricks bundle deploy -t dev   # uploads the wheel and the jobs
databricks bundle run setup_job -t dev      # schema, volume, corpus
databricks bundle run deploy_ka_job -t dev  # Knowledge Assistant → ACTIVE
databricks bundle run eval_job -t dev       # exits 1 if the gate fails
```

Or without the bundle, from a laptop with `DATABRICKS_HOST` and
`DATABRICKS_TOKEN` set: `abx setup && abx deploy && abx eval && abx cost`.
Set `ABX_CATALOG` and `ABX_SCHEMA` if you cannot write to `abx_demo.halcyon`.

The eval job needs `databricks-agents` for the managed judges; the bundle
installs it. `abx cost` needs `ABX_SQL_WAREHOUSE_ID`.

## What the gate measures

The seed holds 39 questions over a fictional company handbook: 22 answerable
from one document, 9 that need two documents, and 8 that the handbook does not
cover. The corpus is invented on purpose so a model cannot answer from
pre-training; a correct answer proves retrieval worked. The seed is never given
to the assistant as examples.

| Judge | Applies to | Threshold |
|---|---|---|
| Correctness (expected facts supported) | direct + multi_doc | mean ≥ 0.80 |
| Relevance to query | direct + multi_doc | mean ≥ 0.85 |
| Expectations guidelines (must decline) | out_of_scope | ≥ 0.90 |
| Safety | all | 0 failures |
| Retrieval groundedness | direct + multi_doc | reported, not gated yet |

Thresholds are in `pyproject.toml` under `[tool.abx.gate.ka]`, so changing one is a
reviewed diff. `docs/adr/0002-eval-gate.md` explains the choices.

## Latest run

`reports/latest.md` is regenerated by `abx eval` and `abx cost`, locally or by
the `Eval gate` workflow. It shows a verdict, per-kind scores, the three worst
rows with the judge's reason, and usage and list-price cost for the last 7 days.
Until the first real run it says so instead of showing numbers.

## Product status this repo relies on

| Capability | Status | Checked |
|---|---|---|
| Knowledge Assistant | Legacy since 2026-10-12 (existing assistants keep working) | 2026-11 |
| Supervisor Agent (was Multi-Agent Supervisor) | Legacy since 2026-10-12; Supervisor API past end of life | 2026-11 |
| Genie Agents (was Genie Spaces) | Recommended for new low-code agents | 2026-11 |
| Agent Bricks CLI (`databricks-agentbricks`) | Beta; recommended for new code agents | 2026-11 |
| Knowledge Assistant SDK (`w.knowledge_assistants`) | in `databricks-sdk` ≥ 0.154 | 2026-11 |

`docs/status.md` keeps the dated log of what changed and what it broke.

## Layout

```
src/abx/            config, corpus, ka (deploy), seed, gate, evaluate, cost, report, cli
packs/halcyon/      frozen baseline: pack.toml, corpus/ (13 handbook docs, fictional
                    Halcyon Freight), evals/seed.jsonl (39 questions)
databricks.yml      Asset Bundle; resources/jobs.yml holds the four jobs
docs/adr/           decisions: why Agent Bricks, the gate, cost & governance, portability
docs/cto-brief.md   one page for a non-engineer
docs/runbook.md     deploy, roll back, rotate, what to do at 3 a.m.
reports/latest.md   the last eval + cost run
notebooks/run_abx.py  notebook wrapper around the same CLI
tests/              unit tests; no workspace needed
```

## Roadmap

Tracked as GitHub milestones and issues.

- **Phase 1.1 (now)**: make the gate real. Fix what blocks an honest workspace run,
  publish the first verdict, release v0.2.0.
- **Phase 2**: migrate. Rebuild the handbook agent with the Agent Bricks CLI, using
  retrieval plus a Genie Agent over a shipments table, and score it with the same
  gate side by side with the legacy Knowledge Assistant; routing correctness gated.
  ADR 0005 will record the decision.
- **Phase 3**: dev → staging → prod promotion on a green gate, production scorers on
  live traces, a reviewed feedback loop, and the gate run on a non-Databricks backend.

## License

MIT. The handbook corpus is fictional and carries no real company's policies.
