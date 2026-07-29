from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app import models


SENSITIVE_METADATA_KEYS = {"csv", "content", "raw", "file", "phone", "id_card", "address"}


class AnalyticsService:
    def record(
        self,
        db: Session,
        *,
        event_name: str,
        anonymous_session_id: str,
        tenant_id: str,
        shop_id: str | None = None,
        sku_code: str | None = None,
        strategy_id: str | None = None,
        experiment_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> models.AnalyticsEvent:
        metadata = self._clean_metadata(metadata or {})
        event = models.AnalyticsEvent(
            shop_id=shop_id,
            tenant_id=tenant_id,
            event_name=event_name,
            anonymous_session_id=anonymous_session_id,
            sku_code=sku_code,
            strategy_id=strategy_id,
            experiment_id=experiment_id,
            metadata_json=metadata,
        )
        db.add(event)
        db.commit()
        db.refresh(event)
        return event

    def _clean_metadata(self, metadata: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for key, value in metadata.items():
            lowered = str(key).lower()
            if any(token in lowered for token in SENSITIVE_METADATA_KEYS):
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                cleaned[str(key)] = value
            else:
                cleaned[str(key)] = str(value)[:200]
        return cleaned
