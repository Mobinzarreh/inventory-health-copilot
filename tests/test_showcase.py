"""The worked example's story still holds in the committed outputs, so the page's words stay true."""
import json

import pandas as pd
import pytest

from src.config import DATA_DIR, OUTPUT_DIR
from src.examples import showcase_part
from src.status import EXCESS_WEEKS


@pytest.fixture(scope="module")
def story():
    part = showcase_part()
    read = lambda name: pd.read_csv(OUTPUT_DIR / f"{name}.csv")  # noqa: E731
    pairs, lines, moves = read("inventory_health"), read("supply_review_lines"), read("stock_moves")
    rows = pairs[pairs["part_number"] == part].set_index("location")
    return {"part": part, "rows": rows, "lines": lines[lines["part_number"] == part],
            "moves": moves[moves["part_number"] == part]}


def test_showcase_part_is_recorded():
    manifest = json.loads((DATA_DIR / "planted_issues.json").read_text())
    assert manifest["showcase_part"] == showcase_part()


def test_sites(story):
    assert set(story["rows"].index) == {"GDC", "PDC2", "PDC3"}


def test_pdc2_is_out_from_day_one(story):
    pdc2 = story["rows"].loc["PDC2"]
    assert pdc2["on_hand_qty"] == 0 and pdc2["status"] == "Stockout"
    assert pdc2["run_out_date"] == "2026-10-22"
    assert pdc2["restock_planned_3m"] == 0  # its restock plan starts in February
    assert pdc2["stock_jan31"] < 0


def test_one_po_that_lands_too_late(story):
    lines = story["lines"]
    assert len(lines) == 1
    line = lines.iloc[0]
    assert line["destination"] == "PDC2" and line["review"] == "lands too late"


def test_gdc_looks_excess_but_is_holding_restock(story):
    gdc = story["rows"].loc["GDC"]
    assert gdc["status"] == "Excess" and gdc["wos"] > EXCESS_WEEKS


def test_pdc3_does_not_run_out(story):
    assert pd.isna(story["rows"].loc["PDC3", "run_out_date"])


def test_move_from_the_gdc_helps_but_does_not_cover_everything(story):
    moves = story["moves"]
    move = moves[(moves["from_site"] == "GDC") & (moves["to_site"] == "PDC2")]
    assert len(move) == 1
    assert 0 < move["pieces"].iloc[0] < -story["rows"].loc["PDC2", "stock_jan31"]
