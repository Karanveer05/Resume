"""The question wizard, live preview and PDF download."""
import base64
import re
import secrets
from functools import lru_cache
from pathlib import Path

from flask import (Blueprint, Response, abort, current_app, flash, redirect,
                   render_template, request, session, url_for)
from flask_login import current_user

from . import db
from .models import Resume
from .pdf import PdfError, html_to_pdf
from .resume_data import (SAMPLE_RESUME, STEP_IDS, STEPS, TEMPLATE_IDS,
                          TEMPLATES, apply_step)

bp = Blueprint("builder", __name__)


def _guest_token():
    token = session.get("guest_token")
    if not token:
        token = secrets.token_urlsafe(24)
        session["guest_token"] = token
        session.permanent = True
    return token


def _get_resume(rid):
    """Only the owner (account or guest session) may open a resume."""
    if not rid:
        abort(404)
    resume = Resume.query.filter_by(public_id=rid).first()
    if resume is None:
        abort(404)
    if current_user.is_authenticated:
        if resume.user_id == current_user.id:
            return resume
        abort(404)
    guest_token = session.get("guest_token") or ""
    if (
        resume.user_id is None
        and resume.guest_token
        and guest_token
        and secrets.compare_digest(resume.guest_token, guest_token)
    ):
        return resume
    abort(404)


def _template_or_default(name, default="classic"):
    return name if name in TEMPLATE_IDS else default


@lru_cache(maxsize=1)
def _sample_photo():
    path = Path(current_app.static_folder) / "img" / "avatar.jpg"
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def _sample():
    data = {k: (v.copy() if isinstance(v, dict) else v) for k, v in SAMPLE_RESUME.items()}
    data["personal"]["photo"] = _sample_photo()
    return data


def render_resume(template, data):
    return render_template(f"resumes/{template}.html", r=data, p=data["personal"])


@bp.route("/start", methods=["POST"])
def start():
    template = _template_or_default(request.form.get("template"))
    resume = Resume(template=template)
    data = resume.content
    if current_user.is_authenticated:
        resume.user_id = current_user.id
        data["personal"]["full_name"] = current_user.name
        data["personal"]["email"] = current_user.email
    else:
        resume.guest_token = _guest_token()
    resume.content = data
    db.session.add(resume)
    db.session.commit()
    return redirect(url_for(".step", rid=resume.public_id, step="personal"))


@bp.route("/resume/<rid>/<step>", methods=["GET", "POST"])
def step(rid, step):
    if step not in STEP_IDS:
        abort(404)
    resume = _get_resume(rid)
    data = resume.content
    index = STEP_IDS.index(step)

    if request.method == "POST":
        if step == "finish":
            resume.template = _template_or_default(request.form.get("template"), resume.template)
        else:
            error = apply_step(step, request.form, request.files, data)
            if error:
                flash(error, "error")
                return render_template("builder/step.html", resume=resume, data=data, step=step,
                                       index=index, steps=STEPS, templates=TEMPLATES), 400
            resume.content = data
        db.session.commit()

        nav = request.form.get("nav", "next")
        if nav == "back" and index > 0:
            target = STEP_IDS[index - 1]
        elif nav in STEP_IDS:
            target = nav
        elif nav == "download":
            return redirect(url_for(".pdf", rid=rid))
        elif nav == "dashboard" and current_user.is_authenticated:
            flash("Resume saved.", "success")
            return redirect(url_for("main.dashboard"))
        else:
            target = STEP_IDS[min(index + 1, len(STEP_IDS) - 1)]
        return redirect(url_for(".step", rid=rid, step=target))

    return render_template("builder/step.html", resume=resume, data=data, step=step,
                           index=index, steps=STEPS, templates=TEMPLATES)


@bp.route("/resume/<rid>/view")
def view(rid):
    resume = _get_resume(rid)
    template = _template_or_default(request.args.get("template"), resume.template)
    return render_resume(template, resume.content)


@bp.route("/resume/<rid>/pdf")
def pdf(rid):
    resume = _get_resume(rid)
    template = _template_or_default(request.args.get("template"), resume.template)
    if template != resume.template:
        resume.template = template
        db.session.commit()
    data = resume.content
    try:
        pdf_bytes = html_to_pdf(render_resume(template, data), base_url=request.url_root)
    except PdfError as e:
        current_app.logger.error("PDF failed: %s", e)
        flash("Sorry, the PDF could not be created right now. Please try again.", "error")
        return redirect(url_for(".step", rid=rid, step="finish"))
    name = re.sub(r"[^A-Za-z0-9]+", "-", data["personal"].get("full_name") or "my").strip("-")
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name or "my"}-resume.pdf"'},
    )


@bp.route("/resume/<rid>/delete", methods=["POST"])
def delete(rid):
    resume = _get_resume(rid)
    db.session.delete(resume)
    db.session.commit()
    flash("Resume deleted.", "info")
    return redirect(url_for("main.dashboard") if current_user.is_authenticated else url_for("main.index"))


@bp.route("/templates/<template>/sample")
def sample(template):
    if template not in TEMPLATE_IDS:
        abort(404)
    return render_resume(template, _sample())


@bp.route("/templates/<template>/sample.pdf")
def sample_pdf(template):
    if template not in TEMPLATE_IDS:
        abort(404)
    try:
        pdf_bytes = html_to_pdf(render_resume(template, _sample()), base_url=request.url_root)
    except PdfError:
        abort(503)
    return Response(pdf_bytes, mimetype="application/pdf")
