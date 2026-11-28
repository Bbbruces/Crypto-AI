# Q5: liquidatie- en stopmodel binnen de candle (28-11-2026)

Alleen development en validation; de holdout is niet gebruikt. Registerregel:
`q5-intrabar-liquidation-20261128` (diagnostic, geen selectie).

## Conservatieve aannames, nu expliciet

1. **Onbekende volgorde binnen een candle.** De liquidatiecheck gebruikt het ongunstigste
   extreem van de bar (low voor longs, high voor shorts). Bij cross-margin (generieke venue)
   gebeurt dat voor **alle** assets tegelijk, ook al vallen die extremen in werkelijkheid zelden
   samen. Dat is conservatief. De liquidatieprijs zelf wordt exact opgelost langs het pad van de
   vorige slotkoers naar dat extreem.
2. **Liquidatie gaat vóór de stop.** Valt binnen een bar zowel een liquidatie als een stop, dan
   telt de liquidatie, ook als de stop in werkelijkheid eerder had kunnen ingrijpen.
3. **Intrabar-stops (nieuw, opt-in: `risk.intrabar_stops`).** De stops worden ook op 15m-sub-bars
   gecontroleerd: elke gehouden asset tegelijk op zijn ongunstigste 15m-extreem, de piek wordt
   nooit verhoogd door een intrabar-koers, en bij een stop wordt alles gesloten tegen die
   ongunstige prijs, verslechterd met een **gedwongen-exit-slippage** (`forced_exit_slippage_bps`,
   standaard 50 bps). Dat gebeurt bovenop de gewone slippage van de venue.
4. **Liquidatieslippage (nieuw, opt-in):** de generieke venue kan de liquidatie slechter laten
   vullen dan de liquidatieprijs (`liquidation_slippage_bps`). Bij Jupiter (isolated margin) maakt
   dat niets uit: een geliquideerde positie verliest altijd de hele collateral (zie Q3).

Alles zit in de gedeelde kern (`Engine.step(..., path=...)`, `RiskManager.intrabar_check`). Een
live stop-monitor op 15m kan dus dezelfde functie aanroepen. Standaard staat alles uit; de
bevroren league-deelnemers hebben `intrabar_stops = False` vast in `V2_FROZEN_DEFAULTS`.

**Datacontrole:** het 4h-low en -high is gelijk aan het min/max van de zestien 15m-sub-bars bij
BTC 99.99%/99.99%, ETH 99.98%/99.99% en SOL 100%/100% van de bars. Er
zijn 18–49 bars met ontbrekende sub-bars; daar valt de replay terug op wat er is. De liquidatiecheck
op het 4h-extreem en de 15m-replay zijn dus consistent.

## Resultaten

### alle 70 gelijk (spot) [spot] — development

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +16.4% | 1.29 | 15.1% | 0 (0) | 0 | nee | 0.0% |
| intrabar 15m, geen extra slippage | +16.4% | 1.29 | 15.2% | 1 (0) | 0 | nee | 0.0% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +16.3% | 1.29 | 15.4% | 1 (0) | 0 | nee | 0.0% |
| intrabar 15m, 100 bps | +16.3% | 1.28 | 15.7% | 1 (0) | 0 | nee | 0.0% |

### alle 70 gelijk (spot) [spot] — validation

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +54.7% | 2.43 | 8.3% | 0 (0) | 0 | nee | 0.0% |
| intrabar 15m, geen extra slippage | +54.7% | 2.43 | 8.3% | 0 (0) | 0 | nee | 0.0% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +54.7% | 2.43 | 8.3% | 0 (0) | 0 | nee | 0.0% |
| intrabar 15m, 100 bps | +54.7% | 2.43 | 8.3% | 0 (0) | 0 | nee | 0.0% |

### BIN team-8 long/short 2x [generic] — development

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +56.9% | 1.48 | 27.0% | 0 (0) | 0 | ja | 2.0% |
| intrabar 15m, geen extra slippage | +4.2% | 0.34 | 25.0% | 2 (1) | 0 | ja | 0.0% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +4.1% | 0.33 | 25.3% | 2 (1) | 0 | ja | 0.3% |
| intrabar 15m, 100 bps | +4.0% | 0.32 | 25.5% | 2 (1) | 0 | ja | 0.5% |
| slotkoers + liquidatie 100 bps slechter | +56.9% | 1.48 | 27.0% | 0 (0) | 0 | ja | 2.0% |

