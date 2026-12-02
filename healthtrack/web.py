"""Flask routes for symptom entry, results, saved history, and PDF download."""

from __future__ import annotations

from datetime import datetime, timezone

from flask import Flask, current_app, render_template, request, send_file

from healthtrack.predictor import PredictionUnavailable, predict_conditions
from healthtrack.report import create_pdf


EMPTY_MESSAGE = "Please enter at least one symptom"
PREDICTION_MESSAGE = "Unable to predict conditions at this time"
MAX_SYMPTOM_LENGTH = 2000


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.update(PREDICTOR=predict_conditions)
    if test_config:
        app.config.update(test_config)

    @app.get("/")
    def index():
        return render_template("index.html", symptoms="")

    def get_predictions():
        symptoms = request.form.get("symptoms", "").strip()
        if not symptoms:
            return symptoms, None, EMPTY_MESSAGE, 400
        if len(symptoms) > MAX_SYMPTOM_LENGTH:
            return symptoms, None, "Please keep your description under 2,000 characters", 400
        try:
            predictions = current_app.config["PREDICTOR"](symptoms)
            if len(predictions) != 3:
                raise PredictionUnavailable("The model did not return three conditions")
        except PredictionUnavailable:
            return symptoms, None, PREDICTION_MESSAGE, 422
        except Exception:
            current_app.logger.exception("Prediction failed")
            return symptoms, None, PREDICTION_MESSAGE, 503
        return symptoms, predictions, None, 200

    @app.post("/predict")
    def predict():
        symptoms, predictions, error, status = get_predictions()
        if error:
            return render_template("index.html", symptoms=symptoms, error=error), status
        return render_template(
            "results.html",
            symptoms=symptoms,
            predictions=predictions,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

    @app.post("/report")
    def report():
        symptoms, predictions, error, status = get_predictions()
        if error:
            return render_template("index.html", symptoms=symptoms, error=error), status
        created_at = datetime.now(timezone.utc)
        pdf = create_pdf(symptoms, predictions, created_at)
        return send_file(
            pdf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"healthtrack-results-{created_at:%Y%m%d}.pdf",
        )

    @app.get("/saved")
    def saved():
        return render_template("saved.html")

    return app
