import pytest

from crypto_ai.config import load_config
from crypto_ai.data import synthetic_ohlcv


@pytest.fixture(scope="session")
def df():
    return synthetic_ohlcv(1200, seed=3)


@pytest.fixture
def cfg():
    return load_config()
