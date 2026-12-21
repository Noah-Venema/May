"""Password-protected admin area for editing site text and payment info.

Edits are stored in SQLite (instance/site.db) and override the defaults in
app.py / the templates. The admin password is stored hashed in the same DB.
"""
import hmac
import os
import re
import secrets
import sqlite3
import time
from functools import wraps
from urllib.parse import urlsplit

import click
from flask import (Blueprint, abort, current_app, flash, g, redirect,
                   render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

# (key, label, kind, help). kind: line | text | lines
COMPANY_FIELDS = [
    ("name", "Business name", "line", ""),
    ("tagline", "Homepage headline", "line", ""),
    ("subtagline", "Homepage small line above headline", "line", ""),
    ("location", "Location", "line", ""),
    ("serves", "Areas served", "line", ""),
    ("phone", "Phone number", "line", "e.g. (616) 430-4452"),
    ("email", "Email", "line", ""),
    ("contact_name", "Contact person", "line", ""),
    ("founder", "Founder", "line", ""),
]

CONTENT_FIELDS = [
    ("about_who", "About page: Who We Are", "text",
     "Separate paragraphs with a blank line."),
    ("about_years", "About page: years in business", "line", "e.g. 5"),
    ("about_story", "About page: Our Story (second paragraph)", "text",
     "Separate paragraphs with a blank line."),
    ("about_love", "About page: why the team loves the work", "line", ""),
]

PAYMENT_FIELDS = [
    ("payment_intro", "Payment page: message", "text",
     "Shown above the payment methods."),
    ("payment_methods", "Accepted payment methods", "lines",
     "One per line. Include any emoji you like, e.g. 💵 Cash"),
    ("payment_instructions", "Payment instructions (e.g. Venmo handle)",
     "text", "Shown under the methods. Leave blank to hide."),
    ("payment_online_url", "Online payment link (optional)", "line",
     "A Stripe/Venmo/PayPal link. When set, a Pay Now button appears."),
]

DEFAULT_CONTENT = {
    "about_who": (
        "{name} is a family-owned and operated business based in Allendale, "
        "Michigan. We specialize in home construction, repairs, drywall "
        "installation and finishing, and painting — but we're also happy to "
        "take on handyman jobs of all sizes.\n\n"
        "What sets us apart? We treat every home like it's our own. From the "
        "first phone call to the final walkthrough, we're committed to clear "
        "communication, quality workmanship, and making sure you're "
        "completely satisfied."
    ),
    "about_years": "",
    "about_story": (
        "Today, that same philosophy drives everything we do. We're proud to "
        "be a local, family-run business that serves Allendale, Grand Haven, "
        "and the surrounding West Michigan communities."
    ),
    "about_love": "",
    "payment_intro": (
        "Online invoice payment isn't set up yet. To arrange payment, "
        "reach out using the info below."
    ),
    "payment_methods": "💵 Cash\n📱 Venmo",
    "payment_instructions": "",
    "payment_online_url": "",
}

ALL_FIELDS = COMPANY_FIELDS + CONTENT_FIELDS + PAYMENT_FIELDS
MAX_LEN = {"line": 200, "text": 4000, "lines": 1000}


# ---------- storage ----------
def get_db():
    if "site_db" not in g:
        g.site_db = sqlite3.connect(
            os.path.join(current_app.instance_path, "site.db"))
        g.site_db.execute(
            "CREATE TABLE IF NOT EXISTS settings "
            "(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    return g.site_db


def get_setting(key, default=None):
    row = get_db().execute(
        "SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(key, value):
    db = get_db()
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, value))
    db.commit()


def delete_setting(key):
    db = get_db()
    db.execute("DELETE FROM settings WHERE key=?", (key,))
    db.commit()


def load_company(defaults):
    company = dict(defaults)
    for key, *_ in COMPANY_FIELDS:
        val = get_setting("company." + key)
        if val:
            company[key] = val
    digits = re.sub(r"\D", "", company["phone"])
    if digits:
        company["phone_tel"] = "+" + (digits if len(digits) > 10 else "1" + digits)
    return company


def paragraphs(text):
    return [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]


def load_content():
    c = {}
    name = get_setting("company.name") or "May Crew Contracting"
    for key, _l, kind, _h in CONTENT_FIELDS + PAYMENT_FIELDS:
        val = get_setting("content." + key)
        if val is None:
            val = DEFAULT_CONTENT[key].replace("{name}", name)
        c[key] = val
    c["about_who_paragraphs"] = paragraphs(c["about_who"])
    c["about_story_paragraphs"] = paragraphs(c["about_story"])
    c["payment_method_list"] = [
        m.strip() for m in c["payment_methods"].splitlines() if m.strip()]
    url = c["payment_online_url"].strip()
    c["payment_online_url"] = url if urlsplit(url).scheme in (
        "http", "https") else ""
    return c


# ---------- security ----------
def init_admin(app):
    os.makedirs(app.instance_path, exist_ok=True)
    key_file = os.path.join(app.instance_path, "secret_key")
    secret = os.environ.get("SECRET_KEY")
    if not secret:
        if not os.path.exists(key_file):
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(32))
        with open(key_file) as f:
            secret = f.read().strip()
    app.config["SECRET_KEY"] = secret
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["PERMANENT_SESSION_LIFETIME"] = 8 * 3600

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("site_db", None)
        if db:
            db.close()

    @app.after_request
    def no_cache_admin(resp):
        if request.path.startswith("/admin"):
            resp.headers["Cache-Control"] = "private, no-store"
        return resp

    @app.cli.command("set-admin-password")
    def set_admin_password():
        """Set or reset the admin password."""
        pw = click.prompt("New admin password", hide_input=True,
                          confirmation_prompt=True)
        if len(pw) < 8:
            raise click.ClickException("Use at least 8 characters.")
        set_setting("admin_password_hash", generate_password_hash(pw))
        click.echo("Admin password saved.")


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


