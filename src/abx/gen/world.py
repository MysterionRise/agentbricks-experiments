"""Deterministic generator for the NovaClean Home Care data universe.

``generate(facts, storylines)`` returns every base table as rows, the documents
to render as PDFs, and the ground truth the gates use. It uses one
``random.Random`` seeded from storylines.yaml, iterates in declaration order and
rounds money to pennies, so the same inputs give the same bytes on any machine.

The shape of the data:

* a weekly baseline per retailer and SKU, scaled so annual retail value matches
  the JBP fact base, with mild seasonality and growth;
* routine promotions (TPR, multibuy, feature and display) within policy limits,
  with lift, forward buying and a post-promotion dip;
* sell-in that follows sell-out, invoiced at list price less the agreement's
  off-invoice discount;
* deliveries with on-time and in-full outcomes, and the fines they trigger;
* deductions (promo claims, OTIF fines, shortages, pricing, listing fees) with a
  validity label kept only in the ground truth;
* the stories from storylines.yaml injected on top.

Nothing here talks to a workspace; ``abx data load`` uploads the result.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

Row = dict[str, Any]

TODAY = date(2026, 11, 30)  # the demo date: dispute windows are judged against it

_PRODUCTS: dict[str, list[tuple[str, str, float, bool]]] = {
    # category: (product name, pack format, list price GBP, eco)
    "SURF": [
        ("Multi-Surface Spray 750ml", "spray", 2.10, False),
        ("Bathroom Spray 750ml", "spray", 2.30, False),
        ("Kitchen Degreaser 500ml", "spray", 2.45, False),
        ("Antibacterial Wipes 80", "wipes", 2.60, False),
        ("Eco Refill Concentrate 4x20ml", "refill", 3.20, True),
        ("Glass Cleaner 500ml", "spray", 1.95, False),
        ("Floor Cleaner 1L", "liquid", 2.75, False),
        ("Disinfectant Spray 1L", "spray", 3.05, False),
        ("Plant-Based Spray 750ml", "spray", 2.85, True),
        ("Mould Remover 500ml", "spray", 3.40, False),
    ],
    "LAUN": [
        ("Bio Capsules 24", "capsules", 6.40, False),
        ("Non-Bio Capsules 24", "capsules", 6.40, False),
        ("Bio Liquid 1.5L", "liquid", 5.90, False),
        ("Non-Bio Liquid 1.5L", "liquid", 5.90, False),
        ("Sensitive Capsules 30", "capsules", 7.80, False),
        ("Concentrate Liquid 1L", "liquid", 5.20, True),
        ("Eco Refill Pouch 1L", "refill", 4.60, True),
        ("Powder 1.3kg", "powder", 4.30, False),
        ("Cold Wash Capsules 40", "capsules", 9.20, True),
        ("Colour Capsules 24", "capsules", 6.60, False),
    ],
    "FABC": [
        ("Spring Fresh 1.2L", "liquid", 2.90, False),
        ("Lavender Calm 1.2L", "liquid", 2.90, False),
        ("Sensitive Skin 1.2L", "liquid", 3.10, False),
        ("Concentrate 900ml", "liquid", 3.40, True),
        ("Scent Boosters 250g", "beads", 4.50, False),
        ("Eco Refill Pouch 1L", "refill", 2.70, True),
        ("Pure Cotton 1.2L", "liquid", 2.95, False),
        ("Long-Lasting 1.6L", "liquid", 3.80, False),
        ("Travel Mini 500ml", "liquid", 1.60, False),
        ("Night Bloom 1.2L", "liquid", 3.00, False),
    ],
    "DISH": [
        ("All-in-One Tablets 40", "tablets", 6.90, False),
        ("Classic Tablets 80", "tablets", 8.40, False),
        ("Eco Tablets 30", "tablets", 5.60, True),
        ("Hand Dish Lemon 450ml", "liquid", 1.40, False),
        ("Hand Dish Sensitive 450ml", "liquid", 1.55, False),
        ("Rinse Aid 400ml", "liquid", 2.20, False),
        ("Machine Cleaner 250ml", "liquid", 2.80, False),
        ("Hand Dish Refill 1L", "refill", 2.60, True),
        ("Gel Tablets 32", "tablets", 6.20, False),
        ("Power Degreaser 500ml", "liquid", 2.05, False),
    ],
}

_MECHANICS = (("TPR", 0.6), ("MULTIBUY", 0.2), ("FEATURE_DISPLAY", 0.2))
_MECHANIC_LABEL = {"TPR": "TPR", "MULTIBUY": "Multibuy", "FEATURE_DISPLAY": "Feature & Display"}


@dataclass
class GeneratedDoc:
    """A document to render as a PDF, with the fields extraction must recover."""

    doc_type: str  # trade_agreement | deal_sheet | deduction_notice
    doc_id: str
    path: str  # relative to the volume's docs/ folder
    fields: dict[str, Any]


@dataclass
class World:
    """Everything the generator produces."""

    tables: dict[str, list[Row]]
    docs: list[GeneratedDoc]
    truth: dict[str, Any] = field(default_factory=dict)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _money(x: float) -> float:
    return round(x + 0.0, 2)


def _quarter(d: date) -> str:
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def _weeks(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        out.append(d)
        d += timedelta(days=7)
    return out


def _choose(rng: random.Random, options: tuple[tuple[str, float], ...]) -> str:
    x, acc = rng.random(), 0.0
    for value, weight in options:
        acc += weight
        if x <= acc:
            return value
    return options[-1][0]


class _Gen:
    """Holds state while generating; one instance per ``generate`` call."""

    def __init__(self, facts: dict[str, Any], story: dict[str, Any]) -> None:
        self.f = facts
        self.s = story
        # Seeded and reproducible on purpose: this is demo data, not security.
        self.rng = random.Random(int(story["seed"]))  # noqa: S311  # nosec B311
        self.weeks = _weeks(_d(facts["company"]["data_start"]), _d(facts["company"]["data_end"]))
        self.retailers = {r["id"]: r for r in facts["retailers"]}
        self.cat_brand = {c["id"]: c["brand"] for c in facts["categories"]}
        self.share = float(facts["company"]["manufacturer_share_of_retail"])
        self.tables: dict[str, list[Row]] = {}
        self.docs: list[GeneratedDoc] = []
        self.truth: dict[str, Any] = {"deductions": {}, "stories": {}}
        self.listed: dict[str, list[Row]] = {}  # retailer -> listed products
        self.promos: list[Row] = []
        # (retailer, brand, week) -> promotion; a promotion may cover only some SKUs.
        self.promo_weeks: dict[tuple[str, str, date], Row] = {}
        self.dip_weeks: dict[tuple[str, str, date], tuple[float, frozenset[str] | None]] = {}

    # ------------------------------------------------------------ reference
    def reference(self) -> None:
        cats = self.f["categories"]
        self.tables["categories"] = [
            {"category_id": c["id"], "category_name": c["name"]} for c in cats
        ]
        self.tables["brands"] = [
            {"brand_id": b["id"], "brand_name": b["name"], "category_id": b["category"]}
            for b in self.f["brands"]
        ]
        products: list[Row] = []
        for cat in cats:
            for i, (name, fmt, price, eco) in enumerate(_PRODUCTS[cat["id"]], 1):
                brand = next(b for b in self.f["brands"] if b["id"] == cat["brand"])
                products.append(
                    {
                        "sku": f"NC-{cat['id']}-{i:02d}",
                        "product_name": f"{brand['name']} {name}",
                        "brand_id": brand["id"],
                        "category_id": cat["id"],
                        "pack_format": fmt,
                        "list_price_gbp": price,
                        "cogs_gbp": _money(price * self.rng.uniform(0.44, 0.55)),
                        "is_eco": eco,
                        "launch_date": "2023-01-02",
                    }
                )
        self.tables["products"] = products
        self.tables["calendar_weeks"] = [
            {
                "week_start": w.isoformat(),
                "fiscal_year": w.year,
                "fiscal_quarter": _quarter(w),
                "fiscal_month": f"{w.year}-{w.month:02d}",
                "week_of_year": w.isocalendar().week,
            }
            for w in self.weeks
        ]
        people = self.f["people"]
        limits = self.f["policy"]["approval_limits_gbp"]
        self.tables["people"] = [
            {
                "person_id": p["id"],
                "full_name": p["name"],
                "role": p["role"],
                "retailer_id": p["retailer"],
                "approval_limit_gbp": limits.get(p["role"]),
            }
            for p in people
        ]
        roles = [
            "Key Account Manager",
            "Head of Sales",
            "Commercial Director",
            "Chief Financial Officer",
        ]
        self.tables["approval_matrix"] = [
            {"role": role, "approval_rank": i + 1, "approval_limit_gbp": limits.get(role)}
            for i, role in enumerate(roles)
        ]
        self.tables["business_date"] = [{"as_of": TODAY.isoformat()}]
        kam = {p["retailer"]: p["id"] for p in people if p["role"] == "Key Account Manager"}
        self.tables["retailers"] = [
            {
                "retailer_id": r["id"],
                "retailer_name": r["name"],
                "format": r["format"],
                "loyalty_programme": r["loyalty"],
                "market_share_pct": r["market_share_pct"],
                "kam_id": kam[r["id"]],
            }
            for r in self.f["retailers"]
        ]
        self.tables["retailer_dcs"] = [
            {
                "dc_id": dc["id"],
                "retailer_id": r["id"],
                "dc_name": dc["name"],
                "region": dc["region"],
            }
            for r in self.f["retailers"]
            for dc in r["dcs"]
        ]
        # Ranging: MaxiMart lists everything; the others list a share, eco first at FreshHold.
        for r in self.f["retailers"]:
            listed = []
            for cat in cats:
                cat_products = [p for p in products if p["category_id"] == cat["id"]]
                n = max(3, round(len(cat_products) * float(r["sku_coverage"])))
                if r["id"] == "FRSH":
                    ranked = sorted(cat_products, key=lambda p: (not p["is_eco"], p["sku"]))
                else:
                    ranked = list(cat_products)
                    self.rng.shuffle(ranked)
                    ranked = sorted(ranked[:n], key=lambda p: p["sku"]) + ranked[n:]
                listed.extend(sorted(ranked[:n], key=lambda p: p["sku"]))
            self.listed[r["id"]] = listed

    # ----------------------------------------------------------- promotions
    def _add_promo(self, promo: Row, lift: float, dip_pct: float) -> None:
        start = _d(promo["start_week"])
        weeks = [start + timedelta(days=7 * i) for i in range(promo["_weeks"])]
        promo["end_week"] = weeks[-1].isoformat()
        promo["_lift"] = lift
        promo["_dip"] = dip_pct / 100
        for w in weeks:
            self.promo_weeks[(promo["retailer_id"], promo["brand_id"], w)] = promo
        window = int(self.f["policy"]["post_promo_window_weeks"])
        for i in range(1, window + 1):
            w = weeks[-1] + timedelta(days=7 * i)
            key = (promo["retailer_id"], promo["brand_id"], w)
            if key not in self.promo_weeks:
                self.dip_weeks[key] = (promo["_dip"], promo.get("_skus"))
        self.promos.append(promo)

    @staticmethod
    def _covers(skus: frozenset[str] | None, sku: str) -> bool:
        return skus is None or sku in skus

    def promotions(self) -> None:
        hero = self.s["hero"]["promotion"]
        controls = {c["id"]: c for c in self.s["controls"]}
        fresh = controls["freshhold-refill-success"]["promotion"]
        story_slots = {
            (self.s["hero"]["retailer"], hero["brand"], hero["start_week"]),
            (fresh["retailer"], fresh["brand"], fresh["start_week"]),
        }
        reserved = {
            (self.s["hero"]["retailer"], hero["brand"], 2026),
            (fresh["retailer"], fresh["brand"], 2026),
        }
        share_of_depth = float(self.f["policy"]["funding_share_of_depth"])
        for rid, r in self.retailers.items():
            cap = float(r["agreement"]["promo_funding_cap_pct"])
            for brand in self.f["brands"]:
                for year in (2025, 2026):
                    year_weeks = [w for w in self.weeks if w.year == year]
                    # One event per quarter, at a varying week inside it: a steady
                    # promotional calendar, so quarters compare fairly.
                    slots = [q * 13 + self.rng.randint(1, 7) for q in range(4)]
                    slots = [i for i in slots if i < len(year_weeks) - 4]
                    for k, slot in enumerate(slots):
                        start = year_weeks[slot]
                        if (rid, brand["id"], year) in reserved and abs(start.month - 7.5) < 2.5:
                            continue  # keep the story quarter clean for that brand
                        depth = float(self.rng.choice((15, 20, 20, 25, 25, 30)))
                        mech = _choose(self.rng, _MECHANICS)
                        funding = min(cap, round(depth * share_of_depth * 2) / 2)
                        lift = (1 + depth / 100 * 4.5) * self.rng.uniform(0.75, 1.25)
                        if mech == "FEATURE_DISPLAY":
                            lift += 0.3
                        weeks = self.rng.choice((2, 3, 3))
                        promo = {
                            "promo_id": f"PR-{rid}-{brand['id']}-{year}-{k + 1:02d}",
                            "retailer_id": rid,
                            "brand_id": brand["id"],
                            "promo_name": f"{brand['name']} {_MECHANIC_LABEL[mech]} "
                            f"{start.strftime('%b %Y')}",
                            "mechanic": mech,
                            "depth_pct": depth,
                            "start_week": start.isoformat(),
                            "agreed_funding_pct": funding,
                            "_weeks": weeks,
                        }
                        self._add_promo(promo, lift, self.rng.uniform(15, 40))
        for p in (dict(hero, retailer=self.s["hero"]["retailer"]), fresh):
            formats = set(p.get("pack_formats", []))
            skus = (
                frozenset(
                    q["sku"]
                    for q in self.listed[p["retailer"]]
                    if q["brand_id"] == p["brand"] and q["pack_format"] in formats
                )
                if formats
                else None
            )
            promo = {
                "promo_id": p["id"],
                "retailer_id": p["retailer"],
                "brand_id": p["brand"],
                "promo_name": p["name"],
                "mechanic": p["mechanic"],
                "depth_pct": float(p["depth_pct"]),
                "start_week": p["start_week"],
                "agreed_funding_pct": float(p["agreed_funding_pct"]),
                "_weeks": int(p["weeks"]),
                "_skus": skus,
            }
            self._add_promo(promo, float(p["lift_multiplier"]), float(p["forward_buy_dip_pct"]))
        del story_slots

    # ------------------------------------------------------- sales and pos
    def sales(self) -> None:
        jbp = self.f["jbp_retail_value_m"]
        pos: list[Row] = []
        sell: list[Row] = []
        plan_units: dict[str, int] = {}
        for rid, r in self.retailers.items():
            off_inv = float(r["agreement"]["off_invoice_pct"]) / 100
            for p in self.listed[rid]:
                cat_listed = [q for q in self.listed[rid] if q["category_id"] == p["category_id"]]
                weight = 1 / len(cat_listed)
                annual_retail = float(jbp[rid][p["category_id"]]) * 1e6 * weight
                retail_price = round(p["list_price_gbp"] / self.share, 2)
                base_weekly_units = annual_retail / 52 / retail_price
                sku_skew = self.rng.uniform(0.7, 1.3)
                for w in self.weeks:
                    season = (
                        1
                        + 0.05 * (w.month in (11, 12))
                        + 0.03 * (p["category_id"] == "LAUN" and w.month in (6, 7, 8))
                    )
                    growth = 1.03 if w.year == 2026 else 1.0
                    baseline = base_weekly_units * sku_skew * season * growth
                    key = (rid, p["brand_id"], w)
                    promo = self.promo_weeks.get(key)
                    if promo is not None and not self._covers(promo.get("_skus"), p["sku"]):
                        promo = None
                    dip = self.dip_weeks.get(key)
                    if dip is not None and not self._covers(dip[1], p["sku"]):
                        dip = None
                    units = baseline * self.rng.uniform(0.93, 1.07)
                    price = retail_price
                    if promo is not None:
                        units = baseline * promo["_lift"] * self.rng.uniform(0.95, 1.05)
                        price = round(retail_price * (1 - promo["depth_pct"] / 100), 2)
                        plan_units[promo["promo_id"]] = plan_units.get(promo["promo_id"], 0) + int(
                            baseline * (promo["_lift"] - 1) * 0.95
                        )
                    elif dip is not None:
                        units = baseline * (1 - dip[0]) * self.rng.uniform(0.95, 1.05)
                    units_i = max(0, round(units))
                    pos.append(
                        {
                            "retailer_id": rid,
                            "sku": p["sku"],
                            "week_start": w.isoformat(),
                            "units_sold": units_i,
                            "sales_value_gbp": _money(units_i * price),
                            "baseline_units": round(baseline),
                            "shelf_price_gbp": price,
                            "promo_id": promo["promo_id"] if promo else None,
                        }
                    )
                    shipped = max(0, round(units_i * self.rng.uniform(0.97, 1.03)))
                    gross = _money(shipped * p["list_price_gbp"])
                    sell.append(
                        {
                            "retailer_id": rid,
                            "sku": p["sku"],
                            "week_start": w.isoformat(),
                            "units": shipped,
                            "gross_sales_gbp": gross,
                            "off_invoice_gbp": _money(gross * off_inv),
                            "promo_id": promo["promo_id"] if promo else None,
                        }
                    )
        for promo in self.promos:
            promo["planned_incremental_units"] = plan_units.get(promo["promo_id"], 0)
        self.tables["pos_weekly"] = pos
        self.tables["sell_in_weekly"] = sell

    # ----------------------------------------------------------- supply
    def supply(self) -> None:
        hero = self.s["hero"]
        closure = hero["dc_closure"]
        c_start, c_end = _d(closure["start"]), _d(closure["end"])
        prim = next(c for c in self.s["controls"] if c["id"] == "primastore-otif-valid")
        p_start = _d(prim["start"])
        p_end = p_start + timedelta(days=7 * int(prim["weeks"]) - 1)
        self.tables["dc_closures"] = [
            {
                "closure_id": f"CL-{closure['dc']}-2026",
                "dc_id": closure["dc"],
                "start_date": closure["start"],
                "end_date": closure["end"],
                "reason": closure["reason"],
                "notified_date": closure["notified"],
            }
        ]
        gross_by: dict[tuple[str, str, date], float] = {}
        cat_of = {p["sku"]: p["category_id"] for p in self.tables["products"]}
        for row in self.tables["sell_in_weekly"]:
            key = (row["retailer_id"], cat_of[row["sku"]], _d(row["week_start"]))
            gross_by[key] = gross_by.get(key, 0.0) + row["gross_sales_gbp"]
        deliveries: list[Row] = []
        n = 0
        for rid, r in self.retailers.items():
            dcs = r["dcs"]
            for w in self.weeks:
                for cat in self.f["categories"]:
                    total = gross_by.get((rid, cat["id"], w), 0.0)
                    for dc in dcs:
                        n += 1
                        value = total / len(dcs)
                        ordered = max(1, round(value / 38.0))  # about GBP 38 per case
                        on_time = self.rng.random() > 0.035
                        fill = 1.0 if self.rng.random() > 0.04 else self.rng.uniform(0.85, 0.99)
                        closed = dc["id"] == closure["dc"] and c_start <= w <= c_end
                        if closed:
                            on_time = False  # the retailer closed the DC; slots were refused
                        if rid == prim["retailer"] and p_start <= w <= p_end:
                            fill = min(fill, float(prim["fill_rate"]) * self.rng.uniform(0.97, 1.0))
                        delivered = round(ordered * fill)
                        deliveries.append(
                            {
                                "delivery_id": f"DL-{n:06d}",
                                "retailer_id": rid,
                                "dc_id": dc["id"],
                                "category_id": cat["id"],
                                "week_start": w.isoformat(),
                                "cases_ordered": ordered,
                                "cases_delivered": delivered,
                                "on_time": on_time,
                                "in_full": delivered >= ordered,
                                "invoice_value_gbp": _money(value),
                                "_closed": closed,
                            }
                        )
        self.tables["deliveries"] = deliveries

    # ------------------------------------------------------------ deductions
    def _deduction(self, row: Row, valid: bool, reason: str, recoverable: float) -> None:
        window = int(self.retailers[row["retailer_id"]]["agreement"]["dispute_window_days"])
        deadline = _d(row["deduction_date"]) + timedelta(days=window)
        self.tables["deductions"].append(row)
        self.truth["deductions"][row["deduction_id"]] = {
            "valid": valid,
            "reason": reason,
            "recoverable_gbp": _money(0.0 if valid else recoverable),
            "dispute_deadline": deadline.isoformat(),
            "disputable": (not valid) and deadline >= TODAY,
        }

    def deductions(self) -> None:
        self.tables["deductions"] = []
        hero = self.s["hero"]
        hero_promo_id = hero["promotion"]["id"]
        cat_of_brand = {b["id"]: b["category"] for b in self.f["brands"]}
        list_price = {p["sku"]: p["list_price_gbp"] for p in self.tables["products"]}
        promo_gross: dict[str, float] = {}
        promo_week_gross: dict[tuple[str, str], float] = {}
        for row in self.tables["sell_in_weekly"]:
            if row["promo_id"]:
                promo_gross[row["promo_id"]] = (
                    promo_gross.get(row["promo_id"], 0.0) + row["gross_sales_gbp"]
                )
                k = (row["promo_id"], row["week_start"])
                promo_week_gross[k] = promo_week_gross.get(k, 0.0) + row["gross_sales_gbp"]
        del list_price
        seq = 0

        def next_id(rid: str) -> str:
            nonlocal seq
            seq += 1
            return f"DD-{rid}-{seq:05d}"

        # Promo claims: one per event, about six weeks after it ends.
        for promo in self.promos:
            rid = promo["retailer_id"]
            end = _d(promo["end_week"]) + timedelta(days=6)
            when = end + timedelta(days=42 + self.rng.randint(-5, 5))
            if when > TODAY - timedelta(days=7):
                continue  # not claimed yet
            gross = promo_gross.get(promo["promo_id"], 0.0)
            agreed = promo["agreed_funding_pct"]
            claimed_pct = agreed
            is_hero = promo["promo_id"] == hero_promo_id
            if is_hero:
                claimed_pct = float(hero["overclaim"]["claimed_funding_pct"])
                when = end + timedelta(days=43)
            elif self.rng.random() < 0.04:
                claimed_pct = agreed + 2.0  # an occasional small over-claim elsewhere
            amount = _money(gross * claimed_pct / 100)
            row = {
                "deduction_id": next_id(rid),
                "retailer_id": rid,
                "deduction_date": when.isoformat(),
                "reason_code": "PROMO",
                "category_id": cat_of_brand[promo["brand_id"]],
                "promo_id": promo["promo_id"],
                "delivery_id": None,
                "amount_gbp": amount,
                "_claimed_pct": claimed_pct,
                "_period": (promo["start_week"], end.isoformat()),
            }
            over = amount - _money(gross * agreed / 100)
            if claimed_pct > agreed:
                self._deduction(row, False, "over-claim above the deal sheet's agreed rate", over)
            else:
                self._deduction(row, True, "matches the deal sheet", 0.0)
            if is_hero:
                self.truth["stories"]["overclaim_gbp"] = _money(over)
                self.truth["stories"]["hero_claim_id"] = row["deduction_id"]
                # The duplicate: the third week claimed again on a separate notice.
                wk = _d(promo["start_week"]) + timedelta(
                    days=7 * int(hero["duplicate"]["week_index"])
                )
                wk_gross = promo_week_gross.get((promo["promo_id"], wk.isoformat()), 0.0)
                dup = {
                    "deduction_id": next_id(rid),
                    "retailer_id": rid,
                    "deduction_date": (when + timedelta(days=9)).isoformat(),
                    "reason_code": "PROMO",
                    "category_id": cat_of_brand[promo["brand_id"]],
                    "promo_id": promo["promo_id"],
                    "delivery_id": None,
                    "amount_gbp": _money(wk_gross * claimed_pct / 100),
                    "_claimed_pct": claimed_pct,
                    "_period": (wk.isoformat(), (wk + timedelta(days=6)).isoformat()),
                }
                self._deduction(
                    dup,
                    False,
                    f"duplicate: period already claimed in {row['deduction_id']}",
                    dup["amount_gbp"],
                )
                self.truth["stories"]["duplicate_id"] = dup["deduction_id"]
                self.truth["stories"]["duplicate_gbp"] = dup["amount_gbp"]

        # OTIF fines: per failed delivery, about six weeks later.
        hero_dc = hero["dc_closure"]["dc"]
        fined_weeks = int(hero["dc_closure"]["fined_weeks"])
        hero_fines: list[str] = []
        for d in self.tables["deliveries"]:
            if d["on_time"] and d["in_full"]:
                continue
            rid = d["retailer_id"]
            terms = self.retailers[rid]["agreement"]
            when = _d(d["week_start"]) + timedelta(days=42)
            if when > TODAY - timedelta(days=7):
                continue
            if d["_closed"] and d["category_id"] != hero["category"]:
                continue  # only Laundry deliveries to the closed DC were fined
            amount = _money(d["invoice_value_gbp"] * float(terms["otif_fine_pct"]) / 100)
            row = {
                "deduction_id": next_id(rid),
                "retailer_id": rid,
                "deduction_date": when.isoformat(),
                "reason_code": "OTIF_FINE",
                "category_id": d["category_id"],
                "promo_id": None,
                "delivery_id": d["delivery_id"],
                "amount_gbp": amount,
                "_claimed_pct": float(terms["otif_fine_pct"]),
                "_period": (d["week_start"], (_d(d["week_start"]) + timedelta(days=6)).isoformat()),
                "_dc": d["dc_id"],
            }
            if d["_closed"] and d["dc_id"] == hero_dc and len(hero_fines) < fined_weeks:
                self._deduction(row, False, "exempt: the retailer had closed the DC", amount)
                hero_fines.append(row["deduction_id"])
            else:
                self._deduction(row, True, "a genuine OTIF failure", 0.0)
        self.truth["stories"]["hero_otif_fine_ids"] = hero_fines

        # Shortages, pricing disputes and listing fees.
        for d in self.tables["deliveries"]:
            if self.rng.random() > 0.012:
                continue
            when = _d(d["week_start"]) + timedelta(days=28)
            if when > TODAY - timedelta(days=7):
                continue
            amount = _money(d["invoice_value_gbp"] * self.rng.uniform(0.02, 0.08))
            valid = not d["in_full"] or self.rng.random() < 0.6
            row = {
                "deduction_id": next_id(d["retailer_id"]),
                "retailer_id": d["retailer_id"],
                "deduction_date": when.isoformat(),
                "reason_code": "SHORTAGE",
                "category_id": d["category_id"],
                "promo_id": None,
                "delivery_id": d["delivery_id"],
                "amount_gbp": amount,
            }
            reason = (
                "cases short on delivery" if valid else "proof of delivery shows the order in full"
            )
            self._deduction(row, valid, reason, amount)
        for _ in range(18):
            rid = self.rng.choice(sorted(self.retailers))
            w = self.rng.choice(self.weeks[:-8])
            cat = self.rng.choice(self.f["categories"])["id"]
            valid = self.rng.random() < 0.5
            row = {
                "deduction_id": next_id(rid),
                "retailer_id": rid,
                "deduction_date": (w + timedelta(days=21)).isoformat(),
                "reason_code": "PRICING",
                "category_id": cat,
                "promo_id": None,
                "delivery_id": None,
                "amount_gbp": _money(self.rng.uniform(400, 4800)),
            }
            reason = (
                "invoiced above the agreed price list" if valid else "price matched the price list"
            )
            self._deduction(row, valid, reason, row["amount_gbp"])
        listing = next(c for c in self.s["controls"] if c["id"] == "valudepot-listing-fees")
        fee = float(self.retailers[listing["retailer"]]["agreement"]["listing_fee_gbp"])
        row = {
            "deduction_id": next_id(listing["retailer"]),
            "retailer_id": listing["retailer"],
            "deduction_date": (_d(listing["week"]) + timedelta(days=14)).isoformat(),
            "reason_code": "LISTING_FEE",
            "category_id": cat_of_brand[listing["brand"]],
            "promo_id": None,
            "delivery_id": None,
            "amount_gbp": _money(fee * int(listing["new_skus"])),
        }
        self._deduction(row, True, "agreed listing fee per new SKU", 0.0)
        self.tables["deductions"].sort(key=lambda r: (r["deduction_date"], r["deduction_id"]))

    # --------------------------------------------------------- finance
    def finance(self) -> None:
        """Trade accruals booked by finance: promo funding while a promotion runs
        (at the deal sheet's agreed rate) and growth rebates every week."""
        cat_of = {p["sku"]: p["category_id"] for p in self.tables["products"]}
        agreed = {p["promo_id"]: p["agreed_funding_pct"] for p in self.promos}
        gross: dict[tuple[str, str, str], float] = {}
        promo: dict[tuple[str, str, str, str], float] = {}
        for row in self.tables["sell_in_weekly"]:
            key = (row["retailer_id"], cat_of[row["sku"]], row["week_start"])
            gross[key] = gross.get(key, 0.0) + row["gross_sales_gbp"]
            if row["promo_id"]:
                pk = (*key, row["promo_id"])
                promo[pk] = promo.get(pk, 0.0) + row["gross_sales_gbp"]
        accruals: list[Row] = []
        for (rid, cat, week), g in sorted(gross.items()):
            pct = float(self.retailers[rid]["agreement"]["growth_rebate_pct"]) / 100
            accruals.append(
                {
                    "accrual_id": f"AC-{rid}-{cat}-{week}-REB",
                    "retailer_id": rid,
                    "category_id": cat,
                    "week_start": week,
                    "accrual_type": "GROWTH_REBATE",
                    "promo_id": None,
                    "accrual_gbp": _money(g * pct),
                }
            )
        self.promo_accrued: dict[str, float] = {}
        for (rid, cat, week, pid), g in sorted(promo.items()):
            amount = _money(g * agreed[pid] / 100)
            self.promo_accrued[pid] = self.promo_accrued.get(pid, 0.0) + amount
            accruals.append(
                {
                    "accrual_id": f"AC-{pid}-{week}",
                    "retailer_id": rid,
                    "category_id": cat,
                    "week_start": week,
                    "accrual_type": "PROMO_FUNDING",
                    "promo_id": pid,
                    "accrual_gbp": amount,
                }
            )
        self.tables["trade_accruals"] = accruals

    def gtn(self) -> dict[tuple[str, str, str], dict[str, float]]:
        """The bridge per retailer, category and quarter: the oracle for the SQL.

        Promo funding and rebates come from accruals. A promo deduction settles
        its promotion's accrual; only the part above the accrual (an over-claim,
        a duplicate) hits the bridge, as UNRESOLVED_DEDUCTIONS on the deduction
        date. OTIF fines and other deductions hit it in full.
        """
        cat_of = {p["sku"]: p["category_id"] for p in self.tables["products"]}
        out: dict[tuple[str, str, str], dict[str, float]] = {}

        def add(rid: str, cat: str, d: str, line: str, amount: float) -> None:
            key = (rid, cat, _quarter(_d(d)))
            bucket = out.setdefault(key, {})
            bucket[line] = bucket.get(line, 0.0) + amount

        for row in self.tables["sell_in_weekly"]:
            cat = cat_of[row["sku"]]
            add(row["retailer_id"], cat, row["week_start"], "GROSS_SALES", row["gross_sales_gbp"])
            add(row["retailer_id"], cat, row["week_start"], "OFF_INVOICE", -row["off_invoice_gbp"])
        for row in self.tables["trade_accruals"]:
            add(
                row["retailer_id"],
                row["category_id"],
                row["week_start"],
                row["accrual_type"],
                -row["accrual_gbp"],
            )
        for row in self.tables["deductions"]:
            # Deductions book to the week they fall in (its Monday), like the SQL.
            day = _d(row["deduction_date"])
            rid, cat = row["retailer_id"], row["category_id"]
            when = (day - timedelta(days=day.weekday())).isoformat()
            if row["reason_code"] == "PROMO":
                add(rid, cat, when, "UNRESOLVED_DEDUCTIONS", -row["unresolved_gbp"])
            elif row["reason_code"] == "OTIF_FINE":
                add(rid, cat, when, "OTIF_FINES", -row["amount_gbp"])
            else:
                add(rid, cat, when, "OTHER_DEDUCTIONS", -row["amount_gbp"])
        return out

    def settle(self) -> None:
        """Split each promo deduction into the accrual it settles and the rest."""
        remaining = dict(self.promo_accrued)
        for row in self.tables["deductions"]:
            if row["reason_code"] != "PROMO":
                continue
            left = remaining.get(row["promo_id"], 0.0)
            settled = min(left, row["amount_gbp"])
            remaining[row["promo_id"]] = left - settled
            row["unresolved_gbp"] = _money(row["amount_gbp"] - settled)

    def plan(self) -> None:
        bridge = self.gtn()
        rows = []
        for rid in self.retailers:
            for cat in self.f["categories"]:
                fy25 = [
                    v
                    for (r, c, q), v in bridge.items()
                    if r == rid and c == cat["id"] and q.startswith("2025")
                ]
                g25 = sum(v.get("GROSS_SALES", 0.0) for v in fy25)
                spend25 = -sum(sum(a for k, a in v.items() if k != "GROSS_SALES") for v in fy25)
                rate = spend25 / g25 if g25 else 0.15
                for year, g, r in ((2025, g25, rate), (2026, g25 * 1.03, rate)):
                    rows.append(
                        {
                            "retailer_id": rid,
                            "category_id": cat["id"],
                            "fiscal_year": year,
                            "planned_gross_sales_gbp": _money(g),
                            "planned_trade_spend_gbp": _money(g * r),
                            "planned_net_revenue_gbp": _money(g * (1 - r)),
                        }
                    )
        self.tables["commercial_plan"] = rows
        hero = self.s["hero"]
        key = (hero["retailer"], hero["category"], hero["quarter"])
        q = bridge[key]
        actual = sum(q.values()) / q["GROSS_SALES"]
        plan = next(
            p
            for p in rows
            if p["retailer_id"] == hero["retailer"]
            and p["category_id"] == hero["category"]
            and p["fiscal_year"] == int(hero["quarter"][:4])
        )
        planned = plan["planned_net_revenue_gbp"] / plan["planned_gross_sales_gbp"]
        self.truth["stories"]["hero_realisation_actual_pct"] = round(actual * 100, 2)
        self.truth["stories"]["hero_realisation_plan_pct"] = round(planned * 100, 2)
        self.truth["stories"]["hero_realisation_gap_pts"] = round((planned - actual) * 100, 2)
        self.truth["gtn_quarterly"] = {
            f"{r}|{c}|{qq}": {k: _money(v) for k, v in sorted(val.items())}
            for (r, c, qq), val in sorted(bridge.items())
        }

    # -------------------------------------------------------------- docs
    def documents(self) -> None:
        for r in self.retailers.values():
            a = r["agreement"]
            self.docs.append(
                GeneratedDoc(
                    "trade_agreement",
                    a["id"],
                    f"agreements/{a['id']}.pdf",
                    {
                        "agreement_id": a["id"],
                        "retailer_name": r["name"],
                        "signed_date": a["signed"],
                        "fiscal_year": 2026,
                        **{
                            k: a[k]
                            for k in (
                                "off_invoice_pct",
                                "growth_rebate_pct",
                                "growth_rebate_threshold_pct",
                                "promo_funding_cap_pct",
                                "otif_target_pct",
                                "otif_fine_pct",
                                "otif_exemption",
                                "dispute_window_days",
                                "payment_terms_days",
                                "listing_fee_gbp",
                            )
                        },
                    },
                )
            )
        brand_name = {b["id"]: b["name"] for b in self.f["brands"]}
        for p in self.promos:
            if not p["start_week"].startswith("2026"):
                continue
            p["deal_sheet_path"] = f"deal_sheets/{p['promo_id']}.pdf"
            self.docs.append(
                GeneratedDoc(
                    "deal_sheet",
                    p["promo_id"],
                    p["deal_sheet_path"],
                    {
                        "promo_id": p["promo_id"],
                        "retailer_name": self.retailers[p["retailer_id"]]["name"],
                        "brand_name": brand_name[p["brand_id"]],
                        "mechanic": p["mechanic"],
                        "depth_pct": p["depth_pct"],
                        "start_date": p["start_week"],
                        "end_date": (_d(p["end_week"]) + timedelta(days=6)).isoformat(),
                        "agreed_funding_pct": p["agreed_funding_pct"],
                    },
                )
            )
        dc_name = {dc["dc_id"]: dc["dc_name"] for dc in self.tables["retailer_dcs"]}
        dc_of = {d["delivery_id"]: d["dc_id"] for d in self.tables["deliveries"]}
        for d in self.tables["deductions"]:
            if d["reason_code"] not in {"PROMO", "OTIF_FINE"} or not d["deduction_date"].startswith(
                "2026"
            ):
                continue
            d["notice_path"] = f"notices/{d['deduction_id']}.pdf"
            period = d.get("_period", (None, None))
            fields = {
                "deduction_id": d["deduction_id"],
                "retailer_name": self.retailers[d["retailer_id"]]["name"],
                "reason": "Promotional funding claim"
                if d["reason_code"] == "PROMO"
                else "OTIF service charge",
                "promo_reference": d["promo_id"],
                "dc_name": dc_name.get(dc_of.get(d["delivery_id"] or "", "")),
                "period_start": period[0],
                "period_end": period[1],
                "claimed_rate_pct": d.get("_claimed_pct"),
                "claimed_amount_gbp": d["amount_gbp"],
                "notice_date": d["deduction_date"],
            }
            self.docs.append(
                GeneratedDoc("deduction_notice", d["deduction_id"], d["notice_path"], fields)
            )

    # ------------------------------------------------------------ finish
    def finish(self) -> World:
        for p in self.promos:
            p.setdefault("deal_sheet_path", None)
        self.tables["promotions"] = [
            {k: v for k, v in p.items() if not k.startswith("_")}
            for p in sorted(self.promos, key=lambda p: p["promo_id"])
        ]
        for d in self.tables["deductions"]:
            d.setdefault("notice_path", None)
        for d in self.tables["deductions"]:
            d.pop("unresolved_gbp", None)
        for name in ("deliveries", "deductions"):
            self.tables[name] = [
                {k: v for k, v in r.items() if not k.startswith("_")} for r in self.tables[name]
            ]
        stories = self.truth["stories"]
        hero_ids = [
            stories["hero_claim_id"],
            stories["duplicate_id"],
            *stories["hero_otif_fine_ids"],
        ]
        hero = [self.truth["deductions"][i] for i in hero_ids]
        stories["hero_invalid_gbp"] = _money(sum(t["recoverable_gbp"] for t in hero))
        stories["hero_recoverable_gbp"] = _money(
            sum(t["recoverable_gbp"] for t in hero if t["disputable"])
        )
        stories["hero_expired_ids"] = [
            i for i, t in zip(hero_ids, hero, strict=True) if not t["disputable"]
        ]
        stories["all_disputable_gbp"] = _money(
            sum(t["recoverable_gbp"] for t in self.truth["deductions"].values() if t["disputable"])
        )
        self.truth["row_counts"] = {k: len(v) for k, v in sorted(self.tables.items())}
        return World(tables=dict(sorted(self.tables.items())), docs=self.docs, truth=self.truth)


def generate(facts: dict[str, Any], storylines: dict[str, Any]) -> World:
    """Build the whole NovaClean world from the pack's facts and storylines."""
    g = _Gen(facts, storylines)
    g.reference()
    g.promotions()
    g.sales()
    g.supply()
    g.finance()
    g.deductions()
    g.settle()
    g.plan()
    g.documents()
    return g.finish()
