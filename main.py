from datetime import date
from typing import Literal
from threading import RLock
from fastapi import FastAPI, APIRouter, HTTPException
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import engine as e
import kb
from copy import deepcopy
from outbox import Outbox, changes
outbox = Outbox()

app = FastAPI(title="模拟骑手报名",version="1.0")
class Error(BaseModel):
    code: int
    message: str


api = APIRouter(prefix="/api/v1", responses={n: {"model": Error} for n in (404,422,500)})
sessions = {}
locks = {}


@app.exception_handler(Exception)
@app.exception_handler(StarError)
@app.exception_handler(RequestValidationError)
async def error(request, exc):
    status = 422 if isinstance(exc,RequestValidationError) else getattr(exc,"status_code",500)
    return JSONResponse({"code":status,"message":{404:"资源不存在",422:"请求参数无效",405:"方法不支持"}.get(status,"服务异常")},status)


class Config(BaseModel):
    city: str = Field("云城", pattern="^[一-龥]{1,10}$")
    version: int | None = Field(None,ge=1)


class Message(BaseModel):
    text: str = Field(min_length=1,max_length=500)


class Secret(BaseModel):
    type: Literal["手机号","身份证","银行卡","称呼","人脸","证件或账号"]
    value: str = Field(min_length=1,max_length=500)


class Reveal(BaseModel):
    token: str
    reason: str = Field(pattern=r"\S")


class Progress(BaseModel):
    done: int
    total: int
    fields: list[str]


class Candidate(BaseModel):
    id: str
    name_token: str | None
    phone_token: str | None
    birth_ym: str | None
    area_text: str | None
    job_type: Literal["fulltime","parttime","undecided"] | None
    has_ebike: bool | None
    start_text: str | None
    experience_text: str | None
    health_cert: str | None
    source_channel: str
    station_id: str | None
    status: Literal["new","collecting","complete","booked","interviewed","hired","rejected","handoff"]
    consent_version: str | None
    consent_at: str | None
    retention_until: str | None
    created_at: str
    updated_at: str


class Station(BaseModel):
    id: str
    name: str
    lat: float
    lng: float
    open_quota: int


class Booking(BaseModel):
    id: str
    candidate_id: str
    station_id: str
    slot_start: str
    status: str


class Output(BaseModel):
    reply: str
    quick_replies: list[str]
    progress: Progress
    actions: list[Literal["show_stations","booking_confirmed","handoff","end_minor"]]
    candidate: Candidate
    stations: list[Station] | None = None
    slots: list[str] | None = None
    booking: Booking | None = None


@api.post("/agent/sessions")
def create(config: Config = Config()) -> dict[str,str]:
    sid = e.uuid4().hex
    session = dict(candidate=e.candidate(),**config.model_dump())
    outbox.append(changes({}, session))
    locks[sid] = RLock()
    sessions[sid] = session
    return {"session_id":sid}


@api.post("/agent/sessions/{id}/messages",response_model=Output,response_model_exclude_unset=True)
def message(id:str, msg:Message):
    if id not in sessions:
        raise HTTPException(404)
    with locks[id]:
        before = sessions[id]
        s = deepcopy(before)
        result = e.turn(s,msg.text)
        if s["candidate"] != before["candidate"]:
            s["candidate"]["updated_at"] = e.now().isoformat()
        output = dict(result,candidate=s["candidate"].copy())
        Output.model_validate(output)
        outbox.append(changes(before, s))
        sessions[id] = s
        return output


@api.post("/vault/tokenize")
def tokenize(secret:Secret):
    return {"token":e.tokenize(secret.type,secret.value)}


@api.post("/vault/detokenize")
def reveal(data:Reveal):
    if data.token not in e.vault:
        raise HTTPException(404)
    return {"value":e.vault[data.token]}


@api.get("/stations")
def stations(city:Literal["云城","星城"]="云城"):
    return e.stations(city)


@api.get("/stations/{id}/slots")
def slots(id:str):
    if id!="demo1":
        raise HTTPException(404)
    return e.slots()


@api.get("/qa/daily")
def daily(day:date|None=None):
    d = str(day or e.now().date())
    events = [v for v in e.samples.copy() if v["day"]==d]
    calls = [v for v in e.calls.copy() if v["day"]==d]
    return dict(day=d, backend=kb.backend, turns=len(events), sample=events[::10][:50],
                calls=len(calls), failures=sum(not x["ok"] for x in calls),
                tokens=sum(x["tokens"] or 0 for x in calls), recent=calls[-10:])


app.include_router(api)