def check_csrf():
    sent = request.form.get("csrf", "")
    if not hmac.compare_digest(sent, session.get("csrf", "")):
        flash("That page expired. Please try again.", "warning")
        abort(redirect(request.url))


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not session.get("admin"):
            return redirect(url_for("admin.login"))
        return view(*a, **kw)
    return wrapped


_failures = {}  # ip -> list of timestamps


def _throttled(ip):
    now = time.time()
    recent = [t for t in _failures.get(ip, []) if now - t < 900]
    _failures[ip] = recent
    return len(recent) >= 5


@admin_bp.app_context_processor
def inject_csrf():
    return {"csrf_token": csrf_token}


# ---------- routes ----------
@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    pw_hash = get_setting("admin_password_hash")
    if not pw_hash:
        return redirect(url_for("admin.setup"))
    if request.method == "POST":
        check_csrf()
        ip = request.remote_addr or "?"
        if _throttled(ip):
            flash("Too many attempts. Try again in 15 minutes.", "danger")
        elif check_password_hash(pw_hash, request.form.get("password", "")):
            session.clear()
            session["admin"] = True
            session.permanent = True
            return redirect(url_for("admin.dashboard"))
        else:
            _failures.setdefault(ip, []).append(time.time())
            flash("Incorrect password.", "danger")
    return render_template("admin/login.html")


@admin_bp.route("/setup", methods=["GET", "POST"])
def setup():
    """First-time password creation, only from the same computer."""
    if get_setting("admin_password_hash"):
        return redirect(url_for("admin.login"))
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403, "Run `flask --app app set-admin-password` on the server.")
    if request.method == "POST":
        check_csrf()
        pw = request.form.get("password", "")
        if len(pw) < 8:
            flash("Use at least 8 characters.", "danger")
        elif pw != request.form.get("confirm", ""):
            flash("Passwords don't match.", "danger")
        else:
            set_setting("admin_password_hash", generate_password_hash(pw))
            session.clear()
            session["admin"] = True
            return redirect(url_for("admin.dashboard"))
    return render_template("admin/setup.html")


@admin_bp.route("/logout", methods=["POST"])
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("home"))


def _save_fields(fields, prefix):
    for key, label, kind, _h in fields:
        val = request.form.get(key, "").replace("\r\n", "\n").strip()
        if len(val) > MAX_LEN[kind]:
            flash(f"{label} is too long.", "danger")
            return False
        if kind == "line":
            val = " ".join(val.split())
        if prefix == "company." and not val:
            delete_setting(prefix + key)  # blank = back to default
        else:
            set_setting(prefix + key, val)
    return True


@admin_bp.route("/", methods=["GET", "POST"])
@login_required
def dashboard():
    if request.method == "POST":
        check_csrf()
        ok = _save_fields(COMPANY_FIELDS, "company.")
        ok = ok and _save_fields(CONTENT_FIELDS, "content.")
        ok = ok and _save_fields(PAYMENT_FIELDS, "content.")
        if ok:
            flash("Saved. Your changes are live.", "success")
            return redirect(url_for("admin.dashboard"))
    values = {}
    company = load_company(current_app.config["COMPANY_DEFAULTS"])
    for key, *_ in COMPANY_FIELDS:
        values[key] = company[key]
    content = load_content()
    for key, *_ in CONTENT_FIELDS + PAYMENT_FIELDS:
        values[key] = content[key]
    if request.method == "POST":
        values.update({k: request.form.get(k, "") for k, *_ in ALL_FIELDS})
    return render_template(
        "admin/dashboard.html", values=values,
        sections=[("Business info", COMPANY_FIELDS),
                  ("About page text", CONTENT_FIELDS),
                  ("Payment information", PAYMENT_FIELDS)])


@admin_bp.route("/password", methods=["GET", "POST"])
@login_required
def password():
    if request.method == "POST":
        check_csrf()
        new = request.form.get("new", "")
        if not check_password_hash(get_setting("admin_password_hash"),
                                   request.form.get("current", "")):
            flash("Current password is wrong.", "danger")
        elif len(new) < 8:
            flash("Use at least 8 characters.", "danger")
        elif new != request.form.get("confirm", ""):
            flash("Passwords don't match.", "danger")
        else:
            set_setting("admin_password_hash", generate_password_hash(new))
            flash("Password changed.", "success")
            return redirect(url_for("admin.dashboard"))
    return render_template("admin/password.html")
