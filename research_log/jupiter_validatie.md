# Q3: validatie van de Jupiter Perps-simulatie (28-11-2026)

Doel: vaststellen welke delen van `JupiterPerpVenue` op echte Jupiter-gegevens rusten en welke
benaderingen zijn, en meten hoe gevoelig de resultaten zijn voor die benaderingen. Alleen
read-only toegang: `getAccountInfo` en `getProgramAccounts` via de publieke Solana-RPC. Geen
wallet, geen keys, geen transacties.

## 1. Wat on-chain gelezen en geverifieerd is (bewezen)

`crypto_ai/solana/jupiter_perps_data.py` leest het **Anchor-IDL dat het programma zelf
on-chain publiceert** (`perpetuals` v0.1.0, account `38GK1i4c…`) en decodeert daarmee de
custody-accounts. De layout staat dus niet hard in de code; een layoutwijziging geeft een
decodeerfout in plaats van stille foute getallen. Een offline fixture van de SOL-custody zit in
`tests/fixtures/`.

| Parameter | On-chain (28-11-2026) | In de simulatie | Status |
|---|---|---|---|
| Open- en sluitfee | 6 bps (SOL, ETH, BTC) | 6 bps | ✅ klopt |
| Lineaire price impact | SOL $375k, ETH $750k, BTC $1,5M per bp (`tradeImpactFeeScalar`/1e10) | idem | ✅ klopt |
| Maximale leverage → onderhoudsmarge | 500× → 1/500 | 1/500 | ✅ klopt |
| Maximale positie (`maxPositionSizeUsd`) | SOL $10M, ETH en BTC $20M | optie `position_caps` (standaard uit) | ✅ toegevoegd |
| Additieve impact (`priceImpactBuffer`) | factor 1, exponent 1,25 (ETH 1,35), drempel SOL $1M / ETH $0,5M / BTC $0,75M, max 100 bps | optie `additive_impact` (standaard uit) | ⚠️ benadering (zie 2) |
| Borrow-model (jump rate) | SOL 10% → 35% bij 80% utilisatie → 150% bij 100%; ETH 10/23/100%; BTC 10/20/100% | constant 14%, of `borrow_schedule` | ⚠️ benadering |
| Utilisatie nu | SOL 10,2%, ETH 8,5%, BTC 17,3%, USDC 27,1% | — | gemeten |

**Borrow-rente gemeten**, uit de verandering van `cumulativeInterestRate` (schaal 1e9) tussen
twee snapshots, vergeleken met de jump-rate-formule:

| Custody | Gemeten | Formule | Wie betaalt |
|---|---|---|---|
| SOL | 13,3% per jaar | 13,2% | longs SOL |
| ETH | 11,5% | 11,4% | longs ETH |
| BTC | 12,2% | 12,2% | longs BTC |
| USDC | **6,5%** | 2,6% | **shorts** (lenen USDC) |

De formule klopt voor de drie long-custodies binnen 0,2 procentpunt. Voor USDC niet: daar is de
gemeten waarde leidend. Longs en shorts betalen dus **verschillende** tarieven. De aanname tot nu
toe (14% voor beide) was licht conservatief voor longs en ruim twee keer te hoog voor shorts.

`hourlyFundingDbps` staat op alle custodies op 0 (ongebruikt veld).
`borrowLendParameters` hoort bij het aparte borrow/lend-product, niet bij perps-posities.

## 2. Wat een benadering blijft (niet bewezen als Jupiter-specifiek)

Elke venue heeft nu een `provenance`-overzicht dat dit per onderdeel vastlegt:

- **Prijzen:** Binance-candles, niet de Jupiter-orakelprijs (Pyth/Doves). Verschillen tussen
  orakel en CEX (vooral bij wicks) zijn niet gemodelleerd.
- **Historische borrow:** Jupiter Perps bestaat sinds 2023. Voor 2020–2022 is er geen
  Jupiter-borrowhistorie, en de historische utilisatie is onbekend. Een gewone RPC geeft geen
  oude accountstanden. Vanaf nu legt `crypto-ai jupiter-snapshot` elk uur de echte stand vast
  (`data/jupiter_perps/custody_snapshots.jsonl`). Dat moet wel elk uur draaien om een reeks op te
  bouwen die `borrow_schedule` later kan afspelen.
- **Additieve impact:** on-chain hangt die af van de verandering in open interest over de
  laatste 60 seconden, wat een backtest niet kan weten. Aangenomen is dat onze eigen order de hele
  onbalans vormt. Bij $10k tot $1M is het effect verwaarloosbaar (+0,0075 bp bij $20k, +1 bp bij
  $1M).
- **Uitvoering:** orakelprijs plus optionele keeper-slippage, zonder latentiemodel.
- **Liquidatieslippage:** bij Jupiters isolated margin verliest een geliquideerde positie haar
  **hele collateral**, ongeacht de prijs waartegen de keeper sluit. Liquidatieslippage verandert
  het accountverlies dus niet. Het risico zit in **wanneer** een liquidatie optreedt; dat komt in
  Q5 (volgorde binnen een candle, kleinere timeframes).

