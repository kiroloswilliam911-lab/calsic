import os
import re
import secrets
import sqlite3
from pathlib import Path

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import db
from admin import admin
from security import validate_csrf as _validate_csrf

app = Flask(
    __name__,
    static_folder="stylcss",
    static_url_path="/static",
    instance_relative_config=True,
)

os.makedirs(app.instance_path, exist_ok=True)
uploads = Path(app.static_folder) / "uploads"
uploads.mkdir(exist_ok=True)


def _load_secret_key():
    secret_path = os.path.join(app.instance_path, "secret_key")
    try:
        with open(secret_path, encoding="ascii") as secret_file:
            return secret_file.read()
    except FileNotFoundError:
        secret_key = secrets.token_hex(32)
        try:
            with open(secret_path, "x", encoding="ascii") as secret_file:
                secret_file.write(secret_key)
        except FileExistsError:
            with open(secret_path, encoding="ascii") as secret_file:
                return secret_file.read()
        return secret_key


def _admin_password():
    """كلمة سر لوحة التحكم: عشوائية أول مرة، وتقدر تغيرها من الملف."""
    path = Path(app.instance_path) / "admin_password.txt"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(12), encoding="utf-8")
    password = path.read_text(encoding="utf-8-sig").strip()
    if len(password) < 8:
        raise RuntimeError(f"كلمة السر في {path} لازم تكون 8 حروف على الأقل")
    return password


app.config.update(
    SECRET_KEY=os.environ.get("CALSIC_SECRET_KEY") or _load_secret_key(),
    DATABASE=os.environ.get(
        "CALSIC_DATABASE", os.path.join(app.instance_path, "calsic.sqlite3")
    ),
    ADMIN_PASSWORD=_admin_password(),
    UPLOAD_FOLDER=str(uploads),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)


def init_db(database=None):
    db.init_db(database or app.config["DATABASE"])


@app.context_processor
def provide_csrf_token():
    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    return {"csrf_token": csrf_token}


init_db()
app.teardown_appcontext(db.close_db)
app.register_blueprint(admin)

SHIPPING = {"same": ("Same day", 40), "next": ("Next day", 20), "regular": ("Regular", 0)}
PAYMENTS = {"cash": "Cash on delivery", "card": "Card on delivery"}
FIELDS = ["first_name", "last_name", "address", "city", "country", "postal_code", "phone"]


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/collection")
def collection():
    items = db.products("WHERE visible = 1 AND featured = 1")
    return render_template("collection.html", products=items, show_all=False)


@app.route("/collection/all")
def collection_all():
    return render_template("collection.html", products=db.products("WHERE visible = 1"), show_all=True)


@app.route("/product/<slug>")
def product(slug):
    items = db.products("WHERE visible = 1 AND slug = ?", (slug,))
    if not items:
        abort(404)
    return render_template("product.html", p=items[0])


@app.route("/checkout")
def checkout():
    return render_template("checkout.html", products=db.products("WHERE visible = 1"))


@app.errorhandler(413)
def too_large(_error):
    return "الصورة أكبر من 5 ميجا. ارجع للصفحة اللي فاتت واختار صورة أصغر.", 413


def fail(message):
    return jsonify(error=message), 400


@app.post("/api/order")
def create_order():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return fail("Invalid request.")

    info = {f: str(data.get(f, "")).strip()[:200] for f in FIELDS}
    if not all(info.values()):
        return fail("Please fill in all fields.")
    ship, payment = str(data.get("ship")), str(data.get("payment"))
    if ship not in SHIPPING or payment not in PAYMENTS:
        return fail("Please choose shipping and payment methods.")
    cart = data.get("items")
    if not isinstance(cart, list) or not 0 < len(cart) <= 50:
        return fail("Your cart is empty.")

    # السعر بيتحسب هنا من قاعدة البيانات، مش من المتصفح
    catalog = {p["slug"]: p for p in db.products("WHERE visible = 1")}
    lines = []
    for item in cart:
        if not isinstance(item, dict):
            return fail("Invalid cart.")
        p = catalog.get(str(item.get("slug")))
        color, size, qty = item.get("color"), item.get("size"), item.get("qty")
        if (p is None or color not in [c[0] for c in p["colors"]] or size not in p["sizes"]
                or size in p["sold_out"] or type(qty) is not int or not 0 < qty <= 20):
            return fail("An item in your cart is no longer available. Remove it and try again.")
        lines.append((p["name"], color, size, p["price"], qty))

    ship_name, ship_cost = SHIPPING[ship]
    total = sum(line[3] * line[4] for line in lines) + ship_cost
    if data.get("total") != total:
        return fail("Prices have changed. Please refresh the page and check your total.")

    conn = db.get_db()
    with conn:
        order_id = conn.execute(
            f"INSERT INTO orders ({','.join(FIELDS)},ship_method,ship_cost,payment,total)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (*info.values(), ship_name, ship_cost, PAYMENTS[payment], total)).lastrowid
        conn.executemany(
            "INSERT INTO order_items (order_id,name,color,size,price,qty) VALUES (?,?,?,?,?,?)",
            [(order_id, *line) for line in lines])
    return jsonify(order=order_id)


@app.route("/account", methods=["GET", "POST"])
def account():
    if request.method == "POST":
        _validate_csrf()
        action = request.form.get("action")
        email = request.form.get("email", "").strip().casefold()

        if action == "login":
            user = db.get_db().execute(
                "SELECT id, password_hash, role FROM users WHERE email = ?",
                (email,),
            ).fetchone()
            if user is None or not check_password_hash(
                user["password_hash"], request.form.get("password", "")
            ):
                flash("Email or password is incorrect.", "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                if user["role"] == "owner" or email == "owner@calsic.local":
                    session["admin"] = True
                flash("You are now signed in.", "success")
                return redirect(url_for("account"))

        elif action == "signup":
            name = request.form.get("name", "").strip()
            password = request.form.get("password", "")
            if not name or len(name) > 100:
                flash("Enter a name between 1 and 100 characters.", "error")
            elif (
                len(email) > 254
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
            ):
                flash("Enter a valid email address.", "error")
            elif not 8 <= len(password) <= 128:
                flash("Your password must be between 8 and 128 characters.", "error")
            else:
                try:
                    cursor = db.get_db().execute(
                        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                        (name, email, generate_password_hash(password)),
                    )
                    db.get_db().commit()
                except sqlite3.IntegrityError:
                    flash("An account with that email already exists.", "error")
                else:
                    session.clear()
                    session["user_id"] = cursor.lastrowid
                    flash("Your account has been created.", "success")
                    return redirect(url_for("account"))
        else:
            abort(400, description="Unknown account action.")

    user_id = session.get("user_id")
    user = None
    if user_id is not None:
        user = db.get_db().execute(
            "SELECT name, email, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user is None:
            session.clear()

    return render_template("account.html", user=user)


@app.route("/logout", methods=["POST"])
def logout():
    _validate_csrf()
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("account"))


if __name__ == "__main__":
    print("Dashboard: http://127.0.0.1:5000/admin")
    print("Password file:", os.path.join(app.instance_path, "admin_password.txt"))
    # للتطوير بس: شغّل بـ FLASK_DEBUG=1
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
