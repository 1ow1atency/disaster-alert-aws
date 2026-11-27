"""
Cloud-Based Disaster Alert & Resource Management System
Main Flask application: public pages, login, health check and setup commands.
Admin pages are in admin.py.

Run locally:   flask --app app init-db      (once: creates tables + admin user)
               flask --app app seed-demo    (optional: sample data)
               flask --app app run --debug
On EC2:        gunicorn runs "app:app"  (see deploy/)
"""
import logging
import os
from datetime import datetime, timedelta, timezone

import click
from dotenv import load_dotenv

load_dotenv()  # read .env when running locally (does nothing if there is no .env)

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from sqlalchemy import func, text

from aws_lambda.lambda_function import (INCIDENT_TYPES, SEVERITIES,
                                        compute_priority, validate)
from aws_services import (allowed_image, image_url, invoke_incident_processor,
                          save_image, server_identity)
from config import Config
from models import HelpRequest, Incident, Shelter, User, Volunteer, db
from security import check_csrf, csrf_token, load_current_user

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("disaster-app")

IST = timezone(timedelta(hours=5, minutes=30))
SEVERITY_ORDER = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
EMERGENCY_NUMBERS = [("112", "All emergencies"), ("1078", "NDMA disaster helpline"),
                     ("101", "Fire"), ("108", "Ambulance")]

# Image files start with these bytes - a cheap check that an upload really is an image
IMAGE_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"RIFF")


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)

    from admin import admin_bp
    app.register_blueprint(admin_bp)

    @app.before_request
    def before():
        load_current_user()
        check_csrf()

    @app.context_processor
    def inject_globals():
        return {
            "csrf_token": csrf_token,
            "current_user": g.get("user"),
            "server_id": server_identity(),
            "emergency_numbers": EMERGENCY_NUMBERS,
            "image_url": image_url,
        }

    @app.template_filter("ist")
    def ist(dt, fmt="%d %b %Y, %I:%M %p"):
        if not dt:
            return ""
        return dt.replace(tzinfo=timezone.utc).astimezone(IST).strftime(fmt)

    @app.template_filter("ago")
    def ago(dt):
        if not dt:
            return ""
        secs = (datetime.now(timezone.utc).replace(tzinfo=None) - dt).total_seconds()
        if secs < 60:
            return "just now"
        if secs < 3600:
            return f"{int(secs // 60)} min ago"
        if secs < 86400:
            return f"{int(secs // 3600)} h ago"
        return f"{int(secs // 86400)} d ago"

    @app.template_filter("slug")
    def slug(value):
        return str(value or "").lower().replace(" ", "-").replace("/", "").replace("&", "and")

    register_public_routes(app)
    register_cli(app)
    register_errors(app)
    return app


# ------------------------------------------------------------- helpers -----
def to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def looks_like_image(file_storage):
    head = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    return head.startswith(IMAGE_SIGNATURES)


def iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def store_incident_locally(data, processed_by):
    score, label = compute_priority(data["incident_type"], data["severity"],
                                    data["people_affected"])
    incident = Incident(**data, priority_score=score, priority_label=label,
                        status="New", processed_by=processed_by)
    db.session.add(incident)
    db.session.commit()
    return {"ok": True, "incident_id": incident.id,
            "priority_score": score, "priority_label": label}


