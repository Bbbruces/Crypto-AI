# Forward-registratie: BIN ensemble gediversifieerd (10) (29-11-2026)

| Veld | Waarde |
|---|---|
| Naam | BIN ensemble gediversifieerd (10) |
| Soort / engine | engine / v2 (de echte kern, zoals paper en live) |
| Startmoment | forward vanaf de eerste candle na **2026-11-28 20:00:00+00:00** (de laatste gesloten bar bij registratie; latere candles waren nog niet beschikbaar) |
| Geregistreerd | 2026-11-29T09:21:42+00:00 |
| Benchmark (primair) | BIN alle 70 gelijk (spot); vergelijking alleen over dezelfde candles vanaf het startmoment van deze kandidaat |
| Code-hash | `c5aa5a7ec3d21fc3343c5ab687f863dd3ab8d9879c49f7f60f7e8f4515d99ac3` (29 bronbestanden: core, strategieën, orchestrator, config, agents, league; per bestand in `config_snapshot._code_manifest`) |
| Spec-hash | `8e02e51a00ac6205bb6c61e64c4c513712fb651b7607aa2193b74f4ce34bc420` |
| Spec | `candidates/ensemble_div10.json` |

**Bevroren configuratie**
- **Leden (10):** keltner_breakout, turn_of_month, momentum, high_proximity, gains_overhang, breakout, squeeze, bollinger_breakout, entropy, abs_momentum
- **Combinatie:** `mean`; gewichten gelijk (`member_weights` leeg); `on_missing = "zero"`
- **Clusters (vastgelegd ter documentatie; `mean` gebruikt ze niet):** {"keltner_breakout": 2, "turn_of_month": 22, "momentum": 4, "high_proximity": 11, "gains_overhang": 0, "breakout": 4, "squeeze": 20, "bollinger_breakout": 2, "entropy": 10, "abs_momentum": 0}
- **Risk:** gelijk aan "BIN alle 70 gelijk (spot)" (`V2_FROZEN_DEFAULTS`), behalve de target vol van
  **0,25**. Deze is vooraf vastgesteld; de exacte risicogelijke waarde in het onderzoek was 0,2454.
  Verder: band 0,15 (absoluut), breaker 15%, harde stop 25%, high-vol-haircut 0,5, max. leverage 1,
  spot long-only, geen intrabar-stops.
- **Execution:** fee 10 bps en slippage 5 bps (gelijk aan de benchmark). Startkapitaal $10.000 uit de
  spec.
- **Volledige configuratie:** `forward/league.json` → `config_snapshot`.

**Afwijking van de onderzoekswaarde (bewust, vooraf afgesproken):** de target vol is **0,25**. De
risicogelijke waarde die in het onderzoek op development werd berekend, was **0,2454**
(0,40 × blootstelling van alle 70 / blootstelling van het model). De gebruiker heeft vóór de
registratie de afgeronde waarde 0,25 vastgesteld. Het verschil is +1,9% risicobudget. In de
league worden altijd de **werkelijke** gerealiseerde volatiliteit en exposure gerapporteerd; de
naar volatiliteit genormaliseerde maat is alleen een analytische vergelijkingsmaatstaf.

**Herkomst:** het ensemble-onderzoek (`ensemble_onderzoek.md`), model M8 (gediversifieerde greedy
selectie op development). Op validation is dit model gezien (Sharpe 1,56 bij target vol 0,40; 1,82
risicogelijk). Daarom de vermelding "na onderzoek toegevoegd".

## Regels tijdens de forward-test
- Er worden geen agenten, gewichten, parameters of risicolimieten aangepast. Elke wijziging aan de
  spec of aan de code die hem doorrekent, is zichtbaar via `verify_entry` (spec- en code-hash).
- Er komt geen nieuwe selectie op basis van forward-resultaten zonder een vooraf vastgelegd
  protocol.

## Rapportage (`crypto-ai league show`, `forward/leaderboard.csv`)
- **Werkelijk:** CAGR, Sharpe, max drawdown, gerealiseerde volatiliteit, gemiddelde exposure,
  turnover per jaar en transactiekosten (fees, slippage en funding na registratie), naast dezelfde
  maatstaven voor de benchmark over dezelfde candles.
- **Vergelijkingsmaat (apart en expliciet gelabeld, geen werkelijk resultaat):** de rendementen van
  de kandidaat geschaald naar de gerealiseerde volatiliteit van de benchmark, met het rendement en
  de max drawdown daarvan.

## Controle
- **Bestaande deelnemers:** de 18 bestaande deelnemers in `forward/league.json` zijn byte-identiek;
  alleen deze deelnemer is toegevoegd.
- **Bestaande stand:** de stand van alle 18 bestaande deelnemers is in de bestaande kolommen
  identiek aan de stand met de code van vóór fase C. Dat is gecontroleerd met een aparte worktree
  van de vorige commit, op dezelfde data.
- **Tests:** alle tests slagen, inclusief de golden tests van league v1 en v2.
- **Hashes:** `verify_entry` → spec en code ongewijzigd.
