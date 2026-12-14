import io

import pytest

from app.pdf import engine_name
from app.resume_data import TEMPLATE_IDS
from tests.conftest import post, start_resume

PNG_1PX = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def test_home_page(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Stand out with a professionally designed resume" in html
    for t in TEMPLATE_IDS:
        assert f"/templates/{t}/sample" in html


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"
    assert r.get_json()["database"] == "ok"


@pytest.mark.parametrize("template", TEMPLATE_IDS)
def test_template_samples_render(client, template):
    r = client.get(f"/templates/{template}/sample")
    assert r.status_code == 200
    assert "Emily Williams" in r.get_data(as_text=True)


def test_unknown_template_404(client):
    assert client.get("/templates/nope/sample").status_code == 404


def test_post_without_csrf_is_rejected(client):
    r = client.post("/start", data={"template": "modern"})
    assert r.status_code == 400


def test_guest_wizard_flow(client):
    rid = start_resume(client, "modern")
    base = f"/resume/{rid}"

    r = post(client, f"{base}/personal", {"full_name": "Karan Singh", "job_title": "DevOps Engineer",
                                          "email": "karan@example.com", "nav": "next"})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"{base}/summary")

    post(client, f"{base}/summary", {"summary": "I automate deployments."})
    # two education blocks: the same field names repeat, one empty block is ignored
    post(client, f"{base}/education", {
        "degree": ["B.Tech CSE", "12th", ""], "school": ["GNDEC", "DAV School", ""],
        "location": ["Ludhiana", "", ""], "start": ["2022", "2020", ""],
        "end": ["2026", "2022", ""], "details": ["CGPA 8.4", "", ""],
    })
    post(client, f"{base}/experience", {"role": ["DevOps Intern"], "company": ["Acme"], "location": [""],
                                        "start": ["Jun 2025"], "end": ["Aug 2025"],
                                        "details": ["Built CI/CD\n- Wrote Dockerfiles"]})
    post(client, f"{base}/skills", {"skills": "Docker, Linux\nGit, docker", "languages": "English, Punjabi"})
    r = post(client, f"{base}/finish", {"template": "creative", "nav": "finish"})
    assert r.status_code == 302

    html = client.get(f"{base}/view").get_data(as_text=True)
    assert "Karan Singh" in html and "DevOps Engineer" in html
    assert "GNDEC" in html and "DAV School" in html
    assert "Wrote Dockerfiles" in html
    assert html.count("Docker</span>") == 1  # duplicates removed
    assert "linear-gradient" in html  # creative template was saved

    # every step page renders with the saved data
    for step in ["personal", "summary", "education", "experience", "projects", "skills", "certificates", "finish"]:
        assert client.get(f"{base}/{step}").status_code == 200


def test_back_button_goes_to_previous_step(client):
    rid = start_resume(client)
    r = post(client, f"/resume/{rid}/summary", {"summary": "x", "nav": "back"})
    assert r.headers["Location"].endswith(f"/resume/{rid}/personal")


def test_name_is_required(client):
    rid = start_resume(client)
    r = post(client, f"/resume/{rid}/personal", {"full_name": "  "})
    assert r.status_code == 400
    assert "Please enter your full name" in r.get_data(as_text=True)


def test_photo_upload(client):
    rid = start_resume(client)
    bad = post(client, f"/resume/{rid}/personal",
               {"full_name": "A", "photo": (io.BytesIO(b"not an image"), "x.png")},
               content_type="multipart/form-data")
    assert bad.status_code == 400
    ok = post(client, f"/resume/{rid}/personal",
              {"full_name": "A", "photo": (io.BytesIO(PNG_1PX), "me.png")},
              content_type="multipart/form-data")
    assert ok.status_code == 302
    html = client.get(f"/resume/{rid}/view?template=modern").get_data(as_text=True)
    assert "data:image/png;base64," in html


def test_other_people_cannot_open_my_resume(client, other_client):
    rid = start_resume(client)
    assert client.get(f"/resume/{rid}/personal").status_code == 200
    assert other_client.get(f"/resume/{rid}/personal").status_code == 404
    assert other_client.get(f"/resume/{rid}/view").status_code == 404
    assert other_client.get(f"/resume/{rid}/pdf").status_code == 404


