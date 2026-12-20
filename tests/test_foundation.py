from datetime import date
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import APP_DIR, ROOT
from app.main import app
from app.models import Photo, Plant, User
from app.services.storage import prepare_photos


def test_private_storage(tmp_path):
    directory = prepare_photos(tmp_path / "photos")
    assert directory.is_dir()
    assert not list(directory.iterdir())
    assert prepare_photos(directory) == directory


def test_reject_public_storage():
    with pytest.raises(ValueError):
        prepare_photos(APP_DIR / "static" / "photos")


@pytest.mark.anyio
async def test_home_and_assets():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        original = (ROOT / "frontend" / "index.html").read_bytes()
        assert b"kaspersky-labs.com" not in page.content
        assert b"ReactDOM.createRoot" in page.content
        assert page.content == original
        assert (await client.get("/static/api.js")).status_code == 200
        assert (await client.get("/frontend/index.html")).status_code == 404
        assert (await client.get("/storage/photos/example.jpg")).status_code == 404


@pytest.mark.anyio
async def test_postgres_startup_and_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_DIR", str(tmp_path))
    async with app.router.lifespan_context(app):
        assert app.state.photo_dir == tmp_path.resolve()
        # Закрытие сессии без commit откатывает тестовые записи.
        with Session(app.state.engine) as session:
            user = User(login=uuid4().hex, password_hash="test")
            session.add(user)
            session.flush()
            plant = Plant(owner_id=user.id, name="Фикус", last_watered=date.today(), interval_days=5)
            session.add(plant)
            session.flush()
            photo = Photo(plant_id=plant.id, storage_key=uuid4().hex)
            session.add(photo)
            query = (
                select(User.login)
                .join(Plant)
                .join(Photo)
                .where(Photo.storage_key == photo.storage_key)
            )
            assert session.scalar(query) == user.login
