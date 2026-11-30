# Demo 01: "Where did the trade money go?"

The exec storyline (about 10 minutes) on the NovaClean pack. Everything you show is built from code in this repository and checked by a gate.

**Data.** All figures come from the generated, fictional NovaClean world and from ground_truth.json. Every number below was checked on the workspace on 2026-11-30. The business date is 30 November 2026.

## Before the demo

```bash
export DATABRICKS_CONFIG_PROFILE=<your profile>
abx --pack novaclean genie diff        # 0 differences: the space is what git says
abx --pack novaclean genie bench       # gate PASSED
abx --pack novaclean extract score     # gate PASSED
```

Open three tabs:

- **Genie Agents:** "NovaClean Commercial Analyst".
- **The copilot app:** `agent-bricks-nc-copilot`.
- **Catalog Explorer:** `abx_demo.novaclean`, showing the ER diagram and the metric views.

## Act 1: Ask the data (Genie Agent)

Ask: *"Which retailer and category is furthest below plan this year?"*

*Recording: `docs/demos/media/novaclean_act1_genie_below_plan.gif`. Kept locally, not in git, because it shows the workspace host and the presenter's account.*

What to expect:

- MaxiMart, Laundry Detergents. In Agent mode Genie may answer year to date: about GBP 808k below plan (GBP 8.71M actual against GBP 9.52M planned), more than twice the next-worst cell. Then ask for 2026-Q3.
- Net revenue realisation is **8.72 points below plan**, and net revenue is **about GBP 363k under plan**.
- The answer comes from the `plan_metrics` metric view. The same definition serves dashboards and the copilot.

Follow-up: *"Show the gross-to-net bridge for MaxiMart Laundry Detergents in 2026-Q3."* Unresolved deductions (claims above what was accrued) stand out at about GBP 191k.

Follow-up: *"Which promotions in 2026-Q3 lost money?"*

- The **PureWash Summer Mega Deal** is a 35% TPR, deeper than the 30% the policy allows. It has an ROI of **0.69x**, after a 45% forward-buying dip.
- The **SoftFold Eco Refill Spotlight** at FreshHold has the best ROI of the quarter, **2.34x**.

Talking point: the Genie Agent is code. Its tables, metric views, instructions, examples and 18 held-out benchmarks live in `packs/novaclean/genie/`. The gate stands at 14 of 15 on the first baseline. The one miss was fixed in the semantic layer, not in the prompt.

## Act 2: Follow the money (copilot)

*Recording: `docs/demos/media/novaclean_act2_copilot_disputes.gif`. Kept locally, not in git, because it shows the workspace host and the presenter's account.*

Ask: *"Which MaxiMart deductions are invalid, how much can we recover, by when, and who must approve?"*

| Deduction | Why it is invalid (evidence from the PDFs) | Recoverable | Deadline | Approver |
|---|---|---|---|---|
| DD-MAXI-00111 | Notice claims 30%; the signed deal sheet agrees 24%; the agreement caps funding at 28% | GBP 72,154.31 | 6 Dec (6 days) | Head of Sales |
| DD-MAXI-00112 | Claims a promotion week already claimed in DD-MAXI-00111 (duplicate) | GBP 119,289.03 | 15 Dec | Commercial Director |
| DD-MAXI-00187 | OTIF fine for a Northgate DC delivery while MaxiMart had closed the DC (WMS migration); clause 7.3 exempts it | GBP 1,247.53 | 6 Dec | Key Account Manager |

The total recoverable is **GBP 192,690.87**. Two more Northgate fines (about GBP 8.7k) are already past their window, which is the cost of not looking.

Where the evidence comes from:

- **The PDFs:** 272 trade agreements, deal sheets and notices, read with `ai_parse_document` and `ai_extract`. Field accuracy is 0.98, checked against the truth the PDFs were rendered from.
- **`deduction_assessments`:** the rules engine that combines the extracted fields.
- **The knowledge graph:** `kg_neighbors('deduction:DD-MAXI-00112')` shows the `OVERLAPS_CLAIM` edge to DD-MAXI-00111.

Ask: *"Draft all of them as disputes raised together this week, with the right approver."* The copilot calls `draft_dispute` once per deduction. The run pauses with **HUMAN APPROVAL REQUIRED**, because the AI assistants policy says an assistant drafts and a person decides.

Because the three disputes are raised together, the copilot routes all three to the **Commercial Director**. Their combined GBP 192,690.87 falls in that role's band (policy 06, section 3 rule 3).

A person clicks Approve, and the drafts are recorded with status `DRAFT_APPROVED_FOR_SUBMISSION`. Nothing is sent to MaxiMart.

## Act 3: Reallocate (copilot, with the JBP Copilot's fact base)

*Recording: `docs/demos/media/novaclean_act3_copilot_reallocate.gif`. Kept locally, not in git, because it shows the workspace host and the presenter's account.*

Ask: *"Where should next year's trade investment go instead?"*

The copilot calls three tools in parallel:

- `commercial_analyst`, for 2026 promo ROI by retailer and brand;
- `jbp_plan`, the "NovaClean JBP Fact Base" Genie Agent, run as the asking user;
- `policy_search`, for the investment rules.

It recommends:

- **Cut** four weak lines that hold about GBP 416k of planned 2027 investment. MaxiMart SoftFold is the weakest, at 0.6x in 2026 and 2.9x in the JBP.
- **Increase** FreshHold SoftFold, MaxiMart BrightDish and PrimaStore PureWash, which beat the 2026 hurdle and run at 4.5x or more in the JBP.
- **Hold and fix** strong JBP lines that lost money in 2026.

It states its assumptions: it maps brands to JBP categories, and the two ROI definitions differ, so it compares rankings rather than levels. It adds that moving more than GBP 250k needs the CFO. This step links plan, execute and settle across two products.

## Acts 4 to 6

- **Govern:** persona row filters and masks.
- **Trust and ROI:** the dashboard showing GBP recovered per dollar of AI.
- **Reach:** Claude and Teams through Genie One MCP.

These are planned in M3 and M4; see the plan.
