# Trade terms policy

**Owner:** Commercial Director. **Applies to:** every trade agreement with MaxiMart, ValuDepot, FreshHold and PrimaStore for fiscal year 2026. Version 1.0, effective 1 January 2026.

## 1. Principles

1. Each retailer has one signed trade agreement per fiscal year. It sets every standing term NovaClean grants that retailer.
2. **The signed trade agreement PDF is the source of truth.** The table in section 2 summarises the agreements. If the table, a playbook or a value extracted into the `agreement_terms` table disagrees with the signed PDF, the PDF wins. Report the difference to the Commercial Director.
3. A term that is not in the signed agreement does not exist. Key Account Managers must not promise terms orally, by email or in side letters.
4. Terms change only by a signed amendment, approved as trade investment under the approval matrix (document 06).

## 2. Terms by retailer

All percentages are of gross sales at list price unless stated otherwise.

| Retailer | Agreement | Off-invoice discount | Growth rebate | Growth rebate threshold | Promo funding cap per event | Payment terms | Listing fee per new SKU |
|---|---|---|---|---|---|---|---|
| MaxiMart | TA-MAXI-2026 | 4.0% | 2.0% | 5.0% | 28.0% | 45 days | None (GBP 0) |
| ValuDepot | TA-VALU-2026 | 6.0% | 1.5% | 4.0% | 25.0% | 30 days | GBP 2,500 |
| FreshHold | TA-FRSH-2026 | 2.5% | 2.5% | 6.0% | 30.0% | 60 days | None (GBP 0) |
| PrimaStore | TA-PRIM-2026 | 3.5% | 1.0% | 3.0% | 28.0% | 45 days | None (GBP 0) |

The agreements also set the OTIF target, fine and exemption clause (document 05) and the deduction dispute window (document 04).

## 3. Off-invoice discounts

The off-invoice discount is deducted on the invoice itself, as a percentage of gross sales at list price. The retailer receives it immediately, and it appears as a separate line on every invoice. Because it is already netted off the invoice, the retailer may not claim it again as a deduction. Any such claim is invalid.

## 4. Growth rebates

A growth rebate is a percentage of the retailer's gross sales for the fiscal year. It is earned only if the retailer's NovaClean gross sales grow year on year by at least the growth rebate threshold. For example, MaxiMart earns a rebate of 2.0% of its gross sales if those gross sales grow by 5.0% or more on the previous fiscal year. Below 5.0% growth it earns nothing.

- The Finance Business Partner accrues the growth rebate weekly, at the agreed rate, while the year runs.
- After the fiscal year closes, growth is measured against the threshold. The rebate is settled if it was earned, and the accrual is released if it was not.
- A growth rebate is never paid early or on part of a year unless the agreement says so.

## 5. Promotional funding caps

The promo funding cap is the most NovaClean will fund for one promotional event, in percent of the promoted gross sales of that event.

- The agreed funding rate on a deal sheet must not exceed the retailer's cap. A deal sheet above the cap needs a signed amendment to the trade agreement first.
- The cap is a ceiling, not an entitlement. NovaClean pays the agreed funding rate on the deal sheet (document 03), which is normally below the cap.
- A deduction claimed at a rate above the agreed rate is invalid for the excess. A claimed rate above the cap is never valid (document 04).

## 6. Payment terms

Payment terms are counted in days from the invoice date. The retailer pays NovaClean invoices net of any deductions and sends a remittance advice that lists each deduction. Deductions are handled under document 04. A late payment is chased by the Finance Business Partner together with the Key Account Manager.

## 7. Listing fees

A listing fee is a one-off fee for each new SKU the retailer agrees to list.

- Only ValuDepot's agreement includes a listing fee: GBP 2,500 per new SKU.
- The MaxiMart, FreshHold and PrimaStore agreements carry no listing fee. A listing fee deducted by one of them is not supported by its agreement and should be disputed.
- A valid listing fee deduction equals the agreed fee times the number of new SKUs actually listed.

## 8. Accounting

Off-invoice discounts reduce the invoice. Growth rebates and promotional funding are accrued weekly in the `trade_accruals` table. All three appear as lines on the gross-to-net bridge, together with OTIF fines and other deductions.
