import pytest

from app import create_app, db

CSRF = "test-csrf-token"


@pytest.fixture()
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "SECRET_KEY": "test",
    })
    yield app
    with app.app_context():
        db.drop_all()


def _client(app):
    c = app.test_client()
    with c.session_transaction() as s:
        s["csrf_token"] = CSRF
    return c


@pytest.fixture()
def client(app):
    return _client(app)


@pytest.fixture()
def other_client(app):
    """A second browser with its own session."""
    return _client(app)


def post(client, url, data=None, **kw):
    data = dict(data or {})
    data.setdefault("csrf_token", CSRF)
    return client.post(url, data=data, **kw)


def start_resume(client, template="classic"):
    r = post(client, "/start", {"template": template})
    assert r.status_code == 302
    # /resume/<public_id>/personal
    return r.headers["Location"].split("/")[2]
