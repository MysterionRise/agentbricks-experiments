# ADR 0005: Build new agents on Genie Agents and the Agent Bricks CLI

Status: accepted. Date: 2026-11-30. Supersedes the agent choice in ADR 0001 for
new work; ADR 0001 still describes the frozen Halcyon baseline.

## Context

On 2026-10-12 Databricks made Knowledge Assistant and Supervisor Agent legacy.
New low-code agents are meant to be **Genie Agents** (formerly Genie spaces).
New code agents are meant to use the **Agent Bricks CLI** (Beta), which deploys
an agent as a Databricks App on Agent Runtime. The Supervisor API reached end of
life on 2026-09-30.

We also want a demo that goes well beyond document Q&A. A commercial team at a
fictional CPG company asks questions that span four sources:

- governed metrics (gross-to-net, promo ROI);
- contract clauses extracted from PDFs;
- a policy manual;
- relationships between retailers, promotions, deductions and agreements.

The team also wants the agent to take an action: drafting a deduction dispute.

## Decision

- **Halcyon stays as it is.** It is a frozen pack (`packs/halcyon`, `frozen =
  true`) with its legacy Knowledge Assistant, scored by the existing gate.
- **NovaClean is the main demo (`packs/novaclean`).** It is built on:
  - **A Genie Agent, "NovaClean Commercial Analyst", defined as code.** Its
    `serialized_space` is compiled from the pack's ontology and Genie YAML:
    tables, metric views, SQL functions, join specs, SQL snippets, sample
    questions and benchmarks. `abx genie deploy` updates the space or creates
    it, using the title as its identity.
  - **An Agent Bricks CLI copilot (`agents/nc-copilot`, LangGraph).** Its tools
    are the Commercial Analyst Genie Agent (`auth = "user"`), the existing
    "NovaClean JBP Fact Base" Genie Agent, a policy-search UC function over an
    AI Search index, knowledge-graph UC functions, and a dispute-drafting tool.
- **Both are gated like the Knowledge Assistant.**
  - Genie benchmarks run through `genie_create_eval_run`.
  - The copilot runs through `mlflow.genai.evaluate`, with tool-routing and
    action scorers added to the judges.
  - Thresholds live in `[tool.abx.gate.<target>]`.

## Findings on the target workspace (2026-11-30)

- **Legacy KA still works here.** Creating a Knowledge Assistant still
  succeeds; a spike created one and deleted it. So the Halcyon baseline can
  still be run for real, despite reports elsewhere that creation is blocked.
- **SDK coverage.** `databricks-sdk` 0.171 exposes `w.genie.create_space` and
  `update_space` with `serialized_space`, and `genie_create_eval_run`,
  `genie_get_eval_run` and `genie_list_eval_results`.
- **Previews.** "Analyze Files in Volumes with Genie Agents" was already on.
  "Agent Memory Sessions" was enabled for the copilot's managed sessions and
  memory (Lakebase-backed, Beta).

## Consequences

- **More moving parts than one managed endpoint.** There is a Genie space, an
  App, an AI Search index and UC functions. Each one gets a thin, mocked SDK
  module and a cost line (ADR 0003), and `abx demo down` stops anything that
  has idle cost.
- **Response shapes are still unverified.** The copilot runs as an App, so CI
  calls it with an OAuth token (personal access tokens are rejected), and the
  eval needs a request adapter. Shapes we have not checked are captured as
  redacted fixtures before code depends on them.
- **Beta lock-in.** We depend on two Beta surfaces: the Agent Bricks CLI and
  the Genie eval-run API. ADR 0004's exit triggers apply. The ontology, seed,
  gate, generated data and corpus stay portable.
