from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

# ── Engine ────────────────────────────────────────────────────────────────────

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=settings.DEBUG,
)

# Enable WAL mode + foreign keys for every SQLite connection
@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# ── Session ───────────────────────────────────────────────────────────────────

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI dependency — yields a DB session and closes it on exit."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Base ──────────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    pass


# ── FTS5 helpers ──────────────────────────────────────────────────────────────
# The FTS5 virtual table `contracts_fts` is created in the Alembic migration.
# These helpers are used by search services at runtime.

FTS_TABLE = "contracts_fts"
FTS_COLUMNS = ("title", "description", "counterparty_name", "contract_type", "governing_law")


def fts_search(db, query: str, limit: int = 50) -> list[int]:
    """
    Run an FTS5 MATCH query and return matching contract IDs ordered by rank.
    Returns an empty list if the query is blank.
    """
    query = query.strip()
    if not query:
        return []

    # Escape double-quotes inside the query to avoid FTS5 syntax errors
    safe_query = query.replace('"', '""')

    rows = db.execute(
        text(f'SELECT rowid FROM {FTS_TABLE} WHERE {FTS_TABLE} MATCH :q ORDER BY rank'),
        {"q": safe_query},
    ).fetchmany(limit)

    return [row[0] for row in rows]