def test_signup_saves_guest_resume_to_account(client):
    rid = start_resume(client)
    post(client, f"/resume/{rid}/personal", {"full_name": "Guest Person"})
    r = post(client, "/signup", {"name": "Karan", "email": "Karan@Example.com",
                                 "password": "secret123", "confirm": "secret123"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard")
    dash = client.get("/dashboard").get_data(as_text=True)
    assert "Guest Person" in dash

    # log out and back in: resume is still there
    post(client, "/logout")
    assert client.get("/dashboard").status_code == 302
    r = post(client, "/login", {"email": "karan@example.com", "password": "secret123"})
    assert r.status_code == 302
    assert "Guest Person" in client.get("/dashboard").get_data(as_text=True)


def test_signup_validation(client):
    r = post(client, "/signup", {"name": "K", "email": "bad", "password": "secret123", "confirm": "secret123"})
    assert "valid email" in r.get_data(as_text=True)
    r = post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "short", "confirm": "short"})
    assert "at least 8" in r.get_data(as_text=True)
    post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    post(client, "/logout")
    r = post(client, "/signup", {"name": "K2", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    assert "already exists" in r.get_data(as_text=True)


def test_wrong_password(client):
    post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    post(client, "/logout")
    r = post(client, "/login", {"email": "k@e.com", "password": "wrong-pass"})
    assert r.status_code == 200 and "Wrong email or password" in r.get_data(as_text=True)


def test_logged_in_user_resume_and_delete(client, other_client):
    post(client, "/signup", {"name": "Karan", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    rid = start_resume(client)
    # name and email are pre-filled from the account
    assert 'value="Karan"' in client.get(f"/resume/{rid}/personal").get_data(as_text=True)
    assert other_client.get(f"/resume/{rid}/view").status_code == 404
    r = post(client, f"/resume/{rid}/delete")
    assert r.status_code == 302
    assert client.get(f"/resume/{rid}/view").status_code == 404


def test_open_redirect_blocked(client):
    post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    post(client, "/logout")
    r = post(client, "/login?next=//evil.example.com", {"email": "k@e.com", "password": "secret123"})
    assert r.headers["Location"].endswith("/dashboard")
    post(client, "/logout")
    r = post(client, "/login?next=/\\evil.example.com", {"email": "k@e.com", "password": "secret123"})
    assert r.headers["Location"].endswith("/dashboard")


def test_resume_urls_are_unguessable_and_isolated(client, other_client):
    post(client, "/signup", {"name": "Alice", "email": "alice@e.com", "password": "secret123", "confirm": "secret123"})
    rid = start_resume(client)
    assert not rid.isdigit()
    assert len(rid) >= 32
    assert client.get("/resume/1/personal").status_code == 404
    assert client.get("/resume/1/view").status_code == 404

    post(other_client, "/signup", {"name": "Bob", "email": "bob@e.com", "password": "secret123", "confirm": "secret123"})
    assert other_client.get(f"/resume/{rid}/personal").status_code == 404
    assert post(other_client, f"/resume/{rid}/personal", {"full_name": "Hacked"}).status_code == 404
    assert other_client.get(f"/resume/{rid}/view").status_code == 404
    assert other_client.get(f"/resume/{rid}/pdf").status_code == 404
    assert post(other_client, f"/resume/{rid}/delete").status_code == 404
    # Original owner still has the resume intact
    assert client.get(f"/resume/{rid}/personal").status_code == 200


def test_logout_clears_guest_token_between_users(client, other_client):
    rid = start_resume(client)
    post(client, "/signup", {"name": "Alice", "email": "a@e.com", "password": "secret123", "confirm": "secret123"})
    with client.session_transaction() as s:
        assert "guest_token" not in s
    post(client, "/logout")
    with client.session_transaction() as s:
        assert "guest_token" not in s

    # Even if Alice logs back in, she cannot access another guest's resume by URL
    other_rid = start_resume(other_client)
    post(client, "/login", {"email": "a@e.com", "password": "secret123"})
    assert client.get(f"/resume/{rid}/personal").status_code == 200
    assert client.get(f"/resume/{other_rid}/personal").status_code == 404


def test_login_rate_limiting_by_ip(client):
    post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    post(client, "/logout")

    for _ in range(5):
        r = post(client, "/login", {"email": "k@e.com", "password": "wrong"})
        assert r.status_code == 200

    blocked = post(client, "/login", {"email": "k@e.com", "password": "secret123"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert "Too many attempts" in blocked.get_data(as_text=True)


def test_login_rate_limiting_by_email_across_ips_and_window_expiry(app, client, other_client, monkeypatch):
    app.config["LOGIN_RATE_WINDOW"] = 60
    app.config["LOGIN_EMAIL_RATE_WINDOW"] = 300
    now = [1000.0]
    monkeypatch.setattr("app.rate_limit._now", lambda: now[0])

    post(client, "/signup", {"name": "K", "email": "victim@e.com", "password": "secret123", "confirm": "secret123"})
    post(client, "/logout")

    # 5 failed logins for the same email from IP 1
    for _ in range(5):
        r = post(
            client,
            "/login",
            {"email": "victim@e.com", "password": "wrong"},
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
        )
        assert r.status_code == 200

    # Different IP targeting the same email is still blocked
    blocked = post(
        other_client,
        "/login",
        {"email": "victim@e.com", "password": "secret123"},
        environ_base={"REMOTE_ADDR": "10.0.0.2"},
    )
    assert blocked.status_code == 429

    # After window expires, login succeeds
    now[0] += 301.0
    ok = post(
        other_client,
        "/login",
        {"email": "victim@e.com", "password": "secret123"},
        environ_base={"REMOTE_ADDR": "10.0.0.2"},
    )
    assert ok.status_code == 302 and ok.headers["Location"].endswith("/dashboard")


def test_signup_rate_limiting(client):
    for i in range(5):
        r = post(client, "/signup", {"name": "K", "email": "bad", "password": "short", "confirm": "short"})
        assert r.status_code == 200
    blocked = post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_security_headers(client):
    r = client.get("/login")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert r.headers["Cache-Control"] == "no-store"


def test_legacy_db_migration_adds_public_id(tmp_path):
    import sqlite3
    from app import create_app, db
    from app.models import Resume

    db_file = tmp_path / "legacy.db"
    con = sqlite3.connect(db_file)
    con.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, "
        "email VARCHAR(255) NOT NULL, password_hash VARCHAR(255) NOT NULL, created_at DATETIME)"
    )
    con.execute(
        "CREATE TABLE resumes (id INTEGER PRIMARY KEY, user_id INTEGER, guest_token VARCHAR(64), "
        "template VARCHAR(30) NOT NULL, data TEXT NOT NULL, created_at DATETIME, updated_at DATETIME)"
    )
    con.execute("INSERT INTO resumes (id, template, data) VALUES (1, 'classic', '{}')")
    con.commit()
    con.close()

    migrated_app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file}",
        "SECRET_KEY": "test",
    })
    with migrated_app.app_context():
        r = db.session.get(Resume, 1)
        assert r.public_id and len(r.public_id) == 32
        db.drop_all()


def test_password_stored_as_scrypt_and_legacy_rehashed(app, client):
    from werkzeug.security import generate_password_hash
    from app import db
    from app.models import User

    post(client, "/signup", {"name": "K", "email": "k@e.com", "password": "secret123", "confirm": "secret123"})
    with app.app_context():
        user = User.query.filter_by(email="k@e.com").first()
        assert user.password_hash.startswith("scrypt:32768:8:1$")
        assert "secret123" not in user.password_hash
        # Simulate an older pbkdf2 hash and verify it upgrades on next login
        user.password_hash = generate_password_hash("secret123", method="pbkdf2:sha256:10000")
        db.session.commit()

    post(client, "/logout")
    r = post(client, "/login", {"email": "k@e.com", "password": "secret123"})
    assert r.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="k@e.com").first()
        assert user.password_hash.startswith("scrypt:32768:8:1$")


def test_resume_data_encrypted_at_rest_and_owner_bound(app, client, other_client):
    from app import db
    from app.models import Resume, User

    post(client, "/signup", {"name": "Alice", "email": "alice@e.com", "password": "secret123", "confirm": "secret123"})
    rid = start_resume(client)
    post(client, f"/resume/{rid}/personal", {"full_name": "Alice Secret", "email": "alice@e.com"})
    post(client, f"/resume/{rid}/summary", {"summary": "Confidential career summary"})

    post(other_client, "/signup", {"name": "Bob", "email": "bob@e.com", "password": "secret123", "confirm": "secret123"})

    with app.app_context():
        resume = Resume.query.filter_by(public_id=rid).first()
        assert resume.data.startswith("enc:v1:")
        assert "Alice Secret" not in resume.data
        assert "Confidential career summary" not in resume.data
        assert resume.content["personal"]["full_name"] == "Alice Secret"

        # Tampering with owner binding (reassigning user_id in DB) fails authentication
        bob = User.query.filter_by(email="bob@e.com").first()
        resume.user_id = bob.id
        with pytest.raises(ValueError, match="Ciphertext authentication failed"):
            _ = resume.content


def test_tampered_ciphertext_rejected(app, client):
    from app.models import Resume

    rid = start_resume(client)
    post(client, f"/resume/{rid}/personal", {"full_name": "Guest Name"})
    with app.app_context():
        resume = Resume.query.filter_by(public_id=rid).first()
        assert resume.data.startswith("enc:v1:")
        # Flip last character of base64 payload
        last = "A" if resume.data[-1] != "A" else "B"
        resume.data = resume.data[:-1] + last
        with pytest.raises(ValueError):
            _ = resume.content


def test_signup_rejects_excessive_password_length(client):
    too_long = "a" * 129
    r = post(client, "/signup", {"name": "K", "email": "k@e.com", "password": too_long, "confirm": too_long})
    assert r.status_code == 200
    assert "at most 128" in r.get_data(as_text=True)


@pytest.mark.skipif(engine_name() is None, reason="no PDF engine on this machine")
def test_pdf_download(client):
    rid = start_resume(client)
    post(client, f"/resume/{rid}/personal", {"full_name": "Karan Singh"})
    r = client.get(f"/resume/{rid}/pdf?template=professional")
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data.startswith(b"%PDF")
    assert 'filename="Karan-Singh-resume.pdf"' in r.headers["Content-Disposition"]
