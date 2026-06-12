from datetime import datetime, timezone

from app.db.database import Base


def utcnow() -> datetime:
    """Retorna datetime atual em UTC sem timezone — compatível com PostgreSQL (TIMESTAMP)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