### BIN team-8 long/short 2x [generic] — validation

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +25.0% | 0.92 | 25.6% | 0 (0) | 0 | ja | 0.6% |
| intrabar 15m, geen extra slippage | +18.0% | 0.77 | 25.1% | 3 (1) | 0 | ja | 0.1% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +17.6% | 0.75 | 25.6% | 3 (1) | 0 | ja | 0.6% |
| intrabar 15m, 100 bps | +17.2% | 0.74 | 25.9% | 3 (1) | 0 | ja | 0.9% |
| slotkoers + liquidatie 100 bps slechter | +25.0% | 0.92 | 25.6% | 0 (0) | 0 | ja | 0.6% |

### BIN team-8 long/short 2x [jupiter] — development

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +131.7% | 1.86 | 25.2% | 0 (0) | 0 | ja | 0.2% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +4.3% | 0.34 | 25.5% | 2 (1) | 0 | ja | 0.5% |

### BIN team-8 long/short 2x [jupiter] — validation

| Variant | CAGR | Sharpe | Max DD | Intrabar-stops (waarvan hard) | Liquidaties | Eind stilgezet | Overschrijding 25% |
|---|---|---|---|---|---|---|---|
| stops op de 4h-slotkoers (tot nu toe) | +24.4% | 0.90 | 25.5% | 0 (0) | 0 | ja | 0.5% |
| intrabar 15m, 50 bps gedwongen-exit-slippage | +17.3% | 0.74 | 25.4% | 3 (1) | 0 | ja | 0.4% |

## Conclusies

**Bewezen:**
1. **Het ongehevelde spotsysteem ("alle 70 gelijk") is ongevoelig voor het stopmodel.** Eén
   intrabar-breaker op development, geen effect op Sharpe of CAGR. De drawdown loopt hooguit
   0,6 procentpunt op bij 100 bps exit-slippage.
2. **Het gehevelde perps-systeem (team-8 2×) is extreem gevoelig.** Met stops op de slotkoers
   draait het op development nog tot de harde stop in april 2021 (CAGR 57%, Jupiter-model 132%;
   zie Q3). Met intrabar-stops vuurt de harde stop eerder, op een wick die bij de slotkoers alweer
   hersteld was: de CAGR zakt naar **4%**, de Sharpe naar 0,34. Op validation zakt de Sharpe van
   0,92 naar 0,74–0,77.
3. **In alle varianten wordt team-8 2× uiteindelijk stilgezet**, in beide periodes. Met 2×
   leverage en een harde stop op 25% vanaf de hoogste stand ooit is stilzetten in deze data
   eerder regel dan uitzondering.
4. **Intrabar-stops beperken de overschrijding van de 25%-grens:** met stops op de slotkoers
   0,2–2,0 procentpunt, met intrabar-stops 0–0,9 procentpunt (inclusief 100 bps slippage).
5. **Liquidaties kwamen niet voor**; de liquidatiebuffer (≥ 3 dag-standaardafwijkingen) werkt. De
   liquidatieslippage had daardoor geen effect.

**Gevolg:** backtests met stops op de slotkoers **flatteren gehevelde strategieën**. Live moet je
kiezen:
- **zonder stop-monitor:** de drawdown kan voorbij 25% lopen (tot ±2 procentpunt in deze data, bij
  een flash crash meer);
- **met een 15m-stop-monitor:** de grens wordt beter bewaakt, maar wicks zetten het systeem
  vaker stil.

De eerlijke backtest voor perps met leverage is daarom de intrabar-variant met exit-slippage.

**Aanbeveling (niet doorgevoerd; jouw besluit):**
- `intrabar_stops = true` als standaard voor nieuw onderzoek met leverage.
- Bij live perps een stop-monitor op 15m die dezelfde kernfunctie gebruikt.
- De bewijsladder voor leverage pas laten stijgen op resultaten die met intrabar-stops
  zijn berekend.

## Wat is gewijzigd
- `core/risk.py`: `intrabar_check()`, met dezelfde regels als `decide()`.
- `core/engine.py`: `_intrabar_stops()` en `step(..., path=)`.
- `orchestrator.py`: `set_subbars()` en `_path()`; publiceert het event `intrabar_stop`.
- `core/venue.py`: `SimPerpVenue(liquidation_slippage_bps=...)`.
- `config.RiskConfig`: `intrabar_stops = False`, `forced_exit_slippage_bps = 50`.
- `V2_FROZEN_DEFAULTS`: `intrabar_stops = False`.
- `research/benchmarks.run_period`: `subbars`, `on_event` en `halted`.
- `research/liquidation_study.py` (deze studie) en `tests/test_intrabar.py` (5 tests).
