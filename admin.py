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
        g.site_db.execute(
            "CREATE TABLE IF NOT EXISTS team_members ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
            "role TEXT NOT NULL DEFAULT '', bio TEXT NOT NULL DEFAULT '', "
            "photo TEXT, position INTEGER NOT NULL DEFAULT 0)")
        g.site_db.execute(
            "CREATE TABLE IF NOT EXISTS services ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
            "short_name TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL "
            "DEFAULT 'bi-tools', description TEXT NOT NULL DEFAULT '', "
            "photo TEXT, position INTEGER NOT NULL DEFAULT 0)")
        g.site_db.execute(
            "CREATE TABLE IF NOT EXISTS testimonials ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, author TEXT NOT NULL, "
            "quote TEXT NOT NULL, rating INTEGER NOT NULL DEFAULT 5, "
            "featured INTEGER NOT NULL DEFAULT 0, "
            "position INTEGER NOT NULL DEFAULT 0)")
        _seed_team(g.site_db)
        _seed_services(g.site_db)
        _seed_testimonials(g.site_db)
    return g.site_db


SEED_TEAM = [
    ("Josh May", "Founder", "josh.jpeg",
     "Josh has been around so long that he remembers when houses came with "
     "assembly instructions written on stone tablets. As the founder of May "
     "Crew Contracting, he leads every project from start to finish with "
     "centuries of experience, questionable dad jokes and an uncanny ability "
     "to find something that he must blame on his dementia. If it can be "
     "built or dramatically sighed at, Josh is your guy."),
    ("Breanna", "Worst Gamer Alive (Office Manager)", "breanna.jpeg",
     "Breanna may be the shortest human alive, but don't let that fool you. "
     "She runs this joint with the organizational skills of a NASA launch "
     "director and the patience of a kindergarten teacher on a field trip. "
     "She's the friendly voice you hear on the phone, the mastermind keeping "
     "our projects on track and living proof that you can be terrible at "
     "video games and still carry the team. Please don't ask her to play "
     "Mario Kart. We have a reputation to protect."),
]


def _seed_team(db):
    """Copy the original hard-coded team into the DB the first time only."""
    if db.execute("SELECT 1 FROM settings WHERE key='team_seeded'").fetchone():
        return
    for i, (name, role, photo, bio) in enumerate(SEED_TEAM):
        db.execute("INSERT INTO team_members(name,role,bio,photo,position) "
                   "VALUES(?,?,?,?,?)", (name, role, bio, "static:" + photo, i))
    db.execute("INSERT INTO settings(key,value) VALUES('team_seeded','1')")
    db.commit()


ICONS = [("bi-house-gear", "House"), ("bi-tools", "Tools"),
         ("bi-bricks", "Bricks"), ("bi-brush", "Paint brush"),
         ("bi-wrench-adjustable", "Wrench"), ("bi-hammer", "Hammer"),
         ("bi-lightning-charge", "Electrical"), ("bi-droplet", "Plumbing"),
         ("bi-tree", "Outdoor"), ("bi-door-open", "Doors"),
         ("bi-window", "Windows"), ("bi-grid-3x3", "Flooring"),
         ("bi-thermometer-half", "Heating/cooling"), ("bi-trash", "Cleanup")]
ICON_VALUES = {i for i, _ in ICONS}

SEED_SERVICES = [
    ("Home Construction", "Construction", "bi-house-gear",
     "From ground-up builds to major additions, we bring your vision to life "
     "with quality craftsmanship and attention to detail every step of the "
     "way."),
    ("Repairs", "Repairs", "bi-tools",
     "Whether it's storm damage, wear and tear, or an unexpected issue, we "
     "handle repairs quickly and correctly so your home stays safe and "
     "sound."),
    ("Drywall Installation & Finishing", "Drywall", "bi-bricks",
     "Clean, smooth, professional-grade drywall work — from full "
     "installations to seamless patch-and-finish repairs."),
    ("Painting", "Painting", "bi-brush",
     "Interior and exterior painting done right — with careful prep, clean "
     "lines, and daily cleanup so your space stays livable throughout the "
     "job."),
    ("Handyman Jobs", "Handyman", "bi-wrench-adjustable",
     "No job too small — from fixing a squeaky door to tackling your to-do "
     "list, we're happy to help keep your home running smoothly."),
]

