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

def run_rest(archive):
    """Exercise the production HTTP routes against an isolated database.

    The expected roster comes from the source snapshot and HR arrivals/departures,
    plus guest date intervals, rather than from allocation output. Punctual
    physical arrival/departure is simulated explicitly. No original records
    leave this process; reports contain aggregate counts only.
    """
    import os
    import secrets
    import tempfile
    import zipfile
    from .core import rotation as parse_rotation
    from datetime import date,timedelta
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from .auth import Accounts
    from .store import Store
    from .main import app

    initial=import_archive(Path(archive).read_bytes())
    report={"imported_rotations":0,"rotations":0,"days":0,"conflict_total":0,"violation_total":0,
            "roster_mismatch_days":0,"physical_mismatch_days":0,"hr_conflict_total":0}
    expected={p["id"] for p in initial["stays"].values() if p["kind"]=="employee"}
    on=date.fromisoformat(initial["date"])
    last=max([on]+[date.fromisoformat(k) for k in initial["rotations"]])
    if (last-on).days>366: raise ValueError("Acceptance horizon exceeds 366 days")
    with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"ALTYN_DB":str(Path(tmp)/"acceptance.db")}):
        st=Store();st.seed({**initial,"rotations":{}})
        password=secrets.token_urlsafe(24)
        Accounts(st).provision("acceptance-admin",password,"admin")
        with TestClient(app) as client:
            def request(method,path,body=None,headers=None):
                kwargs={"headers":headers or {}}
                if body is not None: kwargs["json"]=body
                response=client.request(method,"/api/v1"+path,**kwargs)
                if not response.is_success:
                    raise RuntimeError("Acceptance HTTP failure: "+method+" "+path+" "+str(response.status_code))
                return response.json()
            token=request("POST","/auth/login",{"username":"acceptance-admin","password":password})["access_token"]
            h={"Authorization":"Bearer "+token}
            def get(path):return request("GET",path,headers=h)
            def post(path,body):return request("POST",path,body,h)
            def validate_day(day):
                roster=get("/occupancy")
                actual=get("/occupancy/actual")
                planned_ids={p["id"] for p in roster if p["kind"]=="employee"}
                guest_ids={p["id"] for p in roster if p["kind"]=="guest"}
                expected_guests={p["id"] for p in initial["guests"].values() if p["start"]<=day<p["end"]}
                if planned_ids!=expected or guest_ids!=expected_guests:
                    report["roster_mismatch_days"]+=1
                planned_map={p["id"]:p["bed_id"] for p in roster}
                actual_map={p["id"]:p["bed_id"] for p in actual}
                if planned_map!=actual_map or len(actual_map)!=len(actual) or len(set(actual_map.values()))!=len(actual):
                    report["physical_mismatch_days"]+=1
                report["violation_total"]+=len(get("/validation")["violations"])
            # Initial CSV snapshot is seeded; every future HR workbook goes
            # through the same multipart endpoint used by the commandant.
            imported=set()
            with zipfile.ZipFile(archive) as source:
                for info in source.infolist():
                    if info.is_dir() or not info.filename.lower().endswith(".xlsx"): continue
                    raw=source.read(info)
                    rotation_date=parse_rotation(raw)["date"]
                    if rotation_date<=initial["date"]: continue
                    response=client.post("/api/v1/rotations/import",headers=h,
                                         files={"file":("rotation.xlsx",raw,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
                    if not response.is_success:
                        raise RuntimeError("Acceptance HTTP failure: POST /rotations/import "+str(response.status_code))
                    result=response.json()
                    if result["id"]!=rotation_date or result["duplicate"]:
                        raise RuntimeError("Unexpected workbook import result")
                    imported.add(rotation_date)
            if imported!={k for k in initial["rotations"] if k>initial["date"]}:
                raise RuntimeError("Imported rotation dates differ from source")
            report["imported_rotations"]=len(imported)
            validate_day(on.isoformat())
            while on<last:
                on+=timedelta(days=1)
                day=on.isoformat()
                rotation=initial["rotations"].get(day)
                if rotation:
                    outgoing={p["id"] for p in rotation["departures"]}
                    incoming={p["id"] for p in rotation["arrivals"]}
                    report["hr_conflict_total"]+=len(outgoing-expected)+len(incoming&(expected-outgoing))
                    expected=(expected-outgoing)|incoming
                    preview=post("/allocation/preview",{"rotation_id":day})
                    result=post("/allocation/commit",{"rotation_id":day,"revision":preview["revision"],"accept_unresolved":True})
                    report["rotations"]+=1
                else:
                    preview=post("/calendar/preview",{"until":day})
                    result=post("/calendar/commit",{"until":day,"revision":preview["revision"],"accept_unresolved":True})
                report["conflict_total"]+=len(result["conflicts"])
                planned={p["id"]:p["bed_id"] for p in get("/occupancy")}
                physical={p["id"]:p["bed_id"] for p in get("/occupancy/actual")}
                leaving=sorted(id for id,bed in physical.items() if planned.get(id)!=bed)
                arriving=sorted(id for id,bed in planned.items() if physical.get(id)!=bed)
                if leaving or arriving:
                    post("/occupancy/reconcile",{"revision":get("/overview")["revision"],"check_out":leaving,"check_in":arriving})
                validate_day(day)
                report["days"]+=1
    report["passed"]=not any(report[k] for k in ("conflict_total","violation_total","roster_mismatch_days","physical_mismatch_days","hr_conflict_total"))
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("archive")
    p.add_argument("--rest",action="store_true",help="Strict daily HTTP acceptance in an isolated database")
    p.add_argument("--strict",action="store_true",help="Fail on allocation conflicts in core-only mode")
    a=p.parse_args()
    report=run_rest(a.archive) if a.rest else run(a.archive)
    if a.strict and report["conflict_total"]: report["passed"]=False
    print(json.dumps(report,ensure_ascii=False,indent=2))
    raise SystemExit(0 if report["passed"] else 1)

if __name__=="__main__":
    main()
