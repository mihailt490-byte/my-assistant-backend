import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from demo_data import (
    DEMO_COUNTDOWNS,
    DEMO_DIARY,
    DEMO_GEO,
    DEMO_LINKS,
    DEMO_NOTES,
    DEMO_SUBS,
    DEMO_TASKS,
)

DATABASE_URL = os.environ.get("DATABASE_URL")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
OWNER_TELEGRAM_ID = int(os.environ.get("OWNER_TELEGRAM_ID", "0"))
FRONTEND_URL = os.environ.get("FRONTEND_URL", "").rstrip("/")

MAX_AUTH_AGE_SECONDS = 86400  # 24 часа

# Скрываем публичную документацию /docs и /redoc
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

# Разрешаем запросы только с вашего фронтенда (если переменная не задана, оставляем пустой список)
allowed_origins = [FRONTEND_URL] if FRONTEND_URL else []

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Demo-Mode"],
)


# --- ПРОВЕРКА ПОДПИСИ TELEGRAM И ПРАВ ДОСТУПА ---
def verify_telegram_user(init_data: str) -> Optional[int]:
    if not init_data or not BOT_TOKEN:
        return None
    try:
        parsed_data = dict(urllib.parse.parse_qsl(init_data, strict_parsing=True))
        received_hash = parsed_data.pop("hash", None)
        auth_date = int(parsed_data.get("auth_date", "0"))

        if not received_hash or not auth_date:
            return None

        # Защита от устаревших перехваченных сессий
        if time.time() - auth_date > MAX_AUTH_AGE_SECONDS:
            return None

        data_check_string = "\n".join(
            f"{k}={v}" for k, v in sorted(parsed_data.items())
        )
        secret_key = hmac.new(
            b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256
        ).digest()
        calculated_hash = hmac.new(
            secret_key, data_check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            return None

        user_data = json.loads(parsed_data.get("user", "{}"))
        return user_data.get("id")
    except Exception:
        return None


def get_access_mode(request: Request) -> str:
    """Возвращает 'owner' только при валидной подписи владельца, иначе — 'demo'."""
    if request.headers.get("X-Demo-Mode") == "true":
        return "demo"

    init_data = request.headers.get("Authorization", "")
    user_id = verify_telegram_user(init_data)

    if OWNER_TELEGRAM_ID and user_id == OWNER_TELEGRAM_ID:
        return "owner"

    return "demo"


def require_owner(mode: str = Depends(get_access_mode)) -> str:
    """Блокирует любые изменения в БД для демо-режима и посторонних."""
    if mode != "owner":
        raise HTTPException(
            status_code=403,
            detail="Демо-режим: доступен только просмотр данных",
        )
    return str(OWNER_TELEGRAM_ID)


# --- БАЗА ДАННЫХ ---
@contextmanager
def get_db():
    if not DATABASE_URL:
        raise RuntimeError("Не задана переменная окружения DATABASE_URL")
    conn = psycopg2.connect(DATABASE_URL, sslmode="require")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("""
                CREATE TABLE IF NOT EXISTS notes (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    text TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    title TEXT,
                    status TEXT DEFAULT 'todo',
                    deadline TEXT,
                    notified INTEGER DEFAULT 0
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS geo_notes (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    text TEXT,
                    lat DOUBLE PRECISION,
                    lng DOUBLE PRECISION
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS links (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    url TEXT,
                    title TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS subs (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    title TEXT,
                    amount DOUBLE PRECISION,
                    pay_day INTEGER,
                    notified_month TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS diary (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    mood TEXT,
                    text TEXT,
                    date_str TEXT
                )
            """)
            c.execute("""
                CREATE TABLE IF NOT EXISTS countdowns (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    title TEXT,
                    target_date TEXT
                )
            """)


if DATABASE_URL:
    init_db()


def send_telegram_message(chat_id, text):
    if not BOT_TOKEN:
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    try:
        urllib.request.urlopen(url, data=data)
    except Exception as e:
        print(f"Telegram send error: {e}")


# --- ТАЙМЕР ДЛЯ УВЕДОМЛЕНИЙ ---
@app.get("/cron")
def check_deadlines():
    now = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=3)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, user_id, title, deadline FROM tasks "
                "WHERE status = 'todo' AND deadline IS NOT NULL AND deadline != '' AND notified = 0"
            )
            for task_id, user_id, title, deadline_str in c.fetchall():
                try:
                    deadline_dt = datetime.fromisoformat(deadline_str)
                    if timedelta(hours=0) < (deadline_dt - now) <= timedelta(hours=24):
                        send_telegram_message(
                            user_id,
                            f"🔥 Внимание, дедлайн!\n\n📌 Задача: {title}\n⏰ Сдать до: {deadline_dt.strftime('%d.%m %H:%M')}",
                        )
                        c.execute("UPDATE tasks SET notified = 1 WHERE id = %s", (task_id,))
                except Exception:
                    pass

            tomorrow = now + timedelta(days=1)
            current_month = now.strftime("%Y-%m")
            c.execute(
                "SELECT id, user_id, title, amount FROM subs "
                "WHERE pay_day = %s AND (notified_month IS NULL OR notified_month != %s)",
                (tomorrow.day, current_month),
            )
            for sub_id, user_id, title, amount in c.fetchall():
                send_telegram_message(
                    user_id,
                    f"💳 Напоминание об оплате!\n\nЗавтра спишут {amount} руб. за подписку «{title}».",
                )
                c.execute("UPDATE subs SET notified_month = %s WHERE id = %s", (current_month, sub_id))

    return {"status": "ok", "time": str(now)}


