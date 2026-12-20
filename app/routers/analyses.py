from io import BytesIO
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import select

from app.models import Analysis, Photo, Plant
from app.routers.plants import owned_plant
from app.services.accounts import CurrentUser, Database
from app.services.storage import owned_photo

router = APIRouter(prefix="/api")
MAX_BYTES = 10 * 1024 * 1024
FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


def validate_image(data, mime):
    try:
        with Image.open(BytesIO(data), formats=[FORMATS[mime]]) as image:
            if image.width * image.height > 32_000_000:
                raise HTTPException(413, "Разрешение фото превышает 32 мегапикселя")
            image.verify()
        with Image.open(BytesIO(data), formats=[FORMATS[mime]]) as image:
            image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Файл повреждён или не соответствует формату изображения") from None


def entry(analysis, plant):
    return {
        "id": analysis.photo_id,
        "plantId": str(plant.id),
        "image": f"/api/photos/{analysis.photo_id}",
        "createdAt": analysis.created_at,
        **analysis.result,
    }


@router.get("/analyses")
def history(user: CurrentUser, db: Database):
    rows = db.execute(
        select(Analysis, Plant)
        .join(Photo, Photo.id == Analysis.photo_id)
        .join(Plant, Plant.id == Photo.plant_id)
        .where(Plant.owner_id == user.id)
        .order_by(Analysis.created_at.desc(), Analysis.photo_id.desc())
    )
    return [entry(analysis, plant) for analysis, plant in rows]


@router.get("/photos/{photo_id}")
def download(photo_id: int, request: Request, user: CurrentUser, db: Database):
    photo = owned_photo(db, user.id, photo_id)
    if photo is None:
        raise HTTPException(404, "Фото не найдено")
    path = request.app.state.photo_dir / photo.storage_key
    if not path.is_file():
        raise HTTPException(404, "Фото не найдено")
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/plants/{plant_id}/analyses", status_code=201)
async def upload(plant_id: int, request: Request, user: CurrentUser, db: Database):
    mime = request.headers.get("content-type", "").split(";")[0].lower()
    if mime not in FORMATS:
        raise HTTPException(415, "Выберите фотографию JPG, JPEG или PNG")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "Размер фотографии не должен превышать 10 МБ")
        data.extend(chunk)
    return await run_in_threadpool(save_analysis, plant_id, request, user, db, data, mime)


def save_analysis(plant_id, request, user, db, data, mime):
    plant = owned_plant(plant_id, user, db)
    validate_image(data, mime)
    key = uuid4().hex + (".png" if mime == "image/png" else ".jpg")
    path = request.app.state.photo_dir / key
    try:
        path.write_bytes(data)
        result = request.app.state.analyzer.analyze(path)
        photo = Photo(plant_id=plant.id, storage_key=key)
        db.add(photo)
        db.flush()
        analysis = Analysis(photo_id=photo.id, result=result.model_dump())
        db.add(analysis)
        db.flush()
        response = entry(analysis, plant)
        db.commit()
        return response
    except Exception as error:
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(500, "Не удалось обработать фото. Попробуйте ещё раз.") from error