SEED_TESTIMONIALS = [
    ("Brenda Adams",
     "May Crew came out and painted five rooms at my home in Grand Haven. "
     "They were very professional, timely and at a reasonable price. They "
     "cleaned up every day before leaving and kept me informed on what was "
     "going on. I found out they also do handyman jobs. I will be calling "
     "them back for all of those!", 1),
    ("Noelle Davis", "Very professional and fun to work with!", 0),
    ("Lillian Overton",
     "I would recommend May Crew Contracting to anyone. From the first phone "
     "call to the follow up phone call after the work was completed, they "
     "were very professional. Love the fact that this is a family business. "
     "Very understanding of what we wanted done, moved and replaced all the "
     "furniture in each room. They continued working until everything was "
     "completed then did a walk through with us before leaving to make sure "
     "we were OK with the job.", 0),
]


def _seed_services(db):
    if db.execute("SELECT 1 FROM settings WHERE key='services_seeded'").fetchone():
        return
    for i, (title, short, icon, desc) in enumerate(SEED_SERVICES):
        db.execute("INSERT INTO services(title,short_name,icon,description,"
                   "position) VALUES(?,?,?,?,?)", (title, short, icon, desc, i))
    db.execute("INSERT INTO settings(key,value) VALUES('services_seeded','1')")
    db.commit()


def _seed_testimonials(db):
    if db.execute("SELECT 1 FROM settings WHERE key='testimonials_seeded'").fetchone():
        return
    for i, (author, quote, featured) in enumerate(SEED_TESTIMONIALS):
        db.execute("INSERT INTO testimonials(author,quote,featured,position) "
                   "VALUES(?,?,?,?)", (author, quote, featured, i))
    db.execute("INSERT INTO settings(key,value) VALUES('testimonials_seeded','1')")
    db.commit()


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


def photo_url(photo, kind="team"):
    if not photo:
        return None
    if photo.startswith("static:"):
        return url_for("static", filename="img/team/" + photo[7:])
    return url_for("static", filename=f"uploads/{kind}/" + photo)


def team_list():
    rows = get_db().execute(
        "SELECT id,name,role,bio,photo FROM team_members "
        "ORDER BY position, id").fetchall()
    return [{"id": r[0], "name": r[1], "role": r[2], "bio": r[3],
             "photo": r[4], "photo_url": photo_url(r[4]),
             "initial": (r[1][:1] or "?").upper()} for r in rows]


def services_list():
    rows = get_db().execute(
        "SELECT id,title,short_name,icon,description,photo FROM services "
        "ORDER BY position, id").fetchall()
    return [{"id": r[0], "title": r[1], "short_name": r[2] or r[1],
             "icon": r[3], "description": r[4], "photo": r[5],
             "photo_url": photo_url(r[5], "services")} for r in rows]


def testimonials_list():
    rows = get_db().execute(
        "SELECT id,author,quote,rating,featured FROM testimonials "
        "ORDER BY position, id").fetchall()
    return [{"id": r[0], "author": r[1], "quote": r[2], "rating": r[3],
             "featured": bool(r[4])} for r in rows]


def load_content():
    c = {}
    name = get_setting("company.name") or "May Crew Contracting"
    for key, _l, kind, _h in CONTENT_FIELDS + PAYMENT_FIELDS:
        val = get_setting("content." + key)
        if val is None:
            val = DEFAULT_CONTENT[key].replace("{name}", name)
        c[key] = val
    c["team"] = team_list()
    c["services"] = services_list()
    c["testimonials"] = testimonials_list()
    feat = [t for t in c["testimonials"] if t["featured"]]
    c["featured_testimonial"] = (feat or c["testimonials"] or [None])[0]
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
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get(
        "SESSION_COOKIE_SECURE") == "1"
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
    proxied = "X-Forwarded-For" in request.headers
    if proxied or request.remote_addr not in ("127.0.0.1", "::1"):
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


# ---------- team members ----------
IMAGE_TYPES = {b"\xff\xd8\xff": "jpg", b"\x89PNG\r\n\x1a\n": "png"}
MAX_PHOTO = 5 * 1024 * 1024


def _image_ext(data):
    for magic, ext in IMAGE_TYPES.items():
        if data.startswith(magic):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _upload_dir(kind="team"):
    path = os.path.join(current_app.static_folder, "uploads", kind)
    os.makedirs(path, exist_ok=True)
    return path


