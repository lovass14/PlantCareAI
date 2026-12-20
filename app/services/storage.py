from pathlib import Path
from tempfile import TemporaryFile

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import APP_DIR
from app.models import Photo, Plant


def owned_photo(db: Session, owner_id: int, photo_id: int) -> Photo | None:
    return db.scalar(
        select(Photo).join(Plant).where(Photo.id == photo_id, Plant.owner_id == owner_id)
    )


def prepare_photos(directory: Path) -> Path:
    directory = directory.resolve()
    static = (APP_DIR / "static").resolve()
    if directory.is_relative_to(static):
        raise ValueError("Фотографии нельзя хранить в публичной статике")
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryFile(dir=directory) as probe:
        probe.write(b"ok")
    return directory
