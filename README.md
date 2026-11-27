# Cloud-Based Disaster Alert & Resource Management System

UCS531 Cloud Computing project: Ali Ekram (1024160138), Anushka Pokhriyal (1024160056).
Thapar Institute of Engineering & Technology, Patiala.

**Live demo:** http://disaster-alb-359762714.ap-southeast-2.elb.amazonaws.com
(deployed in AWS Asia Pacific (Sydney), ap-southeast-2)

People report disasters (flood, fire, earthquake…) from a phone or computer with the
location, type, photo, description and severity. AWS Lambda scores each report's
priority and saves it in Amazon RDS. Coordinators see everything on a live control-room
dashboard and manage shelters, volunteers, resources and requests for help.

## Architecture

```
 Users (phone / laptop browser)
            │ HTTP
            ▼
 Application Load Balancer ──► Auto Scaling Group (1–3 × EC2 t3.micro, Flask + Gunicorn)
                                   │            │              │
                    upload photo   │   invoke   │   read/write │
                                   ▼            ▼              ▼
                               Amazon S3   AWS Lambda ──► Amazon RDS (MySQL)
                                               │  write incident
                                               ▼
                                    CloudWatch metrics, logs, alarms ──► SNS email
 IAM roles control what each service may do (EC2 role, Lambda role).
```

| AWS service | What it does in this project |
|---|---|
| **EC2 + Auto Scaling** | Runs the web app. Adds servers automatically when CPU goes above 50% (traffic surge), removes them later. |
| **Elastic Load Balancer** | One public address that spreads users across all running EC2 servers and skips unhealthy ones (`/health`). |
| **S3** | Stores incident photos in a private bucket (shown via 1-hour links). Also holds the app code that new servers download. |
| **Lambda** | Validates each report, calculates a priority score, saves it to RDS and publishes CloudWatch metrics. |
| **RDS (MySQL)** | Incidents, shelters, volunteers, resources, help requests and staff accounts. |
| **IAM** | EC2 role (S3 + invoke Lambda) and Lambda role (logs + VPC). No access keys anywhere in the code. |
| **CloudWatch** | CPU, Lambda errors, custom `CriticalIncidents` metric, alarms that email you, and the scaling trigger. |

## Features

**Public site (no login, works on phones)**
- Report an incident: type, severity, description, people affected, map pin or "Use my location", photo.
- Request help: rescue, medical, food & water, shelter, evacuation.
- Find open shelters with free places on a map.
- Volunteer sign-up.
- Emergency numbers (112, 1078, 101, 108) as tap-to-call buttons.

**Control room (login required)**
- Live dashboard, refreshing every 15 seconds: key figures, incident map, "respond first" queue sorted by priority, charts (last 24 h, by type, by severity), pending help requests, low-stock supplies.
- Incidents: filter, view photo and map, change status, assign a volunteer, add notes.
- Help requests: assign volunteers, update status.
- Shelters (capacity and occupancy), volunteers (availability), resources (stock with low-stock alerts).
- Role-based access: **admin** can do everything; **responder** can't delete records or manage staff accounts.
- Footer shows which EC2 instance answered, to demonstrate load balancing.

**Priority score (0–100)** = severity points × disaster-type weight + bonus for people affected.
P1 Immediate (80+), P2 Urgent (60+), P3 Soon (40+), P4 Routine.
See `compute_priority()` in `aws_lambda/lambda_function.py`.

## Project files

```
app.py              Flask app: public pages, login, /health, setup commands
admin.py            Control room pages + dashboard JSON API
models.py           Database tables
aws_services.py     S3 upload, Lambda invoke, EC2 instance identity
security.py         Login, roles (RBAC), CSRF protection
config.py           Settings from environment variables
seed_data.py        Demo flood scenario around Patiala
templates/          HTML pages (Bootstrap 5)
static/             CSS, map + dashboard JavaScript (Leaflet, Chart.js)
aws_lambda/         Lambda function, ready-to-upload zip, test event
deploy/             EC2 user data script and systemd service
database/schema.sql MySQL schema (for the report; the app creates tables itself)
scripts/load_test.py Traffic-surge simulator for the Auto Scaling demo
AWS_SETUP_GUIDE.md  Step-by-step AWS deployment
```

## Run it on your laptop first (no AWS needed)

Needs Python 3.10 or newer.

```bash
cd disaster-alert-system
python -m venv venv
# Windows:      venv\Scripts\activate
# Mac / Linux:  source venv/bin/activate
pip install -r requirements.txt

copy .env.example .env          # Windows  (Mac/Linux: cp .env.example .env)

flask --app app init-db         # creates tables + admin account
flask --app app seed-demo       # optional: sample data for the demo
flask --app app run --debug
```

Open http://127.0.0.1:5000. Staff sign in: **admin@disaster.local / ChangeMe@123**
(change these in `.env` before running `init-db`).

Locally the app uses a SQLite file (`instance/disaster.db`), saves photos in
`static/uploads/`, and runs the priority logic itself instead of calling Lambda.
On AWS the same code switches to RDS, S3 and Lambda when those settings are filled in.

To start over: delete `instance/disaster.db` and run `init-db` again.

## Deploy to AWS

Follow **AWS_SETUP_GUIDE.md**. Plan about 4–5 hours for the first time.
