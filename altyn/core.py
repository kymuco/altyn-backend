"""Deterministic allocation and source adapters. No network dependencies."""
import csv
import io
import re
import zipfile
from copy import deepcopy
from datetime import date, datetime, timedelta, time
from pathlib import PurePosixPath
from openpyxl import load_workbook

PIONEER = "Пионерский лагерь"
HIGH = "Лагерь 2700"
DAY = "Дневная"
NIGHT = "Ночная"
WOMAN = "Ж"
MAN = "М"

def day(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    s = str(value).strip()
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return datetime.strptime(s, "%d.%m.%Y").date().isoformat()

def person(row):
    p = dict(id=str(row["Таб. №"]).strip(), name=row["ФИО"], sex=row["Пол"],
             department=row["Подразделение"], position=row["Должность"],
             camp=row["Лагерь"], shift=row["Смена"],
             category=row.get("Категория") or "", group=row.get("Вахтовая группа") or "",
             partner=str(row.get("Сменщик (таб. №)") or "").strip())
    if not p["id"] or p["id"] == "None" or p["sex"] not in (MAN, WOMAN) or p["shift"] not in (DAY,NIGHT) or p["camp"] not in (PIONEER,HIGH):
        raise ValueError("Invalid employee: " + p["id"])
    return p

def keyed(rows, convert):
    result = {}
    for row in rows:
        v = convert(row)
        if not v["id"] or v["id"] in result:
            raise ValueError("Missing or duplicate ID: " + v["id"])
        result[v["id"]] = v
    return result

def rotation(raw):
    if len(raw) > 5_000_000:
        raise ValueError("Workbook too large")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist()) > 30_000_000:
            raise ValueError("Expanded workbook too large")
    w = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        result = {}
        for sheet, key in (("Заезд","arrivals"),("Выезд","departures")):
            rows = iter(w[sheet].values)
            header = next((r for r in rows if "Таб. №" in r and "Дата заезда" in r and "Дата выезда" in r), None)
            if header is None:
                raise ValueError("Missing Excel header")
            people = []
            for vals in rows:
                r = dict(zip(header, vals))
                if all(v is None for v in vals):
                    continue
                p = person(r)
                p.update(start=day(r["Дата заезда"]), end=day(r["Дата выезда"]))
                if p["start"] >= p["end"]:
                    raise ValueError("Invalid stay interval")
                people.append(p)
            if len({p["id"] for p in people}) != len(people):
                raise ValueError("Duplicate employee in sheet")
            result[key] = people
        days = {p["start"] for p in result["arrivals"]} | {p["end"] for p in result["departures"]}
        if len(days) != 1:
            raise ValueError("One rotation date required")
        result["date"] = days.pop()
        return result
    finally:
        w.close()

