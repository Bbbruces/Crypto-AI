import numpy as np
import pytest

from crypto_ai.core.hrp import average_linkage, cap_weights, clusters_at, corr_distance, hrp_weights, leaf_order


def _cov_two_blocks():
    rng = np.random.default_rng(0)
    f1, f2 = rng.normal(size=(2, 3000))
    x = np.column_stack([f1 + 0.2 * rng.normal(size=3000) for _ in range(4)] +
                        [f2 + 0.2 * rng.normal(size=3000) for _ in range(2)])
    return np.cov(x.T), np.corrcoef(x.T)


def test_clustering_finds_the_two_groups():
    _, corr = _cov_two_blocks()
    merges = average_linkage(corr_distance(corr))
    labels = clusters_at(merges, 6, threshold=0.3)
    assert len(set(labels[:4])) == 1 and len(set(labels[4:])) == 1 and labels[0] != labels[4]
    assert sorted(leaf_order(merges, 6)) == list(range(6))


def test_hrp_spreads_risk_across_clusters_not_members():
    cov, _ = _cov_two_blocks()
    w = hrp_weights(cov)
    assert w.sum() == pytest.approx(1) and (w > 0).all()
    # four near-copies should not get ~4x the weight of the 2-member cluster
    assert 0.35 < w[:4].sum() < 0.65


def test_hrp_prefers_low_variance():
    cov = np.diag([1.0, 4.0])
    w = hrp_weights(cov)
    assert w[0] == pytest.approx(0.8)


def test_caps_per_weight_and_group():
    w = cap_weights(np.array([0.7, 0.1, 0.1, 0.1]), cap=0.4)
    assert w.max() <= 0.4 + 1e-9 and w.sum() == pytest.approx(1)
    g = cap_weights(np.array([0.3, 0.3, 0.2, 0.2]), cap=0.5, groups=np.array([0, 0, 1, 1]), group_cap=0.5)
    assert g[:2].sum() == pytest.approx(0.5) and g[2:].sum() == pytest.approx(0.5)


def test_conflicting_caps_never_break_the_per_weight_cap():
    # 10 trend agents in one group + 2 singletons; group cap 0.6 is infeasible with cap 0.15
    w0 = np.array([0.08] * 10 + [0.1, 0.1])
    groups = np.array([0] * 10 + [1, 2])
    w = cap_weights(w0, cap=0.15, groups=groups, group_cap=0.6)
    assert w.max() <= 0.15 + 1e-9 and w.sum() == pytest.approx(1)
    assert w[:10].sum() == pytest.approx(0.7)  # relaxed: the singletons are full at 15% each
