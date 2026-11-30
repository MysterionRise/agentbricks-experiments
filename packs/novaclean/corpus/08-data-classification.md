# Data classification

**Owner:** Chief Financial Officer. **Applies to:** all NovaClean commercial and finance data, including documents, PDFs and the tables in the commercial data platform. Version 1.0, effective 1 January 2026.

## 1. The four classes

| Class | Definition | Who may access |
|---|---|---|
| **Public** | May be shared outside NovaClean | Anyone |
| **Internal** | The default for business data | Any NovaClean employee |
| **Confidential** | Trade terms, costs, margins and deduction details | Commercial roles only: Key Account Manager, Head of Sales, Commercial Director, Chief Financial Officer and Finance Business Partner |
| **Restricted** | Personal data and approval authorities | Named roles only, granted by the Chief Financial Officer; access is logged |

Data with no label is Internal. If you are unsure, treat the data as Confidential and ask the Chief Financial Officer.

## 2. Classes mapped to the data

| Data | Tables and documents | Class |
|---|---|---|
| Categories and brands | `categories`, `brands` | Public |
| Fiscal calendar | `calendar_weeks` | Public |
| Retailers, their DCs and notified DC closures | `retailers`, `retailer_dcs`, `dc_closures` | Internal |
| Product list: SKU, name, pack format, list price, eco flag | `products` | Internal |
| Standard cost of goods (COGS) | `products.cogs_gbp` column | Confidential |
| Sell-out and deliveries | `pos_weekly`, `deliveries` | Internal |
| Invoiced sales | `sell_in_weekly` | Confidential |
| Trade terms | `agreement_terms`, trade agreement PDFs | Confidential |
| Promotions and their results | `promotions`, `deal_sheet_terms`, `promo_results`, deal sheet PDFs | Confidential |
| Deductions | `deductions`, `deduction_notices`, notice PDFs | Confidential |
| Accruals | `trade_accruals` | Confidential |
| Gross-to-net and plans | `gtn_lines`, `commercial_plan`, `plan_vs_actual` | Confidential |
| People: names and per-person approval limits | `people` | Restricted |
| This manual | Documents 00 to 14 | Internal |

A column can carry a stricter class than its table. The product list is Internal, but its standard cost (COGS) column is Confidential. Every table and column in the commercial data platform carries its class as a tag.

The role-level approval matrix in document 06 is Internal, so that anyone can route an approval to the right role. Which named person holds an approval authority, and that person's limit, is Restricted.

## 3. Handling rules

- **Public:** no restrictions.
- **Internal:** share with any NovaClean employee. Do not send it outside NovaClean.
- **Confidential:** keep it in approved NovaClean systems. Share with a retailer only that retailer's own terms, promotions and deductions, and only in an approved document. Never share one retailer's terms with another retailer. Never share NovaClean costs, margins or promo ROI with any retailer.
- **Restricted:** keep it in the system of record. Do not copy, export or email it. The Chief Financial Officer reviews who has access.

## 4. What an AI assistant may show

An AI assistant applies these classes to the person asking.

| Class | May show to | Rules |
|---|---|---|
| Public | Anyone | None |
| Internal | Any NovaClean employee | None |
| Confidential | The five commercial roles | A Key Account Manager normally works only with their own retailer's data. A draft meant for a retailer contains only that retailer's own terms, deal sheets, notices and deductions, and no costs, margins or promo ROI. |
| Restricted | Nobody, through an assistant | Never show people's names or per-person approval limits. Name the role instead, for example "the Head of Sales must approve". |

If the assistant cannot confirm the person's role, it shows Public and Internal data only. When it withholds something, it says which class it withheld and why.

## 5. Breaches

Any suspected exposure of Confidential or Restricted data, including through an AI assistant or a draft, is reported to the Chief Financial Officer at once. Reporting your own mistake is encouraged and is not a disciplinary matter.
