"""
Login, role-based access control (RBAC) and CSRF protection for the web app.

Roles:
  admin     - everything, including managing staff accounts
  responder - dashboard, incidents, help requests, shelters, volunteers, resources
(AWS-level access control is done separately with IAM roles - see the guide.)
"""
import secrets
from functools import wraps

from flask import abort, flash, g, redirect, request, session, url_for

from models import User, db

ROLES = ["admin", "responder"]


def load_current_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        g.user = db.session.get(User, user_id)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Sign in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ------------------------------------------------------------------ CSRF ---
def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def check_csrf():
    """Reject any form POST that does not carry our hidden token."""
    if request.method == "POST":
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token")
        if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
            abort(400, description="The form expired. Reload the page and try again.")
