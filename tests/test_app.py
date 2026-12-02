"""Acceptance checks for the form, results, errors, and PDF download."""

import pytest

from healthtrack.web import create_app


SUGGESTIONS = [
    {"condition": "common cold", "confidence": 0.62},
    {"condition": "allergy", "confidence": 0.24},
    {"condition": "bronchial asthma", "confidence": 0.08},
]


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "PREDICTOR": lambda symptoms: SUGGESTIONS})
    return app.test_client()


def test_empty_symptoms_show_required_message(client):
    for symptoms in ("", "   \n   "):
        response = client.post("/predict", data={"symptoms": symptoms})
        assert response.status_code == 400
        assert b"Please enter at least one symptom" in response.data


def test_results_show_three_ranked_conditions_and_scores(client):
    response = client.post("/predict", data={"symptoms": "I have a cough and a sore throat"})
    assert response.status_code == 200
    assert b"Top 3 matches" in response.data
    for label, score in ((b"Common Cold", b"62.0%"), (b"Allergy", b"24.0%"), (b"Bronchial Asthma", b"8.0%")):
        assert label in response.data
        assert score in response.data
    assert b"Save result" in response.data
    assert b"Download PDF report" in response.data


def test_prediction_unavailable_shows_exact_message():
    from healthtrack.predictor import PredictionUnavailable

    def unavailable(_symptoms):
        raise PredictionUnavailable()

    client = create_app({"TESTING": True, "PREDICTOR": unavailable}).test_client()
    response = client.post("/predict", data={"symptoms": "unknown words"})
    assert response.status_code == 422
    assert b"Unable to predict conditions at this time" in response.data


def test_unexpected_model_error_is_handled():
    def broken(_symptoms):
        raise RuntimeError("model failed")

    client = create_app({"TESTING": True, "PREDICTOR": broken}).test_client()
    response = client.post("/predict", data={"symptoms": "cough"})
    assert response.status_code == 503
    assert b"Unable to predict conditions at this time" in response.data


def test_download_is_a_pdf(client):
    response = client.post("/report", data={"symptoms": "cough and sore throat"})
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF-")
    assert "attachment" in response.headers["Content-Disposition"]


def test_saved_history_page_is_available(client):
    response = client.get("/saved")
    assert response.status_code == 200
    assert b"Saved results" in response.data
    assert b"saved-list" in response.data
