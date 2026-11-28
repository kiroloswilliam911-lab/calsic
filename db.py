"""قاعدة البيانات (SQLite): المنتجات والطلبات."""
import json
import sqlite3
from pathlib import Path

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer'
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    art TEXT NOT NULL DEFAULT 'bomber',
    image TEXT,
    colors TEXT NOT NULL,
    sizes TEXT NOT NULL,
    sold_out TEXT NOT NULL DEFAULT '[]',
    length TEXT NOT NULL DEFAULT '',
    featured INTEGER NOT NULL DEFAULT 0,
    visible INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    first_name TEXT, last_name TEXT, address TEXT, city TEXT,
    country TEXT, postal_code TEXT, phone TEXT,
    ship_method TEXT, ship_cost INTEGER, payment TEXT, total INTEGER,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    name TEXT, color TEXT, size TEXT, price INTEGER, qty INTEGER
);
"""

# المنتجات اللي الموقع بيبدأ بيها أول مرة بس
SEED = [
    ("velvet-bomber", "Velvet Bomber Jacket", 1250, "bomber",
     [["Black", "#17171a"], ["Midnight", "#1d2540"], ["Burgundy", "#4a1c25"]], ["S", "M", "L", "XL"], [], "", 1),
    ("cashmere-overcoat", "Cashmere Overcoat", 2100, "overcoat",
     [["Charcoal", "#303033"], ["Camel", "#9a7650"], ["Black", "#151517"]], ["36", "38", "40", "42", "44"], [], "", 1),
    ("leather-weekender", "Leather Weekender", 980, "weekender",
     [["Black", "#19191b"], ["Cognac", "#6b3f24"]], ["One Size"], [], "", 1),
    ("merino-sweater", "Merino Wool Sweater", 450, "sweater",
     [["Navy", "#1b2647"], ["Grey", "#6f6f73"], ["Forest", "#233a2e"]], ["S", "M", "L", "XL"], [], "", 1),
    ("heritage-trench", "Heritage Trench Coat", 1850, "trench",
     [["Honey", "#c9a880"], ["Black", "#17171a"], ["Olive", "#51442f"]],
     ["34", "36", "38", "40", "42", "44", "46"], ["34"], "Long", 0),
    ("tailored-trousers", "Tailored Trousers", 390, "trousers",
     [["Beige", "#cfc3ab"], ["Charcoal", "#333336"]], ["28", "30", "32", "34", "36"], [], "", 0),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    with db:
        # المنتجات المبدئية بتتضاف بس لو جدول المنتجات لسه ماتعملش
        new = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'products'").fetchone() is None
        db.executescript(SCHEMA)
        user_columns = {row[1] for row in db.execute("PRAGMA table_info(users)").fetchall()}
        if "role" not in user_columns:
            db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'customer'")
        db.execute(
            "UPDATE users SET role = 'owner' WHERE email = ?",
            ("owner@calsic.local",),
        )
        if new:
            for slug, name, price, art, colors, sizes, sold, length, featured in SEED:
                db.execute(
                    "INSERT INTO products (slug,name,price,art,colors,sizes,sold_out,length,featured)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    (slug, name, price, art, json.dumps(colors), json.dumps(sizes),
                     json.dumps(sold), length, featured))
    db.close()


def to_product(row):
    p = dict(row)
    for key in ("colors", "sizes", "sold_out"):
        p[key] = json.loads(p[key])
    return p


def products(where="", args=()):
    rows = get_db().execute(f"SELECT * FROM products {where} ORDER BY id", args)
    return [to_product(r) for r in rows]
