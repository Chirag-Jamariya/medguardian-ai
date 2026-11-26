import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    event_type: str,
    *,
    user_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | str | None = None,
    model_version: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            event_type=event_type,
            user_id=user_id,
            patient_id=patient_id,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            model_version=model_version,
            details=details,
        )
    )
