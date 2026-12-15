import json
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from classifier import CATEGORIES, DEPARTMENTS, PRIORITIES, ROOT, Classifier, read_rows

DB = os.getenv("TICKETS_DB", ROOT / "tickets.db")
log = logging.getLogger("uvicorn.error")


def now():
    return datetime.now(UTC)


def dump(value):
    return json.dumps(value, ensure_ascii=False)


def query(sql, args=()):
    with closing(sqlite3.connect(DB)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, args)]


@asynccontextmanager
async def lifespan(app):
    query("""CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY, subject TEXT NOT NULL, text TEXT NOT NULL,
        created_at TEXT NOT NULL, prediction TEXT, decision TEXT)""")
    query("""CREATE TABLE IF NOT EXISTS errors (
        ticket_id INTEGER, timestamp TEXT, error TEXT)""")
    try:
        app.state.model = Classifier()
    except Exception:
        log.exception("Не удалось загрузить классификаторы")
        app.state.model = None
    if os.getenv("DEMO", "1") == "1" and not query("SELECT id FROM tickets LIMIT 1"):
        examples = read_rows(ROOT / "data/demo.tsv")
        for i, row in reversed(list(enumerate(examples))):
            tid = insert(Ticket(**row), now() - timedelta(minutes=3 + 7 * i))
            if app.state.model:
                try:
                    predict(tid)
                except HTTPException:
                    log.warning("Пример %s оставлен для ручного назначения", tid)
    yield


app = FastAPI(title="Вектор · Диспетчер заявок", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "web"), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "web/index.html")


@app.get("/options")
def options():
    return {
        "department": DEPARTMENTS,
        "priority": PRIORITIES,
        "category": CATEGORIES,
        "online": app.state.model is not None,
    }


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(default="", max_length=300)
    text: str = Field(max_length=10000)

    @field_validator("text")
    @classmethod
    def meaningful(cls, value):
        if not any(ch.isalnum() for ch in value):
            raise ValueError("Добавьте текст обращения")
        return value


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: str
    department: str
    priority: str
    author: str = Field(min_length=1, max_length=80)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    detail = "Проверьте формат JSON и поля запроса."
    if request.url.path.endswith("/decision"):
        detail = "Заполните все поля решения и укажите имя диспетчера."
    elif request.url.path in ("/tickets", "/predict"):
        detail = "Введите текст заявки с буквами или цифрами до 10 000 символов и тему до 300 символов."
    return JSONResponse({"detail": detail}, status_code=400)


def insert(body, created):
    return query(
        "INSERT INTO tickets(subject,text,created_at) VALUES (?,?,?) RETURNING id",
        (body.subject.strip(), body.text, created.isoformat()),
    )[0]["id"]


@app.post("/tickets", status_code=201)
def create(body: Ticket):
    return {"ticket_id": insert(body, now())}


def decode(row):
    for key in ("prediction", "decision"):
        if row[key]:
            row[key] = json.loads(row[key])
    return row


@app.get("/tickets")
def tickets():
    return [
        decode(r)
        for r in query(
            "SELECT id,subject,substr(text,1,120) AS excerpt,created_at,prediction,decision FROM tickets ORDER BY id DESC"
        )
    ]


@app.get("/tickets/{tid}")
def card(tid: int):
    rows = query("SELECT * FROM tickets WHERE id=?", (tid,))
    if not rows:
        raise HTTPException(404, "Заявка не найдена")
    return decode(rows[0])


@app.post("/tickets/{tid}/predict")
def predict(tid: int):
    item = card(tid)
    if item["prediction"]:
        return item["prediction"]
    if item["decision"]:
        raise HTTPException(409, "Заявка уже обработана")
    try:
        if app.state.model is None:
            raise RuntimeError("Модель не загружена")
        result = app.state.model.predict(item)
    except Exception as error:
        log.exception("Ошибка прогноза для заявки %s", tid)
        query("INSERT INTO errors VALUES (?,?,?)", (tid, now().isoformat(), str(error)))
        raise HTTPException(
            503, f"Заявка №{tid} сохранена. Повторите анализ или назначьте вручную."
        )
    result.update(request_id=tid, timestamp=now().isoformat())
    query(
        "UPDATE tickets SET prediction=? WHERE id=? AND prediction IS NULL AND decision IS NULL",
        (dump(result), tid),
    )
    stored = card(tid)["prediction"]
    if not stored:
        raise HTTPException(409, "Заявка уже обработана вручную")
    return stored


@app.post("/predict")
def create_and_predict(body: Ticket):
    return predict(insert(body, now()))


@app.put("/tickets/{tid}/decision")
def decide(tid: int, body: Decision):
    if (
        body.department not in DEPARTMENTS
        or body.priority not in PRIORITIES
        or body.category not in CATEGORIES
    ):
        raise HTTPException(400, "Выберите значения из справочника.")
    values = body.model_dump()
    query(
        "UPDATE tickets SET decision=? WHERE id=? AND decision IS NULL",
        (dump(dict(values, saved_at=now().isoformat())), tid),
    )
    saved = card(tid)["decision"]
    if any(saved[k] != v for k, v in values.items()):
        raise HTTPException(409, "Решение уже принято. Обновите страницу.")
    return saved
