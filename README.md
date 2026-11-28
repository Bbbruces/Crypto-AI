# Crypto-AI — multi-agent quant trading op Solana

Een netwerk van gespecialiseerde agenten combineert kwantitatieve strategieën tot één
risicogestuurde beslissing. Die beslissing voert het uit als swap op Solana via de
**Jupiter**-aggregator, vanuit een eigen bot-wallet die je in **Phantom** kunt bekijken.
Geen centrale exchange, geen account, geen KYC.

Dezelfde code draait in **backtest**, **paper**, **dry-run** (echte quotes, niets getekend) en **live**.

> ⚠️ Onderzoekssoftware, geen financieel advies. Standaard wordt er **niets** verhandeld.
> Begin met dry-run, en zet live alleen een bedrag op de wallet dat je kunt missen.

## Het agentennetwerk

```
candle ─► signal-agenten (1 per strategie) ─┐
       └► regime-agent ─────────────────────┤
                                            ▼
                                    portfolio-agent ─► allocation
                                                          │
                     Claude-analist (optioneel) ◄─────────┤
                              │ advice                    ▼
                              └────────────────────► risk-agent ─► target
                                                                     │
                                  execution-agent ─► Jupiter-swap ◄──┘
```

| Agent | Rol |
|---|---|
| **Signal-agenten** | Elk één quant-strategie → signaal in [-1, 1]: momentum, mean reversion, Donchian-breakout, EMA-trend. |
| **Regime-agent** | `trend` / `range` / `high_vol` (Kaufman efficiency ratio + volatiliteitspercentiel). |
| **Portfolio-agent** | Weegt strategieën op recente prestatie (EWMA-Sharpe) en geschiktheid voor het regime. |
| **Claude-analist** *(optioneel)* | Beoordeelt periodiek de voorgestelde positie; kan risico **alleen verlagen**. |
| **Risk-agent** | Laatste woord: volatility targeting, long-only, haircut bij hoge vol, drawdown-circuit breaker. |
| **Execution-agent** | Rebalancet alleen als de positie meer dan 15% afwijkt (no-trade band, scheelt kosten). |

Alle berichten worden gelogd in `runs/<tijd>/journal.jsonl`, dus elke beslissing is te herleiden.

## Architectuur: één rekenkern

```
histories ─► SignalBook ─────────────── alle agenten × alle assets, causaal over de volledige historie
                │  AgentSignal (schema v1: signal, confidence, expected_return, horizon, regime, reason)
                ▼
             core.Engine.step()
                ├ PortfolioManager ─► TargetPortfolio     (gewichten per agent → exposure per asset)
                ├ RiskManager      ─► RiskDecision        (vol targeting, limieten, breaker; Claude mag alleen verlagen)
                └ ExecutionManager ─► Venue               (SimSpotVenue | BrokerVenue → Paper / Jupiter)
```

Backtest, paper, dry-run en live roepen exact dezelfde `Engine.step()` aan; alleen de venue
verschilt. De tests bewijzen dat:

- `tests/test_core_engine.py`: de nieuwe kern reproduceert de backtests van vóór de verbouwing
  exact, en een live-stap neemt dezelfde beslissing als de backtest op die bar;
- `tests/test_parity.py`: het snelle toernooifilter rekent tot op 1e-9 hetzelfde als de kern;
- `tests/test_engine_v1_golden.py`: bevroren league-kandidaten worden altijd met hun bevroren
  engine (v1) gescoord, en elke wijziging die dat zou veranderen faalt;
- `research_log/`: het experimentregister (alle pogingen, voor de Deflated Sharpe) en de teller
  voor de testperiode; `config/datasets.toml` legt vast welke periodes al gezien of verbrand zijn.

## Long, short en leverage (perps, simulatie)

Met `[perps] enabled = true` handelt de kern long, short en flat op een gesimuleerde
perpetuals-venue (`SimPerpVenue`). Die simuleert:

- **margin** over het hele account (cross-margin);
- **funding** per bar. Standaard *pessimistisch*: long én short betalen. Met `signed` betalen
  longs en ontvangen shorts;
- **fees en slippage**;
- **liquidatie** zodra het intrabar-extreem (de high of low van de bar) de onderhoudsmarge raakt.
  Er wordt dan geliquideerd tegen de exacte liquidatieprijs, minus een liquidatiefee.

Risicoregels (besluiten van 27-11-2026):

| Regel | Waarde |
|---|---|
| Absoluut leverageplafond | **5×** (`perps.max_leverage`); een hoger plafond weigert te starten |
| Live leverage | groeit mee met forward-bewijs: 1× → 2× (≥90 dagen, p<0,10) → 3× (≥180 dagen, p<0,05) → 5× (≥365 dagen, p<0,01, Sharpe ≥1,5) |
| Liquidatiebuffer | de liquidatieprijs ligt minstens 3 dag-standaardafwijkingen van de koers |
| Zachte breaker | bij −15%: plat, afkoelperiode, daarna verder |
| **Harde stop** | bij **−25% vanaf de hoogste stand ooit**: plat tot handmatige vrijgave |

