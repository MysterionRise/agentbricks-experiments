"""Render generated documents as PDFs: trade agreements, deal sheets, deduction notices.

The PDFs are what ``ai_parse_document`` and ``ai_extract`` read, so they look
like real commercial paperwork: a clause-numbered agreement, a one-page deal
sheet with a terms table, a retailer debit note. Every field the extraction gate
checks is printed exactly once, in words a human would use, not as a key-value
dump. A fixed creation date and producer make the bytes reproducible.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any

from fpdf import FPDF

if TYPE_CHECKING:
    from abx.gen.world import GeneratedDoc

_FIXED = datetime(2026, 1, 1, tzinfo=UTC)
_TEAL = (15, 110, 120)


def _long_date(iso: str | None) -> str:
    if not iso:
        return "-"
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B %Y')}"


def _gbp(x: float | None) -> str:
    return "-" if x is None else f"GBP {x:,.2f}"


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x:g}%"


class _Doc(FPDF):
    def __init__(self, header_right: str) -> None:
        super().__init__(format="A4")
        self.header_right = header_right
        self.set_creation_date(_FIXED)
        self.set_producer("abx generator")
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 18, 18)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(*_TEAL)
        self.cell(0, 6, "NovaClean Home Care", new_x="LMARGIN", new_y="TOP")
        self.set_text_color(90, 90, 90)
        self.set_font("Helvetica", "", 8)
        self.cell(0, 6, self.header_right, align="R", new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(120, 120, 120)
        self.cell(
            0, 6, f"Fictional document generated for a demo. Page {self.page_no()}", align="C"
        )

    def title_block(self, title: str, subtitle: str) -> None:
        self.set_text_color(20, 20, 20)
        self.set_font("Helvetica", "B", 16)
        self.multi_cell(0, 8, title, new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 10)
        self.set_text_color(70, 70, 70)
        self.multi_cell(0, 5, subtitle, new_x="LMARGIN", new_y="NEXT")
        self.ln(4)
        self.set_text_color(20, 20, 20)

    def clause(self, number: str, heading: str, text: str) -> None:
        self.set_font("Helvetica", "B", 10)
        self.multi_cell(0, 6, f"{number}  {heading}", new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 10)
        self.multi_cell(0, 5, text, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def kv_table(self, rows: list[tuple[str, str]]) -> None:
        self.set_font("Helvetica", "", 10)
        for label, value in rows:
            self.set_fill_color(236, 244, 245)
            self.set_font("Helvetica", "B", 10)
            self.cell(62, 8, label, border=1, fill=True)
            self.set_font("Helvetica", "", 10)
            self.multi_cell(0, 8, value, border=1, new_x="LMARGIN", new_y="NEXT")
        self.ln(4)

    def signatures(self, left: str, right: str) -> None:
        self.ln(6)
        self.set_font("Helvetica", "", 9)
        y = self.get_y()
        self.line(18, y + 10, 90, y + 10)
        self.line(120, y + 10, 192, y + 10)
        self.set_xy(18, y + 11)
        self.cell(72, 5, left)
        self.set_xy(120, y + 11)
        self.cell(72, 5, right)


def _agreement(f: dict[str, Any]) -> FPDF:
    pdf = _Doc(f"Agreement reference {f['agreement_id']}")
    pdf.add_page()
    pdf.title_block(
        f"Joint Trading Agreement {f['fiscal_year']}",
        f"Between NovaClean Home Care Ltd (the Supplier) and {f['retailer_name']} "
        f"(the Retailer). Agreement reference {f['agreement_id']}, signed on "
        f"{_long_date(f['signed_date'])}, for trading from 1 January to 31 December "
        f"{f['fiscal_year']}.",
    )
    pdf.clause(
        "1.",
        "Scope",
        "This agreement sets the trading terms for all NovaClean products the Retailer "
        "lists. Where a promotion deal sheet and this agreement differ, the deal sheet "
        "governs that promotion's funding within the cap in clause 5.",
    )
    pdf.clause(
        "2.",
        "Invoicing",
        "The Supplier invoices at its published list price. The Retailer may not deduct "
        "any amount from an invoice except as set out in this agreement.",
    )
    pdf.clause(
        "3.",
        "Off-invoice discount",
        f"The Supplier grants an off-invoice discount of {_pct(f['off_invoice_pct'])} on "
        "the gross value of every invoice.",
    )
    pdf.clause(
        "4.",
        "Growth rebate",
        f"If the Retailer's purchases grow by at least "
        f"{_pct(f['growth_rebate_threshold_pct'])} year on year, the Supplier pays a growth "
        f"rebate of {_pct(f['growth_rebate_pct'])} of gross purchases for the year.",
    )
    pdf.clause(
        "5.",
        "Promotional funding",
        "Promotional funding is agreed per event on a signed deal sheet as a percentage of "
        f"the promoted gross sales. Funding for any one event may not exceed "
        f"{_pct(f['promo_funding_cap_pct'])} of promoted gross sales.",
    )
    pdf.clause(
        "6.",
        "Payment terms",
        f"The Retailer pays each invoice within {f['payment_terms_days']} days of the "
        "invoice date.",
    )
    pdf.clause(
        "7.",
        "Service level (OTIF)",
        f"7.1 The Supplier targets {_pct(f['otif_target_pct'])} of deliveries on time and "
        "in full. 7.2 For each delivery that is not on time and in full, the Retailer may "
        f"charge {_pct(f['otif_fine_pct'])} of the invoice value of that delivery. "
        f"7.3 {f['otif_exemption']}",
    )
    pdf.clause(
        "8.",
        "Deductions and disputes",
        "Every deduction must reference the invoice, delivery or promotion it relates to. "
        f"The Supplier may dispute a deduction within {f['dispute_window_days']} days of the "
        "remittance date on which it was taken. A deduction not disputed in that time is "
        "final.",
    )
    fee = f["listing_fee_gbp"]
    pdf.clause(
        "9.",
        "Listing fees",
        (
            f"The Retailer may charge a listing fee of {_gbp(float(fee))} for each new SKU "
            "it lists at the Supplier's request."
        )
        if fee
        else "No listing fees apply.",
    )
    pdf.signatures("For NovaClean Home Care Ltd", f"For {f['retailer_name']}")
    return pdf


def _deal_sheet(f: dict[str, Any]) -> FPDF:
    pdf = _Doc(f"Deal sheet {f['promo_id']}")
    pdf.add_page()
    pdf.title_block(
        "Promotion Deal Sheet",
        f"Promotional terms agreed between NovaClean Home Care Ltd and {f['retailer_name']} "
        "under the Joint Trading Agreement. Signed by both parties before the promotion.",
    )
    mechanic = {
        "TPR": "Temporary price reduction",
        "MULTIBUY": "Multibuy",
        "FEATURE_DISPLAY": "Feature and display",
    }.get(f["mechanic"], f["mechanic"])
    pdf.kv_table(
        [
            ("Promotion reference", f["promo_id"]),
            ("Retailer", f["retailer_name"]),
            ("Brand", f["brand_name"]),
            ("Mechanic", mechanic),
            ("Shelf price reduction", _pct(f["depth_pct"])),
            ("Promotion period", f"{_long_date(f['start_date'])} to {_long_date(f['end_date'])}"),
            ("Agreed funding rate", f"{_pct(f['agreed_funding_pct'])} of promoted gross sales"),
        ]
    )
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(
        0,
        5,
        "Funding is settled by deduction after the promotion, at the agreed funding rate "
        "applied to the promoted gross sales invoiced for the promotion period. Any other "
        "rate requires a revised deal sheet signed by both parties.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.signatures("Key Account Manager, NovaClean", f"Category Buyer, {f['retailer_name']}")
    return pdf


def _notice(f: dict[str, Any]) -> FPDF:
    pdf = _Doc(f"{f['retailer_name']} accounts payable")
    pdf.add_page()
    pdf.title_block(
        "Deduction Notice",
        f"{f['retailer_name']} has deducted the amount below from its payment to NovaClean "
        f"Home Care Ltd on {_long_date(f['notice_date'])}.",
    )
    rows = [
        ("Deduction reference", f["deduction_id"]),
        ("Remittance date", _long_date(f["notice_date"])),
        ("Reason", f["reason"]),
    ]
    if f.get("promo_reference"):
        rows.append(("Promotion reference", f["promo_reference"]))
    if f.get("dc_name"):
        rows.append(("Distribution centre", f["dc_name"]))
    rows += [
        ("Period", f"{_long_date(f['period_start'])} to {_long_date(f['period_end'])}"),
        ("Rate applied", _pct(f["claimed_rate_pct"])),
        ("Amount deducted", _gbp(f["claimed_amount_gbp"])),
    ]
    pdf.kv_table(rows)
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(
        0,
        5,
        "Queries must be raised with the reference above within the dispute period in "
        "your Joint Trading Agreement.",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    return pdf


_RENDER = {"trade_agreement": _agreement, "deal_sheet": _deal_sheet, "deduction_notice": _notice}


def render_pdf(doc: GeneratedDoc) -> bytes:
    """The document as PDF bytes; identical input gives identical bytes."""
    try:
        renderer = _RENDER[doc.doc_type]
    except KeyError as exc:
        msg = f"no PDF template for document type {doc.doc_type!r}"
        raise ValueError(msg) from exc
    return bytes(renderer(doc.fields).output())
