import json
import uuid
from datetime import datetime, timezone
from typing import Any

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, login_manager
from .crypto import decrypt_text, encrypt_text, is_encrypted
from .resume_data import empty_resume


def _now():
    return datetime.now(timezone.utc)


def _new_public_id():
    return uuid.uuid4().hex


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), default=_now)

    resumes = db.relationship(
        "Resume", backref="owner", lazy=True, cascade="all, delete-orphan"
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

    PASSWORD_HASH_METHOD = "scrypt:32768:8:1"

    def set_password(self, password):
        self.password_hash = generate_password_hash(
            password, method=self.PASSWORD_HASH_METHOD, salt_length=32
        )

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def needs_rehash(self):
        return not (self.password_hash or "").startswith(f"{self.PASSWORD_HASH_METHOD}$")


@login_manager.user_loader
def load_user(user_id):
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return None
    return db.session.get(User, uid)


class Resume(db.Model):
    """One resume. Guests own theirs through a random token kept in the session."""

    __tablename__ = "resumes"

    id = db.Column(db.Integer, primary_key=True)
    public_id = db.Column(db.String(64), unique=True, nullable=False, index=True, default=_new_public_id)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    guest_token = db.Column(db.String(64), index=True)
    template = db.Column(db.String(30), nullable=False, default="classic")
    data = db.Column(db.Text, nullable=False, default="{}")
    created_at = db.Column(db.DateTime(timezone=True), default=_now)
    updated_at = db.Column(db.DateTime(timezone=True), default=_now, onupdate=_now)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        if not self.public_id:
            self.public_id = _new_public_id()

    def _owner_aad(self):
        if not self.public_id:
            self.public_id = _new_public_id()
        owner = (
            f"user:{self.user_id}"
            if self.user_id is not None
            else f"guest:{self.guest_token or ''}"
        )
        return f"resume:{self.public_id}:{owner}"

    @property
    def content(self):
        merged = empty_resume()
        raw_text = decrypt_text(self.data, aad=self._owner_aad()) if is_encrypted(self.data) else (self.data or "{}")
        try:
            stored = json.loads(raw_text)
        except ValueError:
            stored = {}
        for key, value in stored.items():
            if key == "personal":
                merged["personal"].update(value)
            else:
                merged[key] = value
        return merged

    @content.setter
    def content(self, value):
        self.data = encrypt_text(json.dumps(value), aad=self._owner_aad())

    @property
    def title(self):
        p = self.content["personal"]
        name = p.get("full_name") or "Untitled resume"
        return f"{name} - {p['job_title']}" if p.get("job_title") else name


class RateLimitHit(db.Model):
    """Sliding-window timestamps for auth rate limiting across workers."""

    __tablename__ = "rate_limit_hits"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(255), nullable=False, index=True)
    created_at = db.Column(db.Float, nullable=False, index=True)

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
