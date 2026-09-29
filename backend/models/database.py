import sqlite3
import os
from typing import List, Dict, Any, Optional
from datetime import datetime

DB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "ngx_bot.db")

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS portfolio (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL,
        name TEXT,
        shares REAL NOT NULL,
        buy_price REAL NOT NULL,
        buy_date TEXT NOT NULL,
        notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS watchlist (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticker TEXT NOT NULL UNIQUE,
        name TEXT,
        target_price_high REAL,
        target_price_low REAL,
        added_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS email_subscribers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        frequency TEXT DEFAULT 'daily',
        is_active INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        last_sent TEXT
    );
    """)

    conn.commit()
    conn.close()

# Initialize DB on module import
init_db()

# --- Portfolio Helpers ---
def add_portfolio_item(ticker: str, name: str, shares: float, buy_price: float, buy_date: str, notes: str = "") -> int:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO portfolio (ticker, name, shares, buy_price, buy_date, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (ticker.upper(), name, shares, buy_price, buy_date, notes))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return new_id

def get_portfolio_items() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM portfolio ORDER BY buy_date DESC, id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def delete_portfolio_item(item_id: int) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM portfolio WHERE id = ?", (item_id,))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

# --- Watchlist Helpers ---
def add_watchlist_item(ticker: str, name: str = "", target_high: Optional[float] = None, target_low: Optional[float] = None) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO watchlist (ticker, name, target_price_high, target_price_low)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(ticker) DO UPDATE SET
            name = excluded.name,
            target_price_high = excluded.target_price_high,
            target_price_low = excluded.target_price_low
    """, (ticker.upper(), name, target_high, target_low))
    conn.commit()
    conn.close()
    return True

def get_watchlist_items() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM watchlist ORDER BY added_at DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def delete_watchlist_item(ticker: str) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker.upper(),))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

def is_in_watchlist(ticker: str) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM watchlist WHERE ticker = ?", (ticker.upper(),))
    row = cursor.fetchone()
    conn.close()
    return row is not None

# --- Email Subscribers Helpers ---
def save_subscriber(email: str, frequency: str = "daily") -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO email_subscribers (email, frequency, is_active)
        VALUES (?, ?, 1)
        ON CONFLICT(email) DO UPDATE SET
            frequency = excluded.frequency,
            is_active = 1
    """, (email.strip().lower(), frequency))
    conn.commit()
    conn.close()
    return True

def get_subscribers() -> List[Dict[str, Any]]:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM email_subscribers WHERE is_active = 1 ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]

def update_subscriber_last_sent(email: str) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("UPDATE email_subscribers SET last_sent = ? WHERE email = ?", (now_str, email.strip().lower()))
    conn.commit()
    conn.close()

def remove_subscriber(email: str) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM email_subscribers WHERE email = ?", (email.strip().lower(),))
    deleted = cursor.rowcount > 0
    conn.commit()
    conn.close()
    return deleted

