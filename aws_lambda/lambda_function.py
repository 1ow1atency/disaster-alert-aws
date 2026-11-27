"""
AWS Lambda: processes one incident report.

Flow:  EC2 (Flask app)  --invoke-->  this function  --INSERT-->  RDS MySQL
                                           |
                                           +--> CloudWatch metrics (via logs)

What it does:
  1. Validates the report sent by the web app.
  2. Calculates a priority score (0-100) and label (P1..P4).
  3. Saves the incident into the `incidents` table in RDS.
  4. Publishes custom CloudWatch metrics (IncidentsReported, CriticalIncidents)
     using the Embedded Metric Format - just a special JSON log line, so it
     needs no extra IAM permission and works without internet access.

Lambda settings:
  Runtime : Python 3.12 (or newer)
  Handler : lambda_function.lambda_handler
  Env vars: DB_HOST, DB_USER, DB_PASSWORD, DB_NAME
  VPC     : same VPC as RDS, with a security group RDS allows on port 3306

The web app also imports compute_priority() from this file when it runs
locally without Lambda, so the priority rules live in exactly one place.
"""
import json
import os
import ssl
import time
from datetime import datetime, timezone

INCIDENT_TYPES = [
    "Flood", "Fire", "Earthquake", "Building Collapse",
    "Landslide", "Cyclone / Storm", "Road Accident", "Other",
]
SEVERITIES = ["Low", "Medium", "High", "Critical"]

# How dangerous each disaster type is relative to the others
TYPE_WEIGHT = {
    "Earthquake": 1.25, "Building Collapse": 1.25, "Fire": 1.2,
    "Cyclone / Storm": 1.15, "Flood": 1.15, "Landslide": 1.1,
    "Road Accident": 1.0, "Other": 1.0,
}
SEVERITY_POINTS = {"Low": 15, "Medium": 35, "High": 55, "Critical": 70}


def compute_priority(incident_type, severity, people_affected=0):
    """Return (score 0-100, label). Higher score = respond first."""
    base = SEVERITY_POINTS.get(severity, 15) * TYPE_WEIGHT.get(incident_type, 1.0)
    people = int(people_affected or 0)
    if people > 100:
        bonus = 20
    elif people > 20:
        bonus = 15
    elif people > 5:
        bonus = 10
    elif people > 0:
        bonus = 5
    else:
        bonus = 0
    score = min(100, round(base + bonus))
    if score >= 80:
        label = "P1 - Immediate"
    elif score >= 60:
        label = "P2 - Urgent"
    elif score >= 40:
        label = "P3 - Soon"
    else:
        label = "P4 - Routine"
    return score, label


def validate(event):
    """Clean the incoming report. Raises ValueError with a clear message."""
    incident_type = str(event.get("incident_type", "")).strip()
    severity = str(event.get("severity", "")).strip()
    description = str(event.get("description", "")).strip()
    if incident_type not in INCIDENT_TYPES:
        raise ValueError(f"Unknown incident_type: {incident_type!r}")
    if severity not in SEVERITIES:
        raise ValueError(f"Unknown severity: {severity!r}")
    if len(description) < 5:
        raise ValueError("Description is too short")
    try:
        lat = float(event["latitude"])
        lng = float(event["longitude"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("latitude and longitude are required numbers")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValueError("latitude/longitude out of range")
    people = max(0, int(event.get("people_affected") or 0))
    return {
        "incident_type": incident_type,
        "severity": severity,
        "description": description[:2000],
        "latitude": lat,
        "longitude": lng,
        "location_text": str(event.get("location_text") or "")[:255],
        "people_affected": people,
        "image_key": (event.get("image_key") or None),
        "reporter_name": str(event.get("reporter_name") or "")[:120],
        "reporter_phone": str(event.get("reporter_phone") or "")[:30],
    }


def emit_metrics(incident_type, severity):
    """CloudWatch Embedded Metric Format: printing this JSON creates metrics."""
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "DisasterAlert",
                "Dimensions": [["Severity"], []],
                "Metrics": [
                    {"Name": "IncidentsReported", "Unit": "Count"},
                    {"Name": "CriticalIncidents", "Unit": "Count"},
                ],
            }],
        },
        "Severity": severity,
        "IncidentType": incident_type,
        "IncidentsReported": 1,
        "CriticalIncidents": 1 if severity == "Critical" else 0,
    }))


# Re-use the DB connection between invocations (faster "warm" starts)
_conn = None


def get_connection():
    global _conn
    import pymysql  # packaged into the Lambda zip by build_lambda.sh
    if _conn is None or not _conn.open:
        # Encrypt the connection to RDS (TLS). This also lets MySQL 8 logins
        # work without the extra 'cryptography' package. For a production
        # system, also verify RDS's certificate (global-bundle.pem from AWS).
        tls = ssl.create_default_context()
        tls.check_hostname = False
        tls.verify_mode = ssl.CERT_NONE
        _conn = pymysql.connect(
            ssl=tls,
            host=os.environ["DB_HOST"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            database=os.environ.get("DB_NAME", "disasterdb"),
            port=int(os.environ.get("DB_PORT", "3306")),
            connect_timeout=5,
            charset="utf8mb4",
            autocommit=True,
        )
    else:
        _conn.ping(reconnect=True)
    return _conn


def lambda_handler(event, context):
    print(json.dumps({"msg": "received report", "type": event.get("incident_type"),
                      "severity": event.get("severity")}))
    try:
        data = validate(event)
    except ValueError as err:
        print(json.dumps({"msg": "invalid report", "error": str(err)}))
        return {"ok": False, "error": str(err)}

    score, label = compute_priority(data["incident_type"], data["severity"],
                                    data["people_affected"])
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    sql = """
        INSERT INTO incidents
          (incident_type, severity, description, latitude, longitude,
           location_text, people_affected, image_key, reporter_name,
           reporter_phone, priority_score, priority_label, status,
           processed_by, created_at, updated_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """
    values = (
        data["incident_type"], data["severity"], data["description"],
        data["latitude"], data["longitude"], data["location_text"],
        data["people_affected"], data["image_key"], data["reporter_name"],
        data["reporter_phone"], score, label, "New", "lambda", now, now,
    )
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(sql, values)
        incident_id = cur.lastrowid

    emit_metrics(data["incident_type"], data["severity"])
    print(json.dumps({"msg": "incident saved", "id": incident_id,
                      "priority": label, "score": score}))
    return {"ok": True, "incident_id": incident_id,
            "priority_score": score, "priority_label": label}
