from __future__ import annotations

from sqlalchemy.orm import Session

from app import models
from app.schemas import ExperimentCreate


class ExperimentService:
    def create(self, db: Session, shop_id: str, payload: ExperimentCreate) -> models.Experiment:
        experiment = models.Experiment(shop_id=shop_id, **payload.model_dump())
        db.add(experiment)
        db.flush()
        for metric_name, role in ((payload.core_metric, "core"), (payload.guardrail_metric, "guardrail")):
            db.add(models.ExperimentMetric(shop_id=shop_id, experiment_id=experiment.id, metric_name=metric_name, metric_role=role))
        db.commit()
        db.refresh(experiment)
        return experiment
