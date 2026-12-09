"""HTTP adapter for both clients. Provision credentials outside the repository."""
import zipfile
import os
import secrets
import time
from datetime import date
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from openpyxl.utils.exceptions import InvalidFileException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from . import core
from .store import Store
from .auth import Accounts

app=FastAPI(title="Altyn Core",version="0.1.0")
P="/api/v1"
origins=[x.strip() for x in os.getenv("ALTYN_CORS_ORIGINS","").split(",") if x.strip()]
if origins:
    if "*" in origins: raise RuntimeError("Configure explicit CORS origins")
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST","PATCH","DELETE"],allow_headers=["Authorization","Content-Type"])
bearer=HTTPBearer(auto_error=False)
def store(): return Store()
def state():
    return store().load()[1]
@app.exception_handler(ValueError)
async def bad_value(request,exc):
    return JSONResponse(status_code=409,content={"detail":str(exc)})
@app.exception_handler(KeyError)
async def missing(request,exc):
    return JSONResponse(status_code=404,content={"detail":"Resource not found"})
@app.exception_handler(LookupError)
async def not_seeded(request,exc):
    return JSONResponse(status_code=503,content={"detail":"Import initial data first"})
class Login(BaseModel):
    username:str=Field(min_length=1,max_length=128)
    password:str=Field(min_length=1,max_length=256)
@app.get("/health")
def health(): return {"status":"ok"}
@app.get("/ready")
def ready():
    store().load()
    return {"status":"ready"}
@app.post(P+"/auth/login")
def login(body:Login):
    result=Accounts(store()).login(body.username,body.password)
    if not result: raise HTTPException(401,"Invalid credentials",headers={"WWW-Authenticate":"Bearer"})
    return result
def auth(credentials:HTTPAuthorizationCredentials|None=Depends(bearer)):
    user=Accounts(store()).identify(credentials.credentials) if credentials else None
    if not user: raise HTTPException(401,"Login required",headers={"WWW-Authenticate":"Bearer"})
    return user
@app.post(P+"/auth/logout")
def logout(user=Depends(auth),credentials:HTTPAuthorizationCredentials=Depends(bearer)):
    Accounts(store()).logout(credentials.credentials)
    return {"status":"ok"}
def roles(*allowed):
    def check(user=Depends(auth)):
        if user["role"] not in allowed: raise HTTPException(403,"Forbidden")
        return user
    return check
admin=roles("admin")
control=roles("admin","manager")
sports=roles("admin","instructor")
worker=roles("worker")
def event(s,action,**details):
    s["history"].append({"action":action,"timestamp":time.time(),**details})
@app.get(P+"/overview")
def overview(user=Depends(control)):
    rev,s=store().load()
    return {"revision":rev,"date":s["date"],"camps":core.overview(s),"unresolved":s["unresolved"]}
@app.get(P+"/camps")
def camps(user=Depends(control)): return sorted({r["camp"] for r in state()["rooms"].values()})
@app.get(P+"/buildings")
def buildings(user=Depends(control)): return sorted({r["building"] for r in state()["rooms"].values()})
@app.get(P+"/employees")
def employees(camp:str|None=None,user=Depends(control)):
    return [p for p in state()["employees"].values() if not camp or p["camp"]==camp]
@app.get(P+"/employees/{id}")
def employee(id:str,user=Depends(control)): return state()["employees"][id]
@app.get(P+"/rooms")
def rooms(camp:str|None=None,building:str|None=None,user=Depends(control)):
    return [r for r in state()["rooms"].values() if (not camp or r["camp"]==camp) and (not building or r["building"]==building)]
@app.get(P+"/rooms/{id}")
def room(id:str,user=Depends(control)):
    s=state()
    occupied={x["bed_id"]:x for x in s["stays"].values()}
    return {**s["rooms"][id],"beds":[{**b,"stay":occupied.get(b["id"])} for b in s["beds"].values() if b["room_id"]==id]}
@app.get(P+"/beds")
def beds(user=Depends(control)):
    s=state()
    occupied={x["bed_id"]:x for x in s["stays"].values()}
    return [{**b,"stay":occupied.get(b["id"]),"available":b["id"] not in occupied and s["rooms"][b["room_id"]]["status"]=="работает" and not b["reserved"]} for b in s["beds"].values()]
@app.get(P+"/occupancy")
def occupancy(user=Depends(control)): return list(state()["stays"].values())
@app.get(P+"/guest-bookings")
def guests(user=Depends(control)): return list(state()["guests"].values())
@app.get(P+"/rotations")
def rotations(user=Depends(control)):
    s=state()
    return [{"id":k,"date":k,"arrivals":len(v["arrivals"]),"departures":len(v["departures"]),"applied":k in s["applied"]} for k,v in sorted(s["rotations"].items())]
