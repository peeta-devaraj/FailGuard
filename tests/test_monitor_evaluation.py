import numpy as np
import pytest

from scripts.evaluate_monitors import grouped_metrics, predictive_metrics


def test_perfect_and_reversed_scores_have_expected_discrimination():
    labels = [0, 0, 1, 1]
    perfect = predictive_metrics(labels, [.1, .2, .8, .9])
    reversed_scores = predictive_metrics(labels, [.9, .8, .2, .1])
    assert perfect["auroc"] == perfect["auprc"] == 1
    assert reversed_scores["auroc"] == 0
    assert perfect["prevalence"] == .5


def test_missing_event_class_is_explicit_and_nonfinite_scores_rejected():
    negative_only = predictive_metrics([0, 0], [.1, .2])
    assert negative_only["auroc"] is None and negative_only["auprc"] is None
    with pytest.raises(ValueError, match="finite"):
        predictive_metrics([0, 1], [0, np.nan])


def test_bootstrap_keeps_seed_groups_and_is_reproducible():
    targets, scores, seeds = [0, 1, 0, 1], [.1, .9, .2, .8], [10, 10, 11, 11]
    first = grouped_metrics(targets, scores, seeds, 20)
    second = grouped_metrics(targets, scores, seeds, 20)
    assert first == second
    assert first["environment_seed_groups"] == 2
    assert first["seed_cluster_bootstrap"]["defined_repetitions"]["auroc"] == 20
    assert first["seed_cluster_bootstrap"]["percentile_95"]["auroc"] == [1, 1]
