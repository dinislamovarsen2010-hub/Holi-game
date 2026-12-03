import hmac
import hashlib
import json
import random
import time
from urllib.parse import parse_qsl
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import mysql.connector

app = FastAPI()

BOT_TOKEN = "9223333043:AAHw7dDe8jpOLRaBncsG7JxSJcGkDzfOOhU"
DB_CONFIG = {
    "host": "188.127.241.8",
    "user": "gs151938",
    "password": "triop228",
    "database": "gs151938"
}
DONATE_COLUMN = "donate_current"
DAILY_REWARD = 10000000
COOLDOWN_SECONDS = 86400

ADMIN_PRICES = {
    1: 500,
    2: 1000,
    3: 2000
}

def get_db():
    return mysql.connector.connect(**DB_CONFIG)

def verify_telegram_data(init_data: str) -> dict:
    parsed_data = dict(parse_qsl(init_data))
    if "hash" not in parsed_data:
        raise HTTPException(status_code=403, detail="Нет подписи Telegram")
    
    received_hash = parsed_data.pop("hash")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed_data.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    
    if calculated_hash != received_hash:
        raise HTTPException(status_code=403, detail="Неверная подпись")
    
    return json.loads(parsed_data["user"])

class AuthRequest(BaseModel):
    initData: str

class BuyAdminRequest(BaseModel):
    initData: str
    level: int

@app.get("/", response_class=HTMLResponse)
def serve_page():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.post("/api/profile")
def get_profile(req: AuthRequest):
    user = verify_telegram_data(req.initData)
    tg_id = user["id"]
    
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute(f"SELECT id, name, {DONATE_COLUMN} as bc, admin, last_daily_claim FROM accounts WHERE telegram_id = %s", (tg_id,))
    acc = cursor.fetchone()
    cursor.close()
    db.close()
    
    if not acc:
        return {"linked": False, "tg_id": tg_id}
    
    now = int(time.time())
    seconds_left = max(0, (acc["last_daily_claim"] + COOLDOWN_SECONDS) - now)
    
    return {
        "linked": True,
        "name": acc["name"],
        "bc": acc["bc"],
        "admin": acc["admin"],
        "seconds_left": seconds_left
    }

@app.post("/api/claim_daily")
def claim_daily(req: AuthRequest):
    user = verify_telegram_data(req.initData)
    tg_id = user["id"]
    
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute("SELECT id, last_daily_claim FROM accounts WHERE telegram_id = %s", (tg_id,))
    acc = cursor.fetchone()
    
    if not acc:
        raise HTTPException(status_code=400, detail="Аккаунт не привязан!")
        
    now = int(time.time())
    if now < acc["last_daily_claim"] + COOLDOWN_SECONDS:
        raise HTTPException(status_code=400, detail="24 часа еще не прошли!")
        
    cursor.execute("UPDATE accounts SET last_daily_claim = %s WHERE id = %s", (now, acc["id"]))
    cursor.execute(
        "INSERT INTO miniapp_rewards (telegram_id, reward_type, amount) VALUES (%s, 'money', %s)",
        (tg_id, DAILY_REWARD)
    )
    db.commit()
    cursor.close()
    db.close()
    
    return {"status": "ok", "seconds_left": COOLDOWN_SECONDS}

@app.post("/api/open_case")
def open_case(req: AuthRequest):
    user = verify_telegram_data(req.initData)
    tg_id = user["id"]
    
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute(f"SELECT id, {DONATE_COLUMN} as bc FROM accounts WHERE telegram_id = %s", (tg_id,))
    acc = cursor.fetchone()
    
    if not acc:
        raise HTTPException(status_code=400, detail="Аккаунт не привязан!")
    if acc["bc"] < 100:
        raise HTTPException(status_code=400, detail="Недостаточно BC (нужно 100 BC)")
    
    cursor.execute(f"UPDATE accounts SET {DONATE_COLUMN} = {DONATE_COLUMN} - 100 WHERE id = %s", (acc["id"],))
    
    if random.randint(1, 100) <= 70:
        reward_type = "money"
        amount = random.choice([2000000, 5000000, 15000000, 25000000])
        prize_text = f"{amount:,} $".replace(",", " ")
    else:
        reward_type = "bc"
        amount = random.choice([50, 120, 200, 500])
        prize_text = f"{amount} BC"
        
    cursor.execute(
        "INSERT INTO miniapp_rewards (telegram_id, reward_type, amount) VALUES (%s, %s, %s)",
        (tg_id, reward_type, amount)
    )
    db.commit()
    new_bc = acc["bc"] - 100
    cursor.close()
    db.close()
    
    return {"status": "ok", "prize_text": prize_text, "new_bc": new_bc}

@app.post("/api/buy_admin")
def buy_admin(req: BuyAdminRequest):
    if req.level not in ADMIN_PRICES:
        raise HTTPException(status_code=400, detail="Неверный уровень админки")
        
    price = ADMIN_PRICES[req.level]
    user = verify_telegram_data(req.initData)
    tg_id = user["id"]
    
    db = get_db()
    cursor = db.cursor(dictionary=True)
    cursor.execute(f"SELECT id, {DONATE_COLUMN} as bc, admin FROM accounts WHERE telegram_id = %s", (tg_id,))
    acc = cursor.fetchone()
    
    if not acc:
        raise HTTPException(status_code=400, detail="Аккаунт не привязан!")
    if acc["admin"] >= req.level:
        raise HTTPException(status_code=400, detail=f"У вас уже есть {acc['admin']} уровень админки!")
    if acc["bc"] < price:
        raise HTTPException(status_code=400, detail=f"Недостаточно BC (нужно {price} BC)")
        
    cursor.execute(f"UPDATE accounts SET {DONATE_COLUMN} = {DONATE_COLUMN} - %s WHERE id = %s", (price, acc["id"]))
    cursor.execute(
        "INSERT INTO miniapp_rewards (telegram_id, reward_type, amount) VALUES (%s, 'admin', %s)",
        (tg_id, req.level)
    )
    db.commit()
    new_bc = acc["bc"] - price
    cursor.close()
    db.close()
    
    return {"status": "ok", "new_bc": new_bc, "level": req.level}