@app.get(P+"/rotations/{id}")
def rotation(id:str,user=Depends(control)): return state()["rotations"][id]
@app.post(P+"/rotations/import")
async def upload(file:UploadFile=File(...),user=Depends(admin)):
    try:
        r=core.rotation(await file.read(5_000_001))
    except (ValueError,KeyError,TypeError,zipfile.BadZipFile,InvalidFileException,IndexError) as exc:
        raise HTTPException(422,"Invalid rotation workbook") from exc
    finally:
        await file.close()
    with store().edit() as s:
        if r["date"] in s["rotations"]:
            if s["rotations"][r["date"]]!=r: raise ValueError("Rotation date already exists")
            return {"id":r["date"],"duplicate":True}
        if r["date"]<=s["date"]: raise ValueError("Rotation is in the past")
        s["rotations"][r["date"]]=r
        event(s,"rotation_import",actor=user["username"],id=r["date"])
    return {"id":r["date"],"duplicate":False}
class Plan(BaseModel):
    rotation_id:str
class Commit(Plan):
    revision:int
    accept_unresolved:bool=False
@app.post(P+"/allocation/preview")
def preview(body:Plan,user=Depends(control)):
    rev,s=store().load()
    planned,failures=core.preview(s,body.rotation_id)
    return {"revision":rev,"rotation_id":body.rotation_id,"occupancy":list(planned["stays"].values()),"conflicts":failures,"overview":core.overview(planned)}
@app.post(P+"/allocation/commit")
def commit(body:Commit,user=Depends(admin)):
    with store().edit(body.revision) as s:
        planned,failures=core.preview(s,body.rotation_id)
        if failures and not body.accept_unresolved: raise ValueError("Unresolved conflicts require confirmation")
        violations=core.validate_state(planned)
        if violations: raise ValueError("PLAN_VIOLATES_RULES: "+str(violations[:5]))
        s.clear();s.update(planned)
        event(s,"allocation_commit",actor=user["username"],rotation=body.rotation_id)
    return {"date":body.rotation_id,"conflicts":failures}
class Move(BaseModel):
    employee_id:str
    bed_id:str
@app.post(P+"/allocation/move")
def move(body:Move,user=Depends(admin)):
    with store().edit() as s:
        core.move(s,body.employee_id,body.bed_id)
        event(s,"move",actor=user["username"],id=body.employee_id,bed_id=body.bed_id)
    return {"status":"ok"}
@app.get(P+"/allocation/conflicts/{employee_id}/options")
def conflict_options(employee_id:str,user=Depends(control)):
    rev,s=store().load()
    return {"revision":rev,**core.resolution_options(s,employee_id)}
class Resolve(Move):
    revision:int
@app.post(P+"/allocation/resolve")
def resolve(body:Resolve,user=Depends(admin)):
    with store().edit(body.revision) as s:
        core.resolve_arrival(s,body.employee_id,body.bed_id)
        event(s,"allocation_resolve",actor=user["username"],id=body.employee_id,bed_id=body.bed_id)
    return {"status":"ok"}
@app.get(P+"/forecast")
def forecast(user=Depends(control)):
    s=state()
    results=[]
    for key in sorted(s["rotations"]):
        if key<=s["date"]: continue
        s,errors=core.preview(s,key)
        results.append({"date":key,"camps":core.overview(s),"conflicts":errors})
    return results
@app.get(P+"/forecast/daily")
def daily_forecast(until:date,user=Depends(control)):
    s=state()
    _,timeline=core.advance(s,until.isoformat())
    return {"from":s["date"],"until":until.isoformat(),"days":timeline}
class RepairScenario(BaseModel):
    room_id:str
class RepairCommit(RepairScenario):
    revision:int
@app.post(P+"/simulation/repair")
def simulate_repair(body:RepairScenario,user=Depends(control)):
    rev,s=store().load()
    _,result=core.repair_preview(s,body.room_id)
    return {"revision":rev,**result}
@app.post(P+"/simulation/repair/commit")
def commit_repair(body:RepairCommit,user=Depends(admin)):
    with store().edit(body.revision) as s:
        planned,result=core.repair_preview(s,body.room_id)
        if not result["feasible"]: raise HTTPException(409,detail=result)
        s.clear();s.update(planned)
        event(s,"repair_evacuation",actor=user["username"],room_id=body.room_id,moves=result["moves"])
    return result
@app.get(P+"/validation")
def validation(user=Depends(control)):
    errors=core.validate_state(state())
    return {"valid":not errors,"violations":errors}
@app.get(P+"/me/status")
def me(user=Depends(worker)):
    s=state(); id=user["employee_id"]; p=s["employees"][id]
    stay=s["stays"].get(id)
    return {"employee":p,"status":"checked_in" if stay else "not_checked_in","stay":stay,"room":s["rooms"][s["beds"][stay["bed_id"]]["room_id"]] if stay else None}
