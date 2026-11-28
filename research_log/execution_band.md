# Q4: execution en de no-trade band (28-11-2026)

Systeem: de geregistreerde kandidaat "alle 70 gelijk (spot)" (BTC/ETH/SOL, long-only, kosten
10 + 5 bps, stops aan), via de echte kern met de datagap-fix uit Q3. Alleen de band varieert.
Alleen **development** (2018–2022) en **validation** (2023–2024H1); de holdout is niet gebruikt.

**Protocol, vooraf in het register gezet** (`q4-band-study-preregistration`):
- De variant wordt gekozen op development: de hoogste Sharpe.
- Hij vervangt de huidige standaard (absoluut 0,25) alleen als hij op validation minstens dezelfde
  Sharpe haalt **en** zijn max DD hoogstens 2 procentpunt hoger is.
- 11 varianten → 11 trials in het register.

\*Tracking error = de gejaarde standaardafwijking van (rendement van de variant − rendement van
hetzelfde systeem zonder kosten en zonder band). "Gem. afwijking van doel" = het gemiddelde
|werkelijke blootstelling − goedgekeurd doel|.

## Development 2018–2022

| Band | CAGR | Sharpe | Max DD | Calmar | Gem. expo | Turnover/jr | Kosten | Tracking error* | Gem. afwijking van doel |
|---|---|---|---|---|---|---|---|---|---|
| absoluut 0.05 | +21.2% | 1.49 | 15.5% | 1.37 | 11% | 23.0× | $3,204 | 2.7% | 0.017 |
| absoluut 0.10 | +20.7% | 1.49 | 15.4% | 1.35 | 10% | 14.4× | $1,961 | 5.1% | 0.036 |
| absoluut 0.15 | +16.4% | 1.29 | 15.1% | 1.09 | 9% | 10.2× | $1,298 | 7.3% | 0.055 |
| absoluut 0.20 | +16.4% | 1.35 | 11.8% | 1.38 | 7% | 7.9× | $986 | 8.7% | 0.068 |
| absoluut 0.25 | +15.1% | 1.44 | 11.8% | 1.28 | 5% | 4.8× | $574 | 10.1% | 0.085 |
| absoluut 0.30 | +6.2% | 0.90 | 10.3% | 0.60 | 3% | 2.6× | $242 | 11.7% | 0.100 |
| relatief 0.25 | +18.5% | 1.36 | 21.4% | 0.86 | 11% | 32.5× | $4,383 | 2.4% | 0.009 |
| relatief 0.50 | +20.2% | 1.46 | 14.5% | 1.39 | 11% | 22.9× | $3,072 | 2.9% | 0.021 |
| dynamisch k=1 | +22.4% | 1.56 | 15.3% | 1.47 | 12% | 29.3× | $4,163 | 2.4% | 0.012 |
| dynamisch k=2 | +18.8% | 1.42 | 13.0% | 1.44 | 11% | 18.0× | $2,308 | 5.2% | 0.029 |
| dynamisch k=4 | +12.6% | 1.05 | 19.4% | 0.65 | 8% | 8.6× | $996 | 9.1% | 0.066 |
| *zonder kosten, band 0* | +27.5% | 1.85 | 13.2% | 2.08 | 12% | 50.7× | $0 | 0 | — |

## Validation 2023–2024H1

| Band | CAGR | Sharpe | Max DD | Calmar | Gem. expo | Turnover/jr | Kosten | Tracking error* | Gem. afwijking van doel |
|---|---|---|---|---|---|---|---|---|---|
| absoluut 0.05 | +43.6% | 1.98 | 16.0% | 2.73 | 22% | 52.7× | $1,595 | 2.9% | 0.021 |
| absoluut 0.10 | +44.3% | 2.01 | 13.8% | 3.21 | 22% | 34.8× | $1,075 | 4.4% | 0.046 |
| absoluut 0.15 | +54.7% | 2.43 | 8.3% | 6.57 | 21% | 26.5× | $846 | 7.0% | 0.067 |
| absoluut 0.20 | +41.9% | 2.26 | 8.9% | 4.72 | 18% | 19.3× | $586 | 9.3% | 0.097 |
| absoluut 0.25 | +43.3% | 2.28 | 8.8% | 4.94 | 17% | 14.3× | $430 | 10.7% | 0.114 |
| absoluut 0.30 | +29.3% | 1.86 | 10.3% | 2.84 | 16% | 12.7× | $358 | 11.6% | 0.131 |
| relatief 0.25 | +38.6% | 1.85 | 16.2% | 2.38 | 22% | 62.2× | $1,847 | 4.2% | 0.015 |
| relatief 0.50 | +37.7% | 1.89 | 14.3% | 2.63 | 22% | 43.8× | $1,291 | 4.1% | 0.040 |
| dynamisch k=1 | +42.7% | 1.94 | 15.9% | 2.69 | 23% | 66.3× | $2,012 | 2.4% | 0.012 |
| dynamisch k=2 | +42.5% | 1.94 | 15.8% | 2.68 | 22% | 44.9× | $1,363 | 6.3% | 0.033 |
| dynamisch k=4 | +40.7% | 2.06 | 13.0% | 3.13 | 20% | 25.9× | $756 | 10.4% | 0.084 |
| *zonder kosten, band 0* | +56.9% | 2.41 | 11.9% | 4.79 | 23% | 94.3× | $0 | 0 | — |

