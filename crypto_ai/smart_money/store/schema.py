"""SM1 SQLite schema (portable to PostgreSQL). Raw tables append-only; derived tables rebuildable."""

SCHEMA_VERSION = "sm1.1"

SCHEMA = """
-- Smart Money Engine, SM1 schema (SQLite; types chosen to port to PostgreSQL).
-- Raw tables are append-only. Derived tables carry derivation_version and are rebuilt from raw.
-- Times: *_ms are epoch milliseconds UTC. fetched_at_ms is OUR clock (point-in-time knowledge);
-- time_ms is the exchange's timestamp for the event.

CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_id        TEXT PRIMARY KEY,
    started_ms    INTEGER NOT NULL,
    ended_ms      INTEGER,
    command       TEXT NOT NULL,
    code_version  TEXT,
    config_digest TEXT,
    config_json   TEXT,
    status        TEXT,
    stats_json    TEXT
);

-- Content-addressed, gzip-compressed response bodies (identical bodies are stored once).
CREATE TABLE IF NOT EXISTS blobs (
    sha256      TEXT PRIMARY KEY,
    size_bytes  INTEGER NOT NULL,
    gz          BLOB NOT NULL
);

-- One row per HTTP request we made, successful or not. The immutable archive.
CREATE TABLE IF NOT EXISTS raw_responses (
    response_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        TEXT,
    endpoint      TEXT NOT NULL,          -- e.g. info:userFillsByTime, leaderboard
    request_json  TEXT NOT NULL,
    user          TEXT,                   -- trader address if the request names one
    coin          TEXT,
    fetched_at_ms INTEGER NOT NULL,
    http_status   INTEGER,
    body_sha256   TEXT REFERENCES blobs(sha256),
    error         TEXT
);
CREATE INDEX IF NOT EXISTS ix_raw_endpoint ON raw_responses(endpoint, fetched_at_ms);
CREATE INDEX IF NOT EXISTS ix_raw_user ON raw_responses(user, endpoint, fetched_at_ms);

CREATE TABLE IF NOT EXISTS traders (
    address        TEXT PRIMARY KEY,      -- lower-case 0x address
    first_seen_ms  INTEGER NOT NULL,
    source         TEXT NOT NULL          -- leaderboard | manual
);

-- Discovery / screening observations per trader per run. Never updated in place.
CREATE TABLE IF NOT EXISTS trader_snapshots (
    address        TEXT NOT NULL,
    fetched_at_ms  INTEGER NOT NULL,
    source         TEXT NOT NULL,         -- leaderboard | portfolio | screen
    data_json      TEXT NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, fetched_at_ms, source)
);

CREATE TABLE IF NOT EXISTS raw_fills (
    address        TEXT NOT NULL,
    tid            INTEGER NOT NULL,
    hash           TEXT,
    oid            INTEGER,
    time_ms        INTEGER NOT NULL,
    coin           TEXT NOT NULL,
    dex            TEXT NOT NULL DEFAULT '',
    side           TEXT NOT NULL,         -- B | A
    px             TEXT NOT NULL,         -- decimal strings kept exactly as received
    sz             TEXT NOT NULL,
    start_position TEXT,
    dir            TEXT,
    closed_pnl     TEXT,
    fee            TEXT,
    fee_token      TEXT,
    crossed        INTEGER,
    cloid          TEXT,
    twap_id        INTEGER,
    extra_json     TEXT,                  -- any fields not listed above (liquidation etc.)
    first_fetched_ms INTEGER NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, tid, hash, oid)
);
CREATE INDEX IF NOT EXISTS ix_fills_time ON raw_fills(address, coin, time_ms);

-- Per-trader fill coverage: what range we hold and whether it is known to be complete.
CREATE TABLE IF NOT EXISTS fill_coverage (
    address          TEXT NOT NULL,
    checked_at_ms    INTEGER NOT NULL,
    oldest_fill_ms   INTEGER,
    newest_fill_ms   INTEGER,
    n_fills          INTEGER NOT NULL,
    account_start_ms INTEGER,             -- from portfolio allTime history
    complete         INTEGER NOT NULL,    -- 1 only when proven; never assumed
    reason           TEXT NOT NULL,
    PRIMARY KEY (address, checked_at_ms)
);

-- Observed positions per poll. A coin that disappears gets an explicit szi '0' row.
CREATE TABLE IF NOT EXISTS raw_positions (
    address        TEXT NOT NULL,
    fetched_at_ms  INTEGER NOT NULL,
    exchange_time_ms INTEGER,
    dex            TEXT NOT NULL DEFAULT '',
    coin           TEXT NOT NULL,
    szi            TEXT NOT NULL,
    entry_px       TEXT,
    position_value TEXT,
    unrealized_pnl TEXT,
    leverage_type  TEXT,
    leverage_value TEXT,
    liquidation_px TEXT,
    margin_used    TEXT,
    cum_funding_json TEXT,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, fetched_at_ms, dex, coin)
);

CREATE TABLE IF NOT EXISTS account_snapshots (
    address        TEXT NOT NULL,
    fetched_at_ms  INTEGER NOT NULL,
    dex            TEXT NOT NULL DEFAULT '',
    account_value  TEXT,
    total_ntl_pos  TEXT,
    total_margin_used TEXT,
    withdrawable   TEXT,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, fetched_at_ms, dex)
);

CREATE TABLE IF NOT EXISTS ledger_updates (
    address        TEXT NOT NULL,
    time_ms        INTEGER NOT NULL,
    hash           TEXT,
    delta_type     TEXT,
    delta_json     TEXT NOT NULL,
    first_fetched_ms INTEGER NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, time_ms, hash, delta_json)
);

CREATE TABLE IF NOT EXISTS funding_payments (
    address        TEXT NOT NULL,
    time_ms        INTEGER NOT NULL,
    hash           TEXT,
    coin           TEXT NOT NULL,
    usdc           TEXT,
    szi            TEXT,
    funding_rate   TEXT,
    n_samples      INTEGER,
    first_fetched_ms INTEGER NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (address, time_ms, coin)
);

CREATE TABLE IF NOT EXISTS market_snapshots (
    fetched_at_ms  INTEGER NOT NULL,
    dex            TEXT NOT NULL DEFAULT '',
    coin           TEXT NOT NULL,
    mark_px        TEXT, mid_px TEXT, oracle_px TEXT,
    funding        TEXT, open_interest TEXT, premium TEXT,
    day_ntl_vlm    TEXT, day_base_vlm TEXT, prev_day_px TEXT,
    impact_bid_px  TEXT, impact_ask_px TEXT,
    sz_decimals    INTEGER, max_leverage INTEGER, is_delisted INTEGER,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (fetched_at_ms, dex, coin)
);

CREATE TABLE IF NOT EXISTS funding_history (
    coin           TEXT NOT NULL,
    time_ms        INTEGER NOT NULL,
    funding_rate   TEXT NOT NULL,
    premium        TEXT,
    first_fetched_ms INTEGER NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (coin, time_ms)
);

CREATE TABLE IF NOT EXISTS candles (
    coin           TEXT NOT NULL,
    interval       TEXT NOT NULL,
    open_ms        INTEGER NOT NULL,
    close_ms       INTEGER,
    o TEXT, h TEXT, l TEXT, c TEXT, v TEXT,
    n_trades       INTEGER,
    first_fetched_ms INTEGER NOT NULL,
    response_id    INTEGER REFERENCES raw_responses(response_id),
    PRIMARY KEY (coin, interval, open_ms)
);

-- Derived: rebuilt from raw tables. Never hand-edited.
CREATE TABLE IF NOT EXISTS position_events (
    address        TEXT NOT NULL,
    dex            TEXT NOT NULL DEFAULT '',
    coin           TEXT NOT NULL,
    seq            INTEGER NOT NULL,      -- order within (address, dex, coin)
    time_ms        INTEGER NOT NULL,      -- when it happened (exchange time)
    known_at_ms    INTEGER NOT NULL,      -- when we could first have known it (point-in-time)
    event_type     TEXT NOT NULL,
    prev_szi       TEXT NOT NULL,
    new_szi        TEXT NOT NULL,
    delta_szi      TEXT NOT NULL,
    px             TEXT,
    source         TEXT NOT NULL,         -- fill | poll | baseline
    source_ref     TEXT,
    detail_json    TEXT,
    derivation_version TEXT NOT NULL,
    PRIMARY KEY (address, dex, coin, seq)
);

CREATE TABLE IF NOT EXISTS quality_reports (
    report_id      TEXT PRIMARY KEY,
    created_ms     INTEGER NOT NULL,
    scope          TEXT NOT NULL,
    report_json    TEXT NOT NULL
);
"""
