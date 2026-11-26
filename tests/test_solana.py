import os
import stat

import pandas as pd
import pytest

pytest.importorskip("solders")

from crypto_ai.solana import broker as broker_mod  # noqa: E402
from crypto_ai.solana.broker import SolanaBroker, SolanaLimits  # noqa: E402
from crypto_ai.solana.jupiter import Quote  # noqa: E402
from crypto_ai.solana.tokens import SOL_MINT, USDC_MINT  # noqa: E402
from crypto_ai.solana.wallet import create_keypair, load_keypair  # noqa: E402


class FakeRPC:
    def __init__(self, sol=0.0, usdc=0.0):
        self.bal = {SOL_MINT: sol, USDC_MINT: usdc}
        self.sent = []

    def decimals(self, mint):
        return 9 if mint == SOL_MINT else 6

    def token_balance(self, owner, mint):
        return self.bal[mint]

    def send_raw(self, tx):
        self.sent.append(tx)
        return "sig123"

    def wait_for_confirmation(self, sig):
        return {"confirmationStatus": "confirmed"}


class FakeJupiter:
    """Fills at a fixed price with a configurable price impact."""

    def __init__(self, price=100.0, impact=0.01):
        self.price = price
        self.impact = impact
        self.quotes = []

    def quote(self, in_mint, out_mint, amount, slippage_bps):
        self.quotes.append((in_mint, out_mint, amount))
        if in_mint == USDC_MINT:
            out = int(amount / 1e6 / self.price * 1e9)
        else:
            out = int(amount / 1e9 * self.price * 1e6)
        return Quote(in_mint, out_mint, amount, out, out, self.impact, ["Fake"], {})

    def swap_transaction(self, quote, owner, max_priority):
        return b"unsigned"


def _broker(**kw):
    limits = SolanaLimits(**{k: v for k, v in kw.items() if k in SolanaLimits.__dataclass_fields__})
    return SolanaBroker(limits, mode="dry_run", initial_cash=1000, rpc=FakeRPC(),
                        jupiter=kw.get("jupiter", FakeJupiter()))


def test_dry_run_buy_then_sell_round_trip():
    b = _broker(max_trade_usd=1000, max_position_usd=1000)
    fill = b.rebalance(5.0, 100.0)
    assert fill["side"] == "buy" and abs(b.position - 5.0) < 1e-6
    assert abs(b.equity(100.0) - 1000) < 1e-3
    b.rebalance(0.0, 100.0)
    assert b.position < 1e-9 and abs(b._cash - 1000) < 1e-3


def test_per_trade_and_position_caps():
    b = _broker(max_trade_usd=100, max_position_usd=250)
    assert b.plan(10.0, 100.0) == ("buy", 100_000_000)  # capped at $100
    for _ in range(5):
        b.rebalance(10.0, 100.0)
    assert abs(b.position * 100 - 250) < 1e-3  # never above max_position_usd


def test_min_trade_is_skipped():
    b = _broker(min_trade_usd=5)
    assert b.rebalance(0.03, 100.0) is None  # $3


def test_rejects_high_price_impact_and_bad_quotes():
    b = _broker(jupiter=FakeJupiter(impact=2.0), max_price_impact_pct=0.5)
    assert b.rebalance(1.0, 100.0) is None and "impact" in b.rejections[-1]
    b = _broker(jupiter=FakeJupiter(price=110.0), max_price_deviation_bps=300)
    assert b.rebalance(1.0, 100.0) is None and "deviates" in b.rejections[-1]


def test_live_mode_keeps_gas_reserve_and_signs(monkeypatch):
    monkeypatch.setattr(broker_mod, "sign_transaction", lambda tx, kp: "signed-b64")
    from solders.keypair import Keypair

    rpc = FakeRPC(sol=1.0, usdc=0.0)
    b = SolanaBroker(SolanaLimits(gas_reserve_sol=0.05, max_trade_usd=1000), mode="live",
                     keypair=Keypair(), rpc=rpc, jupiter=FakeJupiter())
    assert abs(b.position - 0.95) < 1e-12
    fill = b.rebalance(0.0, 100.0)
    assert fill["signature"] == "sig123" and rpc.sent == ["signed-b64"]
    assert abs(fill["qty"] - 0.95) < 1e-6  # sold everything except the gas reserve


def test_live_mode_requires_keypair():
    with pytest.raises(ValueError):
        SolanaBroker(SolanaLimits(), mode="live", rpc=FakeRPC(), jupiter=FakeJupiter())


def test_wallet_create_and_load(tmp_path, monkeypatch):
    path = tmp_path / "kp.json"
    kp = create_keypair(path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    with pytest.raises(FileExistsError):
        create_keypair(path)
    monkeypatch.delenv("SOLANA_PRIVATE_KEY", raising=False)
    monkeypatch.setenv("SOLANA_KEYPAIR_PATH", str(path))
    assert load_keypair().pubkey() == kp.pubkey()
    os.chmod(path, 0o644)
    with pytest.raises(PermissionError):
        load_keypair()
    monkeypatch.setenv("SOLANA_PRIVATE_KEY", str(kp))
    assert load_keypair().pubkey() == kp.pubkey()


def test_geckoterminal_paging_and_closed_candles(tmp_path, monkeypatch):
    from crypto_ai.data import market_data

    now = int(pd.Timestamp.now(tz="UTC").floor("h").timestamp())
    pages = [
        [[now - 3600 * i, 1, 2, 0.5, 1.5, 10] for i in range(0, 3)],   # includes the forming candle
        [[now - 3600 * i, 1, 2, 0.5, 1.5, 10] for i in range(3, 6)],
    ]
    calls = []

    def fake_request(url, **kw):
        calls.append(url)
        if len(calls) > len(pages):
            raise RuntimeError("HTTP 401 from x: past 180 days")
        return {"data": {"attributes": {"ohlcv_list": pages[len(calls) - 1]}}}

    monkeypatch.setattr("crypto_ai.solana.http.request_json", fake_request)
    monkeypatch.setattr("time.sleep", lambda s: None)
    df = market_data.fetch_geckoterminal("solana", "POOL", "1h", 100, cache_dir=tmp_path)
    assert len(df) == 5  # 6 candles minus the one still forming
    assert df.index.is_monotonic_increasing
    assert "before_timestamp" in calls[1]
