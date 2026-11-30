# Pricing governance

**Owner:** Commercial Director. **Applies to:** NovaClean list prices, for every SKU and every retailer. Version 1.0, effective 1 January 2026.

## 1. One price list

NovaClean has one price list. It gives the list price per unit of every SKU, in GBP, and it is the same for all four retailers.

- **There are no retailer-specific list prices.** Every retailer is invoiced the same list price for the same SKU on the same date.
- Differences between retailers are expressed only through the trade terms in their signed trade agreements (document 02) and the promotional funding on signed deal sheets (document 03).
- A request for a lower list price for one retailer is a request for trade investment. It is handled as a change to trade terms under the approval matrix (document 06), never as a change to the price list.

## 2. List price and shelf price

The list price is what NovaClean invoices. The shelf price is what the shopper pays, and each retailer sets its own. NovaClean may share a recommended shelf price, but it never sets or enforces a retailer's shelf price and never makes terms conditional on it. Promotions lower the shelf price for a limited period; they never change the list price.

## 3. List price changes

1. The Commercial Director approves every list price change. The Chief Financial Officer is consulted when a change affects the commercial plan.
2. Retailers receive written notice of a list price change at least eight weeks before it takes effect. All four retailers receive the same notice on the same day.
3. A change takes effect on a Monday, the first day of a commercial week. The effective date is printed on the new price list and in the notice.
4. Invoices use the price list in force on the invoice date.
5. Deal sheets that are already signed keep their agreed funding rate after a list price change.

## 4. Price list versions

Each version of the price list has a version number and an effective date. The list price in force for each SKU is held in the `products` table (`list_price_gbp`). The Finance Business Partner keeps every earlier version, so that any invoice can be checked against the price in force on its date.

## 5. The price list as the reference for pricing deductions

The price list is the only reference for a PRICING deduction (document 04).

| Finding | Outcome |
|---|---|
| NovaClean invoiced above the price list in force on the invoice date | The deduction is valid. Accept it and correct the invoicing error. |
| The invoice matched the price list in force on the invoice date | The deduction is invalid. Dispute it within the dispute window. |
| The retailer applied a price that was not yet in force, or no longer in force | The deduction is invalid for the difference. |

The evidence for a pricing dispute is the invoice, the price list version in force on the invoice date and, where relevant, the written notice of the price change sent to the retailer.

## 6. Cost data

The standard cost of goods (COGS) of each SKU sits beside the list price in the product list, but it is confidential (document 08). It is used to calculate margins and promo ROI. It must never be shared with a retailer or included in any document sent to one.

## 7. Responsibilities

| Role | Responsibility |
|---|---|
| Commercial Director | Approves list price changes; owns this document |
| Finance Business Partner | Maintains the price list and its versions; checks invoices against it |
| Key Account Manager | Sends the written notice to their retailer; answers the buyer's questions |
