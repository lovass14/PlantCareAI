from datetime import date

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic.alias_generators import to_camel

from app.services.watering import next_watering


class Credentials(BaseModel):
    login: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=256)

    @field_validator("login", mode="before")
    @classmethod
    def trim_login(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def require_password(cls, value: SecretStr):
        if not value.get_secret_value().strip():
            raise ValueError("Введите пароль")
        return value


class PlantData(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    species: str = Field(default="", max_length=160)
    last_watered: date
    interval_days: int = Field(ge=1, le=60, strict=True)
    personality: str = Field(default="", max_length=250)
    image: str = Field(default="", max_length=2048, pattern=r"^(https?://\S+)?$")

    @field_validator("last_watered", mode="before")
    @classmethod
    def check_date(cls, value):
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError("Укажите дату")
        return date.fromisoformat(value)

    @field_validator("interval_days")
    @classmethod
    def check_schedule(cls, value, info):
        if "last_watered" in info.data:
            next_watering(info.data["last_watered"], value)
        return value