def import_archive(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist()) > 50_000_000:
            raise ValueError("Expanded archive too large")
        names = {}
        for n in z.namelist():
            try:
                decoded = n.encode("cp437").decode("utf8")
            except (UnicodeError, ValueError):
                decoded = n
            name = PurePosixPath(decoded).name
            if name.endswith((".csv",".xlsx")):
                if name in names:
                    raise ValueError("Duplicate filename")
                names[name] = n
        def read(name):
            return list(csv.DictReader(io.StringIO(z.read(names[name]).decode("utf-8-sig")), delimiter=";"))
        employees = keyed(read("сотрудники.csv"), person)
        rooms = keyed(read("комнаты.csv"), lambda r: dict(id=r["Комната"], building=r["Корпус"], camp=r["Лагерь"], floor=int(r["Этаж"]), capacity=int(r["Мест"]), female=r["Женский этаж"]=="да", status=r["Статус"]))
        beds = keyed(read("койко_места.csv"), lambda r: dict(id=r["Койко-место"], room_id=r["Комната"], reserved=[v for v in (r["Закреплено за (таб. №)"],r["Сменщик (таб. №)"]) if v]))
        guests = keyed(read("гости_брони.csv"), lambda r: dict(id=r["ID"], name=r["ФИО"], sex=r["Пол"], organization=r["Организация"], purpose=r["Цель"], start=day(r["Дата заезда"]), end=day(r["Дата выезда"]), camp=PIONEER))
        snapshots = [(n, re.fullmatch(r"заселение_на_(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})\.csv", n)) for n in names]
        snapshots = [(n, m.group(1)) for n, m in snapshots if m]
        if len(snapshots) != 1:
            raise ValueError("Exactly one dated occupancy snapshot required")
        snapshot_name, snapshot_date = snapshots[0]
        snapshot_date = day(snapshot_date)
        stays = keyed(read(snapshot_name), lambda r: dict(id=r["Таб. № / ID"], bed_id=r["Койко-место"], kind="employee" if r["Кто"]=="Сотрудник" else "guest", start=day(r["Заехал"]), end=day(r["Плановый выезд"])))
        facilities = keyed(read("спорт_объекты.csv"), lambda r: dict(id=r["Лагерь"]+":"+r["Объект"], name=r["Объект"], camp=r["Лагерь"], capacity=int(r["Мест на одно занятие"]), instructor=r["Инструктор"]))
        schedule = [dict(id=str(i), facility_id=r["Лагерь"]+":"+r["Объект"], weekday=r["День"], start=r["Начало"], end=r["Конец"], type=r["Тип"]) for i,r in enumerate(read("спорт_расписание.csv"),1)]
        rotations = {}
        for n, path in sorted(names.items()):
            if n.endswith(".xlsx"):
                r = rotation(z.read(path))
                if r["date"] in rotations:
                    raise ValueError("Duplicate rotation")
                rotations[r["date"]] = r
    s = dict(date=snapshot_date, employees=employees, rooms=rooms, beds=beds, guests=guests,
             stays=stays, facilities=facilities, schedule=schedule, rotations=rotations, applied=[],
             bookings={}, maintenance={}, history=[], unresolved=[])
    if any(b["room_id"] not in rooms or any(x not in employees for x in b["reserved"]) for b in beds.values()):
        raise ValueError("Invalid bed references")
    if any(sum(b["room_id"]==r["id"] for b in beds.values()) != r["capacity"] for r in rooms.values()):
        raise ValueError("Room capacity mismatch")
    if len({x["bed_id"] for x in stays.values()}) != len(stays):
        raise ValueError("Duplicate occupied bed")
    for x in stays.values():
        if x["bed_id"] not in beds or x["id"] not in (employees if x["kind"]=="employee" else guests):
            raise ValueError("Invalid occupancy reference")
    if any(x["facility_id"] not in facilities for x in schedule):
        raise ValueError("Invalid sport facility")
    schedule_errors=validate_schedule(s)
    if schedule_errors: raise ValueError("Invalid sports schedule: "+str(schedule_errors[:5]))
    if set(employees) & set(guests):
        raise ValueError("Employee and guest identifiers overlap")
    if any(g["start"]>=g["end"] or g["sex"] not in (MAN,WOMAN) for g in guests.values()):
        raise ValueError("Invalid guest interval or sex")
    errors=validate_state(s)
    if errors: raise ValueError("Initial state violates rules: "+str(errors[:10]))
    return s

def occupant(s, stay):
    return (s["employees"] if stay["kind"]=="employee" else s["guests"])[stay["id"]]

def rule_context(s,p):
    occupied=set()
    shifts={}
    fixed=set()
    reserved_shifts={}
    for stay in s["stays"].values():
        if stay["id"]==p["id"]: continue
        occupied.add(stay["bed_id"])
        if stay["kind"]=="employee":
            room=s["beds"][stay["bed_id"]]["room_id"]
            shifts.setdefault(room,set()).add(occupant(s,stay)["shift"])
    for bed in s["beds"].values():
        if p["id"] in bed["reserved"]: fixed.add(bed["id"])
        for id in bed["reserved"]:
            reserved_shifts.setdefault(bed["room_id"],set()).add(s["employees"][id]["shift"])
    return occupied,shifts,fixed,reserved_shifts