## De varianten

- **absoluut b:** niet handelen zolang |doel − huidig| < b (zo werkt het tot nu toe).
- **relatief b:** de drempel is b × de positie zelf, dus kleine posities krijgen een smalle band.
- **dynamisch k** (Whalley & Wilmott 1997, asymptotische band bij proportionele kosten):
  halve breedte = k · (kosten · w²(1−w)²)^⅓ · (σ / σ_doel)^⅔, met w = max(|doel|, |huidig|).
  Breder bij hogere kosten en hogere volatiliteit, smal bij kleine posities. De vol-term is
  heuristisch.

## Uitkomst

**Besluit volgens het protocol: niet aangenomen.** Op development koos het protocol "dynamisch
k=1" (Sharpe 1,56, de hoogste). Op validation haalde hij 1,94 tegen 2,28 voor absoluut 0,25, met
een max DD van 15,9% tegen 8,8%. De standaard blijft **absoluut 0,25**.

**Bewezen** (deze cijfers, dezelfde kern):
1. **De absolute band verlaagt vooral de blootstelling.** Met drie munten en een gemiddelde
   blootstelling van ±10% is het doel per munt ±3%. Een absolute band van 0,15–0,30 is dan
   groter dan het doel zelf: posities worden pas geopend bij een groot signaal en blijven daarna
   hangen. De gemiddelde blootstelling op development zakt van 11% (band 0,05) naar 3% (band 0,30),
   en de afwijking van het doel stijgt van 0,017 naar 0,100. Een deel van de lagere drawdown bij
   een brede band komt dus door minder risico, niet door slimmere uitvoering.
2. **Kosten zijn wezenlijk.** Zonder kosten haalt hetzelfde systeem op development een Sharpe van
   1,85 bij 51× turnover. Met kosten haalt de beste variant 1,56. Een smalle band volgt het doel
   goed (tracking error 2–3%), maar kost 3–7× zoveel als band 0,25.
3. **De verschillen tussen banden zijn grotendeels ruis.** De rangorde draait om tussen de
   periodes. Op development scoren dynamisch k=1 en absoluut 0,05–0,10 het best; op validation
   absoluut 0,15–0,25. Vrijwel alle varianten tussen 0,05 en 0,25 liggen op development tussen
   Sharpe 1,29 en 1,56. Alleen absoluut 0,30 is in beide periodes duidelijk slechter (te weinig
   blootstelling).
4. **Correctie op de eerdere bandkeuze.** Met de oude kern (vóór de datagap-fix) scoorde band
   0,15 op development 0,94 en 0,25 1,44. Met de gecorrigeerde kern is dat 1,29 tegen 1,44. Het
   verschil dat de keuze voor 0,25 onderbouwde, kwam grotendeels door het fantoomverlies in de
   data van 2018. Op validation scoort 0,15 zelfs beter (2,43 tegen 2,28). 0,25 blijft de standaard
   omdat het protocol geen variant heeft gevonden die beter is, maar de onderbouwing is zwakker
   dan eerder gerapporteerd. De forward-league toetst beide: "BIN alle 70 gelijk (spot)" (0,15) en
   "BIN alle 70 gelijk band 0.25 (spot)".

**Hypothese (niet bewezen):** bij een groter universum of een hogere blootstelling per munt
(minder munten, of een hogere target vol) wordt het nadeel van de absolute band groter, en zou
een relatieve of dynamische band beter moeten werken. Toetsen na Q6, met het bredere universum.

## Wat is gewijzigd
- `core/execution.py`: `band_mode` = absolute (standaard) | relative | dynamic, plus `band_k`.
  De Engine geeft de kosten en de gerealiseerde vol per asset door. Dezelfde kern blijft gelden
  voor backtest, paper, dry-run en live.
- `config.RiskConfig`: `band_mode = "absolute"`, `band_k = 2.0`. Het gedrag is ongewijzigd.
- `V2_FROZEN_DEFAULTS` legt `band_mode = "absolute"` vast, zodat bevroren league-deelnemers
  nooit een latere wijziging van de standaard overnemen.
- De snelle toernooisimulator ondersteunt alleen de absolute band. De pariteit met de kern geldt
  voor die modus; de andere modi zijn alleen via de kern te testen.
- `research/band_study.py`: deze studie. Resultaten: `research_log/band_study.json`.
- Tests: `tests/test_execution_band.py` (4).
