"""Regression guard: the offline benchmark must not fall below these levels."""
from eval.benchmark import bench_gap_detection, bench_normalization


def test_normalization_accuracy():
    result = bench_normalization(n_per_skill=2)
    assert result["accuracy"] >= 0.95
    assert result["distinct_skills_merged"] == 0


def test_gap_detection_beats_exact_matching():
    result = bench_gap_detection(profiles_per_role=10)
    assert result["canonical"]["f1"] >= 0.95
    assert result["canonical"]["precision"] > result["exact_lowercase"]["precision"]
