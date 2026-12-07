from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

_s = get_settings()
engine = create_engine(_s.effective_database_url, pool_pre_ping=True, future=True, pool_size=_s.db_pool_size,
                       max_overflow=_s.db_max_overflow, pool_recycle=_s.db_pool_recycle_seconds)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---- Soft-deleted bookings are invisible to every query (requester, engineer, calendars, counts, Spark ...).
# Admin screens that must see them set session.info["include_deleted"] = True (or the execution option).
from sqlalchemy import event  # noqa: E402
from sqlalchemy.orm import Session as _Session, with_loader_criteria  # noqa: E402


@event.listens_for(_Session, "do_orm_execute")
def _hide_deleted_bookings(state) -> None:
    if (state.is_select and not state.is_column_load and not state.is_relationship_load
            and not state.execution_options.get("include_deleted") and not state.session.info.get("include_deleted")):
        from .models import Booking

        state.statement = state.statement.options(with_loader_criteria(Booking, Booking.deleted_at.is_(None), include_aliases=True))