def reasons(s, p, b, kind="employee", context=None):
    occupied,shifts,fixed,reserved_shifts=context or rule_context(s,p)
    r = s["rooms"][b["room_id"]]
    out = []
    if r["status"] != "работает": out.append("ROOM_REPAIR")
    if p["camp"] != r["camp"]: out.append("WRONG_CAMP")
    if r["female"] != (p["sex"]==WOMAN): out.append("GENDER_ZONE")
    if p["sex"]==WOMAN and not (r["building"]=="П3" and r["floor"]==2): out.append("WOMEN_P3")
    if kind=="guest":
        if not r["female"] and r["building"]!="П4": out.append("GUEST_ZONE")
    else:
        if r["building"]=="П4": out.append("GUEST_ONLY")
        if (r["building"]=="Л1" and p["shift"]!=DAY) or (r["building"]=="Л2" and p["shift"]!=NIGHT): out.append("SHIFT_BUILDING")
        if fixed and b["id"] not in fixed: out.append("FIXED_BED")
        if shifts.get(r["id"],set())-{p["shift"]}: out.append("SHIFT_ROOM")
        if reserved_shifts.get(r["id"],set())-{p["shift"]}: out.append("SHIFT_RESERVED")
    if b["reserved"] and p["id"] not in b["reserved"]: out.append("RESERVED_OTHER")
    if b["id"] in occupied: out.append("BED_OCCUPIED")
    return sorted(set(out))

def placement_options(s,p,kind):
    context=rule_context(s,p)
    allowed=[]; rejected={}
    for b in s["beds"].values():
        errors=reasons(s,p,b,kind,context)
        if not errors: allowed.append(b["id"])
        else:
            for e in errors: rejected[e]=rejected.get(e,0)+1
    return sorted(allowed),rejected

def pair_context(s,p):
    """Return a copy with only this pair's reservation released, never its occupants."""
    id=p["id"]; partner=p.get("partner")
    pair=[id]
    if partner:
        other=s["employees"].get(partner)
        if not other or other.get("partner")!=id or partner==id:
            raise ValueError("PARTNER_RESERVATION_MISMATCH")
        if any(other[k]!=p[k] for k in ("camp","shift","sex")):
            raise ValueError("PARTNER_PROFILE_CONFLICT")
        if partner in s["stays"]: raise ValueError("PARTNER_OCCUPIED")
        pair.append(partner)
    fixed=[b for b in s["beds"].values() if set(b["reserved"]) & set(pair)]
    if len(fixed)>1 or (fixed and set(fixed[0]["reserved"])!=set(pair)):
        raise ValueError("PARTNER_RESERVATION_MISMATCH")
    if fixed and any(st["bed_id"]==fixed[0]["id"] and st["id"]!=id for st in s["stays"].values()):
        raise ValueError("FIXED_BED_OCCUPIED")
    candidate=deepcopy(s)
    if fixed: candidate["beds"][fixed[0]["id"]]["reserved"]=[]
    return candidate,pair

def employee_alternatives(s,p):
    candidate,pair=pair_context(s,p)
    available=set(candidate["beds"])
    for id in pair:
        allowed,_=placement_options(candidate,candidate["employees"][id],"employee")
        available.intersection_update(allowed)
    return candidate,pair,sorted(available)

def retain_reservation(s,p,pair):
    """Only a real pair or an existing explicit reservation is permanent."""
    return len(pair)>1 or any(p["id"] in b["reserved"] for b in s["beds"].values())

def place(s,p,kind,bed_id):
    s["stays"][p["id"]]=dict(id=p["id"],bed_id=bed_id,kind=kind,start=p["start"],end=p["end"])

def capacity_diagnostics(s,p,kind):
    """Count free beds in the modeled occupancy, not guaranteed placements.

    Counts by blocking reason can overlap. Reservations and room shift
    constraints are deliberately excluded from the static zone filter.
    """
    result=dict(free_in_eligible_zone=0,free_reserved_for_others=0,
                free_shift_conflict=0,free_eligible_now=0)
    zone_errors={"ROOM_REPAIR","WRONG_CAMP","GENDER_ZONE","WOMEN_P3",
                 "GUEST_ZONE","GUEST_ONLY","SHIFT_BUILDING","BED_OCCUPIED"}
    context=rule_context(s,p)
    for bed in s["beds"].values():
        errors=set(reasons(s,p,bed,kind,context))
        if errors & zone_errors: continue
        result["free_in_eligible_zone"]+=1
        if "RESERVED_OTHER" in errors: result["free_reserved_for_others"]+=1
        if errors & {"SHIFT_ROOM","SHIFT_RESERVED"}: result["free_shift_conflict"]+=1
        if not errors: result["free_eligible_now"]+=1
    return result

