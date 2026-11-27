import pytest

from crypto_ai.research.datasets import assert_unseen, burned, load


def test_current_test_period_is_burned():
    assert burned("2026-09-21 01:36:00+00:00", None)
    assert burned("2026-10-01", "2026-10-02")
    assert not burned("2024-01-01", "2025-01-01")


def test_holdout_must_be_unseen():
    assert_unseen("2023-01-01", "2025-06-30")
    with pytest.raises(PermissionError):
        assert_unseen("2025-06-01", "2026-01-15")


def test_config_has_seen_and_burned_periods():
    d = load()
    assert d["seen"] and d["burned"]