def _remove_photo(photo, kind="team"):
    if photo and not photo.startswith("static:"):
        try:
            os.remove(os.path.join(_upload_dir(kind), os.path.basename(photo)))
        except OSError:
            pass


def _save_photo(file, kind="team"):
    """Return (filename, error). filename None means no new photo."""
    if not file or not file.filename:
        return None, None
    data = file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        return None, "Photo must be under 5 MB."
    ext = _image_ext(data)
    if not ext:
        return None, "Photo must be a JPG, PNG or WebP image."
    name = secrets.token_hex(12) + "." + ext
    with open(os.path.join(_upload_dir(kind), name), "wb") as f:
        f.write(data)
    return name, None


@admin_bp.route("/team", methods=["GET"])
@login_required
def team():
    return render_template("admin/team.html", members=team_list())


@admin_bp.route("/team/save", methods=["POST"])
@login_required
def team_save():
    check_csrf()
    db = get_db()
    member_id = request.form.get("id", type=int)
    name = " ".join(request.form.get("name", "").split())[:100]
    role = " ".join(request.form.get("role", "").split())[:150]
    bio = request.form.get("bio", "").replace("\r\n", "\n").strip()[:2000]
    position = request.form.get("position", type=int, default=0)
    if not name:
        flash("A team member needs a name.", "danger")
        return redirect(url_for("admin.team"))
    row = None
    if member_id:
        row = db.execute("SELECT photo FROM team_members WHERE id=?",
                         (member_id,)).fetchone()
        if not row:
            abort(404)
    photo, err = _save_photo(request.files.get("photo"))
    if err:
        flash(err, "danger")
        return redirect(url_for("admin.team"))
    if member_id:
        if photo:
            _remove_photo(row[0])
            db.execute("UPDATE team_members SET photo=? WHERE id=?",
                       (photo, member_id))
        db.execute("UPDATE team_members SET name=?,role=?,bio=?,position=? "
                   "WHERE id=?", (name, role, bio, position, member_id))
    else:
        count = db.execute("SELECT COUNT(*) FROM team_members").fetchone()[0]
        if count >= 30:
            flash("Team is limited to 30 members.", "danger")
            return redirect(url_for("admin.team"))
        db.execute("INSERT INTO team_members(name,role,bio,photo,position) "
                   "VALUES(?,?,?,?,?)", (name, role, bio, photo, position))
    db.commit()
    flash(f"Saved {name}.", "success")
    return redirect(url_for("admin.team"))


@admin_bp.route("/team/<int:member_id>/remove-photo", methods=["POST"])
@login_required
def team_remove_photo(member_id):
    check_csrf()
    db = get_db()
    row = db.execute("SELECT photo FROM team_members WHERE id=?",
                     (member_id,)).fetchone()
    if not row:
        abort(404)
    _remove_photo(row[0])
    db.execute("UPDATE team_members SET photo=NULL WHERE id=?", (member_id,))
    db.commit()
    flash("Photo removed.", "success")
    return redirect(url_for("admin.team"))


@admin_bp.route("/team/<int:member_id>/delete", methods=["POST"])
@login_required
def team_delete(member_id):
    check_csrf()
    db = get_db()
    row = db.execute("SELECT photo FROM team_members WHERE id=?",
                     (member_id,)).fetchone()
    if not row:
        abort(404)
    _remove_photo(row[0])
    db.execute("DELETE FROM team_members WHERE id=?", (member_id,))
    db.commit()
    flash("Team member removed.", "success")
    return redirect(url_for("admin.team"))


# ---------- services ----------
def _clean(field, limit):
    return " ".join(request.form.get(field, "").split())[:limit]


@admin_bp.route("/services")
@login_required
def services():
    return render_template("admin/services.html", items=services_list(),
                           icons=ICONS)


