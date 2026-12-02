"""Audit Gretel examples, make a leakage-aware split, and train the text model.

Run from the repository root with ``python -m scripts.train_model``.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from itertools import product
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    log_loss,
    top_k_accuracy_score,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ARTIFACTS = ROOT / "artifacts"
SIMILARITY_THRESHOLD = 0.85
RANDOM_SEED = 42


def normalized_text(text: str) -> str:
    """Normalize only for duplicate checks; model input keeps the original text."""
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def load_source() -> pd.DataFrame:
    frames = []
    for split in ("train", "test"):
        frame = pd.read_json(DATA / f"source_{split}.jsonl", lines=True)
        required = {"input_text", "output_text"}
        if not required.issubset(frame.columns):
            raise ValueError(f"{split} file is missing {required - set(frame.columns)}")
        frame = frame.loc[:, ["input_text", "output_text"]].copy()
        if frame.isna().any().any():
            raise ValueError(f"{split} file has missing text or labels")
        for column in required:
            if not frame[column].map(lambda value: isinstance(value, str) and bool(value.strip())).all():
                raise ValueError(f"{split} file has blank or invalid {column}")
        frame["source_split"] = split
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


class UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def union(self, left: int, right: int) -> None:
        self.parent[self.find(left)] = self.find(right)


def similarity_groups(texts: list[str], threshold: float = SIMILARITY_THRESHOLD) -> list[int]:
    """Connect examples with token-set Jaccard similarity above the threshold."""
    tokens = [set(normalized_text(text).split()) for text in texts]
    groups = UnionFind(len(texts))
    for left in range(len(tokens)):
        for right in range(left + 1, len(tokens)):
            intersection = len(tokens[left] & tokens[right])
            if not intersection:
                continue
            union_size = len(tokens[left]) + len(tokens[right]) - intersection
            if intersection / union_size >= threshold:
                groups.union(left, right)
    return [groups.find(index) for index in range(len(texts))]


def clean_and_group(source: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    source = source.copy()
    source["normalized"] = source["input_text"].map(normalized_text)
    conflicts = source.groupby("normalized")["output_text"].nunique()
    if (conflicts > 1).any():
        raise ValueError("The same normalized description has conflicting labels")

    exact_removed = int(source.duplicated(subset="normalized").sum())
    cleaned = source.drop_duplicates(subset="normalized").reset_index(drop=True)
    cleaned["group"] = similarity_groups(cleaned["input_text"].tolist())

    source_train = set(source.loc[source.source_split == "train", "normalized"])
    source_test = source.loc[source.source_split == "test", "normalized"]
    audit = {
        "source_rows": int(len(source)),
        "source_train_rows": int((source.source_split == "train").sum()),
        "source_test_rows": int((source.source_split == "test").sum()),
        "classes": int(cleaned.output_text.nunique()),
        "exact_duplicate_rows_removed": exact_removed,
        "exact_descriptions_across_source_splits": int(source_test.isin(source_train).sum()),
        "clean_rows": int(len(cleaned)),
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "similarity_groups": int(cleaned.group.nunique()),
        "largest_similarity_group": int(cleaned.group.value_counts().max()),
        "label_counts": dict(sorted(Counter(cleaned.output_text).items())),
    }
    return cleaned, audit


def held_out_split(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Pick a 20% grouped fold with all classes represented on both sides."""
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=RANDOM_SEED)
    all_labels = set(frame.output_text)
    sorted_labels = sorted(all_labels)
    choices = []
    for train_idx, test_idx in splitter.split(frame.input_text, frame.output_text, frame.group):
        if set(frame.output_text.iloc[train_idx]) != all_labels:
            continue
        if set(frame.output_text.iloc[test_idx]) != all_labels:
            continue
        size_gap = abs(len(test_idx) / len(frame) - 0.2)
        class_gap = sum(
            abs((frame.output_text.iloc[test_idx] == label).mean() - (frame.output_text == label).mean())
            for label in sorted_labels
        )
        choices.append((size_gap + class_gap, train_idx, test_idx))
    if not choices:
        raise ValueError("Could not create a grouped split containing all condition labels")
    _, train_idx, test_idx = min(choices, key=lambda choice: choice[0])
    return train_idx, test_idx


def build_pipeline(ngram_range: tuple[int, int], c_value: float) -> Pipeline:
    return Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    lowercase=True,
                    strip_accents="unicode",
                    sublinear_tf=True,
                    ngram_range=ngram_range,
                    max_df=0.98,
                ),
            ),
            ("classifier", LogisticRegression(C=c_value, max_iter=2000)),
        ]
    )