## 3. Gevoeligheid van de resultaten (development en validation; holdout onaangeroerd)

Twee bevroren perps-specificaties uit de forward-league (alleen gelezen, niet gewijzigd), via de
echte kern, met zeven venue-varianten. Development 2020-07 – 2022 en validation 2023 – 2024H1.
Registerregel: `jupiter-sensitivity-20261128` (diagnostic, geen selectie).

### BIN team-8 long/short 2x — development

| Variant | CAGR | Sharpe | Max DD | Fees | Borrow/funding | Liquidaties |
|---|---|---|---|---|---|---|
| Jupiter-model, borrow 14% long+short (tot nu toe) | +131.7% | 1.86 | 25.2% | $8,155 | $9,105 | 0 |
| borrow zoals gemeten 28-11 (long 12,5%, short 6,5%) | +157.1% | 2.03 | 25.0% | $9,266 | $7,275 | 0 |
| hoge utilisatie (long 35%, short 15%) | +108.8% | 1.73 | 25.1% | $5,663 | $12,332 | 0 |
| gemeten + caps + additieve impact + 5 bps keeper | +152.8% | 2.00 | 25.2% | $9,025 | $7,074 | 0 |
| zonder borrow (ondergrens kosten) | +174.6% | 2.11 | 26.3% | $11,311 | $0 | 0 |
| HYPOTHESE: borrow volgt abs(Binance-funding), min 10% | +48.8% | 1.33 | 27.4% | $1,368 | $7,880 | 0 |
| generiek cross-margin + echte Binance-funding (CEX-proxy) | +56.9% | 1.48 | 27.0% | $1,022 | $6,570 | 0 |

### BIN team-8 long/short 2x — validation

| Variant | CAGR | Sharpe | Max DD | Fees | Borrow/funding | Liquidaties |
|---|---|---|---|---|---|---|
| Jupiter-model, borrow 14% long+short (tot nu toe) | +24.4% | 0.90 | 25.5% | $481 | $472 | 0 |
| borrow zoals gemeten 28-11 (long 12,5%, short 6,5%) | +25.0% | 0.92 | 25.4% | $482 | $369 | 0 |
| hoge utilisatie (long 35%, short 15%) | +23.3% | 0.87 | 25.1% | $474 | $974 | 0 |
| gemeten + caps + additieve impact + 5 bps keeper | +24.2% | 0.90 | 25.6% | $480 | $367 | 0 |
| zonder borrow (ondergrens kosten) | +27.3% | 0.98 | 25.2% | $491 | $0 | 0 |
| HYPOTHESE: borrow volgt abs(Binance-funding), min 10% | +23.9% | 0.89 | 25.5% | $478 | $545 | 0 |
| generiek cross-margin + echte Binance-funding (CEX-proxy) | +25.0% | 0.92 | 25.6% | $345 | $206 | 0 |

### BIN alle 70 gelijk long/short 1x — development

| Variant | CAGR | Sharpe | Max DD | Fees | Borrow/funding | Liquidaties |
|---|---|---|---|---|---|---|
| Jupiter-model, borrow 14% long+short (tot nu toe) | +17.8% | 1.06 | 21.7% | $526 | $1,099 | 0 |
| borrow zoals gemeten 28-11 (long 12,5%, short 6,5%) | +18.3% | 1.09 | 22.1% | $537 | $787 | 0 |
| hoge utilisatie (long 35%, short 15%) | +12.8% | 0.81 | 22.4% | $483 | $1,906 | 0 |
| gemeten + caps + additieve impact + 5 bps keeper | +18.1% | 1.07 | 21.7% | $528 | $782 | 0 |
| zonder borrow (ondergrens kosten) | +18.7% | 1.11 | 21.5% | $541 | $0 | 0 |
| HYPOTHESE: borrow volgt abs(Binance-funding), min 10% | +10.3% | 0.67 | 22.1% | $470 | $2,057 | 0 |
| generiek cross-margin + echte Binance-funding (CEX-proxy) | +12.0% | 0.77 | 22.1% | $345 | $1,265 | 0 |

### BIN alle 70 gelijk long/short 1x — validation

