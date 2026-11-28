from sqlalchemy.ext.asyncio import AsyncSession

from models.audit import AuditLog


def record(
    session: AsyncSession,
    *,
    user_id: str | None,
    action: str,
    target: str | None = None,
    before: object = None,
    after: object = None,
) -> None:
    """Adds an audit row to the caller's transaction (committed with the change itself)."""
    session.add(AuditLog(user_id=user_id, action=action, target=target, before=before, after=after))
