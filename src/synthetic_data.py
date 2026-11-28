"""Synthetic data for the inventory health check, with the data problems real exports have.

The network: one Global Distribution Center (GDC) that serves its own customers and restocks three Parts
Distribution Centers (PDC1 to PDC3), each serving its own customers. ``generate`` first builds a consistent
network (part master, 24-month demand forecast, a whole-pallet restock plan, on-hand stock and open supply),
then writes it the way messy exports look and plants every problem the pipeline is built to catch:
inconsistent spellings, numbers and dates stored as text, duplicates, gaps, negatives, missing pallet sizes
and parts missing from the part master. Each planted problem is counted in a manifest, so the tests can
check that the pipeline finds every one of them.

    python generate_data.py              # writes data/*.csv and data/planted_issues.json
    python generate_data.py --seed 11    # another network of the same shape
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_DIR, FORECAST_MONTHS, PDCS, RAW_FILES, SNAPSHOT_DATE

N_PARTS = 100
LAST_ETA = pd.Timestamp("2027-01-15")  # open supply lands before the Jan 31 review horizon
MONTH_DAYS = np.array([pd.Period(m).days_in_month for m in FORECAST_MONTHS])
WOS_WEEKS = MONTH_DAYS[:3].sum() / 7
GAP_DAYS = (pd.Timestamp(FORECAST_MONTHS[0]) - SNAPSHOT_DATE).days

# part type: (descriptions, pallet sizes in pieces). Descriptions repeat across parts on purpose.
CATALOG = {
    "Fastener": (["Hex Bolt M8", "Hex Nut M10", "Washer Kit", "Rivet Pack"], [200, 250, 500]),
    "Filter": (["Oil Filter", "Air Filter", "Fuel Filter", "Cabin Filter"], [24, 36, 48]),
    "Bearing": (["Ball Bearing", "Roller Bearing", "Hub Bearing"], [20, 40, 50]),
    "Electrical": (["Relay", "Fuse Kit", "Wiring Harness", "Control Module"], [10, 25, 50, 100]),
    "Hydraulic": (["Hydraulic Hose", "Pump Seal Kit", "Hydraulic Cylinder"], [6, 10, 20]),
    "Seal": (["O-Ring Kit", "Gasket Set", "Shaft Seal"], [50, 100, 150]),
    "Sensor": (["Temperature Sensor", "Pressure Sensor", "Speed Sensor"], [12, 24, 30]),
    "Belt and Hose": (["Drive Belt", "Coolant Hose", "Timing Belt"], [12, 20, 30]),
    "Lighting": (["LED Lamp", "Work Light", "Indicator Lamp"], [10, 20, 40]),
    "Motor": (["Water Pump", "Fan Motor", "Starter Motor", "Compressor"], [2, 4, 6, 8]),
}
NAME_VARIANTS = ["", "", " HD", " Gen2", " Pro", " Assy", " LH", " RH", " Compact", " XL"]
PLANNERS = ["Jordan Blake", "Maya Patel", "Luis Romero", "Hana Kim", "Omar Haddad"]

# how often each formatting problem is planted
PART_NUMBER_STYLES = [lambda n: f"sku{n}", lambda n: f"SKU-{n}", lambda n: f" SKU{n}", lambda n: f"SKU{n} ",
                      lambda n: f"SKU{n:04d}"]
SITE_STYLES = {"GDC": ["gdc", "GDC ", "Global DC", "Gdc"],
               **{p: [p.lower(), f"PDC-{p[-1]}", f"PDC {p[-1]}", f"{p} "] for p in PDCS}}
DEMAND_TYPE_STYLES = {"Direct": ["DIRECT", "direct", "Direct "], "Replenishment": ["REPLENISHMENT", "Replen", "replenishment"]}


class Network:
    """The consistent network before any problem is planted. Quantities are whole pieces."""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng
        self.parts = self._part_master()
        self.direct: dict[tuple[int, str], np.ndarray] = {}  # (part, site) -> 24 months of customer demand
        self.restock: dict[tuple[int, str], np.ndarray] = {}  # (part, PDC) -> 24 months shipped from the GDC
        self.on_hand: dict[tuple[int, str], int] = {}
        self.zero_rows: list[tuple[int, str]] = []  # Direct rows of all zeros
        self.dead_parts: list[int] = []
        self.wanted_elsewhere: list[tuple[int, str]] = []
        self.missing_inventory_rows: list[tuple[int, str]] = []
        self.supply: list[dict] = []
        self._demand_and_stock()

    # ---- part master -------------------------------------------------------------------------------------
    def _part_master(self) -> pd.DataFrame:
        rng = self.rng
        types = rng.choice(list(CATALOG), size=N_PARTS)
        rows = []
        for n, part_type in enumerate(types, start=1):
            descriptions, pallet_sizes = CATALOG[part_type]
            # a variant makes most names unique, but some repeat, as in real part masters
            name = f"{rng.choice(descriptions)}{rng.choice(NAME_VARIANTS)}"
            rows.append({"part": n, "part_description": name, "part_type": part_type,
                         "planner": rng.choice(PLANNERS), "qpc": int(rng.choice(pallet_sizes))})
        return pd.DataFrame(rows).set_index("part")

    # ---- demand, restock and stock ---------------------------------------------------------------------
    def _series(self, level: float) -> np.ndarray:
        """24 months around a level: seasonality, a mild trend and noise. Never negative, whole pieces."""
        rng = self.rng
        m = np.arange(24)
        season = 1 + rng.uniform(0, 0.25) * np.sin(2 * np.pi * (m + rng.uniform(0, 12)) / 12)
        trend = 1 + rng.uniform(-0.1, 0.12) * m / 12
        noise = rng.lognormal(0, 0.15, 24)
        values = np.floor(level * season * trend * noise + rng.uniform(0, 1, 24))
        values = np.clip(values, 0, None)
        if values[:3].sum() == 0:  # every pair with demand has some in Nov to Jan (WOS needs it)
            values[0] = 1
        return values

    def _cover(self, site: str) -> float:
        """Weeks of cover today, drawn so the network has every status."""
        rng = self.rng
        u = rng.uniform()
        if site == "GDC":
            bands = [(0.04, (0, 0)), (0.30, (0.4, 4)), (0.80, (4, 26)), (1.0, (27, 70))]
        else:
            bands = [(0.05, (0, 0)), (0.32, (0.3, 4)), (0.80, (4, 26)), (1.0, (27, 80))]
        for cut, (low, high) in bands:
            if u < cut:
                return rng.uniform(low, high)
        return 10.0

    def _restock_plan(self, demand: np.ndarray, start_stock: float, qpc: int) -> np.ndarray:
        """Whole-pallet shipments that keep a PDC above a few weeks of cover, month by month."""
        target_weeks = self.rng.uniform(3, 8)
        stock = start_stock
        shipped = np.zeros(24)
        for m in range(24):
            weekly = demand[m] / (MONTH_DAYS[m] / 7)
            need = target_weeks * weekly + demand[m] - stock
            pallets = math.ceil(max(0.0, need) / qpc)
            shipped[m] = pallets * qpc
            stock += shipped[m] - demand[m]
        positive = shipped[shipped > 0]
        if len(positive) and math.gcd(*positive.astype(int).tolist()) != qpc:
            # one extra pallet in the first shipment makes qpc the largest common divisor of the plan
            shipped[np.flatnonzero(shipped)[0]] += qpc
        return shipped

    def _demand_and_stock(self) -> None:
        rng = self.rng
        parts = list(self.parts.index)
        self.dead_parts = sorted(rng.choice(parts, size=5, replace=False).tolist())
        for n in parts:
            qpc = self.parts.at[n, "qpc"]
            if n in self.dead_parts:
                for site in rng.choice(["GDC"] + PDCS, size=rng.integers(1, 4), replace=False):
                    self.on_hand[(n, str(site))] = int(qpc * rng.uniform(1, 12))
                if (n, "GDC") in self.on_hand and rng.uniform() < 0.5:
                    self.zero_rows.append((n, "GDC"))  # a forecast row of zeros where the stock sits
                continue
            gdc_level = qpc * rng.uniform(0.25, 3.0)
            self.direct[(n, "GDC")] = self._series(gdc_level)
            for pdc in PDCS:
                if rng.uniform() < 0.72:
                    demand = self._series(gdc_level * rng.uniform(0.12, 0.5))
                    self.direct[(n, pdc)] = demand
                    weekly = demand[:3].sum() / WOS_WEEKS
                    on_hand = round(self._cover(pdc) * weekly)
                    if rng.uniform() < 0.10:
                        self.missing_inventory_rows.append((n, pdc))
                        on_hand = 0
                    else:
                        self.on_hand[(n, pdc)] = on_hand
                    gap = demand[0] * GAP_DAYS / MONTH_DAYS[0]
                    self.restock[(n, pdc)] = self._restock_plan(demand, on_hand - gap, qpc)
                elif rng.uniform() < 0.08:
                    # old stock at a site that no longer sells the part, while other sites do
                    self.on_hand[(n, pdc)] = int(qpc * rng.uniform(0.5, 4))
                    self.wanted_elsewhere.append((n, pdc))
                    if rng.uniform() < 0.5:
                        self.zero_rows.append((n, pdc))
            gdc_out = self.direct[(n, "GDC")][:3].sum() + sum(
                self.restock[(n, p)][:3].sum() for p in PDCS if (n, p) in self.restock)
            self.on_hand[(n, "GDC")] = round(self._cover("GDC") * gdc_out / WOS_WEEKS)
        self._plant_showcase()
        # forecast rows of all zeros for sites that carry nothing: set aside by the pipeline (4.3)
        candidates = [(n, p) for n in parts if n not in self.dead_parts and n != self.showcase["part"] for p in PDCS
                      if (n, p) not in self.direct and (n, p) not in self.on_hand]
        picks = rng.choice(len(candidates), size=6, replace=False)
        self.empty_rows = [candidates[i] for i in picks]

    def _plant_showcase(self) -> None:
        """One part that shows most of the method, for the dashboard's worked example.

        PDC2 is out from day one and its restock plan only starts in February. Its one open PO lands too late.
        PDC3 is healthy. The GDC looks Excess because its November to January demand is small, but it is holding
        PDC2's later restock early, and part of that stock is the move the pipeline should suggest.
        """
        rng = self.rng
        h = int(rng.choice([n for n in self.parts.index if n not in self.dead_parts]))
        self.parts.loc[h, ["part_description", "part_type", "qpc"]] = ["Oil Filter", "Filter", 24]
        qpc = 24
        for site in PDCS:
            for store in (self.direct, self.restock, self.on_hand):
                store.pop((h, site), None)
        for group in (self.missing_inventory_rows, self.wanted_elsewhere, self.zero_rows):
            group[:] = [pair for pair in group if pair[0] != h]
        self.direct[(h, "GDC")] = self._series(60)
        self.direct[(h, "PDC3")] = self._series(120)
        pdc2 = self._series(300)
        self.direct[(h, "PDC2")] = pdc2
        weekly3 = self.direct[(h, "PDC3")][:3].sum() / WOS_WEEKS
        self.on_hand[(h, "PDC3")] = round(10 * weekly3)
        self.restock[(h, "PDC3")] = self._restock_plan(self.direct[(h, "PDC3")], self.on_hand[(h, "PDC3")], qpc)
        self.on_hand[(h, "PDC2")] = 0
        plan = np.zeros(24)
        for m in range(3, 24):  # nothing until February, then catch up
            plan[m] = math.ceil(pdc2[m] * (1.5 if m < 6 else 1.0) / qpc) * qpc
        plan[3] += qpc if math.gcd(*plan[plan > 0].astype(int).tolist()) != qpc else 0
        self.restock[(h, "PDC2")] = plan
        po_qty = round(0.4 * pdc2[:3].sum() / qpc) * qpc
        short_jan31 = pdc2[0] * GAP_DAYS / MONTH_DAYS[0] + pdc2[:3].sum() - po_qty
        gdc_weekly = (self.direct[(h, "GDC")][:3].sum() + self.restock[(h, "PDC3")][:3].sum()) / WOS_WEEKS
        self.on_hand[(h, "GDC")] = math.ceil(26 * gdc_weekly + 0.6 * short_jan31)
        self.showcase = {"part": h, "po_qty": int(po_qty), "eta": SNAPSHOT_DATE + pd.Timedelta(days=54)}

    # ---- open supply -------------------------------------------------------------------------------------
    def weekly_out(self, n: int, site: str) -> float:
        out = self.direct.get((n, site), np.zeros(24))[:3].sum()
        if site == "GDC":
            out += sum(self.restock[(n, p)][:3].sum() for p in PDCS if (n, p) in self.restock)
        return out / WOS_WEEKS

    def _eta(self, low_days: int, high_days: int) -> pd.Timestamp:
        eta = SNAPSHOT_DATE + pd.Timedelta(days=int(self.rng.integers(low_days, high_days + 1)))
        return min(eta, LAST_ETA)

    def _line(self, n: int, site: str, source: str, qty: int, eta: pd.Timestamp, why: str) -> None:
        self.supply.append({"part": n, "destination": site, "source": source, "qty": int(qty), "eta": eta, "why": why})

    def build_supply(self) -> None:
        rng = self.rng
        hero = self.showcase["part"]
        self._line(hero, "PDC2", "Supplier", self.showcase["po_qty"], self.showcase["eta"], "showcase: lands too late")
        for n in self.parts.index:
            if n in self.dead_parts or n == hero:
                continue
            qpc = int(self.parts.at[n, "qpc"])
            weekly = self.weekly_out(n, "GDC")
            cover = self.on_hand[(n, "GDC")] / weekly if weekly else 99
            if cover < 14 and rng.uniform() < 0.7:
                qty = math.ceil(weekly * rng.uniform(5, 14) / qpc) * qpc
                if rng.uniform() < 0.15:
                    qty = round(qty * rng.uniform(0.7, 0.95))
                self._line(n, "GDC", "Supplier", max(qty, 1), self._eta(4, 85), "replenish the GDC")
            elif cover > 30 and rng.uniform() < 0.25:
                self._line(n, "GDC", "Supplier", qpc * int(rng.integers(2, 6)), self._eta(10, 80), "lands on excess")
        def cover(pair: tuple[int, str]) -> float:
            weekly = self.weekly_out(*pair)
            return self.on_hand.get(pair, 0) / weekly if weekly else 99.0

        # buyers order for sites that need stock: PDC POs and transfers go mostly to low or normal cover
        pdc_pairs = [pair for pair in self.direct if pair[1] != "GDC" and pair[0] != hero and cover(pair) < 8]
        for i in rng.choice(len(pdc_pairs), size=14, replace=False):
            n, pdc = pdc_pairs[i]
            qpc = int(self.parts.at[n, "qpc"])
            self._line(n, pdc, "Supplier", max(1, math.ceil(self.weekly_out(n, pdc) * rng.uniform(3, 8) / qpc)) * qpc, self._eta(5, 80), "direct supplier PO to a PDC")
        restocked = [pair for pair, plan in self.restock.items()
                     if plan[:3].sum() > 0 and pair[0] != hero and cover(pair) < 6]
        for i in rng.choice(len(restocked), size=min(30, len(restocked)), replace=False):
            n, pdc = restocked[i]
            qpc = int(self.parts.at[n, "qpc"])
            self._line(n, pdc, "GDC Transfer", max(1, math.ceil(self.weekly_out(n, pdc) * rng.uniform(2, 5) / qpc)) * qpc, self._eta(2, 21), "transfer in transit")
        for n in self.dead_parts[:2]:
            site = next(site for (part, site) in self.on_hand if part == n)
            self._line(n, site, "Supplier", int(self.parts.at[n, "qpc"]) * 2, self._eta(15, 70), "part with no demand")
        for n, pdc in self.wanted_elsewhere[:2]:
            self._line(n, pdc, "Supplier", int(self.parts.at[n, "qpc"]), self._eta(15, 70), "site with no demand")


# ---- writing the files the way messy exports look --------------------------------------------------------
class Writer:
    def __init__(self, network: Network, rng: np.random.Generator):
        self.net = network
        self.rng = rng
        self.planted: dict[str, int] = {}

    def count(self, key: str, n: int = 1) -> None:
        self.planted[key] = self.planted.get(key, 0) + n

    def part_code(self, n: int, rate: float) -> str:
        n = int(n)
        if self.rng.uniform() < rate:
            return PART_NUMBER_STYLES[self.rng.integers(len(PART_NUMBER_STYLES))](n)
        return f"SKU{n}"

    def site(self, site: str, rate: float) -> str:
        if site and self.rng.uniform() < rate:
            options = SITE_STYLES[site]
            return options[self.rng.integers(len(options))]
        return site

    def number(self, value: float, decimal_rate: float, comma_rate: float) -> str:
        value = int(value)
        if abs(value) >= 1000 and self.rng.uniform() < comma_rate:
            return f"{value:,}"
        if self.rng.uniform() < decimal_rate:
            return f"{value}.0"
        return str(value)

    def date(self, day: pd.Timestamp, us_rate: float, text_rate: float) -> str:
        u = self.rng.uniform()
        if u < us_rate:
            return day.strftime("%m/%d/%Y")
        if u < us_rate + text_rate:
            return day.strftime("%d-%b-%Y")
        return day.strftime("%Y-%m-%d")

    def label(self, text: str, rate: float) -> str:
        if self.rng.uniform() < rate:
            return text.upper() if self.rng.uniform() < 0.5 else text.lower() + " "
        return text

    # ---- the four files --------------------------------------------------------------------------------
    def parts_file(self, unknown: dict[str, tuple[int, str]]) -> pd.DataFrame:
        net, rng = self.net, self.rng
        master = net.parts.copy()
        master["qpc"] = master["qpc"].astype(str)
        # 4.9: a missing or zero pallet size, for parts whose restock plan reveals it
        candidates = [n for n in master.index if n != net.showcase["part"]
                      and sum((net.restock.get((n, p), np.zeros(24)) > 0).sum() for p in PDCS) >= 3]
        picks = rng.choice(candidates, size=3, replace=False)
        master.loc[picks[:2], "qpc"] = ""
        master.loc[picks[2], "qpc"] = "0"
        self.count("4.9 qpc missing or zero", 3)
        rows = []
        for n, row in master.iterrows():
            rows.append({"part_number": self.part_code(int(n), 0.05), "part_description": row["part_description"],
                         "part_type": self.label(row["part_type"], 0.05), "planner": self.label(row["planner"], 0.07),
                         "qpc": row["qpc"]})
        return pd.DataFrame(rows)

    def inventory_file(self, unknown: dict[str, tuple[int, str]]) -> pd.DataFrame:
        net, rng = self.net, self.rng
        stock = dict(net.on_hand)
        # 4.6: negative on-hand (orders taken with an empty shelf) at pairs with demand
        with_demand = [pair for pair in stock if pair in net.direct and pair[0] != net.showcase["part"]]
        for i in rng.choice(len(with_demand), size=4, replace=False):
            stock[with_demand[i]] = -int(rng.integers(4, 19))
        self.count("4.6 negative on-hand", 4)
        rows = [{"part_number": self.part_code(n, 0.06), "location": self.site(site, 0.12),
                 "on_hand_qty": self.number(qty, 0.10, 0.5),
                 "snapshot_date": self.date(SNAPSHOT_DATE, 0.03, 0.0)} for (n, site), qty in stock.items()]
        for code, (qty, site) in unknown.items():
            if site != "supply":
                rows.append({"part_number": code, "location": site, "on_hand_qty": str(qty),
                             "snapshot_date": SNAPSHOT_DATE.strftime("%Y-%m-%d")})
        self.count("4.1 pairs with demand but no inventory row", len(net.missing_inventory_rows))
        return pd.DataFrame(rows)

    def demand_file(self) -> pd.DataFrame:
        net, rng = self.net, self.rng
        rows = []
        for (n, site), values in net.direct.items():
            rows.append(("Direct", n, site, "", values.copy()))
        for (n, pdc), values in net.restock.items():
            rows.append(("Replenishment", n, "GDC", pdc, values.copy()))
        for n, site in net.zero_rows + net.empty_rows:
            rows.append(("Direct", n, site, "", np.zeros(24)))
        self.count("4.2 all-zero demand rows", len(net.zero_rows) + len(net.empty_rows))
        self.count("4.3 pairs set aside", len(net.empty_rows))
        cells = [[self.number(v, 0.05, 0.3) for v in values] for *_, values in rows]
        # 4.7 negative and 4.8 blank months, outside Nov to Jan and never in the first month
        real = [i for i, row in enumerate(rows) if row[4].sum() > 0 and row[1] != net.showcase["part"]]
        spots = set()
        while len(spots) < 6 + 42:
            spots.add((int(rng.choice(real)), int(rng.integers(4, 24))))
        spots = sorted(spots)
        rng.shuffle(spots)
        for k, (i, m) in enumerate(spots):
            if k < 6:
                cells[i][m] = str(-int(rng.integers(3, 20)))
            else:
                cells[i][m] = "N/A" if k % 7 == 0 else ""
        self.count("4.7 negative forecast months", 6)
        self.count("4.8 blank forecast months", 42)
        out = []
        for (demand_type, n, site, ship_to, _), months in zip(rows, cells):
            styles = DEMAND_TYPE_STYLES[demand_type]
            written_type = styles[rng.integers(len(styles))] if rng.uniform() < 0.08 else demand_type
            out.append({"part_number": self.part_code(n, 0.05), "location": self.site(site, 0.10),
                        "demand_type": written_type, "ship_to": self.site(ship_to, 0.10),
                        **dict(zip(FORECAST_MONTHS, months))})
        return pd.DataFrame(out)

    def supply_file(self, unknown: dict[str, tuple[int, str]]) -> pd.DataFrame:
        net, rng = self.net, self.rng
        lines = list(net.supply)
        rng.shuffle(lines)
        # no two lines share part, site and quantity by chance, so the only look-alikes are the planted ones
        seen = set()
        for line in lines:
            qpc = int(net.parts.at[line["part"], "qpc"])
            while (line["part"], line["destination"], line["qty"]) in seen:
                line["qty"] += qpc
            seen.add((line["part"], line["destination"], line["qty"]))
        # 4.5: the same part, site and quantity again on another PO line, a few days apart
        look_alikes = [dict(line, eta=min(line["eta"] + pd.Timedelta(days=int(rng.integers(3, 25))), LAST_ETA))
                       for line in rng.choice([l for l in lines if l["source"] == "Supplier"
                                               and l["part"] != net.showcase["part"]], size=8, replace=False)]
        self.count("4.5 look-alike supply lines", 16)
        lines += look_alikes
        rng.shuffle(lines)
        rows, po, line_no = [], 1001, 10
        for line in lines:
            rows.append({"po_number": f"PO{po}", "po_line": str(line_no), "part_number": self.part_code(line["part"], 0.05),
                         "destination": self.site(line["destination"], 0.12), "source": line["source"],
                         "qty": self.number(line["qty"], 0.15, 0.5), "eta_date": self.date(line["eta"], 0.28, 0.12)})
            if line_no >= 30 or rng.uniform() < 0.55:
                po, line_no = po + 1, 10
            else:
                line_no += 10
        for code, (qty, site) in unknown.items():
            if site == "supply":
                pdc = PDCS[int(rng.integers(len(PDCS)))]
                rows.append({"po_number": "PO9999", "po_line": "10", "part_number": code, "destination": pdc,
                             "source": "Supplier", "qty": str(qty), "eta_date": self._unknown_eta().strftime("%Y-%m-%d")})
        return pd.DataFrame(rows)

    def _unknown_eta(self) -> pd.Timestamp:
        return SNAPSHOT_DATE + pd.Timedelta(days=int(self.rng.integers(20, 60)))

    def add_exact_copies(self, table: pd.DataFrame, n: int, name: str) -> pd.DataFrame:
        """4.4: the same row exported twice (never a showcase row, so the worked example stays simple)."""
        codes = table["part_number"].str.strip().str.upper().str.replace(r"[-\s]", "", regex=True)
        codes = codes.str.replace(r"^SKU0*", "SKU", regex=True)
        allowed = np.flatnonzero(codes != f"SKU{self.net.showcase['part']}")
        picks = self.rng.choice(allowed, size=n, replace=False)
        self.count(f"4.4 exact duplicate rows ({name})", n)
        doubled = pd.concat([table, table.iloc[picks]], ignore_index=True)
        return doubled.sample(frac=1, random_state=int(self.rng.integers(1 << 30))).reset_index(drop=True)


def generate(seed: int = 2026) -> tuple[dict[str, pd.DataFrame], dict]:
    """The four raw tables (all text, as exported) and a manifest of every problem planted in them."""
    rng = np.random.default_rng(seed)
    net = Network(rng)
    net.build_supply()
    writer = Writer(net, rng)

    # 4.10: parts missing from the part master, each a plausible typo of a real one (SKU0nn typed as SKU9nn).
    # The first sits at a PDC that also stocks the part it is probably a typo of, so a fix would change that row
    pdc_stock = sorted((int(n), site) for (n, site) in net.on_hand
                       if site != "GDC" and int(n) < 100 and (n, site) in net.direct and n != net.showcase["part"])
    first, first_site = pdc_stock[int(rng.integers(len(pdc_stock)))]
    others = sorted(rng.choice([n for n in range(1, 100) if n != first], size=2, replace=False).tolist())
    unknown = {f"SKU9{first:02d}": (int(rng.integers(20, 60)), first_site),
               f"SKU9{others[0]:02d}": (int(rng.integers(80, 160)), "GDC"),
               f"SKU9{others[1]:02d}": (int(rng.integers(40, 90)), "supply")}
    writer.count("4.10 parts not in the part master", 3)

    tables = {
        "parts": writer.parts_file(unknown),
        "inventory": writer.inventory_file(unknown),
        "supply": writer.supply_file(unknown),
        "demand": writer.demand_file(),
    }
    for name, copies in {"parts": 1, "inventory": 3, "supply": 4, "demand": 3}.items():
        tables[name] = writer.add_exact_copies(tables[name], copies, name)

    manifest = {
        "seed": seed,
        "planted": dict(sorted(writer.planted.items())),
        "unknown_parts": {code: {"likely_typo_of": f"SKU{int(code[4:])}", "where": where}
                          for code, (_, where) in unknown.items()},
        "rows": {name: len(table) for name, table in tables.items()},
        "showcase_part": f"SKU{net.showcase['part']}",
    }
    return tables, manifest


def write(tables: dict[str, pd.DataFrame], manifest: dict, data_dir: Path = DATA_DIR) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(data_dir / RAW_FILES[name], index=False)
    (data_dir / "planted_issues.json").write_text(json.dumps(manifest, indent=2) + "\n")
