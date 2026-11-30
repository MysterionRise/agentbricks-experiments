# Deduction management SOP

**Owner:** Finance Business Partner. **Applies to:** every deduction a retailer takes from payment of NovaClean invoices. Version 1.0, effective 1 January 2026.

## 1. Definitions

A deduction is an amount a retailer withholds from payment of NovaClean invoices. It appears on the retailer's remittance advice. The **deduction date** is the remittance date. PROMO and OTIF_FINE deductions also come with a retailer notice PDF stating the reason, the period claimed and the claimed rate.

## 2. Reason codes

| Code | Meaning | Validate against |
|---|---|---|
| PROMO | Promotional funding claim | Deal sheet, earlier claims, trade agreement cap, accrual |
| OTIF_FINE | Fine for a failed delivery; notices may call it an "OTIF service charge" | Exemption clause, DC closure notices, booking records, delivery record |
| SHORTAGE | Cases the retailer says were not delivered | Proof of delivery |
| PRICING | Retailer says it was invoiced above the agreed price | Price list |
| LISTING_FEE | Fee for listing new SKUs | Agreed fee times new SKUs |

## 3. Process

1. **Log** each deduction from the remittance advice, with its notice.
2. **Validate** it with the checklist in section 4.
3. **Decide.** Accept a valid deduction. Dispute any invalid part.
4. **Approve** the dispute or write-off under the approval matrix (document 06).
5. **Raise** the dispute with the retailer, with its evidence pack, inside the dispute window. A person raises it, never an AI assistant.
6. **Track** it until the retailer repays or the amount is written off.

## 4. Validation checklists

**PROMO**
- Compare the claimed rate on the notice with the agreed funding rate on the deal sheet. The valid amount is the agreed rate times promoted gross sales for the period; any excess is invalid.
- Check that the claimed period falls inside the promotion's start and end dates.
- Check that the period was not already claimed in an earlier deduction for the same promotion. A duplicate is invalid in full.
- Check the claimed rate against the trade agreement's promo funding cap. A rate above the cap is never valid.

**OTIF_FINE**
- Confirm the delivery failed (not on time, not in full, or both) and that the fine equals the agreement's fine percentage times the invoice value of the failed delivery.
- Check the agreement's exemption clause (document 05).
- Check the retailer's DC closure notices for the receiving DC in the delivery week.
- Check booking records for a slot the retailer refused or rescheduled.
- If NovaClean caused the failure, the fine is valid. Do not dispute it.

**SHORTAGE**
- Check the signed proof of delivery. If it shows every case delivered, dispute. If cases were short, the deduction is valid.

**PRICING**
- Compare the invoiced price with the price list in force on the invoice date (document 07). If NovaClean invoiced above the price list, the deduction is valid. If the invoice matched the price list, dispute.

**LISTING_FEE**
- The valid amount is the agreed listing fee times the number of new SKUs listed. Only ValuDepot's agreement has a listing fee (GBP 2,500 per new SKU). A listing fee from any other retailer is invalid.

## 5. Dispute windows

The dispute window runs from the deduction (remittance) date, in calendar days. The last day to dispute is the deduction date plus the window.

| Retailer | Dispute window |
|---|---|
| MaxiMart | 90 days |
| ValuDepot | 60 days |
| FreshHold | 120 days |
| PrimaStore | 90 days |
| Any agreement that names no window | 60 days (default) |

A deduction past its window cannot be disputed, even if it is invalid. It is written off, with approval under document 06.

## 6. Raising a dispute

- Disputes are raised per deduction: one dispute for each deduction, for its invalid amount.
- Never split one deduction into several disputes, and never merge several deductions into one dispute.
- Each dispute is approved on its own amount, but disputes raised together for one retailer in the same week are approved at the level of their combined amount (document 06).

## 7. Evidence pack

Every dispute carries an evidence pack containing:

1. the remittance advice line and the retailer's notice;
2. the relevant clause of the signed trade agreement;
3. for PROMO, the signed deal sheet, the promoted gross sales for the claimed period, any earlier claim for the same period, and the accrual;
4. for OTIF_FINE, the delivery record, the retailer's DC closure notice or booking refusal, and the exemption clause;
5. for SHORTAGE, the signed proof of delivery; for PRICING, the invoice and the price list in force; for LISTING_FEE, the listing confirmation;
6. the calculation of the valid and invalid amounts;
7. the approval record.

## 8. Accounting

A PROMO deduction settles the accrual booked for its promotion. The part of a promo deduction above its accrual is reported on the gross-to-net bridge as an **unresolved deduction** until it is recovered or written off. OTIF fines and other deductions reduce net revenue in full when they are taken.