def assign(s,p,kind):
    allowed,rejected=placement_options(s,p,kind)
    if kind=="employee":
        # Fast path for a valid existing reservation and compatible partner.
        partner=p.get("partner")
        existing=[id for id in allowed if p["id"] in s["beds"][id]["reserved"]]
        if existing:
            bed=s["beds"][existing[0]]
            expected={p["id"]} | ({partner} if partner else set())
            other=s["employees"].get(partner) if partner else None
            if set(bed["reserved"])==expected and (not partner or (
                other and other.get("partner")==p["id"] and partner not in s["stays"]
                and all(other[k]==p[k] for k in ("camp","shift","sex"))
                and not reasons(s,other,bed,"employee"))):
                place(s,p,kind,bed["id"])
                return None
        try:
            candidate,pair,alternatives=employee_alternatives(s,p)
        except ValueError as exc:
            return dict(id=p["id"],kind=kind,reason="NO_FEASIBLE_BED",rejected=rejected,blocked_by=str(exc),capacity=capacity_diagnostics(s,p,kind))
        preferred=[id for id in allowed if id in alternatives and p["id"] in s["beds"][id]["reserved"]]
        options=preferred or alternatives
        if options:
            bed_id=options[0]
            if retain_reservation(s,p,pair):
                candidate["beds"][bed_id]["reserved"]=pair
            place(candidate,p,kind,bed_id)
            s.clear();s.update(candidate)
            return None
    elif allowed:
        place(s,p,kind,allowed[0])
        return None
    return dict(id=p["id"],kind=kind,reason="NO_FEASIBLE_BED",rejected=rejected,capacity=capacity_diagnostics(s,p,kind))

def pending_arrival(s,id):
    """Only a currently active, applied, failed HR arrival may be resolved."""
    if id in s["stays"]: raise ValueError("ALREADY_OCCUPIED")
    for on in sorted(s["applied"],reverse=True):
        r=s["rotations"][on]
        p=next((p for p in r["arrivals"] if p["id"]==id),None)
        if p:
            if not p["start"]<=s["date"]<p["end"]: break
            if not any(x.get("id")==id and x.get("date")==on and x.get("reason")=="NO_FEASIBLE_BED" and x.get("kind")=="employee" for x in s["unresolved"]):
                break
            current=s["employees"][id]
            if any(current[k]!=p[k] for k in ("camp","sex","shift")):
                raise ValueError("HR_PROFILE_CONFLICT")
            return {**current,"start":p["start"],"end":p["end"]}
        if any(p["id"]==id for p in r["departures"]): break
    raise ValueError("NO_ACTIVE_FAILED_ARRIVAL")

def resolution_options(s,id):
    p=pending_arrival(s,id)
    try:
        _,_,alternatives=employee_alternatives(s,p)
        return {"employee_id":id,"beds":alternatives,"blocked_by":None}
    except ValueError as exc:
        return {"employee_id":id,"beds":[],"blocked_by":str(exc)}

def resolve_arrival(s,id,bed_id):
    p=pending_arrival(s,id)
    candidate,pair,alternatives=employee_alternatives(s,p)
    if bed_id not in alternatives: raise ValueError("INCOMPATIBLE_BED")
    if retain_reservation(s,p,pair):
        candidate["beds"][bed_id]["reserved"]=pair
    place(candidate,p,"employee",bed_id)
    for conflict in candidate["unresolved"]:
        if conflict.get("id")==id and conflict.get("date")==p["start"] and conflict.get("reason")=="NO_FEASIBLE_BED":
            conflict["resolved"]=True
    errors=validate_state(candidate)
    if errors: raise ValueError("INVALID_RESOLUTION: "+str(errors[:5]))
    s.clear();s.update(candidate)

