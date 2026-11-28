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


def test_splits_are_contiguous_and_holdout_is_unseen():
    from crypto_ai.research.datasets import splits
    s = splits()
    assert s["development"].end == s["validation"].start and s["validation"].end == s["final_holdout"].start
    assert_unseen(s["final_holdout"].start, s["final_holdout"].end)   # never looked at before


def test_holdout_guard():
    from crypto_ai.research.datasets import assert_not_holdout
    assert_not_holdout("2018-01-01", "2023-01-01")
    with pytest.raises(PermissionError):
        assert_not_holdout("2024-01-01", "2024-12-31")


def test_splits_are_locked():
    from crypto_ai.research.datasets import splits
    assert {s.status for s in splits().values()} == {"locked"}
