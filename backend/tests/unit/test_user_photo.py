"""A user can set, replace, and clear only their own profile photo."""
import base64

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import AccountBase, get_account_db
from app.user_manager.dependencies import get_current_um_user
from app.user_manager.models.account_models import (
    UmAccountRoleAssignment,
    UmUser,
    UmUserPhoto,
)
from app.user_manager.routes.auth_routes import router

ACCOUNT = "00000000-0000-0000-0000-0000000000aa"
ANA = "00000000-0000-0000-0000-000000000001"
BEN = "00000000-0000-0000-0000-000000000002"
URL = "/api/um/auth/me/photo"


def _data_url(media_type: str, raw: bytes) -> str:
    return f"data:{media_type};base64,{base64.b64encode(raw).decode()}"


JPEG = _data_url("image/jpeg", b"\xff\xd8\xff\xe0photo")
PNG = _data_url("image/png", b"\x89PNG\r\n\x1a\nphoto")


@pytest.fixture
def api():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    AccountBase.metadata.create_all(
        engine,
        tables=[UmUser.__table__, UmUserPhoto.__table__, UmAccountRoleAssignment.__table__],
    )
    session = sessionmaker(bind=engine)()
    for user_id, email in ((ANA, "ana@example.com"), (BEN, "ben@example.com")):
        session.add(UmUser(id=user_id, account_id=ACCOUNT, email=email, status="active"))
    session.commit()

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_account_db] = lambda: session
    client = TestClient(app)

    def sign_in(user):
        app.dependency_overrides[get_current_um_user] = lambda: user

    client.sign_in = lambda user_id: sign_in(session.get(UmUser, user_id))
    client.sign_in_as = sign_in
    client.sign_in(ANA)
    yield client
    session.close()


def _my_photo(api):
    response = api.get("/api/um/auth/me")
    assert response.status_code == 200
    return response.json()["photo"]


def test_set_replace_and_clear(api):
    assert _my_photo(api) is None
    for photo in (JPEG, PNG):
        response = api.put(URL, json={"photo": photo})
        assert response.status_code == 200
        assert response.json() == {"photo": photo}
        assert _my_photo(api) == photo
    assert api.put(URL, json={"photo": None}).status_code == 200
    assert _my_photo(api) is None
    assert api.put(URL, json={"photo": None}).status_code == 200


def test_photo_belongs_to_the_signed_in_user(api):
    api.put(URL, json={"photo": JPEG})
    api.sign_in(BEN)
    assert _my_photo(api) is None
    api.put(URL, json={"photo": PNG})
    api.sign_in(ANA)
    assert _my_photo(api) == JPEG


@pytest.mark.parametrize(
    "photo",
    [
        "not a data url",
        "https://example.com/me.jpg",
        "data:image/jpeg;base64,***",
        _data_url("image/svg+xml", b"<svg onload='alert(1)'/>"),
        _data_url("image/jpeg", b"<html></html>"),
        _data_url("image/jpeg", b""),
    ],
)
def test_rejects_anything_but_a_real_image(api, photo):
    assert api.put(URL, json={"photo": photo}).status_code == 400
    assert _my_photo(api) is None


def test_rejects_large_photo(api):
    big = _data_url("image/jpeg", b"\xff\xd8\xff" + b"0" * 200_000)
    assert api.put(URL, json={"photo": big}).status_code == 413
    assert _my_photo(api) is None


def test_service_principal_cannot_set_a_photo(api):
    api.sign_in_as(UmUser(
        id="00000000-0000-0000-0000-000000000009",
        account_id=ACCOUNT,
        email="app@serviceprincipal.compassx.local",
        status="active",
    ))
    assert api.put(URL, json={"photo": JPEG}).status_code == 403


def test_photo_needs_sign_in(api):
    api.app.dependency_overrides.pop(get_current_um_user)
    assert api.put(URL, json={"photo": JPEG}).status_code == 401
