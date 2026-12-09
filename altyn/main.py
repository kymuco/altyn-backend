"""HTTP adapter for both clients. Provision credentials outside the repository."""
import zipfile
import sqlite3
import os
import secrets
import time
from datetime import date
from typing import Literal
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware
from openpyxl.utils.exceptions import InvalidFileException
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from .http_limits import RequestBodyLimit
from pydantic import BaseModel, Field
from . import core, sports as sport_engine, residence, pairs
from .store import Store
from .auth import Accounts

app=FastAPI(title="Altyn Core",version="0.1.0")
app.add_middleware(RequestBodyLimit)
P="/api/v1"
origins=[x.strip() for x in os.getenv("ALTYN_CORS_ORIGINS","").split(",") if x.strip()]
if origins:
    if "*" in origins: raise RuntimeError("Configure explicit CORS origins")
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST","PUT","PATCH","DELETE"],allow_headers=["Authorization","Content-Type"])
bearer=HTTPBearer(auto_error=False)
def store(): return Store()
def state():
    return store().load()[1]
@app.exception_handler(RequestValidationError)
async def invalid_request(request,exc):
    # Pydantic's default error includes input values, potentially credentials.
    detail=[{"loc":list(e["loc"]),"msg":e["msg"],"type":e["type"]} for e in exc.errors()]
    return JSONResponse(status_code=422,content={"detail":detail})
@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(request,exc):
    return JSONResponse(status_code=409,content={"detail":"DATABASE_CONSTRAINT_VIOLATION"})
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
class LoginResult(BaseModel):
    access_token:str
    token_type:Literal["bearer"]
    role:Literal["admin","manager","worker","master","instructor"]
    expires_in:int
class ErrorDetail(BaseModel):
    detail:str
@app.post(P+"/auth/login",response_model=LoginResult,responses={
    401:{"model":ErrorDetail,"description":"Invalid credentials"},
    429:{"model":ErrorDetail,"description":"Login attempt limit reached","headers":{"Retry-After":{"description":"Seconds until the next attempt","schema":{"type":"integer"}}}}
})
def login(body:Login,request:Request):
    accounts=Accounts(store())
    peer=request.client.host if request.client else "unknown"
    retry=accounts.admit_login(body.username,peer)
    if retry: raise HTTPException(429,"LOGIN_RATE_LIMIT",headers={"Retry-After":str(retry)})
    result=accounts.login(body.username,body.password)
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
    return {"revision":rev,"date":s["date"],"camps":residence.camp_summary(s),"unresolved":s["unresolved"],"physical_occupied":len(residence.actual(s))}
@app.get(P+"/camps")
def camps(user=Depends(control)): return sorted({r["camp"] for r in state()["rooms"].values()})
@app.get(P+"/buildings")
def buildings(user=Depends(control)): return sorted({r["building"] for r in state()["rooms"].values()})
@app.get(P+"/employees")
def employees(camp:str|None=None,user=Depends(control)):
    return [p for p in state()["employees"].values() if not camp or p["camp"]==camp]
