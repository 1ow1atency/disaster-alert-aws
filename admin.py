"""
Admin side: dashboard, incidents, help requests, shelters, volunteers,
resources and staff accounts. Every page needs a login (see security.py).
Shelters, volunteers and resources share one generic add/edit/list screen
driven by the ENTITIES settings below, to keep the code short.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)
from sqlalchemy import or_

from aws_lambda.lambda_function import INCIDENT_TYPES, SEVERITIES
from aws_services import server_identity
from models import HelpRequest, Incident, Resource, Shelter, User, Volunteer, db
from security import ROLES, login_required, role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
STAFF = ("admin", "responder")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


# --------------------------------------------------------------- dashboard -
@admin_bp.route("/")
@login_required
def dashboard():
    return render_template("admin/dashboard.html",
                           refresh=current_app.config["DASHBOARD_REFRESH_SECONDS"])


@admin_bp.route("/api/dashboard")
@login_required
def dashboard_data():
    """JSON the dashboard polls every few seconds (near real-time updates)."""
    active = Incident.query.filter(Incident.status != "Resolved").all()
    shelters = Shelter.query.filter(Shelter.status != "Closed").all()
    volunteers = Volunteer.query.all()
    resources = Resource.query.all()
    pending_help = (HelpRequest.query.filter_by(status="Pending")
                    .order_by(HelpRequest.created_at.desc()).all())

    capacity = sum(s.capacity or 0 for s in shelters)
    occupied = sum(s.occupancy or 0 for s in shelters)

    by_type = Counter(i.incident_type for i in active)
    by_sev = Counter(i.severity for i in active)

    # Reports per hour over the last 24 hours
    now = _now().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=23)
    recent = Incident.query.filter(Incident.created_at >= start).all()
    hourly = Counter(i.created_at.replace(minute=0, second=0, microsecond=0) for i in recent)
    timeline = [{"hour": _iso(start + timedelta(hours=h)),
                 "count": hourly.get(start + timedelta(hours=h), 0)} for h in range(24)]

    queue = sorted(active, key=lambda i: (-(i.priority_score or 0), i.created_at))[:8]

    def incident_json(i):
        return {"id": i.id, "type": i.incident_type, "severity": i.severity,
                "status": i.status, "priority": i.priority_label, "score": i.priority_score,
                "lat": i.latitude, "lng": i.longitude, "place": i.location_text or "",
                "people": i.people_affected or 0, "when": _iso(i.created_at),
                "url": url_for("admin.incident_detail", incident_id=i.id)}

    return jsonify(
        kpis={
            "open_incidents": len(active),
            "critical_open": by_sev.get("Critical", 0),
            "new_unreviewed": sum(1 for i in active if i.status == "New"),
            "pending_help": len(pending_help),
            "occupancy_pct": round(100 * occupied / capacity) if capacity else 0,
            "free_beds": max(0, capacity - occupied),
            "available_volunteers": sum(1 for v in volunteers if v.availability == "Available"),
            "deployed_volunteers": sum(1 for v in volunteers if v.availability == "Deployed"),
            "low_stock": sum(1 for r in resources if r.is_low),
        },
        by_type=[{"label": t, "count": by_type.get(t, 0)} for t in INCIDENT_TYPES
                 if by_type.get(t, 0)],
        by_severity=[{"label": s, "count": by_sev.get(s, 0)} for s in reversed(SEVERITIES)],
        timeline=timeline,
        incidents=[incident_json(i) for i in active],
        queue=[incident_json(i) for i in queue],
        help=[{"id": h.id, "need": h.need_type, "urgency": h.urgency, "people": h.people_count,
               "place": h.location_text or "", "when": _iso(h.created_at)}
              for h in pending_help[:6]],
        low_stock=[{"name": r.name, "quantity": r.quantity, "unit": r.unit,
                    "min": r.min_quantity, "location": r.location or ""}
                   for r in resources if r.is_low][:6],
        server=server_identity(),
        generated_at=_iso(_now()),
    )


# --------------------------------------------------------------- incidents -
@admin_bp.route("/incidents")
@login_required
def incidents():
    q = Incident.query
    f = {k: request.args.get(k, "") for k in ("status", "severity", "type", "search")}
    if f["status"] == "active":
        q = q.filter(Incident.status != "Resolved")
    elif f["status"]:
        q = q.filter_by(status=f["status"])
    if f["severity"]:
        q = q.filter_by(severity=f["severity"])
    if f["type"]:
        q = q.filter_by(incident_type=f["type"])
    if f["search"]:
        like = f"%{f['search']}%"
        q = q.filter(or_(Incident.description.ilike(like), Incident.location_text.ilike(like)))
    rows = q.order_by(Incident.priority_score.desc(), Incident.created_at.desc()).limit(300).all()
    return render_template("admin/incidents.html", rows=rows, f=f, statuses=Incident.STATUSES,
                           severities=SEVERITIES, types=INCIDENT_TYPES)


@admin_bp.route("/incidents/<int:incident_id>", methods=["GET", "POST"])
@login_required
def incident_detail(incident_id):
    incident = db.get_or_404(Incident, incident_id)
    if request.method == "POST":
        status = request.form.get("status")
        if status in Incident.STATUSES:
            incident.status = status
        vol_id = request.form.get("assigned_volunteer_id", type=int)
        previous = incident.assigned_volunteer
        incident.assigned_volunteer_id = vol_id or None
        if vol_id:
            vol = db.session.get(Volunteer, vol_id)
            if vol and status != "Resolved":
                vol.availability = "Deployed"
        if previous and (previous.id != vol_id or status == "Resolved"):
            previous.availability = "Available"
        incident.admin_notes = request.form.get("admin_notes", "")[:4000]
        db.session.commit()
        flash(f"Incident #{incident.id} updated.", "success")
        return redirect(url_for("admin.incident_detail", incident_id=incident.id))
    volunteers = Volunteer.query.filter(
        or_(Volunteer.availability == "Available", Volunteer.id == incident.assigned_volunteer_id)
    ).order_by(Volunteer.name).all()
    return render_template("admin/incident_detail.html", i=incident,
                           statuses=Incident.STATUSES, volunteers=volunteers)


@admin_bp.route("/incidents/<int:incident_id>/delete", methods=["POST"])
@role_required("admin")
def incident_delete(incident_id):
    incident = db.get_or_404(Incident, incident_id)
    db.session.delete(incident)
    db.session.commit()
    flash(f"Incident #{incident_id} deleted.", "success")
    return redirect(url_for("admin.incidents"))


# ----------------------------------------------------------- help requests -
@admin_bp.route("/help-requests", methods=["GET", "POST"])
@login_required
def help_requests():
    if request.method == "POST":
        hr = db.get_or_404(HelpRequest, request.form.get("id", type=int))
        status = request.form.get("status")
        if status in HelpRequest.STATUSES:
            hr.status = status
        vol_id = request.form.get("assigned_volunteer_id", type=int)
        if vol_id:
            hr.assigned_volunteer_id = vol_id
            if hr.status == "Pending":
                hr.status = "Assigned"
        db.session.commit()
        flash(f"Help request #{hr.id} updated.", "success")
        return redirect(url_for("admin.help_requests", status=request.args.get("status", "")))
    status = request.args.get("status", "")
    q = HelpRequest.query
    if status:
        q = q.filter_by(status=status)
    urgency_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    rows = sorted(q.order_by(HelpRequest.created_at.desc()).limit(300).all(),
                  key=lambda h: (h.status not in ("Pending", "Assigned"),
                                 urgency_rank.get(h.urgency, 9)))
    volunteers = Volunteer.query.filter_by(availability="Available").order_by(Volunteer.name).all()
    return render_template("admin/help_requests.html", rows=rows, status=status,
                           statuses=HelpRequest.STATUSES, volunteers=volunteers)


# ------------------------------------- shelters / volunteers / resources ---
ENTITIES = {
    "shelters": {
        "model": Shelter, "title": "Shelters", "singular": "shelter", "map": True,
        "order": Shelter.name,
        "fields": [
            ("name", "Shelter name", "text", True, None),
            ("address", "Address", "text", True, None),
            ("capacity", "Capacity (people)", "number", True, None),
            ("occupancy", "People currently staying", "number", True, None),
            ("contact_phone", "Contact phone", "text", False, None),
            ("facilities", "Facilities", "text", False, "e.g. Food, Medical, Drinking water"),
            ("status", "Status", "select", True, Shelter.STATUSES),
        ],
        "columns": [("Name", "name", None), ("Address", "address", None),
                    ("Occupancy", None, "occupancy"), ("Contact", "contact_phone", None),
                    ("Status", "status", "badge")],
    },
    "volunteers": {
        "model": Volunteer, "title": "Volunteers", "singular": "volunteer", "map": False,
        "order": Volunteer.name,
        "fields": [
            ("name", "Full name", "text", True, None),
            ("phone", "Phone", "text", True, None),
            ("email", "Email", "email", False, None),
            ("skills", "Skills", "text", False, "e.g. First aid, Swimming, Driving"),
            ("area", "Area they can cover", "text", False, None),
            ("availability", "Availability", "select", True, Volunteer.AVAILABILITY),
        ],
        "columns": [("Name", "name", None), ("Phone", "phone", None),
                    ("Skills", "skills", None), ("Area", "area", None),
                    ("Availability", "availability", "badge")],
    },
    "resources": {
        "model": Resource, "title": "Resources", "singular": "resource", "map": False,
        "order": Resource.category,
        "fields": [
            ("name", "Item", "text", True, None),
            ("category", "Category", "select", True, Resource.CATEGORIES),
            ("quantity", "Quantity in stock", "number", True, None),
            ("unit", "Unit", "text", False, "e.g. packets, litres, kits"),
            ("min_quantity", "Alert when stock falls to", "number", True, None),
            ("location", "Stored at", "text", False, None),
        ],
        "columns": [("Item", "name", None), ("Category", "category", None),
                    ("Stock", None, "stock"), ("Stored at", "location", None)],
    },
}


def _entity(name):
    cfg = ENTITIES.get(name)
    if not cfg:
        abort(404)
    return cfg


@admin_bp.route("/manage/<entity>")
@login_required
def entity_list(entity):
    cfg = _entity(entity)
    rows = cfg["model"].query.order_by(cfg["order"]).all()
    return render_template("admin/entity_list.html", entity=entity, cfg=cfg, rows=rows)


@admin_bp.route("/manage/<entity>/new", methods=["GET", "POST"])
@admin_bp.route("/manage/<entity>/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def entity_form(entity, item_id=None):
    cfg = _entity(entity)
    item = db.get_or_404(cfg["model"], item_id) if item_id else cfg["model"]()
    if request.method == "POST":
        errors = []
        for name, label, ftype, required, options in cfg["fields"]:
            raw = request.form.get(name, "").strip()
            if required and raw == "":
                errors.append(f"{label} is required.")
                continue
            if ftype == "number":
                try:
                    value = max(0, int(raw or 0))
                except ValueError:
                    errors.append(f"{label} must be a whole number.")
                    continue
            elif ftype == "select":
                if raw not in options:
                    errors.append(f"Choose a valid {label.lower()}.")
                    continue
                value = raw
            else:
                value = raw[:255]
            setattr(item, name, value)
        if cfg["map"]:
            try:
                item.latitude = float(request.form["latitude"]) if request.form.get("latitude") else None
                item.longitude = float(request.form["longitude"]) if request.form.get("longitude") else None
            except ValueError:
                errors.append("Location must be picked on the map.")
        if entity == "shelters" and not errors and item.occupancy > item.capacity:
            errors.append("People currently staying can't be more than the capacity.")
        if errors:
            for e in errors:
                flash(e, "danger")
            db.session.rollback()
            return render_template("admin/entity_form.html", entity=entity, cfg=cfg,
                                   item=item, values=request.form), 400
        if item_id is None:
            db.session.add(item)
        db.session.commit()
        flash(f"{cfg['singular'].capitalize()} saved.", "success")
        return redirect(url_for("admin.entity_list", entity=entity))
    return render_template("admin/entity_form.html", entity=entity, cfg=cfg, item=item, values=None)


@admin_bp.route("/manage/<entity>/<int:item_id>/delete", methods=["POST"])
@role_required("admin")
def entity_delete(entity, item_id):
    cfg = _entity(entity)
    item = db.get_or_404(cfg["model"], item_id)
    if entity == "volunteers":  # unlink from incidents/help requests first
        Incident.query.filter_by(assigned_volunteer_id=item_id).update({"assigned_volunteer_id": None})
        HelpRequest.query.filter_by(assigned_volunteer_id=item_id).update({"assigned_volunteer_id": None})
    db.session.delete(item)
    db.session.commit()
    flash(f"{cfg['singular'].capitalize()} deleted.", "success")
    return redirect(url_for("admin.entity_list", entity=entity))


# ------------------------------------------------------- staff accounts ----
@admin_bp.route("/users", methods=["GET", "POST"])
@role_required("admin")
def users():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create":
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            role = request.form.get("role")
            if not name or not email or len(password) < 8 or role not in ROLES:
                flash("Enter a name, email, a role and a password of at least 8 characters.", "danger")
            elif User.query.filter_by(email=email).first():
                flash("An account with that email already exists.", "danger")
            else:
                user = User(name=name, email=email, role=role)
                user.set_password(password)
                db.session.add(user)
                db.session.commit()
                flash(f"Account created for {name}.", "success")
        elif action in ("role", "delete"):
            user = db.get_or_404(User, request.form.get("id", type=int))
            if user.id == g.user.id:
                flash("You can't change or delete your own account here.", "warning")
            elif action == "role" and request.form.get("role") in ROLES:
                user.role = request.form["role"]
                db.session.commit()
                flash(f"{user.name} is now {user.role}.", "success")
            elif action == "delete":
                db.session.delete(user)
                db.session.commit()
                flash(f"Account for {user.name} deleted.", "success")
        return redirect(url_for("admin.users"))
    return render_template("admin/users.html", users=User.query.order_by(User.name).all(), roles=ROLES)
