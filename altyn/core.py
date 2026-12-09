"""Deterministic allocation and source adapters. No network dependencies."""
import csv
import io
import zipfile
from copy import deepcopy
from datetime import date, datetime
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
        stays = keyed(read("заселение_на_10.12.2026.csv"), lambda r: dict(id=r["Таб. № / ID"], bed_id=r["Койко-место"], kind="employee" if r["Кто"]=="Сотрудник" else "guest", start=day(r["Заехал"]), end=day(r["Плановый выезд"])))
        facilities = keyed(read("спорт_объекты.csv"), lambda r: dict(id=r["Лагерь"]+":"+r["Объект"], name=r["Объект"], camp=r["Лагерь"], capacity=int(r["Мест на одно занятие"]), instructor=r["Инструктор"]))
        schedule = [dict(id=str(i), facility_id=r["Лагерь"]+":"+r["Объект"], weekday=r["День"], start=r["Начало"], end=r["Конец"], type=r["Тип"]) for i,r in enumerate(read("спорт_расписание.csv"),1)]
        rotations = {}
        for n, path in sorted(names.items()):
            if n.endswith(".xlsx"):
                r = rotation(z.read(path))
                if r["date"] in rotations:
                    raise ValueError("Duplicate rotation")
                rotations[r["date"]] = r
    s = dict(date="2026-12-10", employees=employees, rooms=rooms, beds=beds, guests=guests,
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

def assign(s,p,kind):
    options=[]; rejected={}
    context=rule_context(s,p)
    for b in s["beds"].values():
        errors=reasons(s,p,b,kind,context)
        if not errors:
            options.append(b)
        else:
            for e in errors: rejected[e]=rejected.get(e,0)+1
    if not options:
        return dict(id=p["id"], kind=kind, reason="NO_FEASIBLE_BED", rejected=rejected)
    b=min(options,key=lambda b:(p["id"] not in b["reserved"],b["id"]))
    s["stays"][p["id"]]=dict(id=p["id"],bed_id=b["id"],kind=kind,start=p["start"],end=p["end"])
    if kind=="employee" and not b["reserved"]:
        b["reserved"]=[p["id"]]
        if p.get("partner") in s["employees"]: b["reserved"].append(p["partner"])
    return None

def preview(source, rotation_id):
    s=deepcopy(source)
    r=s["rotations"][rotation_id]
    if rotation_id <= s["date"] or rotation_id in s["applied"]:
        raise ValueError("Rotation already applied or out of order")
    pending=sorted(k for k in s["rotations"] if k>s["date"] and k not in s["applied"])
    if pending and pending[0]!=rotation_id:
        raise ValueError("Apply earlier rotations first")
    failures=[]
    for p in r["departures"]:
        if p["id"] not in s["stays"]:
            failures.append(dict(id=p["id"],reason="DEPARTURE_NOT_OCCUPIED"))
        else:
            del s["stays"][p["id"]]
    for id, stay in list(s["stays"].items()):
        if stay["kind"]=="guest" and stay["end"]<=rotation_id:
            del s["stays"][id]
    for p in r["arrivals"]:
        old=s["employees"].get(p["id"])
        if old and any(old[k]!=p[k] for k in ("camp","sex","shift")):
            failures.append(dict(id=p["id"],reason="HR_PROFILE_CONFLICT"))
            continue
        if not old: s["employees"][p["id"]]={k:v for k,v in p.items() if k not in ("start","end")}
        if p["id"] in s["stays"]:
            failures.append(dict(id=p["id"],reason="ALREADY_OCCUPIED"))
            continue
        err=assign(s,{**s["employees"][p["id"]],"start":p["start"],"end":p["end"]},"employee")
        if err: failures.append(err)
    for p in sorted(s["guests"].values(),key=lambda p:(p["start"],p["id"])):
        if p["start"]<=rotation_id<p["end"] and p["id"] not in s["stays"]:
            err=assign(s,p,"guest")
            if err: failures.append(err)
    s["date"]=rotation_id
    s["applied"].append(rotation_id)
    s["unresolved"].extend(failures)
    return s, failures

def move(s,employee_id,bed_id):
    stay=s["stays"][employee_id]
    p=occupant(s,stay)
    errors=reasons(s,p,s["beds"][bed_id],stay["kind"])
    if errors: raise ValueError(",".join(errors))
    stay["bed_id"]=bed_id

def overview(s):
    rows=[]
    for camp in sorted({r["camp"] for r in s["rooms"].values()}):
        ids={b["id"] for b in s["beds"].values() if s["rooms"][b["room_id"]]["camp"]==camp}
        broken={b["id"] for b in s["beds"].values() if b["id"] in ids and s["rooms"][b["room_id"]]["status"]!="работает"}
        occupied={x["bed_id"] for x in s["stays"].values()} & ids
        rows.append(dict(camp=camp,total=len(ids),occupied=len(occupied),repair=len(broken),free=len(ids-occupied-broken)))
    return rows

def sessions(s, on, camp=None):
    weekday=("Пн","Вт","Ср","Чт","Пт","Сб","Вс")[date.fromisoformat(on).weekday()]
    result=[]
    for item in s["schedule"]:
        f=s["facilities"][item["facility_id"]]
        if item["weekday"]!=weekday or (camp and f["camp"]!=camp): continue
        id=on+":"+item["id"]
        count=sum(b["session_id"]==id and b["status"]!="cancelled" for b in s["bookings"].values())
        result.append({**item,"id":id,"date":on,"camp":f["camp"],"facility":f["name"],"capacity":f["capacity"],"booked":count,"available":max(0,f["capacity"]-count)})
    return result