@app.get(P+"/sports/facilities")
def facilities(user=Depends(auth)):
    s=state()
    camp=s["employees"][user["employee_id"]]["camp"] if user["role"]=="worker" else None
    return [f for f in s["facilities"].values() if not camp or f["camp"]==camp]
@app.get(P+"/sports/sessions")
def sessions(on:date|None=None,user=Depends(auth)):
    s=state(); camp=s["employees"][user["employee_id"]]["camp"] if user["role"]=="worker" else None
    return core.sessions(s,on.isoformat() if on else s["date"],camp)
class Booking(BaseModel):
    session_id:str
@app.post(P+"/sports/bookings")
def book(body:Booking,user=Depends(worker)):
    with store().edit() as s:
        id=user["employee_id"]; camp=s["employees"][id]["camp"]
        on=core.day(body.session_id.split(":")[0])
        if on<s["date"]: raise ValueError("Session is in the past")
        session=next((x for x in core.sessions(s,on,camp) if x["id"]==body.session_id),None)
        if session is None: raise HTTPException(404,"Session not found")
        old=next((b for b in s["bookings"].values() if b["employee_id"]==id and b["session_id"]==session["id"] and b["status"]!="cancelled"),None)
        if old: return old
        if session["available"]<=0: raise ValueError("SESSION_FULL")
        booking={"id":secrets.token_hex(12),"employee_id":id,"session_id":session["id"],"status":"booked"}
        s["bookings"][booking["id"]]=booking
        event(s,"sport_booking",actor=user["username"],id=booking["id"])
    return booking
@app.get(P+"/me/bookings")
def my_bookings(user=Depends(worker)):
    return [b for b in state()["bookings"].values() if b["employee_id"]==user["employee_id"]]
@app.delete(P+"/sports/bookings/{id}")
def cancel(id:str,user=Depends(worker)):
    with store().edit() as s:
        b=s["bookings"][id]
        if b["employee_id"]!=user["employee_id"]: raise HTTPException(403,"Forbidden")
        if b["status"]=="attended": raise ValueError("Already attended")
        if b["status"]!="cancelled":
            b["status"]="cancelled"
            event(s,"sport_cancel",actor=user["username"],id=id)
    return {"status":"cancelled"}
@app.get(P+"/sports/bookings")
def bookings(session_id:str,user=Depends(sports)):
    return [b for b in state()["bookings"].values() if b["session_id"]==session_id]
@app.post(P+"/sports/bookings/{id}/attendance")
def attendance(id:str,user=Depends(sports)):
    with store().edit() as s:
        b=s["bookings"][id]
        if b["status"]=="cancelled": raise ValueError("Cancelled booking")
        if b["status"]!="attended":
            b["status"]="attended"
            event(s,"sport_attendance",actor=user["username"],id=id)
    return {"status":"attended"}
class Repair(BaseModel):
    room_id:str
    description:str=Field(min_length=1,max_length=2000)
class RepairStatus(BaseModel):
    status:Literal["open","in_progress","closed"]
@app.get(P+"/maintenance")
def maintenance(user=Depends(roles("admin","manager","master"))):
    return list(state()["maintenance"].values())
@app.post(P+"/maintenance")
def repair(body:Repair,user=Depends(admin)):
    with store().edit() as s:
        s["rooms"][body.room_id]
        id=secrets.token_hex(12)
        s["maintenance"][id]={"id":id,**body.model_dump(),"status":"open"}
        event(s,"repair_open",actor=user["username"],id=id)
    return {"id":id}
@app.patch(P+"/maintenance/{id}")
def repair_status(id:str,body:RepairStatus,user=Depends(roles("admin","master"))):
    with store().edit() as s:
        item=s["maintenance"][id]
        allowed={"open":{"in_progress","closed"},"in_progress":{"closed"},"closed":set()}
        if body.status!=item["status"]:
            if body.status not in allowed[item["status"]]: raise ValueError("INVALID_REPAIR_TRANSITION")
            item["status"]=body.status
            event(s,"repair_status",actor=user["username"],id=id,status=body.status)
    return {"status":body.status}
class RoomStatus(BaseModel):
    status:Literal["работает","на ремонте"]
@app.patch(P+"/rooms/{id}")
def room_status(id:str,body:RoomStatus,user=Depends(admin)):
    with store().edit() as s:
        r=s["rooms"][id]
        if body.status=="на ремонте" and any(s["beds"][x["bed_id"]]["room_id"]==id for x in s["stays"].values()):
            raise ValueError("ROOM_OCCUPIED")
        r["status"]=body.status
        event(s,"room_status",actor=user["username"],id=id,status=body.status)
    return r
@app.get(P+"/audit")
def audit(user=Depends(control)): return state()["history"]
