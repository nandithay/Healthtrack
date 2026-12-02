"""Evaluate the saved model without retraining it.

Run from the repository root with ``python -m scripts.evaluate_model``.
The command prints a concise summary and writes files under ``evaluation/``.
"""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, log_loss

from scripts.train_model import (
    ARTIFACTS,
    ROOT,
    clean_and_group,
    expected_calibration_error,
    held_out_split,
    load_source,
    top_three_accuracy,
)


OUTPUT = ROOT / "evaluation"
MODEL_PATH = ARTIFACTS / "symptom_model.joblib"
TRAINING_METRICS_PATH = ARTIFACTS / "metrics.json"


def load_saved_model():
    if not MODEL_PATH.is_file():
        raise FileNotFoundError(f"Model artifact not found: {MODEL_PATH}. Run python -m scripts.train_model first.")
    model = joblib.load(MODEL_PATH)
    if not hasattr(model, "predict_proba") or not hasattr(model, "classes_"):
        raise ValueError("The saved artifact is not a fitted probability classifier")
    return model


def check_model_settings(model) -> None:
    """Catch an artifact accidentally replaced after the recorded training run."""
    if not TRAINING_METRICS_PATH.is_file():
        return
    settings = json.loads(TRAINING_METRICS_PATH.read_text(encoding="utf-8"))["selected_settings"]
    actual_ngrams = tuple(model.named_steps["tfidf"].ngram_range)
    actual_c = float(model.named_steps["classifier"].C)
    if actual_ngrams != tuple(settings["ngram_range"]) or actual_c != float(settings["C"]):
        raise ValueError("The saved model does not match artifacts/metrics.json; retrain before evaluating")


def report_markdown(summary: dict, per_condition: pd.DataFrame) -> str:
    weakest = per_condition.sort_values("f1_score").head(3)
    weak_rows = "\n".join(
        f"| {row.condition} | {row.f1_score:.2f} | {int(row.support)} |"
        for row in weakest.itertuples(index=False)
    )
    return f"""# HealthTrack AI model evaluation

Run `python -m scripts.evaluate_model` from the project root to regenerate this report. The command **loads the saved model**; it does not train a new one.

## Evaluation set

- Gretel source examples: **{summary['source_rows']}**
- Clean examples after exact-duplicate removal: **{summary['clean_rows']}**
- Training examples: **{summary['train_rows']}**
- Held-out test examples: **{summary['test_rows']}**
- Condition labels: **{summary['classes']}**
- Similarity groups shared between training and test: **{summary['shared_similarity_groups']}**

## Headline metrics

| Metric | Result | Meaning |
| --- | ---: | --- |
| Top-one accuracy | {summary['top_one_accuracy']:.1%} ({summary['top_one_correct']}/{summary['test_rows']}) | The highest-ranked condition matches the dataset label. |
| Top-three accuracy | {summary['top_three_accuracy']:.1%} ({summary['top_three_correct']}/{summary['test_rows']}) | The dataset label appears among the three displayed conditions. |
| Macro F1 | {summary['macro_f1']:.3f} | F1 averaged equally across all condition labels. |
| Weighted F1 | {summary['weighted_f1']:.3f} | F1 averaged according to the number of test examples per label. |
| Log loss | {summary['log_loss']:.3f} | Penalizes probability assigned away from the correct label; lower is better. |
| Top-class ECE | {summary['top_class_ece']:.3f} | Rough confidence-versus-accuracy gap across 10 score bins; lower is better. |

## Three lowest per-condition F1 values

| Condition | F1 | Test examples |
| --- | ---: | ---: |
{weak_rows}

The complete per-condition precision, recall, F1, and support are in `per_condition.csv`. `confusion_matrix.csv` shows actual labels by row and predicted top-one labels by column. `errors.csv` lists the top-one mistakes for review.

## How to explain these results

The model uses word-level TF-IDF features and multiclass logistic regression. It was selected using grouped cross-validation on training data. The test split has no token-similarity groups shared with training, reducing obvious duplicate leakage. Top-three accuracy measures the exact behavior of the results page.

These are **exploratory metrics on mock data**, not clinical performance. The dataset includes repeated language patterns and LLM-rewritten descriptions. The grouping heuristic may miss paraphrases, and the held-out results were inspected while refining the model-setting search. The displayed percentages are model scores across the dataset's 22 labels, not probabilities that a person has a condition.
"""


