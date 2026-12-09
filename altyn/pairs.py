"""Explicit, validated pairing operations. Never evict or silently move residents."""
from copy import deepcopy
from . import core, residence

def link(s,first,second,bed_id=None):
    if first==second: raise ValueError("SELF_PARTNER")
    p,q=s["employees"][first],s["employees"][second]
    if p.get("partner") or q.get("partner"): raise ValueError("ALREADY_PAIRED")
    if any(p[k]!=q[k] for k in ("camp","sex","shift")): raise ValueError("PARTNER_PROFILE_CONFLICT")
    ids={first,second}
    active=[x for x in s["stays"].values() if x["id"] in ids]
    physical=[x for x in residence.actual(s).values() if x["id"] in ids]
    if len(active)>1 or len(physical)>1: raise ValueError("BOTH_PARTNERS_OCCUPIED")
    if physical and (not active or physical[0]["id"]!=active[0]["id"] or physical[0]["bed_id"]!=active[0]["bed_id"]):
        raise ValueError("PHYSICAL_ASSIGNMENT_PENDING")
    fixed=[b["id"] for b in s["beds"].values() if ids.intersection(b["reserved"])]
    if bed_id is None:
        bed_id=active[0]["bed_id"] if active else fixed[0] if len(fixed)==1 else None
    if active and bed_id!=active[0]["bed_id"]: raise ValueError("MOVE_REQUIRED")
    candidate=deepcopy(s)
    for b in candidate["beds"].values():
        if ids.intersection(b["reserved"]):
            if set(b["reserved"])-ids: raise ValueError("RESERVATION_CONFLICT")
            b["reserved"]=[]
    candidate["employees"][first]["partner"]=second
    candidate["employees"][second]["partner"]=first
    if bed_id is not None:
        bed=candidate["beds"][bed_id]
        if bed["reserved"]: raise ValueError("RESERVED_OTHER")
        for other in residence.actual(s).values():
            if other["bed_id"]==bed_id and other["id"] not in ids: raise ValueError("BED_PHYSICALLY_OCCUPIED")
        # Both profiles must fit, ignoring only the one current member of this pair.
        shadow={**candidate,"stays":{id:x for id,x in candidate["stays"].items() if id not in ids}}
        for id in sorted(ids):
            errors=core.reasons(shadow,candidate["employees"][id],bed,"employee")
            if errors: raise ValueError(",".join(errors))
        bed["reserved"]=[first,second]
    errors=core.validate_state(candidate)
    if errors: raise ValueError("PAIR_INVALID: "+str(errors[:5]))
    s.clear();s.update(candidate)
    return {"employees":[first,second],"bed_id":bed_id}

def unlink(s,first):
    p=s["employees"][first];second=p.get("partner")
    if not second: raise ValueError("NOT_PAIRED")
    if s["employees"][second].get("partner")!=first: raise ValueError("PAIR_NOT_RECIPROCAL")
    ids={first,second}
    active=[x for x in s["stays"].values() if x["id"] in ids]
    physical=[x for x in residence.actual(s).values() if x["id"] in ids]
    if physical and (not active or physical[0]["id"]!=active[0]["id"] or physical[0]["bed_id"]!=active[0]["bed_id"]):
        raise ValueError("PHYSICAL_ASSIGNMENT_PENDING")
    candidate=deepcopy(s)
    for id in ids: candidate["employees"][id]["partner"]=""
    for b in candidate["beds"].values():
        if ids.intersection(b["reserved"]):
            if set(b["reserved"])-ids: raise ValueError("RESERVATION_CONFLICT")
            b["reserved"]=[x["id"] for x in active if x["bed_id"]==b["id"]]
    errors=core.validate_state(candidate)
    if errors: raise ValueError("PAIR_INVALID: "+str(errors[:5]))
    s.clear();s.update(candidate)
    return {"employees":[first,second]}
