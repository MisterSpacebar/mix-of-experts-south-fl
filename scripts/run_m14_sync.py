"""M14.1–2 evidence and synchronized archive acquisition."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.m14_sync import run

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--out",type=Path,default=Path("data/m14/sync_v1"))
    p.add_argument("--raw",type=Path,default=Path("data/raw/m14_sync_v1"))
    p.add_argument("--old-raw",type=Path,default=Path("data/raw/m12_recovery_v1"))
    p.add_argument("--execute",action="store_true")
    p.add_argument("--resume",action="store_true")
    p.add_argument("--offline",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,a.out,a.raw,a.old_raw,a.execute,a.resume,a.offline),indent=2))
