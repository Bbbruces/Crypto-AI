# Kwaliteits- en validatieronde: samenvatting (28-11-2026)

Zeven onderdelen, uitgevoerd in de volgorde 1 → 3 → 2 → 4 → 5 → 6 → 7. Per onderdeel staat er
een rapport in `research_log/`. Alle 379 tests slagen.

## Borging (de tien voorwaarden)

| Voorwaarde | Hoe |
|---|---|
| 1–2. Bestaande code hergebruiken, modulair blijven | Uitbreidingen van de bestaande `ExecutionManager`, `RiskManager`, `Engine`, venues, `simulate_xs` en `run_period`; nieuwe modules alleen voor nieuwe taken (collector, listing, PIT-universum, diversificatie, studies) |
| 3. Bevroren kandidaten ongewijzigd | Elke nieuwe optie staat standaard uit. `V2_FROZEN_DEFAULTS` legt `band_mode = absolute` en `intrabar_stops = False` vast. Golden tests v1 en v2 zijn ongewijzigd en slagen |
| 4. Forward-league ongewijzigd | `forward/league.json` en `tests/golden/` zijn niet aangeraakt in deze ronde (geen diff) |
| 5. Holdout niet opnieuw verbranden | Alle nieuwe studies op development/validation. Alleen de Q1-rapportage las de al verbrande holdout opnieuw, via `load_burned_holdout`, voor de correctie na de datagap-fix (rapportage, geen selectie); de holdout-cijfers waren identiek |
| 6. Alles in het experimentregister | 14 nieuwe regels, waaronder een vooraf geregistreerd protocol (Q4); cumulatief nu 4.433 trials |
| 7. Tests voor elke wijziging | +28 tests: `test_jupiter_perps_data`, de datagaptest, `test_diversification`, `test_execution_band`, `test_intrabar`, `test_universe_pit` |
| 8. Eén kernlogica | De datagap-fix, de bandmodi en de intrabar-stops zitten in `Engine.step` / `ExecutionManager` / `RiskManager` en gelden dus voor backtest, paper, dry-run en live |
| 9. Bewezen, benadering, hypothese | In elk rapport apart; venues hebben `provenance`-labels |
| 10. Veiligheidslimieten niet omzeild | De intrabar-stops maken de bestaande stops strenger, nooit losser. De Jupiter-collector is read only (geen wallet, geen keys, geen transacties) |

## Belangrijkste bevindingen

1. **Fout in de kern gevonden en hersteld (Q3):** een asset zonder bar viel uit de equity.
   Dat gaf een fantoomverlies dat de harde stop kon activeren. Getroffen waren de
   development-cijfers op spot (BTC/ETH-gaten vóór 2020) en de perps-data (SOL 2022). De
   holdout en validation waren niet getroffen.
2. **Holdout-diagnose (Q1):** buy & hold op dezelfde blootstelling verslaat het systeem op de
   holdout; de lage blootstelling verklaart het risicoprofiel. Een enkele TSMOM-agent scoort beter
   dan het gemiddelde van 70 (hypothese, forward in toetsing).
3. **Jupiter-model (Q3):**
   - Kosten, impact, marge en limieten kloppen met on-chain.
   - Borrow verschilt voor long (11–13%) en short (6,5%).
   - Historische borrow is onbekend. De development-resultaten met hefboom zijn een
     bovengrens; validation is robuust.
4. **Diversificatie (Q2):**
   - Er zijn feitelijk 1,8 onafhankelijke families.
   - Trend draagt alles. Reversion is een rem op de blootstelling, geen hedge.
   - Geen agent betaalt uit als de rest verliest.
   - Een walk-forward-selectie haalde de lat niet, dus gelijk wegen blijft.
   - Carry faalt door instappen op ruis en kan niet op Jupiter. Bij pairs was de koersverhouding
     niet stationair. Cross-sectioneel op het korte Solana-jaar was niet te onderscheiden van ruis.
5. **Band (Q4):**
   - De absolute band verlaagt vooral de blootstelling.
   - Verschillen tussen banden zijn grotendeels ruis.
   - De dynamische band won op development maar niet op validation, dus de standaard blijft 0,25.
   - De eerdere onderbouwing van 0,25 kwam deels door de datagap-fout.
6. **Liquidatie en stops (Q5):**
   - Met intrabar-stops op 15m stort het gehevelde team-8 2× in (CAGR op development 57% → 4%).
     Stops op de slotkoers flatteren hefboomstrategieën.
   - Het spotsysteem is ongevoelig.
   - Er traden geen liquidaties op.
7. **PIT-universum (Q6):**
   - 698 USDT-paren ooit, waarvan 190 gedelist.
   - Survivorship bias flatteert de marktbenchmark met 34 procentpunt over vijf jaar.
   - Long-only XS is marktbeta (correlatie 0,76 met BTC) en geen tweede bron.
8. **Dashboard (Q7):** voorstel voor read-only met SQLite en eerst statische HTML; nog niet
   gebouwd.

## Aandachtspunten en besluiten voor jou

1. **Intrabar-stops als standaard voor onderzoek met hefboom**, en een 15m-stop-monitor bij live
   perps (Q5). Dat raakt de bewijsladder voor leverage.
2. **De hefboomkandidaat "team-8 long/short 2×"** wordt in elke variant stilgezet door de stop van
   25%. Laat hem in de forward-league staan als toets, maar verwacht er niets van zonder een
   lagere hefboom of andere stopregels. Aanpassen kan alleen als nieuwe kandidaat.
3. **De band:** 0,25 blijft volgens het protocol, maar 0,15 is niet aantoonbaar slechter. De
   forward-league beslist (beide staan erin).
4. **Een tweede rendementsbron** vraagt marktneutraal XS (shorts op alts) of carry met funding.
   Beide kunnen niet op Jupiter. Dat is een venue-keuze (Drift), binnen de bestaande
   read-only-afspraken eerst als onderzoek.
5. **De Jupiter-collector** moet elk uur draaien om echte borrow-historie op te bouwen; dat kan
   op je pc (cron of Taakplanner: `crypto-ai jupiter-snapshot`).
6. **GitHub-push geeft nog 403.** De bundle `crypto-ai.bundle` bevat alle commits.
