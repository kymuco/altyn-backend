"""Sports domain: all mutations must run inside Store.edit."""
from datetime import date, time, timedelta
import secrets
from . import core, residence

ACTIVE={"booked","waitlist","attended"}

def session(s,id,camp=None):
    on,sep,slot=id.partition(":")
    if not sep or not slot or core.day(on)!=on: raise ValueError("INVALID_SESSION_ID")
    return next((x for x in core.sessions(s,on,camp) if x["id"]==id),None)

def interval(x):
    start=time.fromisoformat(x["start"])
    end=time.fromisoformat(x["end"])
    if end<=start: raise ValueError("INVALID_SESSION_TIME")
    return x["date"],start,end

def policy(s):
    return {"require_on_site":True,"outside_work":False,"weekly_limit":None,**s.get("sport_policy",{})}

def eligibility(s,id,x,ignore=None):
    p=s["employees"][id]
    pol=policy(s)
    on,start,end=interval(x)
    if on<s["date"]: return "SESSION_PAST"
    if p["camp"]!=x["camp"]: return "WRONG_CAMP"
    if pol["require_on_site"]:
        stay=s["stays"].get(id)
        present=residence.actual(s).get(id)
        if not present or not stay or stay["kind"]!="employee" or not (stay["start"]<=s["date"]<stay["end"] and stay["start"]<=on<stay["end"]):
            return "NOT_ON_SITE_FOR_SESSION"
    if pol["outside_work"]:
        ranges=[(time(8),time(20))] if p["shift"]==core.DAY else [(time(0),time(8)),(time(20),time.max)]
        if any(start<b and end>a for a,b in ranges): return "WORK_SHIFT_OVERLAP"
    monday=date.fromisoformat(on)-timedelta(days=date.fromisoformat(on).weekday())
    next_monday=monday+timedelta(days=7)
    count=0
    for b in s["bookings"].values():
        if b["id"]==ignore or b["employee_id"]!=id or b["status"] not in ACTIVE: continue
        other=session(s,b["session_id"])
        if other is None: continue
        d,a,z=interval(other)
        if d==on and start<z and end>a: return "BOOKING_OVERLAP"
        if monday<=date.fromisoformat(d)<next_monday: count+=1
    if pol["weekly_limit"] is not None and count>=pol["weekly_limit"]: return "WEEKLY_LIMIT"
    return None

def promote(s,session_id):
    x=session(s,session_id)
    if x is None or x["date"]<s["date"]: return []
    available=x["available"]
    promoted=[]
    queue=sorted((b for b in s["bookings"].values() if b["session_id"]==session_id and b["status"]=="waitlist"),key=lambda b:(b["sequence"],b["id"]))
    for b in queue:
        if available<=0: break
        reason=eligibility(s,b["employee_id"],x,ignore=b["id"])
        if reason:
            b["status"]="cancelled";b["cancel_reason"]=reason
            continue
        b["status"]="booked";available-=1;promoted.append(b["id"])
    return promoted

def book(s,id,session_id,join_waitlist=False):
    x=session(s,session_id,s["employees"][id]["camp"])
    if x is None: raise KeyError("SESSION_NOT_FOUND")
    old=next((b for b in s["bookings"].values() if b["employee_id"]==id and b["session_id"]==session_id and b["status"] in ACTIVE),None)
    if old: return old,False,[]
    reason=eligibility(s,id,x)
    if reason: raise ValueError(reason)
    promoted=promote(s,session_id)
    x=session(s,session_id)
    if x["available"]<=0 and not join_waitlist: raise ValueError("SESSION_FULL")
    sequence=s.get("sport_sequence",0)+1
    s["sport_sequence"]=sequence
    b={"id":secrets.token_hex(16),"employee_id":id,"session_id":session_id,
       "status":"booked" if x["available"]>0 else "waitlist","sequence":sequence}
    s["bookings"][b["id"]]=b
    return b,True,promoted

def cancel(s,id):
    b=s["bookings"][id]
    if b["status"]=="attended": raise ValueError("ALREADY_ATTENDED")
    if b["status"]=="cancelled": return False,[]
    x=session(s,b["session_id"])
    if x and x["date"]<s["date"]: raise ValueError("SESSION_PAST")
    b["status"]="cancelled"
    return True,promote(s,b["session_id"])

def view(s,b):
    x=session(s,b["session_id"])
    queue=sorted((q for q in s["bookings"].values() if q["session_id"]==b["session_id"] and q["status"]=="waitlist"),key=lambda q:(q["sequence"],q["id"]))
    position=next((i for i,q in enumerate(queue,1) if q["id"]==b["id"]),None)
    return {**b,"session":x,"position":position}

def attendance(s,id):
    b=s["bookings"][id]
    if b["status"]=="attended": return False
    if b["status"]!="booked": raise ValueError("BOOKING_NOT_CONFIRMED")
    x=session(s,b["session_id"])
    if x is None or x["date"]!=s["date"]: raise ValueError("ATTENDANCE_WRONG_DATE")
    b["status"]="attended"
    return True