@app.get(P+"/employees/{id}")
def employee(id:str,user=Depends(control)): return state()["employees"][id]
class EmployeeCreate(BaseModel):
    id:str=Field(min_length=1,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")
    name:str=Field(min_length=1,max_length=200)
    sex:Literal["М","Ж"]
    department:str=Field(min_length=1,max_length=200)
    position:str=Field(min_length=1,max_length=200)
    camp:Literal["Пионерский лагерь","Лагерь 2700"]
    shift:Literal["Дневная","Ночная"]
    category:str=Field(default="",max_length=100)
    group:str=Field(default="",max_length=100)
class EmployeeEdit(BaseModel):
    name:str|None=Field(default=None,min_length=1,max_length=200)
    department:str|None=Field(default=None,min_length=1,max_length=200)
    position:str|None=Field(default=None,min_length=1,max_length=200)
    category:str|None=Field(default=None,max_length=100)
    group:str|None=Field(default=None,max_length=100)
@app.post(P+"/employees",status_code=201)
def create_employee(body:EmployeeCreate,user=Depends(admin)):
    with store().edit() as s:
        if body.id in s["employees"] or body.id in s["guests"]: raise ValueError("DUPLICATE_ID")
        p={**body.model_dump(),"partner":""}
        s["employees"][body.id]=p
        event(s,"employee_create",actor=user["username"],id=body.id)
    return p
@app.patch(P+"/employees/{id}")
def edit_employee(id:str,body:EmployeeEdit,user=Depends(admin)):
    with store().edit() as s:
        p=s["employees"][id]
        updates=body.model_dump(exclude_none=True)
        if any(p.get(k)!=v for k,v in updates.items()):
            p.update(updates)
            event(s,"employee_update",actor=user["username"],id=id,fields=sorted(updates))
    return p
class PairCreate(BaseModel):
    first_id:str=Field(min_length=1,max_length=128)
    second_id:str=Field(min_length=1,max_length=128)
    bed_id:str|None=None
    revision:int
class PairRemove(BaseModel):
    employee_id:str=Field(min_length=1,max_length=128)
    revision:int
@app.post(P+"/partners")
def create_partner(body:PairCreate,user=Depends(admin)):
    with store().edit(body.revision) as s:
        result=pairs.link(s,body.first_id,body.second_id,body.bed_id)
        event(s,"partner_link",actor=user["username"],**result)
    return result
@app.post(P+"/partners/unlink")
def remove_partner(body:PairRemove,user=Depends(admin)):
    with store().edit(body.revision) as s:
        result=pairs.unlink(s,body.employee_id)
        event(s,"partner_unlink",actor=user["username"],**result)
    return result
@app.get(P+"/rooms")
def rooms(camp:str|None=None,building:str|None=None,user=Depends(control)):
    return [r for r in state()["rooms"].values() if (not camp or r["camp"]==camp) and (not building or r["building"]==building)]
@app.get(P+"/rooms/{id}")
def room(id:str,user=Depends(control)):
    s=state()
    return {**s["rooms"][id],"beds":[b for b in residence.bed_views(s) if b["room_id"]==id]}
@app.get(P+"/beds")
def beds(user=Depends(control)):
    return residence.bed_views(state())
@app.get(P+"/occupancy")
def occupancy(user=Depends(control)): return list(state()["stays"].values())
@app.get(P+"/guest-bookings")
def guests(user=Depends(control)): return list(state()["guests"].values())
class GuestCreate(BaseModel):
    id:str=Field(min_length=1,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")
    name:str=Field(min_length=1,max_length=200)
    sex:Literal["М","Ж"]
    organization:str=Field(min_length=1,max_length=200)
    purpose:str=Field(min_length=1,max_length=500)
    start:date
    end:date
class GuestEdit(BaseModel):
    name:str|None=Field(default=None,min_length=1,max_length=200)
    organization:str|None=Field(default=None,min_length=1,max_length=200)
    purpose:str|None=Field(default=None,min_length=1,max_length=500)
    sex:Literal["М","Ж"]|None=None
    start:date|None=None
    end:date|None=None
def validate_guest(s,g):
    if g["start"]<=s["date"] or g["end"]<=g["start"]:
        raise ValueError("GUEST_INTERVAL_MUST_BE_FUTURE")
@app.post(P+"/guest-bookings",status_code=201)
def create_guest(body:GuestCreate,user=Depends(admin)):
    with store().edit() as s:
        if body.id in s["guests"] or body.id in s["employees"]: raise ValueError("DUPLICATE_ID")
        g={**body.model_dump(mode="json"),"camp":core.PIONEER}
        validate_guest(s,g)
        s["guests"][body.id]=g
        event(s,"guest_create",actor=user["username"],id=body.id)
    return g
@app.patch(P+"/guest-bookings/{id}")
def update_guest(id:str,body:GuestEdit,user=Depends(admin)):
    with store().edit() as s:
        original=s["guests"][id]
        if original["start"]<=s["date"] or id in s["stays"]: raise ValueError("GUEST_ALREADY_STARTED")
        updated={**original,**body.model_dump(mode="json",exclude_none=True)}
        validate_guest(s,updated)
        if updated!=original:
            s["guests"][id]=updated
            event(s,"guest_update",actor=user["username"],id=id)
    return updated
@app.delete(P+"/guest-bookings/{id}")
def delete_guest(id:str,user=Depends(admin)):
    with store().edit() as s:
        g=s["guests"][id]
        if g["start"]<=s["date"] or id in s["stays"]: raise ValueError("GUEST_ALREADY_STARTED")
        del s["guests"][id]
        event(s,"guest_cancel",actor=user["username"],id=id)
    return {"status":"cancelled"}
@app.get(P+"/rotations")
def rotations(user=Depends(control)):
    s=state()
    return [{"id":k,"date":k,"arrivals":len(v["arrivals"]),"departures":len(v["departures"]),"applied":k in s["applied"]} for k,v in sorted(s["rotations"].items())]
@app.get(P+"/rotations/{id}")
def rotation(id:str,user=Depends(control)): return state()["rotations"][id]
@app.post(P+"/rotations/import")
def upload(file:UploadFile=File(...),user=Depends(admin)):
    # Sync route is run in FastAPI's worker pool, not the event loop.
    try:
        r=core.rotation(file.file.read(5_000_001))
    except (ValueError,KeyError,TypeError,zipfile.BadZipFile,InvalidFileException,IndexError) as exc:
        raise HTTPException(422,"Invalid rotation workbook") from exc
    finally:
        file.file.close()
    with store().edit() as s:
        if r["date"] in s["rotations"]:
            if s["rotations"][r["date"]]!=r: raise ValueError("Rotation date already exists")
            return {"id":r["date"],"duplicate":True}
        if r["date"]<=s["date"]: raise ValueError("Rotation is in the past")
        s["rotations"][r["date"]]=r
        event(s,"rotation_import",actor=user["username"],id=r["date"])
    return {"id":r["date"],"duplicate":False}
class RotationStay(BaseModel):
    employee_id:str
    start:date
    end:date
class RotationCreate(BaseModel):
    date:date
    arrivals:list[RotationStay]=Field(default_factory=list,max_length=2000)
    departures:list[RotationStay]=Field(default_factory=list,max_length=2000)
def normalized_rotation(s,body):
    on=body.date.isoformat()
    if on<=s["date"]: raise ValueError("ROTATION_NOT_FUTURE")
    if not body.arrivals and not body.departures: raise ValueError("EMPTY_ROTATION")
    out={"date":on}
    for key in ("arrivals","departures"):
        rows=getattr(body,key)
        if len({r.employee_id for r in rows})!=len(rows): raise ValueError("DUPLICATE_EMPLOYEE")
        out[key]=[]
        for r in rows:
            start,end=r.start.isoformat(),r.end.isoformat()
            if start>=end or (start if key=="arrivals" else end)!=on: raise ValueError("INVALID_ROTATION_INTERVAL")
            out[key].append({**s["employees"][r.employee_id],"start":start,"end":end})
    return out
@app.post(P+"/rotations",status_code=201)
def create_rotation(body:RotationCreate,user=Depends(admin)):
    with store().edit() as s:
        r=normalized_rotation(s,body)
        if r["date"] in s["rotations"]: raise ValueError("ROTATION_EXISTS")
        s["rotations"][r["date"]]=r
        event(s,"rotation_create",actor=user["username"],id=r["date"])
    return r
@app.put(P+"/rotations/{id}")
def update_rotation(id:str,body:RotationCreate,user=Depends(admin)):
    with store().edit() as s:
        s["rotations"][id]
        if id in s["applied"] or id!=body.date.isoformat(): raise ValueError("ROTATION_IMMUTABLE")
        r=normalized_rotation(s,body)
        s["rotations"][id]=r
        event(s,"rotation_update",actor=user["username"],id=id)
    return r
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
        residence.initialize(s)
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
    revision:int=Field(ge=0)
@app.post(P+"/allocation/move")
def move(body:Move,user=Depends(admin)):
    with store().edit(body.revision) as s:
        residence.initialize(s)
        core.move(s,body.employee_id,body.bed_id)
        event(s,"move",actor=user["username"],id=body.employee_id,bed_id=body.bed_id)
    return {"status":"ok"}
@app.get(P+"/allocation/conflicts/{employee_id}/options")
def conflict_options(employee_id:str,user=Depends(control)):
    rev,s=store().load()
    return {"revision":rev,**core.resolution_options(s,employee_id)}
class Resolve(Move):
    pass
@app.post(P+"/allocation/resolve")
def resolve(body:Resolve,user=Depends(admin)):
    with store().edit(body.revision) as s:
        residence.initialize(s)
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
    return {"revision":rev,**result,"physical_residents":residence.residents(s,body.room_id)}
@app.post(P+"/simulation/repair/commit")
def commit_repair(body:RepairCommit,user=Depends(admin)):
    with store().edit(body.revision) as s:
        if residence.residents(s,body.room_id): raise ValueError("ROOM_PHYSICALLY_OCCUPIED")
        residence.initialize(s)
        planned,result=core.repair_preview(s,body.room_id)
        if not result["feasible"]: raise HTTPException(409,detail=result)
        s.clear();s.update(planned)
        event(s,"repair_evacuation",actor=user["username"],room_id=body.room_id,moves=result["moves"])
    return result
class AdvanceDate(BaseModel):
    until:date
class AdvanceCommit(AdvanceDate):
    revision:int
    accept_unresolved:bool=False
def guest_day_plan(s,until):
    on=until.isoformat()
    if any(s["date"]<d<=on and d not in s["applied"] for d in s["rotations"]):
        raise ValueError("PENDING_ROTATION_REQUIRES_ALLOCATION")
    return core.advance(s,on)
@app.post(P+"/calendar/preview")
def calendar_preview(body:AdvanceDate,user=Depends(control)):
    rev,s=store().load()
    _,timeline=guest_day_plan(s,body.until)
    return {"revision":rev,"days":timeline}
@app.post(P+"/calendar/commit")
def calendar_commit(body:AdvanceCommit,user=Depends(admin)):
    with store().edit(body.revision) as s:
        residence.initialize(s)
        planned,timeline=guest_day_plan(s,body.until)
        failures=[e for row in timeline for e in row["conflicts"]]
        if failures and not body.accept_unresolved: raise ValueError("Unresolved conflicts require confirmation")
        violations=core.validate_state(planned)
        if violations: raise ValueError("PLAN_VIOLATES_RULES: "+str(violations[:5]))
        s.clear();s.update(planned)
        event(s,"calendar_advance",actor=user["username"],date=s["date"])
    return {"date":body.until.isoformat(),"conflicts":failures}
@app.get(P+"/validation")
def validation(user=Depends(control)):
    s=state()
    planned=core.validate_state(s)
    physical=residence.validate_actual(s)
    schedule=core.validate_schedule(s)
    errors=[{**e,"scope":scope} for scope,items in (("planned",planned),("physical",physical),("sports",schedule)) for e in items]
    return {"valid":not errors,"violations":errors,"planned_violations":planned,
            "physical_violations":physical,"schedule_violations":schedule}
@app.get(P+"/me/status")
def me(user=Depends(worker)):
    s=state(); id=user["employee_id"]; p=s["employees"][id]
    return {"employee":p,**residence.status(s,id),"date":s["date"],"partner":s["employees"].get(p.get("partner"))}
@app.get(P+"/occupancy/actual")
def actual_occupancy(user=Depends(control)):
    return list(residence.actual(state()).values())
class ResidenceCommand(BaseModel):
    person_id:str=Field(min_length=1,max_length=128)
    revision:int
@app.post(P+"/occupancy/check-in")
def check_in(body:ResidenceCommand,user=Depends(admin)):
    with store().edit(body.revision) as s:
        if residence.check_in(s,body.person_id):
            event(s,"check_in",actor=user["username"],id=body.person_id)
        return residence.status(s,body.person_id)
@app.post(P+"/occupancy/check-out")
def check_out(body:ResidenceCommand,user=Depends(admin)):
    with store().edit(body.revision) as s:
        if residence.check_out(s,body.person_id):
            event(s,"check_out",actor=user["username"],id=body.person_id)
        return residence.status(s,body.person_id)
@app.post(P+"/occupancy/confirm-move")
def confirm_move(body:ResidenceCommand,user=Depends(admin)):
    with store().edit(body.revision) as s:
        if residence.confirm_move(s,body.person_id):
            event(s,"confirm_move",actor=user["username"],id=body.person_id)
        return residence.status(s,body.person_id)
class ResidenceBatch(BaseModel):
    revision:int=Field(ge=0)
    check_out:list[str]=Field(default_factory=list,max_length=2000)
    check_in:list[str]=Field(default_factory=list,max_length=2000)
@app.post(P+"/occupancy/reconcile")
def reconcile(body:ResidenceBatch,user=Depends(admin)):
    with store().edit(body.revision) as s:
        result=residence.reconcile(s,body.check_out,body.check_in)
        if body.check_out or body.check_in:
            event(s,"residence_reconcile",actor=user["username"],check_out=body.check_out,check_in=body.check_in)
        return {**result,"revision":body.revision+int(bool(body.check_out or body.check_in))}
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
    session_id:str=Field(min_length=1,max_length=128)
    join_waitlist:bool=False
class SportPolicy(BaseModel):
    require_on_site:bool=True
    outside_work:bool=False
    weekly_limit:int|None=Field(default=None,ge=1,le=50)
@app.get(P+"/sports/policy")
def sport_policy(user=Depends(auth)):
    return sport_engine.policy(state())
@app.put(P+"/sports/policy")
def update_sport_policy(body:SportPolicy,user=Depends(admin)):
    with store().edit() as s:
        s["sport_policy"]=body.model_dump()
        event(s,"sport_policy",actor=user["username"],policy=s["sport_policy"])
    return body
@app.post(P+"/sports/bookings")
def book(body:Booking,user=Depends(worker)):
    with store().edit() as s:
        b,created,promoted=sport_engine.book(s,user["employee_id"],body.session_id,body.join_waitlist)
        if created: event(s,"sport_booking",actor=user["username"],id=b["id"],status=b["status"])
        for id in promoted: event(s,"sport_promote",actor=user["username"],id=id)
        result=sport_engine.view(s,b)
    return result
@app.get(P+"/me/bookings")
def my_bookings(user=Depends(worker)):
    s=state()
    return [sport_engine.view(s,b) for b in s["bookings"].values() if b["employee_id"]==user["employee_id"]]
@app.delete(P+"/sports/bookings/{id}")
def cancel(id:str,user=Depends(worker)):
    with store().edit() as s:
        if s["bookings"][id]["employee_id"]!=user["employee_id"]: raise HTTPException(403,"Forbidden")
        changed,promoted=sport_engine.cancel(s,id)
        if changed: event(s,"sport_cancel",actor=user["username"],id=id)
        for other in promoted: event(s,"sport_promote",actor=user["username"],id=other)
    return {"status":"cancelled"}
@app.get(P+"/sports/bookings")
def bookings(session_id:str,user=Depends(sports)):
    s=state()
    return [sport_engine.view(s,b) for b in s["bookings"].values() if b["session_id"]==session_id]
@app.post(P+"/sports/bookings/{id}/attendance")
def attendance(id:str,user=Depends(sports)):
    with store().edit() as s:
        if sport_engine.attendance(s,id): event(s,"sport_attendance",actor=user["username"],id=id)
    return {"status":"attended"}
class Repair(BaseModel):
    room_id:str
    description:str=Field(min_length=1,max_length=2000)
class RepairStatus(BaseModel):
    status:Literal["open","in_progress","closed"]
class RepairAssignment(BaseModel):
    assignee:str=Field(min_length=1,max_length=128)
@app.get(P+"/maintenance/masters")
def masters(user=Depends(admin)):
    return Accounts(store()).list_role("master")
@app.get(P+"/maintenance")
def maintenance(user=Depends(roles("admin","manager","master"))):
    return [x for x in state()["maintenance"].values() if user["role"]!="master" or x.get("assignee")==user["username"]]
@app.post(P+"/maintenance",status_code=201)
def repair(body:Repair,user=Depends(admin)):
    with store().edit() as s:
        s["rooms"][body.room_id]
        id=secrets.token_hex(12)
        item={"id":id,**body.model_dump(),"status":"open","assignee":None,"created_by":user["username"],"created_at":time.time()}
        s["maintenance"][id]=item
        event(s,"repair_open",actor=user["username"],id=id)
    return item
@app.put(P+"/maintenance/{id}/assignee")
def assign_repair(id:str,body:RepairAssignment,user=Depends(admin)):
    if body.assignee not in Accounts(store()).list_role("master"): raise ValueError("UNKNOWN_MASTER")
    with store().edit() as s:
        item=s["maintenance"][id]
        if item["status"]=="closed": raise ValueError("REPAIR_CLOSED")
        if item.get("assignee")!=body.assignee:
            item["assignee"]=body.assignee
            event(s,"repair_assign",actor=user["username"],id=id,assignee=body.assignee)
    return item
@app.patch(P+"/maintenance/{id}")
def repair_status(id:str,body:RepairStatus,user=Depends(roles("admin","master"))):
    with store().edit() as s:
        item=s["maintenance"][id]
        if user["role"]=="master" and item.get("assignee")!=user["username"]:
            raise HTTPException(403,"Forbidden")
        allowed={"open":{"in_progress","closed"},"in_progress":{"closed"},"closed":set()}
        if body.status!=item["status"]:
            if body.status not in allowed[item["status"]]: raise ValueError("INVALID_REPAIR_TRANSITION")
            if body.status=="in_progress" and not item.get("assignee"): raise ValueError("MASTER_REQUIRED")
            item["status"]=body.status
            event(s,"repair_status",actor=user["username"],id=id,status=body.status)
    return item
class RoomStatus(BaseModel):
    status:Literal["работает","на ремонте"]
@app.patch(P+"/rooms/{id}")
def room_status(id:str,body:RoomStatus,user=Depends(admin)):
    with store().edit() as s:
        r=s["rooms"][id]
        if body.status=="на ремонте" and (residence.residents(s,id) or any(s["beds"][x["bed_id"]]["room_id"]==id for x in s["stays"].values())):
            raise ValueError("ROOM_OCCUPIED")
        r["status"]=body.status
        event(s,"room_status",actor=user["username"],id=id,status=body.status)
    return r
@app.get(P+"/audit")
def audit(user=Depends(control)): return state()["history"]
