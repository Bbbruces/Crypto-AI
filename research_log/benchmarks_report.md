# Benchmarks (28-11-2026)

Alle strategieën via dezelfde core engine, kosten (10 + 5 bps) en risicoregels als het systeem; per periode opwarmen zonder orders, daarna handelen met $10.000. Systeem = de geregistreerde holdout-kandidaat (alle 70 gelijk, band 0,15, stops aan). **De holdout is verbrand: alleen rapportage en diagnose, geen selectie.**

## development 2018–2022

| Strategie | CAGR | Sharpe | Sortino | Calmar | Max DD | Gem. expo | Turnover/jr | Kosten |
|---|---|---|---|---|---|---|---|---|
| systeem | +16.4% | +1.29 | +0.93 | +1.09 | 15.1% | 9% | 10.2× | $1,298 |
| buy & hold | +15.9% | +0.65 | +0.87 | +0.17 | 94.1% | 100% | 0.0× | $15 |
| buy & hold op 9% blootstelling | +5.6% | +0.85 | +1.09 | +0.47 | 12.1% | 8% | 0.2× | $21 |
| vol-targeted buy & hold | -2.1% | -0.25 | -0.04 | -0.08 | 26.1% | 1% | 0.4× | $26 |
| cash | +0.0% | +0.00 | +0.00 | +0.00 | 0.0% | 0% | 0.0× | $0 |
| trend long-only (TSMOM) | +53.1% | +1.59 | +1.40 | +2.33 | 22.8% | 25% | 32.4× | $10,337 |

## validation 2023–2024H1

| Strategie | CAGR | Sharpe | Sortino | Calmar | Max DD | Gem. expo | Turnover/jr | Kosten |
|---|---|---|---|---|---|---|---|---|
| systeem | +54.7% | +2.43 | +2.36 | +6.57 | 8.3% | 21% | 26.5× | $846 |
| buy & hold | +270.7% | +2.24 | +3.11 | +7.54 | 35.9% | 100% | 0.2× | $15 |
| buy & hold op 21% blootstelling | +31.0% | +2.37 | +3.22 | +5.07 | 6.1% | 20% | 0.5× | $13 |
| vol-targeted buy & hold | +11.0% | +0.55 | +0.36 | +0.41 | 27.1% | 24% | 4.6× | $127 |
| cash | +0.0% | +0.00 | +0.00 | +0.00 | 0.0% | 0% | 0.0× | $0 |
| trend long-only (TSMOM) | +50.7% | +1.44 | +1.45 | +2.08 | 24.3% | 42% | 65.6× | $2,092 |

## holdout 2024H2–2025 (verbrand, alleen rapportage)

| Strategie | CAGR | Sharpe | Sortino | Calmar | Max DD | Gem. expo | Turnover/jr | Kosten |
|---|---|---|---|---|---|---|---|---|
| systeem | +1.3% | +0.16 | +0.15 | +0.11 | 11.9% | 18% | 24.7× | $521 |
| buy & hold | +5.9% | +0.40 | +0.53 | +0.12 | 49.6% | 100% | 0.6× | $15 |
| buy & hold op 18% blootstelling | +4.8% | +0.51 | +0.70 | +0.45 | 10.5% | 17% | 0.4× | $9 |
| vol-targeted buy & hold | -17.7% | -1.15 | -0.48 | -0.70 | 25.2% | 9% | 6.7× | $110 |
| cash | +0.0% | +0.00 | +0.00 | +0.00 | 0.0% | 0% | 0.0× | $0 |
| trend long-only (TSMOM) | +20.9% | +0.86 | +0.87 | +1.10 | 19.0% | 37% | 53.4× | $1,330 |

## Analyse: waarom de holdout faalde

**Bewezen** (de cijfers hierboven, dezelfde kern, kosten en regels):
1. **De timing voegt weinig toe.** Buy & hold op de gemiddelde blootstelling van het systeem
   scoort in de holdout beter dan het systeem (Sharpe 0,51 tegen 0,16, Calmar 0,45 tegen 0,11),
   bij een fractie van de kosten ($9 tegen $521). Op validation zijn ze vrijwel gelijk (2,37 tegen
   2,43). Alleen op development is het systeem duidelijk beter (1,29 tegen 0,85). Het gunstige
   risicoprofiel komt dus vooral uit de **lage blootstelling**.
2. **Middelen over 70 agenten verdunt het trendsignaal.** De enkele TSMOM-agent heeft in alle drie
   de periodes een hogere Sharpe en Calmar dan het gemiddelde van 70, maar ook 2–3× meer turnover
   en kosten.
3. **Kosten:** het systeem draait 10–27× zijn kapitaal per jaar om. In de holdout kostte dat $521
   (5,2% van het startkapitaal).
4. **De stops domineren de vol-targeted benchmark:** de harde stop zette hem in elke periode
   vroeg stil. Dit blijft zo na de correctie van de datagaten (zie hieronder): het is een
   echte eigenschap van 100% long met vol-targeting en een stop van 25%, geen artefact.

**Hypothese** (niet bewezen; de holdout is verbrand en mag niet sturen):
- Een geconcentreerd trendsignaal zou beter zijn dan het gemiddelde van 70. De enige eerlijke
  toets daarvan is forward: "BIN TSMOM (spot)" staat vanaf nu in de forward-league, met de
  vermelding dat hij na deze diagnose is toegevoegd.

## Correctie 28-11-2026: datagaten (fantoomverlies)

Bij de validatie van de Jupiter-simulatie (Q3) bleek dat de kern een positie in een asset
zonder bar (datagat) uit de equity liet vallen. Dat verscheen als een verlies en kon de harde
stop activeren. De Binance-spotdata van BTC en ETH heeft vóór 2020 negen korte gaten (8 uur tot
1,3 dag, beursstoringen), en de SOL-futuresdata twee gaten in 2022. `Engine.step` waardeert een
gehouden asset zonder bar nu tegen de laatst bekende prijs; dat is alleen informatie uit het
verleden en er wordt die bar niet in gehandeld (test: `test_data_gap_marks_held_asset_at_last_price_not_zero`).

Gevolg voor dit rapport: **alleen de development-tabel verandert**. Systeem: Sharpe 0,96 → 1,29,
max DD 19,6% → 15,1%. TSMOM: Sharpe 1,44 → 1,59. Validation en holdout hebben geen gaten en
zijn identiek gebleven, dus de holdout-conclusies blijven staan. De bandkeuze van 0,25 (gemaakt
op development 2018–2022) wordt in Q4 opnieuw onderzocht met de gecorrigeerde kern. De
forward-league en de golden tests zijn ongewijzigd (spotdata na 2020 heeft geen gaten).
