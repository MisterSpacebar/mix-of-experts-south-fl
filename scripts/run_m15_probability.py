"""Run M15 probabilistic simulation and organized visual atlas offline."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.m15_probability import run
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--out",type=Path,default=Path("data/m15/probability_v1"))
    p.add_argument("--resume",action="store_true")
    a=p.parse_args();print(json.dumps(run(a.root,a.out,a.resume),indent=2))
