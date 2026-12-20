from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from app.models import Base


def prepare_database(dsn: str) -> Engine:
    url = make_url(dsn).set(drivername="postgresql+psycopg")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            Base.metadata.create_all(conn)
            # create_all не добавляет столбцы в таблицу первого этапа.
            conn.execute(text("""
                ALTER TABLE plants
                  ADD COLUMN IF NOT EXISTS species VARCHAR NOT NULL DEFAULT '',
                  ADD COLUMN IF NOT EXISTS last_watered DATE NOT NULL DEFAULT CURRENT_DATE,
                  ADD COLUMN IF NOT EXISTS interval_days INTEGER NOT NULL DEFAULT 5,
                  ADD COLUMN IF NOT EXISTS added_date DATE NOT NULL DEFAULT CURRENT_DATE,
                  ADD COLUMN IF NOT EXISTS personality VARCHAR NOT NULL DEFAULT '',
                  ADD COLUMN IF NOT EXISTS image VARCHAR NOT NULL DEFAULT ''
            """))
    except Exception:
        engine.dispose()
        raise
    return engine
