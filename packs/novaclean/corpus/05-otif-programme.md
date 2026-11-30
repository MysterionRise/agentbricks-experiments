# OTIF programme

**Owner:** Head of Sales. **Applies to:** every NovaClean delivery to a retailer distribution centre (DC) or store hub. Version 1.0, effective 1 January 2026.

## 1. What OTIF means

OTIF (on time in full) is the share of deliveries that arrived in the agreed slot with every case ordered. A delivery fails OTIF if it arrives outside its booked slot, if it delivers fewer cases than the purchase order, or both. OTIF is measured per delivery and reported weekly by retailer, DC and category. Fill rate (cases delivered divided by cases ordered) is tracked alongside it.

## 2. Targets and fines

| Retailer | OTIF target | OTIF fine per failed delivery |
|---|---|---|
| MaxiMart | 95.0% | 3.0% |
| ValuDepot | 97.0% | 5.0% |
| FreshHold | 92.0% | 2.0% |
| PrimaStore | 95.0% | 3.0% |

- The fine is a percentage of the invoice value of the failed delivery. For example, a failed ValuDepot delivery is fined 5.0% of its invoice value.
- Retailers charge the fine per failed delivery and take it as an OTIF_FINE deduction. Their notices may call it an "OTIF service charge".
- The target is the service level NovaClean commits to in the joint business plan. Missing it in a quarter triggers a corrective plan led by the Key Account Manager.

## 3. Exemption clauses

Each trade agreement states when no OTIF charge applies. The signed agreement PDF is the source of truth; the clauses are paraphrased here.

- **MaxiMart (TA-MAXI-2026).** No OTIF charge applies to a delivery affected by a disruption MaxiMart caused. This includes a closure of the receiving distribution centre that MaxiMart has notified, and a booking slot that MaxiMart refused.
- **ValuDepot (TA-VALU-2026).** No OTIF charge applies where ValuDepot refused or rescheduled the booked delivery slot. The clause names nothing else.
- **FreshHold (TA-FRSH-2026).** No OTIF charge applies to a delivery affected by a disruption FreshHold caused, or by force majeure.
- **PrimaStore (TA-PRIM-2026).** No OTIF charge applies to a delivery affected by a closure of the receiving store hub that PrimaStore has notified. The clause names nothing else.

| Situation | MaxiMart | ValuDepot | FreshHold | PrimaStore |
|---|---|---|---|---|
| Retailer notified a closure of the receiving DC or hub | Exempt | Exempt only if the booked slot was refused or rescheduled | Exempt, as a retailer-caused disruption | Exempt |
| Retailer refused or rescheduled the booked slot | Exempt | Exempt | Exempt, as a retailer-caused disruption | Not in the clause |
| Force majeure | Not in the clause | Not in the clause | Exempt | Not in the clause |
| Failure caused by NovaClean | Not exempt | Not exempt | Not exempt | Not exempt |

## 4. Failures NovaClean caused

When NovaClean caused the failure, for example through a production or capacity shortfall, a picking error or a late haulier, the fine is valid under every agreement. Accept it, do not dispute it, and fix the cause. Disputing a valid fine damages the relationship and spends approval time on claims that will fail.

## 5. Evidencing an exemption

An exemption must be proven, not asserted. Before an OTIF fine is disputed, its evidence pack (document 04) must show:

1. **The failed delivery:** the delivery record with the DC, week, cases ordered and delivered, the on-time and in-full flags, and the invoice value.
2. **The fine calculation:** the claimed rate and amount on the notice, against the agreement's fine percentage.
3. **The retailer's cause:**
   - for a DC or hub closure, the retailer's closure notification as held in the `dc_closures` table (the DC, the first and last day closed, the reason, and the date the retailer notified NovaClean), showing that the delivery fell inside the closure;
   - for a refused or rescheduled slot, the booking record showing the retailer's refusal or reschedule;
   - for force majeure (FreshHold only), an independent record of the event and its effect on the delivery.
4. **The clause:** the exemption clause quoted from the signed trade agreement.

The dispute must be raised inside the retailer's dispute window (document 04) and approved under the approval matrix (document 06).

## 6. Monitoring

The Key Account Manager reviews OTIF, fill rate and failed delivery value for their retailer every week, by DC and category. A run of failures at one DC is checked first against the retailer's closure notices and booking records, then against NovaClean's own supply performance.