# --------------------------------------------------------- public pages ----
def register_public_routes(app):

    @app.route("/")
    def home():
        active = (Incident.query.filter(Incident.status != "Resolved")
                  .order_by(Incident.created_at.desc()).limit(200).all())
        shelters = Shelter.query.filter(Shelter.status != "Closed").all()
        stats = {
            "active": len(active),
            "critical": sum(1 for i in active if i.severity == "Critical"),
            "open_shelters": sum(1 for s in shelters if s.status == "Open"),
            "free_beds": sum(s.free_beds for s in shelters if s.status == "Open"),
        }
        map_incidents = [
            {"lat": i.latitude, "lng": i.longitude, "type": i.incident_type,
             "severity": i.severity, "place": i.location_text or "",
             "when": iso(i.created_at)} for i in active]
        map_shelters = [
            {"lat": s.latitude, "lng": s.longitude, "name": s.name, "free": s.free_beds,
             "status": s.status} for s in shelters if s.latitude and s.longitude]
        return render_template("index.html", stats=stats, incidents=active[:6],
                               map_incidents=map_incidents, map_shelters=map_shelters)

    @app.route("/report", methods=["GET", "POST"])
    def report():
        form = request.form
        if request.method == "POST":
            payload = {
                "incident_type": form.get("incident_type"),
                "severity": form.get("severity"),
                "description": form.get("description", ""),
                "latitude": form.get("latitude"),
                "longitude": form.get("longitude"),
                "location_text": form.get("location_text", "").strip(),
                "people_affected": to_int(form.get("people_affected")),
                "reporter_name": form.get("reporter_name", "").strip(),
                "reporter_phone": form.get("reporter_phone", "").strip(),
            }
            photo = request.files.get("photo")
            error = None
            try:
                validate(payload)  # same checks the Lambda function runs
            except ValueError as err:
                error = {"latitude and longitude are required numbers":
                         "Pick the location on the map, or tap 'Use my location'.",
                         "Description is too short":
                         "Describe what is happening in a few words."}.get(str(err), str(err))
            if not error and photo and photo.filename:
                if not allowed_image(photo.filename) or not looks_like_image(photo):
                    error = "The photo must be a JPG, PNG, WEBP or GIF image."
            if error:
                flash(error, "danger")
                return render_template("report.html", types=INCIDENT_TYPES,
                                       severities=SEVERITIES, form=form), 400

            if photo and photo.filename:
                try:
                    payload["image_key"] = save_image(photo)
                except Exception:  # noqa: BLE001
                    log.exception("Photo upload failed")
                    flash("The photo could not be uploaded, but your report was saved.", "warning")

            result = None
            if app.config["LAMBDA_FUNCTION_NAME"]:
                try:
                    result = invoke_incident_processor(payload)
                    if not result.get("ok"):
                        flash(result.get("error", "The report was rejected."), "danger")
                        return render_template("report.html", types=INCIDENT_TYPES,
                                               severities=SEVERITIES, form=form), 400
                except Exception:  # noqa: BLE001
                    # Never lose a report: if Lambda is down, save it directly.
                    log.exception("Lambda failed - saving report directly")
                    result = None
                    processed_by = "app-fallback"
            else:
                processed_by = "local"
            if result is None:
                result = store_incident_locally(validate(payload), processed_by)

            session["last_report"] = result
            return redirect(url_for("submitted", kind="incident"))

        return render_template("report.html", types=INCIDENT_TYPES,
                               severities=SEVERITIES, form={})

    @app.route("/help", methods=["GET", "POST"])
    def help_request():
        form = request.form
        if request.method == "POST":
            name = form.get("name", "").strip()
            phone = form.get("phone", "").strip()
            need = form.get("need_type")
            urgency = form.get("urgency")
            lat, lng = to_float(form.get("latitude")), to_float(form.get("longitude"))
            location_text = form.get("location_text", "").strip()
            error = None
            if not name or not phone:
                error = "Enter your name and a phone number we can call."
            elif need not in HelpRequest.NEEDS or urgency not in HelpRequest.URGENCY:
                error = "Choose what you need and how urgent it is."
            elif lat is None and not location_text:
                error = "Pick your location on the map or type your address."
            if error:
                flash(error, "danger")
                return render_template("help.html", needs=HelpRequest.NEEDS,
                                       urgencies=HelpRequest.URGENCY, form=form), 400
            hr = HelpRequest(name=name[:120], phone=phone[:30], need_type=need,
                             urgency=urgency,
                             people_count=max(1, to_int(form.get("people_count"), 1)),
                             description=form.get("description", "")[:2000],
                             latitude=lat, longitude=lng, location_text=location_text[:255])
            db.session.add(hr)
            db.session.commit()
            session["last_help"] = hr.id
            return redirect(url_for("submitted", kind="help"))
        return render_template("help.html", needs=HelpRequest.NEEDS,
                               urgencies=HelpRequest.URGENCY, form={})

    @app.route("/volunteer", methods=["GET", "POST"])
    def volunteer_signup():
        form = request.form
        if request.method == "POST":
            name, phone = form.get("name", "").strip(), form.get("phone", "").strip()
            if not name or not phone:
                flash("Enter your name and phone number.", "danger")
                return render_template("volunteer.html", form=form), 400
            db.session.add(Volunteer(
                name=name[:120], phone=phone[:30], email=form.get("email", "")[:160],
                skills=", ".join(request.form.getlist("skills"))[:255],
                area=form.get("area", "")[:160], availability="Available"))
            db.session.commit()
            return redirect(url_for("submitted", kind="volunteer"))
        return render_template("volunteer.html", form={})

    @app.route("/shelters")
    def shelters():
        rows = (Shelter.query.filter(Shelter.status != "Closed")
                .order_by(Shelter.status, Shelter.name).all())
        pins = [{"lat": s.latitude, "lng": s.longitude, "name": s.name, "free": s.free_beds,
                 "status": s.status} for s in rows if s.latitude and s.longitude]
        return render_template("shelters.html", shelters=rows, pins=pins)

    @app.route("/submitted/<kind>")
    def submitted(kind):
        if kind not in ("incident", "help", "volunteer"):
            abort(404)
        return render_template("submitted.html", kind=kind,
                               report=session.get("last_report"),
                               help_id=session.get("last_help"))

    # ------------------------------------------------------------ auth ----
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = User.query.filter(func.lower(User.email) == email).first()
            if user and user.check_password(request.form.get("password", "")):
                session.clear()
                session["user_id"] = user.id
                nxt = request.args.get("next", "")
                if not nxt.startswith("/") or nxt.startswith("//"):
                    nxt = url_for("admin.dashboard")
                return redirect(nxt)
            flash("That email and password don't match an account.", "danger")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("You have signed out.", "info")
        return redirect(url_for("home"))

    # ------------------------------------------- health (load balancer) ---
    @app.route("/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        # Always 200 while the web server is alive, so Auto Scaling does not
        # replace healthy servers just because the database is stopped.
        return jsonify(status="ok", database="ok" if db_ok else "unreachable",
                       server=server_identity())


# ------------------------------------------------------- CLI commands ------
def register_cli(app):

    @app.cli.command("init-db")
    def init_db():
        """Create all tables and the first admin account (safe to run again)."""
        if os.getenv("DB_HOST"):
            # Create the MySQL database itself if 'Initial database name' was
            # left empty when the RDS instance was created.
            import pymysql
            conn = pymysql.connect(host=os.getenv("DB_HOST"), user=os.getenv("DB_USER", "admin"),
                                   password=os.getenv("DB_PASSWORD", ""),
                                   port=int(os.getenv("DB_PORT", "3306")), connect_timeout=10)
            with conn.cursor() as cur:
                name = os.getenv("DB_NAME", "disasterdb").replace("`", "")
                cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` "
                            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            conn.close()
        db.create_all()
        if User.query.count() == 0:
            email = os.getenv("ADMIN_EMAIL", "admin@disaster.local")
            password = os.getenv("ADMIN_PASSWORD", "ChangeMe@123")
            admin = User(name="System Admin", email=email.lower(), role="admin")
            admin.set_password(password)
            db.session.add(admin)
            try:
                db.session.commit()
                click.echo(f"Created admin account: {email}")
            except Exception:  # another server created it at the same moment
                db.session.rollback()
        click.echo("Database ready.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add sample incidents, shelters, volunteers and resources for demos."""
        from seed_data import seed
        click.echo(seed())


def register_errors(app):
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def handle_error(err):
        messages = {
            400: ("Request not accepted", getattr(err, "description", "")),
            403: ("You don't have access to this page",
                  "Ask an admin to change your role if you need it."),
            404: ("Page not found", "The link may be old. Go back to the home page."),
            413: ("That photo is too large", "Choose a photo under 5 MB."),
        }
        title, detail = messages.get(err.code, ("Something went wrong", ""))
        return render_template("error.html", code=err.code, title=title, detail=detail), err.code


app = create_app()
