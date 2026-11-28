# Q7: technisch voorstel voor het dashboard (28-11-2026; nog niet gebouwd)

## Uitgangspunten

1. **Alleen lezen.** Het dashboard kan niets veranderen: geen knoppen om te handelen, geen
   `reset_halt` (dat blijft een bewuste handeling via de CLI), geen toegang tot de wallet, keys of
   `.env`. Het draait als apart proces met alleen leesrechten op de data.
2. **Eén bron van waarheid.** Alles wat het dashboard toont, komt uit wat de kern al publiceert
   (message bus: `signal`, `regime`, `allocation`, `target`, `fill`, `rejected`, `liquidation`,
   `intrabar_stop`, `status`) en uit de bestaande onderzoeksbestanden (`experiments.jsonl`,
   `forward/league.json`, `config/datasets.toml`, `research_log/*.json`). Er komt geen tweede
   rekenlogica: backtest, paper, dry-run en live verschijnen in dezelfde vorm.
3. **Herkomst zichtbaar.** Elk perps-getal krijgt het `provenance`-label van de venue
   ("Jupiter on-chain", "benadering", "Binance-proxy"), en elk onderzoeksresultaat zijn status:
   bewezen, benadering of hypothese.

## Architectuur

```
core.Engine / Orchestrator ──► MessageBus ──► journal (JSONL, bestaat al)
                                    │
                                    └──► StateStore-writer (nieuw, een bus-subscriber)
                                              │  SQLite (stdlib, 1 bestand, WAL-modus)
research_log/*, forward/league.json ──► importer ──┤
                                              ▼
                              fase 1: `crypto-ai dashboard build` → statische HTML
                              fase 2: FastAPI (read-only) + SSE → browser
```

**Datalaag: `crypto_ai/monitoring/store.py` (StateStore op SQLite)**
- Tabellen:
  - `equity(ts, mode, run_id, equity, gross, net, drawdown, halted, cooldown)`
  - `positions(ts, run_id, asset, units, exposure, target)`
  - `fills(ts, run_id, asset, side, qty, price, notional, fee, slippage_est, venue)`
  - `signals(ts, run_id, asset, agent, family, signal, weight)`: alleen bij elke rebalance,
    anders wordt het te groot
  - `risk_events(ts, run_id, type, reason, details_json)`: stops, halts, intrabar-stops,
    liquidaties en afwijzingen
  - `league(ts, entry, sharpe, ret, maxdd, days, required_days)`
  - `experiments`: een spiegel van het register
- Geschreven door één subscriber op de bus, die ook in backtests kan meedraaien (opt-in), zodat
  een backtest-run en een live-run naast elkaar te vergelijken zijn.
- SQLite in plaats van een server-database: geen extra dienst, het bestand is een back-up, en
  WAL laat één schrijver en meerdere lezers tegelijk toe.

**Fase 1: statische HTML (aanbevolen eerste stap)**
- `crypto-ai dashboard build` genereert één HTML-bestand met de data ingebed en grafieken via
  één pinned library (uPlot of Plotly van een CDN, met een vaste versie).
- Eens per 4 uur opnieuw bouwen (cron, samen met `league update`).
- Geen server, geen poort, dus geen aanvalsoppervlak. Lokaal te openen, of als privé-pagina te
  delen.
- Inspanning: ±1–2 dagen.

**Fase 2: live (later, als paper of live draait)**
- FastAPI met alleen GET-endpoints: `/api/portfolio`, `/api/agents`, `/api/execution`,
  `/api/research`, plus een Server-Sent-Events-stroom van de bus voor live updates.
- Frontend: dezelfde pagina's als fase 1 (htmx of vanilla JS met uPlot), geen buildstap.
- Draait op `127.0.0.1`; van buitenaf alleen via een tunnel met authenticatie (Tailscale, of
  SSH-port-forward), nooit publiek.
- Inspanning: ±3–5 dagen.

## Pagina's

| Pagina | Inhoud | Bron |
|---|---|---|
| **Portefeuille** | equity tegenover buy & hold, buy & hold op dezelfde blootstelling, en cash; drawdown met de lijnen van 15% (breaker) en 25% (harde stop); bruto- en netto-blootstelling per asset; huidige trede op de leverage-ladder; status (actief, cooldown, stilgezet); voor perps de liquidatieafstand in dag-sigma's | `equity`, `positions`, `risk_events`, benchmarks uit `research/benchmarks.py` |
| **Agenten** | heatmap van signalen per agent en asset; bijdrage per familie aan het doel; correlatie tussen families (rollend 90 dagen); toegevoegde waarde (LOO-delta's uit Q2, periodiek herberekend); welke agenten het doel op dit moment drijven | `signals`, `diversification.py` |
| **Execution** | fills en turnover per jaar; kosten volgens het model tegenover de werkelijkheid (fee, slippage, borrow, funding); hoe vaak de band een trade tegenhield; afwijzingen; tracking error tegenover het doel; voor perps de borrow-rente volgens het model tegenover on-chain gemeten (de Jupiter-collector) | `fills`, `positions`, `risk_events`, `data/jupiter_perps/custody_snapshots.jsonl` |
| **Onderzoek** | experimentregister met het cumulatieve aantal trials en de deflated Sharpe; forward-league met het aantal dagen dat nog nodig is tot significantie; status van de datasets (gezien, verbrand); de open hypotheses en hun toets; herkomstlabels | `experiments.jsonl`, `forward/league.json`, `config/datasets.toml`, `research_log/*.md` |

## Waarschuwingen in het dashboard (en via Discord)

- Afstand tot de harde stop < 5 procentpunt.
- Liquidatieafstand < 3 dag-sigma's.
- De gemeten Jupiter-borrow ligt > 50% boven de aanname in de backtest.
- Een datagat bij een gehouden asset (de fix uit Q3 waardeert dan tegen de laatste koers; het
  dashboard moet dat zichtbaar maken).
- De league-kandidaat blijft > 30 dagen achter bij cash of buy & hold.

## Wat niet in het dashboard komt

- Geen strategie-instellingen wijzigen, geen orders, geen reset van de stop, geen wallet-export.
- Geen live data van betaalde bronnen.
- Geen geheimen in de HTML of de API-responses: webhooks en RPC-URL's met een key worden
  gemaskeerd.

## Volgorde als je akkoord gaat

1. StateStore + subscriber + tests: ook een backtest schrijft dan dezelfde tabellen.
2. Statische HTML (fase 1) met de vier pagina's.
3. Pas als paper of live loopt: FastAPI en SSE (fase 2).