def top_three_accuracy(labels: list[str], probabilities: np.ndarray, classes: np.ndarray) -> float:
    return float(top_k_accuracy_score(labels, probabilities, k=3, labels=classes))


def select_settings(frame: pd.DataFrame) -> tuple[tuple[int, int], float, list[dict]]:
    """Select settings on grouped training folds only, never on the held-out set."""
    folds = list(
        StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=RANDOM_SEED).split(
            frame.input_text, frame.output_text, frame.group
        )
    )
    results = []
    for ngram_range, c_value in product(((1, 1), (1, 2)), (0.3, 1.0, 3.0, 10.0, 30.0)):
        fold_scores = []
        for fit_idx, valid_idx in folds:
            model = build_pipeline(ngram_range, c_value)
            model.fit(frame.input_text.iloc[fit_idx], frame.output_text.iloc[fit_idx])
            labels = frame.output_text.iloc[valid_idx].tolist()
            probabilities = model.predict_proba(frame.input_text.iloc[valid_idx])
            fold_scores.append(
                {
                    "top_one_accuracy": float(accuracy_score(labels, model.classes_[probabilities.argmax(axis=1)])),
                    "top_three_accuracy": top_three_accuracy(labels, probabilities, model.classes_),
                    "log_loss": float(log_loss(labels, probabilities, labels=model.classes_)),
                }
            )
        results.append(
            {
                "ngram_range": list(ngram_range),
                "C": c_value,
                "mean_top_one_accuracy": float(np.mean([row["top_one_accuracy"] for row in fold_scores])),
                "mean_top_three_accuracy": float(np.mean([row["top_three_accuracy"] for row in fold_scores])),
                "mean_log_loss": float(np.mean([row["log_loss"] for row in fold_scores])),
            }
        )
    best = max(
        results,
        key=lambda row: (
            row["mean_top_three_accuracy"],
            row["mean_top_one_accuracy"],
            -row["mean_log_loss"],
        ),
    )
    return tuple(best["ngram_range"]), best["C"], results


def expected_calibration_error(labels: list[str], probabilities: np.ndarray, classes: np.ndarray) -> float:
    """Top-class ECE; a descriptive check, not proof of calibrated scores."""
    confidence = probabilities.max(axis=1)
    predicted = classes[probabilities.argmax(axis=1)]
    correct = predicted == np.asarray(labels)
    error = 0.0
    for lower in np.linspace(0, 1, 11)[:-1]:
        upper = lower + 0.1
        in_bin = (confidence >= lower) & (confidence < upper if upper < 1 else confidence <= upper)
        if in_bin.any():
            error += float(in_bin.mean() * abs(correct[in_bin].mean() - confidence[in_bin].mean()))
    return error


def main() -> None:
    source = load_source()
    frame, audit = clean_and_group(source)
    train_idx, test_idx = held_out_split(frame)
    train = frame.iloc[train_idx].reset_index(drop=True)
    test = frame.iloc[test_idx].reset_index(drop=True)
    ngram_range, c_value, tuning = select_settings(train)

    model = build_pipeline(ngram_range, c_value)
    model.fit(train.input_text, train.output_text)
    probabilities = model.predict_proba(test.input_text)
    predictions = model.classes_[probabilities.argmax(axis=1)]
    labels = test.output_text.tolist()
    metrics = {
        "audit": audit,
        "split": {
            "train_rows": int(len(train)),
            "test_rows": int(len(test)),
            "shared_similarity_groups": int(len(set(train.group) & set(test.group))),
            "seed": RANDOM_SEED,
        },
        "selected_settings": {"ngram_range": list(ngram_range), "C": c_value},
        "cross_validation": tuning,
        "held_out": {
            "top_one_accuracy": float(accuracy_score(labels, predictions)),
            "top_three_accuracy": top_three_accuracy(labels, probabilities, model.classes_),
            "log_loss": float(log_loss(labels, probabilities, labels=model.classes_)),
            "top_class_expected_calibration_error": expected_calibration_error(labels, probabilities, model.classes_),
            "per_condition": classification_report(labels, predictions, output_dict=True, zero_division=0),
        },
    }

    ARTIFACTS.mkdir(exist_ok=True)
    joblib.dump(model, ARTIFACTS / "symptom_model.joblib")
    (ARTIFACTS / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"split": metrics["split"], "selected_settings": metrics["selected_settings"], "held_out": {key: value for key, value in metrics["held_out"].items() if key != "per_condition"}}, indent=2))


if __name__ == "__main__":
    main()