def main() -> None:
    model = load_saved_model()
    check_model_settings(model)
    frame, audit = clean_and_group(load_source())
    train_idx, test_idx = held_out_split(frame)
    train_groups = set(frame.group.iloc[train_idx])
    test_groups = set(frame.group.iloc[test_idx])
    shared_groups = len(train_groups & test_groups)
    if shared_groups:
        raise ValueError("Evaluation split contains similar examples on both sides")

    test = frame.iloc[test_idx].reset_index(drop=True)
    labels = test.output_text.to_numpy()
    probabilities = model.predict_proba(test.input_text)
    classes = model.classes_
    if probabilities.shape != (len(test), len(classes)) or not np.isfinite(probabilities).all():
        raise ValueError("The model returned invalid probability scores")
    ranked_indices = np.argsort(probabilities, axis=1)[:, ::-1]
    predictions = classes[ranked_indices[:, 0]]
    top_three = classes[ranked_indices[:, :3]]
    top_three_hits = np.any(top_three == labels[:, None], axis=1)
    report = classification_report(labels, predictions, labels=classes, output_dict=True, zero_division=0)

    summary = {
        "source_rows": audit["source_rows"],
        "clean_rows": audit["clean_rows"],
        "train_rows": int(len(train_idx)),
        "test_rows": int(len(test_idx)),
        "classes": int(len(classes)),
        "shared_similarity_groups": shared_groups,
        "top_one_correct": int((predictions == labels).sum()),
        "top_one_accuracy": float(accuracy_score(labels, predictions)),
        "top_three_correct": int(top_three_hits.sum()),
        "top_three_accuracy": top_three_accuracy(labels.tolist(), probabilities, classes),
        "macro_f1": float(report["macro avg"]["f1-score"]),
        "weighted_f1": float(report["weighted avg"]["f1-score"]),
        "log_loss": float(log_loss(labels, probabilities, labels=classes)),
        "top_class_ece": expected_calibration_error(labels.tolist(), probabilities, classes),
    }
    per_condition = pd.DataFrame(
        [
            {
                "condition": label,
                "precision": report[label]["precision"],
                "recall": report[label]["recall"],
                "f1_score": report[label]["f1-score"],
                "support": int(report[label]["support"]),
            }
            for label in classes
        ]
    )
    matrix = pd.DataFrame(confusion_matrix(labels, predictions, labels=classes), index=classes, columns=classes)
    mistakes = pd.DataFrame(
        {
            "symptoms": test.input_text,
            "actual_condition": labels,
            "predicted_condition": predictions,
            "top_three_conditions": [" | ".join(row) for row in top_three],
            "top_one_score": probabilities.max(axis=1),
            "correct_in_top_three": top_three_hits,
        }
    ).loc[predictions != labels]

    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (OUTPUT / "report.md").write_text(report_markdown(summary, per_condition), encoding="utf-8")
    per_condition.to_csv(OUTPUT / "per_condition.csv", index=False)
    matrix.to_csv(OUTPUT / "confusion_matrix.csv", index_label="actual_condition")
    mistakes.to_csv(OUTPUT / "errors.csv", index=False)

    print(f"Evaluation set: {len(test)} examples, {len(classes)} conditions, {shared_groups} shared similarity groups")
    print(f"Top-one accuracy:   {summary['top_one_accuracy']:.1%} ({summary['top_one_correct']}/{len(test)})")
    print(f"Top-three accuracy: {summary['top_three_accuracy']:.1%} ({summary['top_three_correct']}/{len(test)})")
    print(f"Macro F1:           {summary['macro_f1']:.3f}")
    print(f"Weighted F1:        {summary['weighted_f1']:.3f}")
    print(f"Log loss:           {summary['log_loss']:.3f}")
    print(f"Top-class ECE:      {summary['top_class_ece']:.3f}")
    print(f"Top-one mistakes:   {len(mistakes)}")
    print(f"Detailed results:   {OUTPUT / 'report.md'}")


if __name__ == "__main__":
    main()
