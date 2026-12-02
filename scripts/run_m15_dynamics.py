"""Run M15.1–2 deterministic coastal thermal experiments offline."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.m15_dynamics import run
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--out",type=Path,default=Path("data/m15/thermal_v1"))
    p.add_argument("--resume",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,a.out,a.resume),indent=2))
