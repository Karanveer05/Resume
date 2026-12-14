from flask import Blueprint, current_app, jsonify, render_template
from flask_login import current_user, login_required
from sqlalchemy import text

from . import db
from .models import Resume
from .pdf import engine_name
from .resume_data import TEMPLATES

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    return render_template("index.html", templates=TEMPLATES)


@bp.route("/dashboard")
@login_required
def dashboard():
    resumes = (
        Resume.query.filter_by(user_id=current_user.id)
        .order_by(Resume.updated_at.desc())
        .all()
    )
    return render_template("dashboard.html", resumes=resumes, templates=TEMPLATES)


@bp.route("/privacy")
def privacy():
    return render_template("page.html", title="Privacy Policy", kind="privacy")


@bp.route("/terms")
def terms():
    return render_template("page.html", title="Terms", kind="terms")


@bp.route("/healthz")
def healthz():
    """Used by Docker, Render and the CI pipeline to check the app is alive."""
    try:
        db.session.execute(text("SELECT 1"))
        database = "ok"
    except Exception:  # pragma: no cover - only when the DB is down
        database = "down"
    status = 200 if database == "ok" else 503
    return jsonify(
        status="ok" if status == 200 else "error",
        database=database,
        pdf_engine=engine_name() or "missing",
        version=current_app.config["APP_VERSION"],
    ), status


@bp.app_errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="We couldn't find that page."), 404


@bp.app_errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, message=e.description), 400


@bp.app_errorhandler(429)
def too_many_requests(_e):
    return render_template(
        "error.html",
        code=429,
        message="Too many requests. Please wait a moment and try again.",
    ), 429
