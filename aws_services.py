"""
Everything that talks to AWS lives here: S3 (photos), Lambda (processing)
and EC2 instance metadata (to show which server answered - useful when
demonstrating the load balancer and Auto Scaling).

No access keys are written anywhere. On EC2, boto3 automatically uses the
IAM role attached to the instance. Locally, if S3_BUCKET / LAMBDA_FUNCTION_NAME
are empty, the local fallbacks are used instead.
"""
import json
import logging
import os
import urllib.request
import uuid
from functools import lru_cache

from flask import current_app, url_for
from werkzeug.utils import secure_filename

log = logging.getLogger(__name__)


@lru_cache(maxsize=None)
def _client(service, region):
    import boto3
    return boto3.client(service, region_name=region)


def allowed_image(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]


# ---------------------------------------------------------------- photos ---
def save_image(file_storage):
    """Store an uploaded photo. Returns the key/filename to save in the DB."""
    original = secure_filename(file_storage.filename or "photo.jpg")
    ext = original.rsplit(".", 1)[-1].lower()
    cfg = current_app.config

    if cfg["S3_BUCKET"]:
        key = f"incidents/{uuid.uuid4().hex}.{ext}"
        _client("s3", cfg["AWS_REGION"]).upload_fileobj(
            file_storage, cfg["S3_BUCKET"], key,
            ExtraArgs={"ContentType": file_storage.mimetype or "image/jpeg"},
        )
        return key

    name = f"{uuid.uuid4().hex}.{ext}"
    os.makedirs(cfg["UPLOAD_FOLDER"], exist_ok=True)
    file_storage.save(os.path.join(cfg["UPLOAD_FOLDER"], name))
    return name


def image_url(key):
    """URL the browser can use to show a stored photo.
    The S3 bucket stays private; we hand out a link that expires in 1 hour."""
    if not key:
        return None
    cfg = current_app.config
    if cfg["S3_BUCKET"] and key.startswith("incidents/"):
        try:
            return _client("s3", cfg["AWS_REGION"]).generate_presigned_url(
                "get_object", Params={"Bucket": cfg["S3_BUCKET"], "Key": key},
                ExpiresIn=3600,
            )
        except Exception:  # noqa: BLE001
            log.exception("Could not create S3 link")
            return None
    return url_for("static", filename=f"uploads/{key}")


# ------------------------------------------------------------ processing ---
def invoke_incident_processor(payload):
    """Send a report to the Lambda function and return its result dict.
    Raises RuntimeError if Lambda is not configured or fails."""
    cfg = current_app.config
    if not cfg["LAMBDA_FUNCTION_NAME"]:
        raise RuntimeError("Lambda not configured")
    response = _client("lambda", cfg["AWS_REGION"]).invoke(
        FunctionName=cfg["LAMBDA_FUNCTION_NAME"],
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode(),
    )
    result = json.loads(response["Payload"].read() or b"{}")
    if response.get("FunctionError"):
        raise RuntimeError(f"Lambda error: {result.get('errorMessage', result)}")
    return result


# ---------------------------------------------------- server identity ------
@lru_cache(maxsize=1)
def server_identity():
    """Return e.g. 'i-0abc123 (ap-southeast-2a)' on EC2, or 'local' on a laptop.
    Uses IMDSv2 with a very short timeout so it never slows the app down."""
    base = "http://169.254.169.254/latest"
    try:
        token_req = urllib.request.Request(
            f"{base}/api/token", method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"})
        token = urllib.request.urlopen(token_req, timeout=0.3).read().decode()
        headers = {"X-aws-ec2-metadata-token": token}

        def get(path):
            req = urllib.request.Request(f"{base}/meta-data/{path}", headers=headers)
            return urllib.request.urlopen(req, timeout=0.3).read().decode()

        return f"{get('instance-id')} ({get('placement/availability-zone')})"
    except Exception:  # noqa: BLE001
        return "local"