def validate_state(s):
    """Independently check invariants; conflicts are not themselves violations."""
    errors=[]
    occupied=set()
    reserved={}
    for b in s["beds"].values():
        for id in b["reserved"]:
            if id in reserved:
                errors.append({"id":id,"reason":"MULTIPLE_FIXED_BEDS"})
            reserved[id]=b["id"]
            if id not in s["employees"]:
                errors.append({"id":id,"reason":"UNKNOWN_RESERVATION"})
    if errors: return errors
    for b in s["beds"].values():
        members=b["reserved"]
        if len(members)>2:
            errors.append({"id":b["id"],"reason":"TOO_MANY_BED_RESERVATIONS"})
        elif len(members)==2:
            first,second=members
            if s["employees"][first].get("partner")!=second or s["employees"][second].get("partner")!=first:
                errors.append({"id":b["id"],"reason":"UNRELATED_BED_RESERVATION"})
    for id,p in s["employees"].items():
        partner=p.get("partner")
        if partner:
            other=s["employees"].get(partner)
            if other is not None and any(p[k]!=other[k] for k in ("camp","sex","shift")):
                errors.append({"id":id,"reason":"PARTNER_PROFILE_CONFLICT"})
            if partner==id or partner not in s["employees"] or s["employees"][partner].get("partner")!=id or reserved.get(id)!=reserved.get(partner):
                errors.append({"id":id,"reason":"PARTNER_RESERVATION_MISMATCH"})
            if id in s["stays"] and partner in s["stays"]:
                errors.append({"id":id,"reason":"PARTNER_SIMULTANEOUS_STAY"})
            if id in s["stays"] and reserved.get(id)!=s["stays"][id]["bed_id"]:
                errors.append({"id":id,"reason":"PARTNER_ACTIVE_WITHOUT_SHARED_RESERVATION"})
    for id,stay in s["stays"].items():
        bed=stay["bed_id"]
        if bed in occupied:
            errors.append({"id":id,"reason":"DOUBLE_OCCUPANCY"})
        occupied.add(bed)
        if bed not in s["beds"]:
            errors.append({"id":id,"reason":"UNKNOWN_BED"})
            continue
        if not stay["start"]<=s["date"]<stay["end"]:
            # Model may carry overdue workers until an HR departure is confirmed.
            if stay["kind"]=="guest" or stay["start"]>s["date"]:
                errors.append({"id":id,"reason":"INVALID_ACTIVE_INTERVAL"})
        for reason in reasons(s,occupant(s,stay),s["beds"][bed],stay["kind"]):
            errors.append({"id":id,"reason":reason})
    return errors

def reconcile_guests(s,on):
    """Reconcile guests on a calendar date, checkout day exclusive."""
    for id,stay in list(s["stays"].items()):
        if stay["kind"]=="guest" and stay["end"]<=on:
            del s["stays"][id]
    failures=[]
    for p in sorted(s["guests"].values(),key=lambda p:(p["start"],p["id"])):
        if p["start"]<=on<p["end"] and p["id"] not in s["stays"]:
            err=assign(s,p,"guest")
            if err: failures.append({**err,"date":on})
    return failures

def advance(source,target):
    """Advance modeled state without mutating input. Process every calendar day."""
    target=day(target)
    if target<=source["date"]: raise ValueError("Target must be after state date")
    if (date.fromisoformat(target)-date.fromisoformat(source["date"])).days>366:
        raise ValueError("Forecast horizon exceeds 366 days")
    s=deepcopy(source)
    timeline=[]
    current=date.fromisoformat(s["date"])
    while current.isoformat()<target:
        current+=timedelta(days=1)
        on=current.isoformat()
        failures=[]
        r=s["rotations"].get(on)
        if r and on not in s["applied"]:
            for p in r["departures"]:
                if p["id"] not in s["stays"]:
                    failures.append(dict(id=p["id"],reason="DEPARTURE_NOT_OCCUPIED",date=on))
                else:
                    del s["stays"][p["id"]]
            # Guest departures release beds before employee arrivals.
            for id,stay in list(s["stays"].items()):
                if stay["kind"]=="guest" and stay["end"]<=on: del s["stays"][id]
            for p in r["arrivals"]:
                old=s["employees"].get(p["id"])
                if old and any(old[k]!=p[k] for k in ("camp","sex","shift")):
                    failures.append(dict(id=p["id"],reason="HR_PROFILE_CONFLICT",date=on))
                    continue
                if not old: s["employees"][p["id"]]={k:v for k,v in p.items() if k not in ("start","end")}
                if p["id"] in s["stays"]:
                    failures.append(dict(id=p["id"],reason="ALREADY_OCCUPIED",date=on))
                    continue
                err=assign(s,{**s["employees"][p["id"]],"start":p["start"],"end":p["end"]},"employee")
                if err: failures.append({**err,"date":on})
            s["applied"].append(on)
        failures.extend(reconcile_guests(s,on))
        s["date"]=on
        s["unresolved"].extend(failures)
        timeline.append({"date":on,"rotation":bool(r),"camps":overview(s),"conflicts":failures})
    return s,timeline

