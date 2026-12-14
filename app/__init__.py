"""Resume Builder - Flask application factory."""
import os
import secrets
import uuid
from datetime import timedelta

from flask import Flask, abort, request, session
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.middleware.proxy_fix import ProxyFix

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please log in to see your saved resumes."
login_manager.login_message_category = "info"


def _database_url():
    """DATABASE_URL from the environment (Docker / Render), else a local SQLite file."""
    url = os.environ.get("DATABASE_URL", "").strip()
    # Render and Heroku hand out postgres://, SQLAlchemy wants postgresql://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def _ensure_resume_public_ids():
    """Add and backfill resumes.public_id for existing databases."""
    inspector = inspect(db.engine)
    if "resumes" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("resumes")}
    if "public_id" in cols:
        return
    with db.engine.begin() as conn:
        conn.execute(text("ALTER TABLE resumes ADD COLUMN public_id VARCHAR(64)"))
        rows = conn.execute(text("SELECT id FROM resumes WHERE public_id IS NULL")).fetchall()
        for (row_id,) in rows:
            conn.execute(
                text("UPDATE resumes SET public_id = :pid WHERE id = :id"),
                {"pid": uuid.uuid4().hex, "id": row_id},
            )
        conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_resumes_public_id ON resumes (public_id)"))


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DATA_ENCRYPTION_KEY=os.environ.get("DATA_ENCRYPTION_KEY", ""),
        SQLALCHEMY_DATABASE_URI=_database_url()
        or "sqlite:///" + os.path.join(app.instance_path, "resume_builder.db"),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        MAX_CONTENT_LENGTH=3 * 1024 * 1024,  # photo uploads
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        REMEMBER_COOKIE_HTTPONLY=True,
        REMEMBER_COOKIE_SAMESITE="Lax",
        APP_VERSION=(
            os.environ.get("APP_VERSION")
            if os.environ.get("APP_VERSION", "dev") != "dev"
            else (os.environ.get("RENDER_GIT_COMMIT", "")[:7] or "dev")
        ),
        CSRF_ENABLED=True,
        RATELIMIT_ENABLED=True,
        LOGIN_RATE_LIMIT=int(os.environ.get("LOGIN_RATE_LIMIT", "5")),
        LOGIN_RATE_WINDOW=int(os.environ.get("LOGIN_RATE_WINDOW", "60")),
        LOGIN_EMAIL_RATE_LIMIT=int(os.environ.get("LOGIN_EMAIL_RATE_LIMIT", "5")),
        LOGIN_EMAIL_RATE_WINDOW=int(os.environ.get("LOGIN_EMAIL_RATE_WINDOW", "300")),
        SIGNUP_RATE_LIMIT=int(os.environ.get("SIGNUP_RATE_LIMIT", "5")),
        SIGNUP_RATE_WINDOW=int(os.environ.get("SIGNUP_RATE_WINDOW", "60")),
    )
    if config:
        app.config.update(config)

    if os.environ.get("TRUST_PROXY") or os.environ.get("RENDER"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    login_manager.init_app(app)

    from . import models  # noqa: F401  (registers tables)
    from .auth import bp as auth_bp
    from .builder import bp as builder_bp
    from .main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(builder_bp)

    _setup_csrf(app)
    _setup_security_headers(app)

    @app.template_filter("lines")
    def lines_filter(text):
        """Split a textarea into bullet lines, dropping leading -, * or bullets."""
        out = []
        for line in (text or "").splitlines():
            line = line.strip().lstrip("-*• ").strip()
            if line:
                out.append(line)
        return out

    with app.app_context():
        db.create_all()
        _ensure_resume_public_ids()
        # gunicorn --preload forks workers after this; don't share connections
        db.engine.dispose()

    return app


def _setup_csrf(app):
    """Tiny CSRF guard: every POST form carries a per-session token."""

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def check_csrf():
        if request.method != "POST" or not app.config.get("CSRF_ENABLED"):
            return
        sent = request.form.get("csrf_token", "")
        expected = session.get("csrf_token", "")
        if not sent or not expected or not secrets.compare_digest(sent, expected):
            abort(400, description="Form expired, please go back and try again.")


def _setup_security_headers(app):
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.endpoint and (
            request.endpoint.startswith("auth.")
            or request.endpoint == "main.dashboard"
            or (
                request.endpoint.startswith("builder.")
                and not request.endpoint.startswith("builder.sample")
            )
        ):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
