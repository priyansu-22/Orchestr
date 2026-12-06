import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import router as api_router
from app.intel_api import router as intel_api_router
from app.memory_api import router as memory_api_router
from app.plans_api import router as plans_api_router
from app.scheduler.service import recover_interrupted_jobs, scheduler_loop
from app.config import get_settings
from app.database import Base, check_database, engine
from app import models  # noqa: F401  (register tables on Base.metadata)

logger = logging.getLogger("orchestr")


# Columns added after initial release — create_all() never alters existing
# tables, so apply idempotent ADD COLUMN IF NOT EXISTS on startup.
_COLUMN_MIGRATIONS = [
    ("messages", "tool_events", "JSON"),
    ("tool_calls", "plan_id", "VARCHAR(36)"),
    ("session_prefs", "proactive_enabled", "BOOLEAN DEFAULT TRUE"),
    ("session_prefs", "notifications_enabled", "BOOLEAN DEFAULT TRUE"),
    ("scheduled_jobs", "run_claimed_at", "TIMESTAMP WITH TIME ZONE"),
]


def _ensure_columns() -> None:
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError, ProgrammingError

    is_pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        for table, column, ddl in _COLUMN_MIGRATIONS:
            if is_pg:
                conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {ddl}")
                )
            else:
                # SQLite lacks ADD COLUMN IF NOT EXISTS — tolerate duplicate errors
                try:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                except (OperationalError, ProgrammingError):
                    pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        Base.metadata.create_all(engine)
        _ensure_columns()
    except Exception:
        logger.warning("Could not create tables; database may be unavailable.")
    try:
        recover_interrupted_jobs()
    except Exception:
        logger.warning("Scheduler recovery failed", exc_info=True)
    import asyncio

    task = asyncio.create_task(scheduler_loop(get_settings().scheduler_interval_seconds))
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Orchestr API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(memory_api_router)
app.include_router(plans_api_router)
app.include_router(intel_api_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db")
def health_db() -> dict[str, str]:
    return {"database": "up" if check_database() else "down"}