def preview(source, rotation_id):
    if rotation_id not in source["rotations"]: raise KeyError(rotation_id)
    pending=sorted(k for k in source["rotations"] if k>source["date"] and k not in source["applied"])
    if not pending or pending[0]!=rotation_id:
        raise ValueError("Apply earlier rotations first or rotation already applied")
    s,timeline=advance(source,rotation_id)
    return s,[e for row in timeline for e in row["conflicts"]]

def move(s,employee_id,bed_id):
    """Move a current resident; rebind a fixed pair atomically if both profiles fit."""
    stay=s["stays"][employee_id]
    p=occupant(s,stay)
    destination=s["beds"][bed_id]
    if stay["bed_id"]==bed_id: return
    candidate=deepcopy(s)
    if stay["kind"]=="employee":
        fixed=[b for b in candidate["beds"].values() if employee_id in b["reserved"]]
        if len(fixed)>1: raise ValueError("MULTIPLE_FIXED_BEDS")
        pair=list(fixed[0]["reserved"]) if fixed else [employee_id]
        partner=p.get("partner")
        if partner and partner not in pair:
            raise ValueError("PARTNER_RESERVATION_MISMATCH")
        if any(id!=employee_id and id in candidate["stays"] for id in pair):
            raise ValueError("PARTNER_OCCUPIED")
        if destination["reserved"]: raise ValueError("RESERVED_OTHER")
        if fixed: fixed[0]["reserved"]=[]
        for id in pair:
            errors=reasons(candidate,candidate["employees"][id],candidate["beds"][bed_id],"employee")
            # The current resident is leaving their old room; target occupancy is still checked.
            if errors: raise ValueError(",".join(errors))
        if fixed: candidate["beds"][bed_id]["reserved"]=pair
    else:
        errors=reasons(candidate,p,candidate["beds"][bed_id],stay["kind"])
        if errors: raise ValueError(",".join(errors))
    candidate["stays"][employee_id]["bed_id"]=bed_id
    errors=validate_state(candidate)
    if errors: raise ValueError("INVALID_MOVE: "+str(errors[:5]))
    s.clear();s.update(candidate)

def repair_preview(source,room_id):
    """Pure, conservative evacuation of one room; never modify the source."""
    room=source["rooms"][room_id]
    if room["status"]!="работает": raise ValueError("ROOM_ALREADY_UNAVAILABLE")
    s=deepcopy(source)
    closed_beds={id for id,b in s["beds"].items() if b["room_id"]==room_id}
    residents=sorted((x for x in s["stays"].values() if x["bed_id"] in closed_beds),key=lambda x:x["id"])
    moves=[]; conflicts=[]
    for stay in residents:
        id=stay["id"]; p=occupant(s,stay)
        try:
            if stay["kind"]=="employee":
                _,_,options=employee_alternatives(s,p)
            else:
                options,_=placement_options(s,p,stay["kind"])
        except ValueError as exc:
            conflicts.append({"id":id,"reason":str(exc)})
            continue
        options=[bed for bed in options if bed not in closed_beds]
        moved=False
        for bed in options:
            try:
                move(s,id,bed)
            except ValueError:
                continue
            moves.append({"id":id,"from_bed":stay["bed_id"],"to_bed":bed,"kind":stay["kind"]})
            moved=True
            break
        if not moved:
            conflicts.append({"id":id,"reason":"NO_EVACUATION_BED"})
    # Do not expose a partially evacuated state as a committable plan.
    if not conflicts:
        s["rooms"][room_id]["status"]="на ремонте"
        conflicts.extend(validate_state(s))
    feasible=not conflicts
    result={"room_id":room_id,"feasible":feasible,"moves":moves,"conflicts":conflicts,
            "before":overview(source),"after":overview(s) if feasible else None,
            "remaining_fixed_reservations":[{"bed_id":id,"employees":s["beds"][id]["reserved"]} for id in sorted(closed_beds) if s["beds"][id]["reserved"]]}
    return (s if feasible else deepcopy(source)),result

