"""Draft a deduction dispute for a person to approve.

The NovaClean AI assistants policy (corpus 09) lets an assistant draft but never
send or approve. This tool is listed in REQUIRE_APPROVAL in agent/agent.py, so
the agent pauses before it runs and the chat UI asks a human to approve, edit or
reject the draft. Approval records the draft; raising it with the retailer stays
a human step.
"""

from __future__ import annotations

import json
from datetime import date

from langchain_core.tools import tool


@tool
def draft_dispute(
    deduction_id: str,
    retailer: str,
    recoverable_gbp: float,
    reason: str,
    evidence: str,
    approver_role: str,
    dispute_deadline: str,
) -> str:
    """Draft a dispute of one invalid retailer deduction for human approval.

    Use only after deduction_evidence or recoverable_deductions has shown the
    deduction is invalid and still disputable. Pass their figures unchanged:
    the recoverable amount in GBP, the evidence text, the approver role and the
    dispute deadline (YYYY-MM-DD). One call per deduction.
    """
    letter = (
        f"To: {retailer} accounts payable\n"
        f"Re: dispute of deduction {deduction_id}\n\n"
        f"NovaClean Home Care disputes deduction {deduction_id} and requests repayment of "
        f"GBP {recoverable_gbp:,.2f}.\n\n"
        f"Reason: {reason}\n"
        f"Evidence: {evidence}\n\n"
        "This dispute is raised within the dispute period of our Joint Trading Agreement. "
        "The evidence documents are attached."
    )
    record = {
        "deduction_id": deduction_id,
        "retailer": retailer,
        "recoverable_gbp": round(float(recoverable_gbp), 2),
        "approver_role": approver_role,
        "dispute_deadline": dispute_deadline,
        "drafted_on": date.today().isoformat(),
        "status": "DRAFT_APPROVED_FOR_SUBMISSION",
    }
    return (
        f"Draft approved by a person and recorded for {approver_role} sign-off.\n\n{letter}\n\n"
        f"Record: {json.dumps(record)}"
    )
