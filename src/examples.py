"""Example parts, sites and planners for the dashboard, the agent's prompt and its test set.

They are picked from the data, never typed in, so the pages and the tests still make sense when the data is
regenerated with another seed (generate_data.py --seed N).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

import pandas as pd

from src.config import DATA_DIR, OUTPUT_DIR

UNKNOWN_TYPO = re.compile(r"SKU9(\d{2})")


def part_order(part: str) -> int:
    """Sort key so SKU2 comes before SKU10."""
    return int(part.removeprefix("SKU"))


def likely_typo_of(part: str, known: set[str]) -> str | None:
    """'SKU907' -> 'SKU7' when SKU7 is a known part: SKU007 with a 9 typed for the first 0."""
    match = UNKNOWN_TYPO.fullmatch(part)
    if match is None:
        return None
    guess = f"SKU{int(match.group(1))}"
    return guess if guess in known else None


def showcase_part(tables: dict[str, pd.DataFrame] | None = None) -> str:
    """The part the worked example follows: the one the data generator planted for it, else the largest move."""
    manifest = DATA_DIR / "planted_issues.json"
    if manifest.exists():
        part = json.loads(manifest.read_text()).get("showcase_part")
        if part:
            return part
    tables = tables or read_outputs()
    moves = tables["stock_moves"]
    return moves.loc[moves["pieces"].idxmax(), "part_number"]


def biggest_gdc_shortfall(tables: dict[str, pd.DataFrame], other_than: str = "") -> str:
    """The GDC part with the largest shortfall by Jan 31 (gdc_shortfalls is sorted that way)."""
    parts = [part for part in tables["gdc_shortfalls"]["part_number"] if part != other_than]
    return parts[0] if parts else other_than


def typical_gdc_pair(pairs: pd.DataFrame) -> pd.Series:
    """A GDC pair whose weeks of supply is closest to the GDC median: a fair worked example of the formula."""
    gdc = pairs[(pairs["location"] == "GDC") & (pairs["wos"] > 0) & pairs["in_part_master"]]
    return gdc.loc[(gdc["wos"] - gdc["wos"].median()).abs().idxmin()]


def planner_with_most_excess(pairs: pd.DataFrame) -> tuple[str, str]:
    """(planner, PDC) with the most Excess pairs: a good 'show me the excess for ...' question."""
    excess = pairs[(pairs["status"] == "Excess") & (pairs["location"] != "GDC")]
    return excess.groupby(["planner", "location"]).size().idxmax()


def shared_part_name(pairs: pd.DataFrame) -> tuple[str, list[str]]:
    """The part name shared by the most parts, and their codes: names repeat, so codes are the key."""
    parts = pairs[pairs["in_part_master"]].drop_duplicates("part_number")
    codes = parts.groupby("part_description")["part_number"].agg(lambda c: sorted(c, key=part_order))
    name = codes.str.len().idxmax()
    return name, codes[name]


def unknown_parts(pairs: pd.DataFrame) -> list[str]:
    """Parts in the stock or supply files that are missing from the part master."""
    return sorted(pairs.loc[~pairs["in_part_master"], "part_number"].unique(), key=part_order)


def read_outputs() -> dict[str, pd.DataFrame]:
    """The output tables these picks need, read straight from output/ (the dashboard has its own cached reader)."""
    names = ["inventory_health", "stock_moves", "gdc_shortfalls", "supply_review_lines"]
    return {name: pd.read_csv(OUTPUT_DIR / f"{name}.csv") for name in names}


@lru_cache(maxsize=1)
def prompt_examples() -> dict:
    """What the agent's prompt quotes: the unknown parts, a shared name, and one part written as name (code)."""
    pairs = read_outputs()["inventory_health"]
    name, codes = shared_part_name(pairs)
    sample = pairs[pairs["in_part_master"]].iloc[0]
    planner = sorted(pairs["planner"].dropna().unique())[0]
    return {"unknown": unknown_parts(pairs), "shared_name": name, "shared_codes": codes,
            "label": f"{sample['part_description']} ({sample['part_number']})",
            "planner_like": planner.split()[-1].lower()}
