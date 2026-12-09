# Smart Money Engine — SM1 data foundation

Status: in progress (branch `sm1/data-foundation`). Full plan with rationale: the project's
"Smart Money Engine: SM1 data foundation plan" doc. This file is the in-repo summary.

## Scope
Read-only Hyperliquid data: trader discovery, fills, observed positions, funding, ledger, market
data, raw archive, position reconstruction, data-quality reporting. No signals, no execution.

## Layout
- `crypto_ai/smart_money/` — new package; entry point `python -m crypto_ai.smart_money`
  (separate from `crypto_ai/cli.py`, which is left untouched).
- `config/smart_money.toml` — all parameters.
- `data_cache/smart_money/sm1.sqlite` — database + raw archive (gitignored).
- `tests/smart_money/` — tests.

## API facts that shape the design (official docs + live probe, 9 Dec 2026)
- `userFillsByTime`: 2,000 per page, oldest-first from `startTime` (inclusive, boundary repeats).
  Documented cap "10,000 most recent fills"; probe saw ~13.5k for active accounts and a
  non-count pattern for others → coverage is measured per trader, never assumed complete.
- Page sizes: ledger 2,000; `userFunding` 500; `fundingHistory` 500; `candleSnapshot` 5,000.
- Weight: 1,200/min/IP; `clearinghouseState` 2; most info 20; +1 per 20 items on fill/funding/
  ledger endpoints; candles +1 per 60. 2,000-fill page ≈ 120 weight. Limiter budgets by weight.
- WebSocket user subscriptions: max 10 unique users → REST polling for 50–100 traders.
- No official leaderboard; `stats-data.hyperliquid.xyz/Mainnet/leaderboard` (47,910 rows,
  ~40 MB) seeds candidates only. Top of it is dominated by market makers (filtered by fills/day).
- HIP-3 markets use `dex:COIN`; SM1 covers the main dex and stores `dex` everywhere.

## Data principles
- Every HTTP response (also errors) archived raw, gzip, content-addressed, sha256-verified.
- Raw tables append-only; `fetched_at_ms` = our clock for point-in-time queries.
- Derived tables (`position_events`, quality reports) carry `derivation_version` and are rebuilt
  from raw. Gaps are recorded, never filled. Positions open at first observation → `BASELINE`.

## Steps
| Step | Content | Status |
|---|---|---|
| SM1.0 | Live probe of all endpoints | done 9 Dec 2026 |
| SM1.1 | Client, weight limiter, pagination, archive, schema, config | done |
| SM1.2 | Discovery: leaderboard seed, portfolio screen, HFT filter | done (offline tests) |
| SM1.3 | Collectors: positions, fills, funding, ledger, market, candles | done (offline tests) |
| SM1.4 | Position reconstruction + reconciliation | done |
| SM1.5 | Data-quality report (done), 14-day live run (pending) | |

## Acceptance criteria
1. ≥300 candidates archived daily; ≥100 pass the data-availability screen.
2. 14 consecutive collection days; ≥99% of scheduled polls succeed per trader; gaps logged.
3. Rebuilding derived tables twice from the archive gives identical hashes (test).
4. ≥95% of traders: replayed positions match observed at every poll within lot tolerance;
   every mismatch is a STATE_CORRECTION with a cause.
5. Per-trader fill coverage + completeness flag; truncated history never marked complete (test).
6. Market snapshots every 5 min, hourly funding, 1h candles for all main-dex perps.
7. One command produces the quality report (Markdown + JSON).
8. Existing suite still passes; no existing module changed.
9. Unit tests for open/increase/reduce/close/reverse, partial fills, baseline, liquidation,
   pagination dedupe, rate limiter.
