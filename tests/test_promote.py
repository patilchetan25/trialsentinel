"""The gate rule from CLAUDE.md: beat the baseline AND the current champion."""

from src.training.promote import should_promote


def test_first_model_promoted_if_it_beats_baseline():
    assert should_promote(candidate=0.61, baseline=0.59, champion=None)


def test_rejected_if_not_better_than_baseline():
    assert not should_promote(candidate=0.58, baseline=0.59, champion=None)


def test_rejected_if_not_better_than_champion():
    assert not should_promote(candidate=0.61, baseline=0.59, champion=0.62)


def test_tie_with_champion_is_not_promoted():
    assert not should_promote(candidate=0.61, baseline=0.59, champion=0.61)


def test_lower_is_better_promotes_smaller_error():
    assert should_promote(15.6, 17.7, None, higher_is_better=False)


def test_lower_is_better_rejects_larger_error_than_champion():
    assert not should_promote(15.6, 17.7, 15.0, higher_is_better=False)
