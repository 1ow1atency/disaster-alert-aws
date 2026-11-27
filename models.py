"""
Database tables (SQLAlchemy models).
The same tables work on SQLite (local) and MySQL (Amazon RDS).
The Lambda function writes to the `incidents` table with plain SQL,
so keep the column names in sync with aws_lambda/lambda_function.py.
"""
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class User(TimestampMixin, db.Model):
    """Staff who log in. role = 'admin' (everything) or 'responder' (operations only)."""
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="responder")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method="pbkdf2:sha256")

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Incident(TimestampMixin, db.Model):
    __tablename__ = "incidents"
    STATUSES = ["New", "Verified", "In Progress", "Resolved"]

    id = db.Column(db.Integer, primary_key=True)
    incident_type = db.Column(db.String(40), nullable=False, index=True)
    severity = db.Column(db.String(20), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    location_text = db.Column(db.String(255))
    people_affected = db.Column(db.Integer, default=0)
    image_key = db.Column(db.String(255))          # S3 key or local file name
    reporter_name = db.Column(db.String(120))
    reporter_phone = db.Column(db.String(30))
    priority_score = db.Column(db.Integer, default=0, index=True)
    priority_label = db.Column(db.String(30))
    status = db.Column(db.String(20), default="New", nullable=False, index=True)
    processed_by = db.Column(db.String(20))       # 'lambda', 'local' or 'app-fallback'
    admin_notes = db.Column(db.Text)
    assigned_volunteer_id = db.Column(db.Integer, db.ForeignKey("volunteers.id"))

    assigned_volunteer = db.relationship("Volunteer", foreign_keys=[assigned_volunteer_id])


class Shelter(TimestampMixin, db.Model):
    __tablename__ = "shelters"
    STATUSES = ["Open", "Full", "Closed"]

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    capacity = db.Column(db.Integer, nullable=False, default=0)
    occupancy = db.Column(db.Integer, nullable=False, default=0)
    contact_phone = db.Column(db.String(30))
    facilities = db.Column(db.String(255))   # e.g. "Food, Medical, Drinking water"
    status = db.Column(db.String(20), nullable=False, default="Open")

    @property
    def free_beds(self):
        return max(0, (self.capacity or 0) - (self.occupancy or 0))


class Volunteer(TimestampMixin, db.Model):
    __tablename__ = "volunteers"
    AVAILABILITY = ["Available", "Deployed", "Unavailable"]

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    email = db.Column(db.String(160))
    skills = db.Column(db.String(255))       # e.g. "First aid, Swimming, Driving"
    area = db.Column(db.String(160))         # where they can help
    availability = db.Column(db.String(20), nullable=False, default="Available")


class Resource(TimestampMixin, db.Model):
    __tablename__ = "resources"
    CATEGORIES = ["Food", "Drinking Water", "Medical", "Rescue Equipment",
                  "Clothing & Blankets", "Shelter Supplies", "Other"]

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(40), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    unit = db.Column(db.String(30), default="units")
    min_quantity = db.Column(db.Integer, nullable=False, default=0)  # alert below this
    location = db.Column(db.String(160))

    @property
    def is_low(self):
        return (self.quantity or 0) <= (self.min_quantity or 0)


class HelpRequest(TimestampMixin, db.Model):
    __tablename__ = "help_requests"
    NEEDS = ["Rescue", "Medical Help", "Food & Water", "Shelter", "Evacuation", "Other"]
    URGENCY = ["Low", "Medium", "High", "Critical"]
    STATUSES = ["Pending", "Assigned", "Fulfilled", "Cancelled"]

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    need_type = db.Column(db.String(40), nullable=False)
    urgency = db.Column(db.String(20), nullable=False, default="Medium")
    people_count = db.Column(db.Integer, default=1)
    description = db.Column(db.Text)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    location_text = db.Column(db.String(255))
    status = db.Column(db.String(20), nullable=False, default="Pending", index=True)
    assigned_volunteer_id = db.Column(db.Integer, db.ForeignKey("volunteers.id"))

    assigned_volunteer = db.relationship("Volunteer", foreign_keys=[assigned_volunteer_id])
