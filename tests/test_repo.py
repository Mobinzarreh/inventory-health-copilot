"""Repository hygiene: the committed data is what the generator writes, and no company names are left in."""
import subprocess
from pathlib import Path

import pandas as pd

from src.config import DATA_DIR, RAW_FILES
from src.load_raw import read_all_raw
from src.synthetic_data import generate

ROOT = Path(__file__).resolve().parent.parent
# brand names that must not appear anywhere in the repo, written split so this file doesn't match itself
BANNED = ["tes" + "la", "salt " + "river"]


def test_committed_data_is_the_default_seed():
    generated, _ = generate()
    committed = read_all_raw()
    for name in RAW_FILES:
        pd.testing.assert_frame_equal(committed[name], generated[name].astype(str), check_dtype=False)
    assert (DATA_DIR / "planted_issues.json").exists()


def tracked_files() -> list[Path]:
    try:
        names = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):  # not a git checkout: check every file but the environment
        return [p for p in ROOT.rglob("*") if p.is_file() and ".venv" not in p.parts and ".git" not in p.parts]
    return [ROOT / name for name in names]


def test_no_company_names():
    hits = []
    for path in tracked_files():
        if path.suffix.lower() in {".png", ".xlsx", ".pptx", ".pdf", ".ico"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        hits += [f"{path.relative_to(ROOT)}: {word}" for word in BANNED if word in text]
    assert hits == []
