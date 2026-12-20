from datetime import date

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from app.models import Photo, Plant, Watering
from app.schemas.accounts import PlantData
from app.services.accounts import CurrentUser, Database
from app.services.watering import next_watering

router = APIRouter(prefix="/api/plants")


def card(plant: Plant):
    return {
        "id": str(plant.id),
        "name": plant.name,
        "species": plant.species,
        "lastWatered": plant.last_watered,
        "intervalDays": plant.interval_days,
        "nextWaterDate": next_watering(plant.last_watered, plant.interval_days),
        "waterings": [{"day": event.day, "nextDate": event.next_date} for event in plant.waterings],
        "addedDate": plant.added_date,
        "image": plant.image,
        "personality": plant.personality,
    }


def owned_plant(plant_id: int, user: CurrentUser, db: Database):
    plant = db.scalar(select(Plant).where(Plant.id == plant_id, Plant.owner_id == user.id))
    if plant is None:
        raise HTTPException(404, "Растение не найдено")
    return plant


@router.get("")
def collection(user: CurrentUser, db: Database):
    plants = db.scalars(select(Plant).options(selectinload(Plant.waterings))
                        .where(Plant.owner_id == user.id).order_by(Plant.id.desc()))
    return [card(plant) for plant in plants]


@router.get("/{plant_id}")
def get_plant(plant_id: int, user: CurrentUser, db: Database):
    return card(owned_plant(plant_id, user, db))


@router.post("/{plant_id}/water")
def water(plant_id: int, user: CurrentUser, db: Database):
    plant = owned_plant(plant_id, user, db)
    plant.last_watered = date.today()
    db.execute(insert(Watering).values(
        plant_id=plant.id, day=plant.last_watered,
        next_date=next_watering(plant.last_watered, plant.interval_days),
    ).on_conflict_do_nothing())
    db.commit()
    return card(plant)


@router.post("", status_code=201)
def create(data: PlantData, user: CurrentUser, db: Database):
    plant = Plant(owner_id=user.id, **data.model_dump())
    db.add(plant)
    db.commit()
    return card(plant)


@router.put("/{plant_id}")
def update(plant_id: int, data: PlantData, user: CurrentUser, db: Database):
    plant = owned_plant(plant_id, user, db)
    for field, value in data.model_dump().items():
        setattr(plant, field, value)
    db.commit()
    return card(plant)


@router.delete("/{plant_id}", status_code=204)
def remove(plant_id: int, user: CurrentUser, db: Database, request: Request):
    plant = owned_plant(plant_id, user, db)
    keys = db.scalars(delete(Photo).where(Photo.plant_id == plant.id).returning(Photo.storage_key)).all()
    db.delete(plant)
    db.commit()
    for key in keys:
        (request.app.state.photo_dir / key).unlink(missing_ok=True)