Twee perps-modellen (`perps.venue`):

- `generic`: cross-margin. Funding volgt de **werkelijke historische reeks** zodra je
  `perps.funding_files` opgeeft (Binance-funding uit `crypto-ai data`), en anders een vaste aanname.
- `jupiter` (gekozen op 28-11-2026): simuleert de JLP-markten van Jupiter Perps volgens de docs.
  Margin is geïsoleerd per positie (de equity wordt naar positiegrootte over de posities verdeeld).
  Openen en sluiten kost 0,06%, plus lineaire impact. Long én short betalen een borrow fee per uur.
  De onderhoudsmarge is 1/500, en een liquidatie kost de volledige collateral van die positie.
  Zie `research_log/perps_vergelijking.md`.

De gewenste leverage stel je in via het volatiliteitsdoel (`risk.target_annual_vol`); de
leverage is daarbij het plafond. Het snelle toernooifilter rekent ook met perps exact hetzelfde
als de kern (`tests/test_perps.py`). Live perps-handel (Drift / Jupiter Perps) is nog niet gebouwd.

## Installatie

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[all]"
pytest
```

## Backtesten op echte Solana-data

Koersdata komen van GeckoTerminal (DEX-pools, gratis; ±180 dagen op 1h, ±1 jaar op 4h/1d).

```bash
crypto-ai compare                    # elke strategie los vs. ensemble, SOL/USDC 4h
crypto-ai backtest --timeframe 1h
crypto-ai backtest --pool <pooladres> --symbol JUP/USDC   # andere pool op Solana
```

**Resultaten SOL/USDC (dec 2025 – nov 2026, 4h, long-only):**

| Kosten per trade | Ensemble | Sharpe | Max DD | Buy & hold |
|---|---|---|---|---|
| 8 bps | +8,5% | 1,00 | 8,0% | −19,0% (DD 47%) |
| 15 bps (standaard) | +6,4% | 0,77 | 8,6% | −19,0% |
| 25 bps | +3,5% | 0,45 | 9,6% | −19,0% |

Eerlijke kanttekeningen hierbij: dit is één jaar, één coin, en een dalende markt. De winst
komt grotendeels doordat het systeem weinig blootstelling had (gemiddeld ±14%), en in een
stijgende markt zal het fors achterblijven bij buy & hold. Op 1h vreten de kosten de
edge op. Dit is **geen** bewijs dat de strategie werkt; daarvoor is langere forward-testing nodig.

## Agententoernooi: 70 theorieën tegen elkaar

`crypto_ai/strategies/library.py` bevat 70 agenten. Elk agent implementeert één gepubliceerde
theorie, met bronvermelding:

| Categorie | Aantal | Voorbeelden |
|---|---|---|
| Trend / momentum | 30 | Moskowitz e.a. (2012) time-series momentum, Wilder ADX & Parabolic SAR, Ichimoku, Turtle, George & Hwang 52-week high, Daniel & Moskowitz crash-protectie, Kalman-trend |
| Mean reversion | 17 | Wilder RSI, Connors RSI(2), Ornstein-Uhlenbeck s-score, Jegadeesh short-term reversal, De Bondt & Thaler overreactie, Bali e.a. MAX-effect, candlesticks (Nison) |
| Volume | 8 | Granville OBV, Chaikin Money Flow, Wyckoff volume-breakout, Grinblatt & Han capital gains overhang |
| Statistiek | 6 | Hurst-exponent, Lo & MacKinlay variance ratio, AR-forecast (Box-Jenkins), Shannon-entropie |
| Volatiliteit | 5 | Moreira & Muir vol-managed, Crabel NR7, Bollinger squeeze, Larry Williams volatility breakout |
| Kalender | 4 | Uur-van-de-dag, dag-van-de-week, turn-of-the-month, weekendeffect |

```bash
crypto-ai tournament                 # echt toernooi op het Solana-universum
crypto-ai tournament --null          # zelfde toernooi op geschudde ruis: hoeveel is geluk?
crypto-ai backtest --champion runs/tournament-.../champion.json
crypto-ai run --mode dry-run --champion runs/tournament-.../champion.json
```

**Hoe het werkt.** Elke generatie worden alle kandidaten over alle tokens gesimuleerd, na
kosten en met dezelfde risicoregels als de live bot. De besten overleven. Ze krijgen gemuteerde
parameters, worden gecombineerd tot teams, en er komen willekeurige nieuwe agenten bij. Dat
gaat door tot de score niet meer verbetert.

**Bescherming tegen schijnwinst.** Met honderden varianten ziet er altijd wel één goed uit. Daarom:

- **Walk-forward cross-validatie:** een agent moet in de meeste van zes opeenvolgende periodes werken.
- **De laatste 20% van de data is test:** die wordt pas aan het eind één keer bekeken, en
  `data_cache/holdout_ledger.json` telt hoe vaak dat al gebeurd is.
- **Deflated Sharpe Ratio** (Bailey & López de Prado 2014): corrigeert voor het aantal pogingen.
- **Nultest:** het hele toernooi op ruis laat zien hoe "goed" een winnaar door puur toeval lijkt.

Het rapport (`report.md`, `leaderboard.csv`, `theories.csv`) staat in de run-map. Pas als alle
criteria gehaald zijn, spreekt het van een winstgevend systeem.

## Cross-sectionele strategieën: tokens rangschikken

In plaats van één token te timen, rangschikt de bot bij elke rebalance álle tokens in het
universum op een factor, en houdt hij de top-k aan (long-only, met optioneel een marktfilter en
volatility targeting). Omdat de hele doorsnede van tokens meetelt, geeft dezelfde periode veel
meer statistische kracht. Dertien factoren uit de literatuur zijn ingebouwd:

| Factor | Theorie |
|---|---|
| `xs_momentum` | Jegadeesh & Titman (1993); in crypto: Liu, Tsyvinski & Wu (2022) |
| `xs_reversal` | Lehmann (1990), korte-termijn-reversal |
| `xs_low_vol` | Ang, Hodrick, Xing & Zhang (2006) |
| `xs_bab` | Frazzini & Pedersen (2014), betting against beta |
| `xs_max` | Bali, Cakici & Whitelaw (2011), loterij-effect |
| `xs_skew` | Boyer, Mitton & Vorkink (2010) |
| `xs_illiquidity` | Amihud (2002) |
| `xs_attention` | Da, Engelberg & Gao (2011); Liu & Tsyvinski (2021) |
| `xs_sharpe_mom` | Rachev e.a. (2007); Barroso & Santa-Clara (2015) |
| `xs_frog` | Da, Gurun & Warachka (2014), frog-in-the-pan |
| `xs_52w_high` | George & Hwang (2004) |
| `xs_residual_mom` | Blitz, Huij & Martens (2011) |
| `xs_rel_strength` | Faber (2010) |

```bash
crypto-ai xs-tournament              # evolueert factoren, teams en portefeuilleregels
crypto-ai xs-tournament --null       # nultest op ruis
```

Let op survivorship bias: het universum bestaat uit tokens die *nu* liquide zijn. Tokens die in
de tussentijd zijn verdwenen ontbreken, waardoor met name momentum er beter uitziet dan het was.

## Dashboard (alleen lezen)

Eén zelfstandig HTML-bestand met vier pagina's: portefeuille, agenten, execution en onderzoek.
Paper en live schrijven elke bar naar `runs/<run>/state.sqlite` (StateStore, SQLite). Het
dashboard opent die alleen-lezen, samen met het experimentregister, de forward-league, de
datasetstatus en de Jupiter-snapshots. Het dashboard heeft geen knoppen, geen keys en geen
netwerk; een harde stop resetten kan alleen via de CLI.

```bash
crypto-ai dashboard build --backtest validation          # demo: backtest van de kandidaat in runs/state.sqlite
crypto-ai dashboard build --store runs/<run>/state.sqlite  # een paper-/live-run
# open dashboard/index.html in de browser; elke 4 uur opnieuw bouwen, bv. met cron:
# 10 */4 * * * cd ~/Crypto-AI && crypto-ai league update && crypto-ai dashboard build --store runs/<run>/state.sqlite
```

## Forward league: de enige test die niet kan overfitten

Kandidaten worden bevroren en geregistreerd. Daarna telt **alleen data van ná de registratie**:
candles die geen toernooi ooit gezien kan hebben.

```bash
crypto-ai league add-benchmarks                                  # cash, buy&hold universum, buy&hold SOL
crypto-ai league add --file candidates/xs_evolved.json --name "XS evolved"
crypto-ai league update --notify                                 # nieuwe candles ophalen, scorebord (+ Discord)
crypto-ai league show
```

Laat `league update --notify` elke 4 uur draaien, bijvoorbeeld met cron:
`5 */4 * * * cd ~/Crypto-AI && crypto-ai league update --notify`. Een echte Sharpe van 1,5 is
pas na ongeveer 440 dagen statistisch aan te tonen, en een Sharpe van 3 na ongeveer 110 dagen.
Geduld is hier dus onderdeel van de methode. Kandidaten die duidelijk achterblijven bij cash of
buy & hold vallen wel al eerder af.

## Wallet opzetten (eenmalig)

De bot moet zelf transacties kunnen tekenen en heeft dus een eigen private key nodig. Phantom
kan niet automatisch goedkeuren.

```bash
crypto-ai wallet new      # maakt ~/.config/crypto-ai/bot-keypair.json (chmod 600), toont het adres
```

1. Stuur een **klein** bedrag USDC + ~0,05 SOL (voor transactiekosten) naar dat adres.
2. Wil je meekijken in Phantom: `crypto-ai wallet export`, en dan in Phantom
   *Account toevoegen → Privésleutel importeren*. Je kunt het geld er dan altijd zelf afhalen.
3. `crypto-ai wallet show` toont de balansen.

**Gebruik nooit je hoofdwallet**, en plak je private key of seed phrase nergens in: niet in een
chat, niet in de repo, niet in een config-bestand. De bot leest de key alleen uit het keyfile of
uit de env-variabele `SOLANA_PRIVATE_KEY`.

## Draaien

```bash
crypto-ai run --mode paper      # gesimuleerd
crypto-ai run --mode dry-run    # echte Jupiter-quotes en routes, niets getekend  ← begin hier
crypto-ai run --mode live       # echte swaps (vraagt bevestiging)
crypto-ai run --mode live --llm # met de Claude-analist (zet ANTHROPIC_API_KEY)
```

De bot reageert op elke nieuw gesloten 4h-candle. **Noodstop:** maak een bestand `STOP` in de
run-map (het pad staat in de eerste logregel); de bot stopt dan direct.

### Discord-meldingen

1. In Discord: *Kanaalinstellingen → Integraties → Webhooks → Nieuwe webhook → Webhook-URL kopiëren*.
2. Zet de URL in een env-variabele (niet in de config of repo; wie de URL heeft kan in je kanaal posten):
   ```bash
   export DISCORD_WEBHOOK_URL='https://discord.com/api/webhooks/...'
   crypto-ai notify-test
   ```
3. Start de bot zoals gewoonlijk; meldingen gaan automatisch aan zodra de variabele gezet is.

| Melding | Wanneer |
|---|---|
| 🟢 / 🔴 BUY / SELL | Elke swap, met prijs, waarde, route, price impact en (live) een Solscan-link |
| ⚠️ Trade geweigerd | Een veiligheidslimiet blokkeerde een swap (price impact, afwijkende quote) |
| 🛑 Circuit breaker | Drawdown-limiet geraakt: alles naar USDC (met ping) |
| 🧠 Claude-analist | Advies om te verlagen of te blokkeren |
| 🔄 Regime | Marktregime wisselt (trend / range / high_vol) |
| 📊 Status | Periodiek overzicht: equity, positie, regime (standaard dagelijks) |
| ▶️ ⏹️ 💥 | Bot gestart, gestopt/noodstop, gecrasht (met ping) |

Wil je gepingd worden bij kritieke meldingen? Zet in `config/local.toml`:
```toml
[notifications]
mention = "<@jouw-discord-user-id>"   # Discord: Instellingen → Geavanceerd → Ontwikkelaarsmodus, dan rechtsklik op jezelf → ID kopiëren
```

### Veiligheidslimieten (`[solana]` in `config/default.toml`)

| Instelling | Standaard | Betekenis |
|---|---|---|
| `max_trade_usd` | 100 | Maximaal per swap; grotere rebalances worden over meerdere candles verdeeld |
| `max_position_usd` | 1000 | Harde bovengrens op de SOL-positie |
| `slippage_bps` | 50 | Maximale slippage per swap |
| `max_price_impact_pct` | 0,5 | Swap weigeren bij hogere price impact |
| `max_price_deviation_bps` | 300 | Weigeren als de quote te ver van de marktprijs ligt |
| `gas_reserve_sol` | 0,05 | Wordt nooit verkocht |

Zet aanpassingen in `config/local.toml` (staat in `.gitignore`) en start met `--config config/local.toml`.

## Projectstructuur

```
crypto_ai/
  agents/        message bus + alle agenten (incl. notifier)
  notify/        Discord-webhook
  strategies/    quant-strategieën (causaal; elke strategie wordt getest op look-ahead)
  solana/        wallet, RPC, Jupiter-client, SolanaBroker
  data/          GeckoTerminal, CSV, synthetische data
  execution/     broker-interface + paper broker
  backtest/      event-driven backtester + metrics
  orchestrator.py, live.py, cli.py
```

## Volgende stappen

- Meerdere tokens tegelijk (SOL, JUP, JTO, …) met allocatie over de portefeuille
- Walk-forward-validatie zodra er meer historie is (of een eigen data-archief opbouwen)
- On-chain signalen: DEX-volume, liquiditeit, funding op Drift
- Dashboard voor equity curve en agent-beslissingen
