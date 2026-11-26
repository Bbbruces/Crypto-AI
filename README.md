# Crypto-AI — multi-agent quant trading voor crypto

Een netwerk van gespecialiseerde agenten dat kwantitatieve strategieën combineert tot één
risicogestuurde handelsbeslissing. Dezelfde code draait in **backtest**, **paper trading** en
(optioneel) **live**, dus wat je test is wat je handelt.

> ⚠️ Dit is onderzoekssoftware, geen financieel advies. Standaard wordt er **niets** echt
> verhandeld. Een goede backtest is geen garantie voor toekomstig rendement.

## Het agentennetwerk

```
bar ──► signal-agenten (1 per strategie) ──┐
    └─► regime-agent ──────────────────────┤
                                           ▼
                                   portfolio-agent ──► allocation
                                                          │
                     Claude-analist (optioneel) ◄─────────┤
                              │ advice                    ▼
                              └────────────────────► risk-agent ──► target
                                                                      │
                                              execution-agent ◄───────┘ ──► fill
```

Agenten roepen elkaar nooit direct aan; ze communiceren via een **message bus** met topics.
Elk bericht (behalve ruwe koersdata) wordt naar `journal.jsonl` geschreven, zodat je elke
beslissing achteraf kunt herleiden.

| Agent | Rol |
|---|---|
| **Signal-agenten** | Elk draait één quant-strategie en geeft een signaal in [-1, 1]. |
| **Regime-agent** | Classificeert de markt als `trend`, `range` of `high_vol` (Kaufman efficiency ratio + volatiliteitspercentiel). |
| **Portfolio-agent** | Meta-allocator: weegt strategieën op hun recente (exponentieel gewogen) Sharpe én hun geschiktheid voor het huidige regime. |
| **Claude-analist** *(optioneel)* | Beoordeelt periodiek de voorgestelde positie en geeft gestructureerd advies (`approve`/`reduce`/`veto`). Kan risico **alleen verlagen**, nooit verhogen. Valt de API weg, dan draait het systeem gewoon door. |
| **Risk-agent** | Heeft het laatste woord: volatility targeting, max. leverage, long-only, haircut bij hoge vol, en een drawdown-circuit breaker. |
| **Execution-agent** | Zet de doelpositie om in orders (paper broker of ccxt), met een drempel om onnodige fees te voorkomen. |

### Strategieën

| Naam | Type | Werkt het best in |
|---|---|---|
| `momentum` | Time-series momentum over meerdere horizons, vol-genormaliseerd | trend |
| `mean_reversion` | Bollinger z-score fade | range |
| `breakout` | Donchian channel breakout (turtle-stijl) | trend / high vol |
| `trend_ma` | Snelle/trage EMA-spread | trend |

Een nieuwe strategie toevoegen = een klasse met een `signals(df) -> Series` methode in
`crypto_ai/strategies/library.py` en registreren in `REGISTRY`. De test
`test_no_lookahead` controleert automatisch dat je strategie geen toekomstige data gebruikt.

## Installatie

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[all]"      # of: ".[dev]" zonder ccxt/anthropic
pytest
```

## Gebruik

```bash
# Backtest op synthetische data (offline)
crypto-ai backtest

# Backtest op echte Binance-data (publiek, geen API-key nodig)
crypto-ai backtest --source ccxt --symbol ETH/USDT --timeframe 4h --bars 3000

# Elke strategie los vs. het ensemble
crypto-ai compare --source ccxt --symbol BTC/USDT

# Eigen CSV (kolommen: timestamp, open, high, low, close, volume)
crypto-ai backtest --csv data/btc.csv

# Forward paper trading op live koersen (geen echte orders)
crypto-ai run --symbol BTC/USDT --timeframe 1h

# Met de Claude-analist erbij
export ANTHROPIC_API_KEY=...
crypto-ai run --llm
```

Resultaten (equity curve + journal) komen in `runs/<tijdstip>/`.

### Live handelen

Pas na uitgebreid paper traden. Zet `BINANCE_API_KEY` / `BINANCE_API_SECRET` (of
`<EXCHANGE>_API_KEY`) en start met `crypto-ai run --live`. Standaard gaat dat naar de
**testnet** van de exchange; `--mainnet` is nodig voor echt geld, en je moet expliciet bevestigen.

## Configuratie

Alle parameters staan in `config/default.toml`. Maak een `config/local.toml` (staat in
`.gitignore`) met alleen de waarden die je wilt aanpassen en gebruik `--config config/local.toml`.

## Belangrijke kanttekeningen

- **Synthetische data** dient alleen om de machinerie te testen; de resultaten zeggen niets over
  echte markten. Test altijd op echte historische data, over meerdere coins en periodes.
- **Overfitting** is het grootste risico in quant trading. Tune parameters op één periode en
  valideer op een andere (walk-forward). Wantrouw resultaten die te mooi zijn.
- **Backtests met de LLM-agent zijn onbetrouwbaar**: het model kan "weten" hoe een historische
  periode afliep. Beoordeel die agent alleen forward (paper trading). Daarom staat hij standaard uit.
- Fees en slippage zijn gemodelleerd (10 + 5 bps), maar bij kleine coins kan de werkelijke
  slippage veel hoger zijn.

## Projectstructuur

```
crypto_ai/
  agents/        message bus + alle agenten
  strategies/    quant-strategieën (causaal, getest op look-ahead)
  data/          synthetische, CSV- en ccxt-data
  execution/     paper broker en ccxt broker
  backtest/      event-driven backtester + metrics
  orchestrator.py  bedraadt het netwerk, één cyclus per bar
  live.py        forward loop (paper/live)
  cli.py         command line
config/default.toml
tests/
```

## Mogelijke volgende stappen

- Walk-forward optimalisatie en parameter-robuustheidsanalyse
- Multi-asset portfolio (meerdere coins, correlatie-bewuste allocatie)
- Extra signaalbronnen: funding rates, open interest, on-chain data, orderbook-imbalans
- Cross-sectionele momentum / carry over een universum van coins
- Dashboard voor equity curve en agent-beslissingen
