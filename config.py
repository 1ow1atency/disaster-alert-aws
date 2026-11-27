"""
App settings. Everything comes from environment variables so the SAME code
runs on your laptop and on AWS:

  - On your laptop: put values in a file called .env (copy .env.example).
  - On EC2: values are written to /etc/disaster-app.env by deploy/user_data.sh.

If DB_HOST is empty, the app uses a local SQLite file (no MySQL needed).
If S3_BUCKET is empty, photos are saved in static/uploads/.
If LAMBDA_FUNCTION_NAME is empty, reports are processed inside the app.
So you can build and test everything locally before touching AWS.
"""
import os
from sqlalchemy.engine import URL

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _database_url():
    host = os.getenv("DB_HOST", "").strip()
    if not host:
        os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)
        return "sqlite:///" + os.path.join(BASE_DIR, "instance", "disaster.db")
    # URL.create handles special characters in the password safely
    return URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER", "admin"),
        password=os.getenv("DB_PASSWORD", ""),
        host=host,
        port=int(os.getenv("DB_PORT", "3306")),
        database=os.getenv("DB_NAME", "disasterdb"),
        query={"charset": "utf8mb4"},
    )


class Config:
    # Must be the SAME value on every EC2 instance, otherwise logins break
    # when the load balancer sends you to a different instance.
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")

    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True, "pool_recycle": 280}

    AWS_REGION = os.getenv("AWS_REGION", "ap-southeast-2")
    S3_BUCKET = os.getenv("S3_BUCKET", "").strip()
    LAMBDA_FUNCTION_NAME = os.getenv("LAMBDA_FUNCTION_NAME", "").strip()

    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024  # 6 MB per request (photo limit is 5 MB)
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}

    # How often the admin dashboard refreshes itself (seconds)
    DASHBOARD_REFRESH_SECONDS = int(os.getenv("DASHBOARD_REFRESH_SECONDS", "15"))

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
