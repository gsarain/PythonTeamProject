from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


def test_signup_returns_token_and_hashes_password(client, db: Session):
    resp = client.post("/auth/signup", json={"email": "Bob@Example.com", "password": "s3cret-pass"})
    assert resp.status_code == 201
    assert resp.json()["token_type"] == "bearer"

    user = db.scalar(select(User).where(User.email == "bob@example.com"))
    assert user is not None
    assert user.password_hash != "s3cret-pass"
    assert "s3cret-pass" not in user.password_hash
    assert user.password_hash.startswith("$argon2")


def test_signup_duplicate_email_conflicts(client, make_user):
    make_user("dup@example.com")
    resp = client.post("/auth/signup", json={"email": "DUP@example.com", "password": "another-pw"})
    assert resp.status_code == 409


def test_signup_rejects_short_password(client):
    resp = client.post("/auth/signup", json={"email": "x@example.com", "password": "short"})
    assert resp.status_code == 422


def test_login_success_and_me(client, make_user):
    make_user("carol@example.com", "carol-password")
    resp = client.post(
        "/auth/login", json={"email": "carol@example.com", "password": "carol-password"}
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "carol@example.com"
    assert "password_hash" not in me.json()


def test_login_wrong_password(client, make_user):
    make_user("dave@example.com", "dave-password")
    resp = client.post("/auth/login", json={"email": "dave@example.com", "password": "wrong-pass"})
    assert resp.status_code == 401


def test_login_unknown_user(client):
    resp = client.post("/auth/login", json={"email": "nobody@example.com", "password": "whatever1"})
    assert resp.status_code == 401


def test_protected_route_rejects_missing_and_bad_tokens(client):
    assert client.get("/auth/me").status_code == 401
    bad = client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401


def test_oauth_is_stubbed(client):
    assert client.get("/auth/oauth/google/start").status_code == 501
    assert client.get("/auth/oauth/microsoft/callback").status_code == 501
