"""Physical residence is independent of modeled allocation and calendar."""
from copy import deepcopy
from . import core

def actual(s):
    # Legacy snapshots are initially treated as confirmed. Once initialized,
    # planned changes cannot silently modify physical presence.
    return s.get("actual_stays",s["stays"])

def initialize(s):
    if "actual_stays" not in s:
        s["actual_stays"]=deepcopy(s["stays"])
    return s["actual_stays"]

def room_id(s,bed_id):
    return s["beds"][bed_id]["room_id"]

def residents(s,room):
    return [x for x in actual(s).values() if room_id(s,x["bed_id"])==room]

def physical_options(s,id,planned):
    p=core.occupant(s,planned)
    if planned["kind"]=="employee" and p.get("partner") and p["partner"] in actual(s):
        raise ValueError("PARTNER_PHYSICALLY_PRESENT")
    bed=s["beds"][planned["bed_id"]]
    # Check the same rules against actual occupants, not the projected roster.
    shadow={**s,"stays":actual(s)}
    errors=core.reasons(shadow,p,bed,planned["kind"])
    if errors: raise ValueError("PHYSICAL_CONFLICT: "+",".join(errors))

def check_in(s,id):
    current=actual(s).get(id)
    planned=s["stays"].get(id)
    if planned is None or not planned["start"]<=s["date"]<planned["end"]:
        raise ValueError("NO_ACTIVE_ASSIGNMENT")
    if current:
        if current["bed_id"]==planned["bed_id"]: return False
        raise ValueError("ALREADY_CHECKED_IN_USE_MOVE")
    physical_options(s,id,planned)
    initialize(s)[id]={**planned,"confirmed_on":s["date"]}
    return True

def check_out(s,id):
    if id not in actual(s): return False
    del initialize(s)[id]
    return True

def confirm_move(s,id):
    current=actual(s).get(id); planned=s["stays"].get(id)
    if not current or not planned or not planned["start"]<=s["date"]<planned["end"]:
        raise ValueError("NO_ACTIVE_MOVE")
    if current["bed_id"]==planned["bed_id"]: return False
    physical_options(s,id,planned)
    initialize(s)[id]={**current,"bed_id":planned["bed_id"],"moved_on":s["date"]}
    return True

def status(s,id):
    planned=s["stays"].get(id); present=actual(s).get(id)
    if present and planned and present["bed_id"]!=planned["bed_id"]: label="move_pending"
    elif present and (not planned or planned["end"]<=s["date"]): label="checkout_pending"
    elif present: label="checked_in"
    elif planned: label="awaiting_checkin"
    else: label="not_checked_in"
    return {"status":label,"stay":present,"planned_stay":planned,
            "room":s["rooms"][room_id(s,present["bed_id"])] if present else None,
            "planned_room":s["rooms"][room_id(s,planned["bed_id"])] if planned else None}

def bed_views(s):
    """Both rosters, with conservative availability for an unallocated bed."""
    planned={x["bed_id"]:x for x in s["stays"].values()}
    present={x["bed_id"]:x for x in actual(s).values()}
    return [
        {**b,"stay":planned.get(b["id"]),
         "planned_stay":planned.get(b["id"]),"actual_stay":present.get(b["id"]),
         "available":b["id"] not in planned and b["id"] not in present
                     and not b["reserved"] and s["rooms"][b["room_id"]]["status"]=="работает"}
        for b in s["beds"].values()
    ]

def camp_summary(s):
    rows=core.overview(s)
    beds=bed_views(s)
    for row in rows:
        in_camp=[b for b in beds if s["rooms"][b["room_id"]]["camp"]==row["camp"]]
        row.update(
            planned_occupied=row["occupied"],planned_free=row["free"],
            physical_occupied=sum(b["actual_stay"] is not None for b in in_camp),
            physical_free=sum(b["actual_stay"] is None and s["rooms"][b["room_id"]]["status"]=="работает" for b in in_camp),
            unallocated_free=sum(b["available"] for b in in_camp),
        )
    return rows

def reconcile(s,check_out_ids,check_in_ids):
    """Confirm a batch against the plan; stage all changes before publication."""
    if len(set(check_out_ids))!=len(check_out_ids) or len(set(check_in_ids))!=len(check_in_ids):
        raise ValueError("DUPLICATE_PERSON")
    candidate=deepcopy(s)
    for id in check_out_ids:
        if id not in actual(candidate): raise ValueError("NOT_PHYSICALLY_PRESENT")
        check_out(candidate,id)
    for id in check_in_ids:
        if id in actual(candidate): raise ValueError("ALREADY_PHYSICALLY_PRESENT")
        check_in(candidate,id)
    s.clear();s.update(candidate)
    return {"checked_out":len(check_out_ids),"checked_in":len(check_in_ids)}

def validate_actual(s):
    """Validate physical safety independently of future reservations.

    A pending move or overdue checkout is not a violation by itself.
    Planned reservations may already point to a different bed.
    """
    errors=[]
    occupied=set()
    valid={}
    roster=actual(s)
    for id,stay in roster.items():
        bed_id=stay.get("bed_id")
        if bed_id in occupied:
            errors.append({"id":id,"reason":"DOUBLE_OCCUPANCY"})
        occupied.add(bed_id)
        bed=s["beds"].get(bed_id)
        kind=stay.get("kind")
        people=s["employees"] if kind=="employee" else s["guests"] if kind=="guest" else {}
        if stay.get("id")!=id or id not in people:
            errors.append({"id":id,"reason":"UNKNOWN_PHYSICAL_PERSON"})
            continue
        if bed is None or bed["room_id"] not in s["rooms"]:
            errors.append({"id":id,"reason":"UNKNOWN_BED"})
            continue
        if not stay.get("start") or not stay.get("end") or stay["start"]>=stay["end"] or stay["start"]>s["date"]:
            errors.append({"id":id,"reason":"INVALID_PHYSICAL_INTERVAL"})
        partner=people[id].get("partner") if kind=="employee" else None
        if partner and partner in roster:
            errors.append({"id":id,"reason":"PARTNER_SIMULTANEOUS_STAY"})
        valid[id]=stay
    # Clear planned reservation metadata, not physical occupants.
    beds={id:{**b,"reserved":[]} for id,b in s["beds"].items()}
    shadow={**s,"beds":beds,"stays":valid}
    for id,stay in valid.items():
        for reason in core.reasons(shadow,core.occupant(shadow,stay),beds[stay["bed_id"]],stay["kind"]):
            errors.append({"id":id,"reason":reason})
    return errors
