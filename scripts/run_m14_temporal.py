"""Offline M14 chronological/regime experiment."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.m14_temporal import run
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--sync",type=Path,default=Path("data/m14/sync_v1"))
    p.add_argument("--out",type=Path,default=Path("data/m14/temporal_v1"))
    p.add_argument("--resume",action="store_true")
    p.add_argument("--prepare-only",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,a.sync,a.out,a.resume,a.prepare_only),indent=2))
