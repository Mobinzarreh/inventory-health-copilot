"""Write a synthetic network to data/: the four raw CSVs and data/planted_issues.json.

Run from the repo root: python generate_data.py [--seed N]
The committed data/ was made with the default seed. The pipeline (run_pipeline.py) reads it unchanged.
"""
import argparse

from src.synthetic_data import generate, write


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    tables, manifest = generate(args.seed)
    write(tables, manifest)
    print(f"wrote data/ for seed {args.seed}: " + ", ".join(f"{name} {rows} rows" for name, rows in manifest["rows"].items()))
    for issue, count in manifest["planted"].items():
        print(f"  {count:>3}  {issue}")


if __name__ == "__main__":
    main()
