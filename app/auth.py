import re
from urllib.parse import urlsplit

from flask import (Blueprint, current_app, flash, make_response, redirect,
                   render_template, request, session, url_for)
from flask_login import current_user, login_required, login_user, logout_user

from . import db
from .models import Resume, User
from .rate_limit import check_rate_limit, clear_rate_limit, get_client_ip

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _safe_next(target):
    if not target or not target.startswith("/") or target.startswith(("//", "/\\")):
        return None
    parsed = urlsplit(target)
    if parsed.scheme or parsed.netloc:
        return None
    return target


def _rate_limited_response(template, retry_after, **context):
    flash(
        f"Too many attempts. Please wait {retry_after} second{'s' if retry_after != 1 else ''} and try again.",
        "error",
    )
    resp = make_response(render_template(template, **context), 429)
    resp.headers["Retry-After"] = str(retry_after)
    return resp


def _claim_guest_resumes(user):
    """Resumes built before logging in move into the new account."""
    token = session.pop("guest_token", None)
    if not token:
        return 0
    claimed = Resume.query.filter_by(guest_token=token, user_id=None).all()
    for r in claimed:
        data = r.content
        r.user_id = user.id
        r.guest_token = None
        r.content = data
    db.session.commit()
    return len(claimed)


def _finish_login(user, remember=False):
    login_user(user, remember=remember)
    session.permanent = True
    claimed = _claim_guest_resumes(user)
    if claimed:
        flash(f"Saved {claimed} resume{'s' if claimed > 1 else ''} to your account.", "success")
    return redirect(_safe_next(request.args.get("next")) or url_for("main.dashboard"))


@bp.route("/signup", methods=["GET", "POST"])
def signup():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = {"name": "", "email": ""}
    if request.method == "POST":
        form["name"] = request.form.get("name", "").strip()
        form["email"] = request.form.get("email", "").strip().lower()
        if current_app.config.get("RATELIMIT_ENABLED", True):
            blocked, retry_after = check_rate_limit(
                f"signup:ip:{get_client_ip()}",
                current_app.config.get("SIGNUP_RATE_LIMIT", 5),
                current_app.config.get("SIGNUP_RATE_WINDOW", 60),
            )
            if blocked:
                return _rate_limited_response("auth/signup.html", retry_after, form=form)
        password = request.form.get("password", "")
        error = None
        if not form["name"]:
            error = "Please enter your name."
        elif not EMAIL_RE.match(form["email"]):
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif len(password) > 128:
            error = "Password must be at most 128 characters."
        elif password != request.form.get("confirm", ""):
            error = "Passwords do not match."
        elif User.query.filter_by(email=form["email"]).first():
            error = "An account with this email already exists. Try logging in."
        if error:
            flash(error, "error")
        else:
            user = User(name=form["name"][:120], email=form["email"])
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash(f"Welcome, {user.name}! Your account is ready.", "success")
            return _finish_login(user)
    return render_template("auth/signup.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        ratelimit_on = current_app.config.get("RATELIMIT_ENABLED", True)
        email_limit = current_app.config.get("LOGIN_EMAIL_RATE_LIMIT", 5)
        email_window = current_app.config.get("LOGIN_EMAIL_RATE_WINDOW", 300)
        email_key = f"login:email:{email}" if email else None

        if ratelimit_on:
            blocked, retry_after = check_rate_limit(
                f"login:ip:{get_client_ip()}",
                current_app.config.get("LOGIN_RATE_LIMIT", 5),
                current_app.config.get("LOGIN_RATE_WINDOW", 60),
            )
            if blocked:
                return _rate_limited_response("auth/login.html", retry_after, email=email)
            if email_key:
                blocked, retry_after = check_rate_limit(
                    email_key, email_limit, email_window, record=False
                )
                if blocked:
                    return _rate_limited_response("auth/login.html", retry_after, email=email)

        user = User.query.filter_by(email=email).first()
        password = request.form.get("password", "")
        if user and user.check_password(password):
            if user.needs_rehash():
                user.set_password(password)
                db.session.commit()
            if ratelimit_on and email_key:
                clear_rate_limit(email_key)
            return _finish_login(user, remember=bool(request.form.get("remember")))

        if ratelimit_on and email_key:
            check_rate_limit(email_key, email_limit, email_window, record=True)
        flash("Wrong email or password.", "error")
    return render_template("auth/login.html", email=email)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.pop("guest_token", None)
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.index"))
