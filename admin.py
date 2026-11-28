"""لوحة التحكم: /admin"""
import json
import re
import secrets
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, session, url_for)

import db
from security import validate_csrf

admin = Blueprint("admin", __name__, url_prefix="/admin")

STATUSES = {"new": "جديد", "processing": "بيتجهز", "shipped": "اتشحن",
            "delivered": "اتسلم", "cancelled": "ملغي"}
ARTS = {"bomber": "جاكيت", "overcoat": "بالطو", "trench": "ترنش",
        "sweater": "سويتر", "trousers": "بنطلون", "weekender": "شنطة"}


@admin.before_request
def protect():
    if request.method == "POST":
        validate_csrf()
    if request.endpoint != "admin.login" and not session.get("admin"):
        return redirect(url_for("admin.login"))


@admin.context_processor
def shared():
    return {"STATUSES": STATUSES, "ARTS": ARTS}


@admin.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin"):
        return redirect(url_for("admin.dashboard"))
    if request.method == "POST":
        flash("سجل دخول بحساب مالك الموقع.", "error")
    return redirect(url_for("account"))


@admin.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("admin.login"))


@admin.route("/")
def dashboard():
    conn = db.get_db()
    one = lambda sql: conn.execute(sql).fetchone()[0]
    stats = {
        "orders": one("SELECT COUNT(*) FROM orders"),
        "new": one("SELECT COUNT(*) FROM orders WHERE status = 'new'"),
        "sales": one("SELECT COALESCE(SUM(total), 0) FROM orders WHERE status != 'cancelled'"),
        "products": one("SELECT COUNT(*) FROM products"),
    }
    latest = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 5").fetchall()
    return render_template("admin/dashboard.html", stats=stats, orders=latest)


# ---------- المنتجات ----------

@admin.route("/products")
def products():
    return render_template("admin/products.html", products=db.products())


def parse_price(text):
    text = text.strip()
    if not re.fullmatch(r"[0-9]{1,7}", text) or int(text) == 0:
        raise ValueError("السعر لازم يكون رقم صحيح أكبر من صفر")
    return int(text)


def split_list(text):
    parts = [x.strip()[:30] for x in re.split(r"[,،\n]", text)]
    return list(dict.fromkeys(x for x in parts if x))


def save_image(file):
    """يحفظ الصورة بعد ما يتأكد من نوعها. بيرجع اسم الملف."""
    head = file.stream.read(12)
    file.stream.seek(0)
    if head.startswith(b"\xff\xd8\xff"):
        ext = "jpg"
    elif head.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif head[:4] == b"RIFF" and head[8:] == b"WEBP":
        ext = "webp"
    else:
        raise ValueError("الصورة لازم تكون JPG أو PNG أو WEBP")
    name = f"{secrets.token_hex(12)}.{ext}"
    file.save(Path(current_app.config["UPLOAD_FOLDER"]) / name)
    return name


def delete_image(name):
    if name:
        (Path(current_app.config["UPLOAD_FOLDER"]) / name).unlink(missing_ok=True)


def read_form(old):
    form = request.form
    name = form.get("name", "").strip()[:100]
    if not name:
        raise ValueError("اكتب اسم المنتج")
    colors = {}
    for label, value in zip(form.getlist("color_name"), form.getlist("color_hex")):
        label = label.strip()[:30]
        if label and re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            colors[label] = value
    if not colors:
        raise ValueError("ضيف لون واحد على الأقل واكتب اسمه")
    sizes = split_list(form.get("sizes", "")) or ["One Size"]
    art = form.get("art")
    return {
        "name": name,
        "price": parse_price(form.get("price", "")),
        "art": art if art in ARTS else "bomber",
        "image": old.get("image"),
        "colors": [list(c) for c in colors.items()],
        "sizes": sizes,
        "sold_out": [s for s in split_list(form.get("sold_out", "")) if s in sizes],
        "length": form.get("length", "").strip()[:30],
        "featured": int("featured" in form),
        "visible": int("visible" in form),
    }


@admin.route("/products/new", methods=["GET", "POST"], defaults={"product_id": None})
@admin.route("/products/<int:product_id>", methods=["GET", "POST"])
def edit_product(product_id):
    old = {}
    if product_id is not None:
        found = db.products("WHERE id = ?", (product_id,))
        if not found:
            abort(404)
        old = found[0]
    p = old or {"colors": [["Black", "#17171a"]], "sizes": ["S", "M", "L", "XL"],
                "sold_out": [], "visible": 1, "featured": 1, "art": "bomber"}

    if request.method == "POST":
        try:
            data = read_form(old)
            file = request.files.get("image")
            if file and file.filename:
                data["image"] = save_image(file)
            elif "remove_image" in request.form:
                data["image"] = None
        except ValueError as error:
            flash(str(error), "error")
            # نرجّع اللي اتكتب عشان مايضيعش
            p = {**p, **request.form.to_dict(),
                 "colors": [list(c) for c in zip(request.form.getlist("color_name"),
                                                 request.form.getlist("color_hex")) if c[0]],
                 "sizes": split_list(request.form.get("sizes", "")),
                 "sold_out": split_list(request.form.get("sold_out", "")),
                 "featured": "featured" in request.form, "visible": "visible" in request.form}
        else:
            row = {k: json.dumps(v) if isinstance(v, list) else v for k, v in data.items()}
            conn = db.get_db()
            with conn:
                if old:
                    sets = ",".join(f"{k} = ?" for k in row)
                    conn.execute(f"UPDATE products SET {sets} WHERE id = ?", (*row.values(), product_id))
                else:
                    base = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-") or "product"
                    row["slug"] = f"{base}-{secrets.token_hex(3)}"
                    marks = ",".join("?" * len(row))
                    conn.execute(f"INSERT INTO products ({','.join(row)}) VALUES ({marks})", tuple(row.values()))
            if old.get("image") != data["image"]:
                delete_image(old.get("image"))
            flash("اتحفظ المنتج", "ok")
            return redirect(url_for("admin.products"))

    return render_template("admin/product_form.html", p=p, is_new=product_id is None)


@admin.post("/products/<int:product_id>/price")
def update_price(product_id):
    try:
        price = parse_price(request.form.get("price", ""))
    except ValueError as error:
        flash(str(error), "error")
    else:
        conn = db.get_db()
        with conn:
            conn.execute("UPDATE products SET price = ? WHERE id = ?", (price, product_id))
        flash("اتعدل السعر", "ok")
    return redirect(url_for("admin.products"))


@admin.post("/products/<int:product_id>/delete")
def delete_product(product_id):
    found = db.products("WHERE id = ?", (product_id,))
    if found:
        conn = db.get_db()
        with conn:
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        delete_image(found[0]["image"])
        flash("اتمسح المنتج", "ok")
    return redirect(url_for("admin.products"))


# ---------- الطلبات ----------

@admin.route("/orders")
def orders():
    status = request.args.get("status")
    sql, args = "SELECT * FROM orders", ()
    if status in STATUSES:
        sql, args = sql + " WHERE status = ?", (status,)
    rows = db.get_db().execute(sql + " ORDER BY id DESC", args).fetchall()
    return render_template("admin/orders.html", orders=rows, current=status)


@admin.route("/orders/<int:order_id>", methods=["GET", "POST"])
def order(order_id):
    conn = db.get_db()
    row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        abort(404)
    if request.method == "POST":
        status = request.form.get("status")
        if status in STATUSES:
            with conn:
                conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
            flash("اتحدثت حالة الطلب", "ok")
        return redirect(url_for("admin.order", order_id=order_id))
    items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    return render_template("admin/order.html", o=row, items=items)