| Variant | CAGR | Sharpe | Max DD | Fees | Borrow/funding | Liquidaties |
|---|---|---|---|---|---|---|
| Jupiter-model, borrow 14% long+short (tot nu toe) | +41.6% | 1.71 | 20.3% | $626 | $962 | 0 |
| borrow zoals gemeten 28-11 (long 12,5%, short 6,5%) | +43.5% | 1.77 | 19.5% | $632 | $722 | 0 |
| hoge utilisatie (long 35%, short 15%) | +32.7% | 1.42 | 22.2% | $610 | $1,845 | 0 |
| gemeten + caps + additieve impact + 5 bps keeper | +42.0% | 1.72 | 20.1% | $627 | $716 | 0 |
| zonder borrow (ondergrens kosten) | +46.3% | 1.85 | 20.3% | $642 | $0 | 0 |
| HYPOTHESE: borrow volgt abs(Binance-funding), min 10% | +38.2% | 1.59 | 20.1% | $629 | $1,279 | 0 |
| generiek cross-margin + echte Binance-funding (CEX-proxy) | +41.2% | 1.69 | 19.5% | $457 | $542 | 0 |

## 4. Conclusies

**Bewezen:**
1. Het kostenmodel (fees, lineaire impact, onderhoudsmarge, positielimieten) komt overeen met
   de on-chain parameters.
2. **Validation 2023–2024H1** (de periode waarin Jupiter Perps bestond) is robuust voor de
   aannames. Team-8 2× haalt in alle varianten een Sharpe van 0,87 tot 0,98; "alle 70 gelijk
   long/short 1×" haalt 1,42 tot 1,85. De grootste daling komt van een aanhoudend hoge
   utilisatie (borrow long 35%).
3. Positielimieten, additieve impact en 5 bps keeper-slippage maken bij dit kapitaal vrijwel
   niets uit (−0,1 tot −0,2 Sharpe-punt op zijn hoogst).
4. In geen enkele variant trad een liquidatie op. De max drawdown loopt licht over de harde stop
   van 25% heen (25,0–27,4%), omdat de stop pas bij de slotkoers van de bar ingrijpt. Dat wordt
   onderzocht in Q5.

**Fragiel (belangrijkste bevinding):** de development-resultaten van team-8 2× hangen
grotendeels af van één gebeurtenis. Met goedkope borrow (constant 10–14%) raakte de harde stop
van 25% vanaf de hoogste stand ooit pas op **4 mei 2022**. Met de duurdere CEX-funding van de
bullmarkt van 2021 raakte hij al op **18 april 2021**. Daarna staat het systeem permanent stil;
de stop vraagt om een handmatige reset. Dat ene moment verklaart het verschil tussen ±50% en
±130–175% CAGR. De development-cijfers op het Jupiter-model zijn dus een **bovengrens** en niet
Jupiter-specifiek: de werkelijke borrow in een bullmarkt met hoge utilisatie is onbekend.

**Hypothese (niet bewezen):** in een overspannen bullmarkt volgt de Jupiter-borrow de
CEX-funding (veel longs → hoge JLP-utilisatie → borrow richting het maximum). Toetsen kan alleen
met de eigen uurreeks van de collector, die vanaf nu wordt opgebouwd.

## 5. Gevonden en opgeloste fout: fantoomverlies bij datagaten

Tijdens deze validatie bleek dat de kern een gehouden asset zonder bar uit de equity liet vallen.
De SOL-futuresdata heeft gaten van 25-02 tot 01-03-2022 en van 31-03 tot 03-04-2022, en de
BTC/ETH-spotdata heeft vóór 2020 negen korte gaten. Op 1 april 2022 verscheen zo een
"verlies" van 57%, dat de harde stop activeerde (een max drawdown van 60–65% in de eerste
run).

`Engine.step` waardeert zo'n positie nu tegen de laatst bekende prijs. Dat is alleen informatie
uit het verleden; er wordt die bar niet in die asset gehandeld. De fix zit in de gedeelde kern,
dus backtest, paper, dry-run en live krijgen hem allemaal. Hij geldt ook voor een
orakelstoring live. Test: `test_data_gap_marks_held_asset_at_last_price_not_zero`. Die faalt
op de oude code; alle golden tests en de forward-league zijn ongewijzigd.

De Q1-benchmarks zijn opnieuw gedraaid (`benchmarks_report.md`, correctiesectie): alleen de
development-tabel veranderde, validation en holdout zijn identiek.

## 6. Wat is gewijzigd

- `solana/jupiter_perps_data.py`: read-only IDL- en custody-collector, IDL-gestuurde
  Borsh-decoder, jump-rate-formule, gerealiseerde borrow uit de cumulatieve index.
- `crypto-ai jupiter-snapshot`: één regel per custody naar een JSONL-bestand (elk uur draaien).
- `JupiterPerpVenue`: `provenance`, `position_caps`, `additive_impact`,
  `short_borrow_rate_annual`. Allemaal standaard uit of gelijk aan het oude gedrag, zodat
  bevroren kandidaten ongewijzigd blijven. `SimPerpVenue` heeft ook `provenance`.
- `research/benchmarks.run_period`: optionele venue, en accepteert datums zonder tijdzone.
- `research/jupiter_sensitivity.py`: deze studie; resultaten in `jupiter_sensitivity.json`.
- Tests: `tests/test_jupiter_perps_data.py` (12) en de datagaptest in `test_core_engine.py`.