@admin_bp.route("/services/save", methods=["POST"])
@login_required
def service_save():
    check_csrf()
    db = get_db()
    item_id = request.form.get("id", type=int)
    title = _clean("title", 120)
    short = _clean("short_name", 40)
    icon = request.form.get("icon", "")
    icon = icon if icon in ICON_VALUES else "bi-tools"
    desc = request.form.get("description", "").replace("\r\n", "\n").strip()[:2000]
    position = request.form.get("position", type=int, default=0)
    if not title:
        flash("A service needs a title.", "danger")
        return redirect(url_for("admin.services"))
    row = None
    if item_id:
        row = db.execute("SELECT photo FROM services WHERE id=?",
                         (item_id,)).fetchone()
        if not row:
            abort(404)
    elif db.execute("SELECT COUNT(*) FROM services").fetchone()[0] >= 30:
        flash("Services are limited to 30.", "danger")
        return redirect(url_for("admin.services"))
    photo, err = _save_photo(request.files.get("photo"), "services")
    if err:
        flash(err, "danger")
        return redirect(url_for("admin.services"))
    if item_id:
        if photo:
            _remove_photo(row[0], "services")
            db.execute("UPDATE services SET photo=? WHERE id=?",
                       (photo, item_id))
        db.execute("UPDATE services SET title=?,short_name=?,icon=?,"
                   "description=?,position=? WHERE id=?",
                   (title, short, icon, desc, position, item_id))
    else:
        db.execute("INSERT INTO services(title,short_name,icon,description,"
                   "photo,position) VALUES(?,?,?,?,?,?)",
                   (title, short, icon, desc, photo, position))
    db.commit()
    flash(f"Saved {title}.", "success")
    return redirect(url_for("admin.services"))


@admin_bp.route("/services/<int:item_id>/remove-photo", methods=["POST"])
@login_required
def service_remove_photo(item_id):
    check_csrf()
    db = get_db()
    row = db.execute("SELECT photo FROM services WHERE id=?",
                     (item_id,)).fetchone()
    if not row:
        abort(404)
    _remove_photo(row[0], "services")
    db.execute("UPDATE services SET photo=NULL WHERE id=?", (item_id,))
    db.commit()
    flash("Photo removed.", "success")
    return redirect(url_for("admin.services"))


@admin_bp.route("/services/<int:item_id>/delete", methods=["POST"])
@login_required
def service_delete(item_id):
    check_csrf()
    db = get_db()
    row = db.execute("SELECT photo FROM services WHERE id=?",
                     (item_id,)).fetchone()
    if not row:
        abort(404)
    _remove_photo(row[0], "services")
    db.execute("DELETE FROM services WHERE id=?", (item_id,))
    db.commit()
    flash("Service removed.", "success")
    return redirect(url_for("admin.services"))


# ---------- testimonials ----------
@admin_bp.route("/testimonials")
@login_required
def testimonials():
    return render_template("admin/testimonials.html",
                           items=testimonials_list())


@admin_bp.route("/testimonials/save", methods=["POST"])
@login_required
def testimonial_save():
    check_csrf()
    db = get_db()
    item_id = request.form.get("id", type=int)
    author = _clean("author", 100)
    quote = request.form.get("quote", "").replace("\r\n", "\n").strip()[:3000]
    rating = min(5, max(1, request.form.get("rating", type=int, default=5)))
    featured = 1 if request.form.get("featured") else 0
    position = request.form.get("position", type=int, default=0)
    if not author or not quote:
        flash("A testimonial needs a name and a quote.", "danger")
        return redirect(url_for("admin.testimonials"))
    if item_id:
        if not db.execute("SELECT 1 FROM testimonials WHERE id=?",
                          (item_id,)).fetchone():
            abort(404)
        db.execute("UPDATE testimonials SET author=?,quote=?,rating=?,"
                   "featured=?,position=? WHERE id=?",
                   (author, quote, rating, featured, position, item_id))
    else:
        if db.execute("SELECT COUNT(*) FROM testimonials").fetchone()[0] >= 100:
            flash("Testimonials are limited to 100.", "danger")
            return redirect(url_for("admin.testimonials"))
        db.execute("INSERT INTO testimonials(author,quote,rating,featured,"
                   "position) VALUES(?,?,?,?,?)",
                   (author, quote, rating, featured, position))
    db.commit()
    flash(f"Saved testimonial from {author}.", "success")
    return redirect(url_for("admin.testimonials"))


@admin_bp.route("/testimonials/<int:item_id>/delete", methods=["POST"])
@login_required
def testimonial_delete(item_id):
    check_csrf()
    db = get_db()
    db.execute("DELETE FROM testimonials WHERE id=?", (item_id,))
    db.commit()
    flash("Testimonial removed.", "success")
    return redirect(url_for("admin.testimonials"))
