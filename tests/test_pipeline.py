"""The pipeline finds every problem the generator planted, for the committed seed and for others."""
import pandas as pd
import pytest

from src.clean import clean_all
from src.master_table import build_master
from src.standardize import standardize_all
from src.status import add_status
from src.supply_review import review_supply
from src.synthetic_data import generate
from src.weeks_of_supply import add_wos


def run(seed: int) -> dict:
    """The pipeline in memory, from generated raw tables to the reviewed master table."""
    raw, manifest = generate(seed)
    clean, cleaning_flags = clean_all(standardize_all(raw))
    master, set_aside_flags = build_master(clean)
    master, timing_flags = add_status(add_wos(master))
    master, review_tables, review_flags = review_supply(master, clean)
    flags = pd.concat([cleaning_flags, set_aside_flags, timing_flags, review_flags], ignore_index=True)
    return {"manifest": manifest, "clean": clean, "master": master, "flags": flags, "review": review_tables}


@pytest.fixture(scope="module", params=[2026, 7, 11])
def result(request):
    return run(request.param)


def flagged(flags: pd.DataFrame, rule: str, issue: str | None = None) -> int:
    rows = flags[flags["rule"] == rule]
    return int((rows["issue"] == issue).sum()) if issue else len(rows)


def test_every_planted_problem_is_flagged(result):
    planted, flags = result["manifest"]["planted"], result["flags"]
    copies = sum(count for key, count in planted.items() if key.startswith("4.4"))
    assert flagged(flags, "4.4") == copies
    assert flagged(flags, "4.5") == planted["4.5 look-alike supply lines"]
    assert flagged(flags, "4.6") == planted["4.6 negative on-hand"]
    assert flagged(flags, "4.7") == planted["4.7 negative forecast months"]
    assert flagged(flags, "4.8") == planted["4.8 blank forecast months"]
    assert flagged(flags, "4.9") == planted["4.9 qpc missing or zero"]
    assert flagged(flags, "4.3") == planted["4.3 pairs set aside"]
    unknown = flags[(flags["rule"] == "4.10") & (flags["issue"] == "part not in part master")]
    assert unknown["part_number"].nunique() == planted["4.10 parts not in the part master"]


def test_missing_inventory_rows_count_as_zero(result):
    master, planted = result["master"], result["manifest"]["planted"]
    no_row = master["pair_group"] == "demand, no inventory row"
    assert no_row.sum() == planted["4.1 pairs with demand but no inventory row"]
    assert (master.loc[no_row, "on_hand_qty"] == 0).all()


def test_unknown_parts_get_the_planted_guess(result):
    notes = result["flags"].query("rule == '4.10' and issue == 'part not in part master'")
    for code, info in result["manifest"]["unknown_parts"].items():
        assert notes.loc[notes["part_number"] == code, "note"].str.contains(f"Best guess {info['likely_typo_of']} ").all()


def test_missing_pallet_sizes_are_recovered(result):
    parts = result["clean"]["parts"]
    estimated = parts[parts["qpc_is_estimate"]]
    assert len(estimated) == 3
    assert (estimated["qpc"] > 0).all()


def test_every_status_appears(result):
    statuses = set(result["master"]["status"])
    assert statuses == {"Stockout", "Short", "Healthy", "Excess", "No demand"}


def test_supply_review_has_every_common_verdict(result):
    verdicts = set(result["review"]["supply_lines"]["review"])
    assert {"on time", "lands too late", "adds to excess", "not in the part master"} <= verdicts


def test_generator_is_deterministic():
    first, _ = generate(2026)
    second, _ = generate(2026)
    for name in first:
        pd.testing.assert_frame_equal(first[name], second[name])
