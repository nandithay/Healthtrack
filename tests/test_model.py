"""Checks that the trained pipeline can rank labels and reject unknown input."""

import pytest

from healthtrack.predictor import PredictionUnavailable, predict_conditions
from scripts.train_model import clean_and_group, held_out_split, load_source


def test_trained_model_returns_three_ranked_scores():
    results = predict_conditions("I have a runny nose, sneezing, and a sore throat")
    assert len(results) == 3
    assert len({item["condition"] for item in results}) == 3
    assert all(0 <= item["confidence"] <= 1 for item in results)
    assert [item["confidence"] for item in results] == sorted(
        [item["confidence"] for item in results], reverse=True
    )


def test_unrecognized_text_is_not_forced_into_a_condition():
    with pytest.raises(PredictionUnavailable):
        predict_conditions("qzxvplm qzxvplm qzxvplm")


def test_evaluation_split_has_no_shared_similarity_groups():
    frame, audit = clean_and_group(load_source())
    train_idx, test_idx = held_out_split(frame)
    assert audit["exact_duplicate_rows_removed"] == 5
    assert not set(frame.group.iloc[train_idx]) & set(frame.group.iloc[test_idx])
