"""M13.3–6 consolidated offline coupling, diagnostics and atlas."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from southfl.m13_coupling import run

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--alignment",type=Path,default=Path("data/m13/alignment_v1"))
    p.add_argument("--out",type=Path,default=Path("data/m13/coupling_v1"))
    a=p.parse_args()
    m=run(a.root,a.alignment,a.out)
    print(json.dumps({k:v for k,v in m.items() if k not in ("lineage","outputs")},indent=2))