# --- СХЕМЫ ДАННЫХ (с защитой от переполнения) ---
class Item(BaseModel):
    user_id: Optional[str] = None
    text: str = Field(..., min_length=1, max_length=10000)


class TaskCreate(BaseModel):
    user_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=500)
    deadline: Optional[str] = Field(default=None, max_length=50)


class TaskStatus(BaseModel):
    status: str = Field(..., max_length=20)


class GeoCreate(BaseModel):
    user_id: Optional[str] = None
    text: str = Field(..., min_length=1, max_length=1000)
    lat: float
    lng: float


class LinkCreate(BaseModel):
    user_id: Optional[str] = None
    url: str = Field(..., min_length=1, max_length=2000)
    title: str = Field(..., min_length=1, max_length=300)


class SubCreate(BaseModel):
    user_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=200)
    amount: float
    pay_day: int = Field(..., ge=1, le=31)


class DiaryCreate(BaseModel):
    user_id: Optional[str] = None
    mood: str = Field(..., min_length=1, max_length=20)
    text: str = Field(..., min_length=1, max_length=10000)
    date_str: str = Field(..., min_length=1, max_length=30)


class CountdownCreate(BaseModel):
    user_id: Optional[str] = None
    title: str = Field(..., min_length=1, max_length=200)
    target_date: str = Field(..., min_length=1, max_length=30)