def overview(s):
    rows=[]
    for camp in sorted({r["camp"] for r in s["rooms"].values()}):
        ids={b["id"] for b in s["beds"].values() if s["rooms"][b["room_id"]]["camp"]==camp}
        broken={b["id"] for b in s["beds"].values() if b["id"] in ids and s["rooms"][b["room_id"]]["status"]!="работает"}
        occupied={x["bed_id"] for x in s["stays"].values()} & ids
        rows.append(dict(camp=camp,total=len(ids),occupied=len(occupied),repair=len(broken),free=len(ids-occupied-broken)))
    return rows

WEEKDAYS=("Пн","Вт","Ср","Чт","Пт","Сб","Вс")

def slot_interval(item):
    start,end=time.fromisoformat(item["start"]),time.fromisoformat(item["end"])
    if start.tzinfo is not None or end.tzinfo is not None or start>=end:
        raise ValueError("Invalid same-day sport interval")
    return start,end

def validate_schedule(s):
    """Reject ambiguous same-facility overlapping weekly slots at import."""
    errors=[]
    groups={}
    for item in s["schedule"]:
        id=item["id"]
        f=s["facilities"].get(item["facility_id"])
        if f is None or f["capacity"]<=0 or item["weekday"] not in WEEKDAYS:
            errors.append({"id":id,"reason":"INVALID_SPORT_SLOT"})
            continue
        try:
            start,end=slot_interval(item)
        except (ValueError,TypeError):
            errors.append({"id":id,"reason":"INVALID_SPORT_INTERVAL"})
            continue
        groups.setdefault((item["facility_id"],item["weekday"]),[]).append((start,end,id))
    for slots in groups.values():
        latest=None
        for start,end,id in sorted(slots):
            if latest is not None and start<latest:
                errors.append({"id":id,"reason":"SPORT_SCHEDULE_OVERLAP"})
            latest=max(latest,end) if latest is not None else end
    return errors

def sessions(s, on, camp=None):
    weekday=WEEKDAYS[date.fromisoformat(on).weekday()]
    counts={}
    waiting={}
    for b in s["bookings"].values():
        id=b["session_id"]
        if b["status"] in ("booked","attended"): counts[id]=counts.get(id,0)+1
        elif b["status"]=="waitlist": waiting[id]=waiting.get(id,0)+1
    result=[]
    slots=[]
    for item in s["schedule"]:
        f=s["facilities"][item["facility_id"]]
        if item["weekday"]!=weekday or (camp and f["camp"]!=camp): continue
        start,end=slot_interval(item)
        id=on+":"+item["id"]
        slots.append((item,f,start,end,id))
    for item,f,start,end,id in slots:
        # Legacy overlapping schedules share the facility's physical capacity.
        # Sweep clipped intervals; touching boundaries are not overlaps.
        events={}
        for other,_,a,z,other_id in slots:
            if other["facility_id"]!=item["facility_id"]: continue
            a,z=max(a,start),min(z,end)
            if a>=z: continue
            n=counts.get(other_id,0)
            events[a]=events.get(a,0)+n
            events[z]=events.get(z,0)-n
        running=peak=0
        for t in sorted(events):
            running+=events[t]
            peak=max(peak,running)
        result.append({**item,"id":id,"date":on,"camp":f["camp"],"facility":f["name"],
                       "capacity":f["capacity"],"booked":counts.get(id,0),"waiting":waiting.get(id,0),
                       "available":max(0,f["capacity"]-peak)})
    return result
