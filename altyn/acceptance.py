"""Local acceptance harness for private competition archive, aggregate output only."""
import argparse
import json
from collections import Counter
from pathlib import Path
from .core import import_archive, preview, validate_state

def run(archive):
    s=import_archive(Path(archive).read_bytes())
    rows=[]
    for rotation_id in sorted(s["rotations"]):
        s,conflicts=preview(s,rotation_id)
        violations=validate_state(s)
        rows.append({"date":rotation_id,"employees":len(s["employees"]),
                     "occupied":len(s["stays"]),
                     "conflicts":dict(Counter(x["reason"] for x in conflicts)),
                     "violations":dict(Counter(x["reason"] for x in violations))})
    return {"rotations":len(rows),"passed":not any(x["violations"] for x in rows),
            "conflict_total":sum(sum(x["conflicts"].values()) for x in rows),
            "violation_total":sum(sum(x["violations"].values()) for x in rows),
            "results":rows}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("archive")
    a=p.parse_args()
    report=run(a.archive)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report["passed"] else 1)

if __name__=="__main__":
    main()
