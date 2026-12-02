"""Load the fitted pipeline and return ranked condition suggestions."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np


MODEL_PATH = Path(__file__).resolve().parents[1] / "artifacts" / "symptom_model.joblib"


class PredictionUnavailable(Exception):
    """The input cannot be represented by the fitted vocabulary."""


@lru_cache(maxsize=1)
def load_model():
    return joblib.load(MODEL_PATH)


def predict_conditions(symptoms: str) -> list[dict[str, float | str]]:
    """Return the top three labels and model scores for usable input."""
    model = load_model()
    vectorizer = model.named_steps["tfidf"]
    if vectorizer.transform([symptoms]).nnz == 0:
        raise PredictionUnavailable("No terms matched the training vocabulary")

    probabilities = model.predict_proba([symptoms])[0]
    if not np.isfinite(probabilities).all() or len(probabilities) < 3:
        raise PredictionUnavailable("The model returned unusable scores")
    ranked = np.argsort(probabilities)[::-1][:3]
    return [
        {"condition": str(model.classes_[index]), "confidence": float(probabilities[index])}
        for index in ranked
    ]