# --- ЗАМЕТКИ ---
@app.get("/notes")
def get_notes(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_NOTES
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("SELECT id, text FROM notes WHERE user_id = %s ORDER BY id ASC", (owner_id,))
            return [{"id": r[0], "text": r[1]} for r in c.fetchall()]


@app.post("/notes")
def add_note(item: Item, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("INSERT INTO notes (user_id, text) VALUES (%s, %s)", (owner_id, item.text))
    return {"status": "ok"}


@app.delete("/notes/{item_id}")
def delete_note(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM notes WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- ЗАДАЧИ ---
@app.get("/tasks")
def get_tasks(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_TASKS
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, title, status, deadline FROM tasks WHERE user_id = %s ORDER BY id ASC",
                (owner_id,),
            )
            return [{"id": r[0], "title": r[1], "status": r[2], "deadline": r[3]} for r in c.fetchall()]


@app.post("/tasks")
def add_task(item: TaskCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO tasks (user_id, title, status, deadline, notified) VALUES (%s, %s, 'todo', %s, 0)",
                (owner_id, item.title, item.deadline),
            )
    return {"status": "ok"}


@app.put("/tasks/{item_id}")
def update_task(item_id: int, status: TaskStatus, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("UPDATE tasks SET status = %s WHERE id = %s AND user_id = %s", (status.status, item_id, owner_id))
    return {"status": "ok"}


@app.delete("/tasks/{item_id}")
def delete_task(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM tasks WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- ГЕО ---
@app.get("/geo")
def get_geo(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_GEO
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, text, lat, lng FROM geo_notes WHERE user_id = %s ORDER BY id ASC",
                (owner_id,),
            )
            return [{"id": r[0], "text": r[1], "lat": r[2], "lng": r[3]} for r in c.fetchall()]


@app.post("/geo")
def add_geo(item: GeoCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO geo_notes (user_id, text, lat, lng) VALUES (%s, %s, %s, %s)",
                (owner_id, item.text, item.lat, item.lng),
            )
    return {"status": "ok"}


@app.delete("/geo/{item_id}")
def delete_geo(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM geo_notes WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- ССЫЛКИ ---
@app.get("/links")
def get_links(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_LINKS
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("SELECT id, url, title FROM links WHERE user_id = %s ORDER BY id ASC", (owner_id,))
            return [{"id": r[0], "url": r[1], "title": r[2]} for r in c.fetchall()]


@app.post("/links")
def add_link(item: LinkCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO links (user_id, url, title) VALUES (%s, %s, %s)",
                (owner_id, item.url, item.title),
            )
    return {"status": "ok"}


@app.delete("/links/{item_id}")
def delete_link(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM links WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- ПОДПИСКИ ---
@app.get("/subs")
def get_subs(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_SUBS
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, title, amount, pay_day FROM subs WHERE user_id = %s ORDER BY id ASC",
                (owner_id,),
            )
            return [{"id": r[0], "title": r[1], "amount": r[2], "pay_day": r[3]} for r in c.fetchall()]


@app.post("/subs")
def add_sub(item: SubCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO subs (user_id, title, amount, pay_day) VALUES (%s, %s, %s, %s)",
                (owner_id, item.title, item.amount, item.pay_day),
            )
    return {"status": "ok"}


@app.delete("/subs/{item_id}")
def delete_sub(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM subs WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- ДНЕВНИК ---
@app.get("/diary")
def get_diary(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_DIARY
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, mood, text, date_str FROM diary WHERE user_id = %s ORDER BY id DESC",
                (owner_id,),
            )
            return [{"id": r[0], "mood": r[1], "text": r[2], "date_str": r[3]} for r in c.fetchall()]


@app.post("/diary")
def add_diary(item: DiaryCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO diary (user_id, mood, text, date_str) VALUES (%s, %s, %s, %s)",
                (owner_id, item.mood, item.text, item.date_str),
            )
    return {"status": "ok"}


@app.delete("/diary/{item_id}")
def delete_diary(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM diary WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}


# --- СЧЕТЧИКИ ---
@app.get("/countdowns")
def get_countdowns(user_id: Optional[str] = None, mode: str = Depends(get_access_mode)):
    if mode == "demo":
        return DEMO_COUNTDOWNS
    owner_id = str(OWNER_TELEGRAM_ID)
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "SELECT id, title, target_date FROM countdowns WHERE user_id = %s ORDER BY id ASC",
                (owner_id,),
            )
            return [{"id": r[0], "title": r[1], "target_date": r[2]} for r in c.fetchall()]


@app.post("/countdowns")
def add_countdown(item: CountdownCreate, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute(
                "INSERT INTO countdowns (user_id, title, target_date) VALUES (%s, %s, %s)",
                (owner_id, item.title, item.target_date),
            )
    return {"status": "ok"}


@app.delete("/countdowns/{item_id}")
def delete_countdown(item_id: int, owner_id: str = Depends(require_owner)):
    with get_db() as conn:
        with conn.cursor() as c:
            c.execute("DELETE FROM countdowns WHERE id = %s AND user_id = %s", (item_id, owner_id))
    return {"status": "ok"}
