"""Run M13.1–2 without network access or changes to earlier milestones."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from southfl.m13_alignment import run

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out", type=Path, default=Path("data/m13/alignment_v1"))
    args = parser.parse_args()
    result = run(args.root, args.out)
    print(json.dumps({k: v for k, v in result.items() if k != "lineage"}, indent=2))
