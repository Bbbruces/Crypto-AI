# Onderzoeksronde lange historie (28-11-2026)

Universum: BTC en ETH (vanaf 2017-08) en SOL (vanaf 2020-08), Binance 4h. Tot 2020 spotkoersen,
daarna de perp-koersen met de werkelijke funding. Development loopt tot 2023-01-01, validation
van 2023-01-01 tot 2024-07-01. **De final holdout (2024-07 – 2025-11) zit niet in de data**,
want de lader snijdt hem eraf.

Selectie: de evolutie optimaliseert op development (walk-forward over 8 periodes, met de
uitgebreide fitness). De kampioen is de beste op validation uit de top 10 van development. De
nultest is een gezamenlijke block bootstrap met blokken van 42 bars (1 week), zonder drift.

## Resultaten (validation)

| Run | Kampioen | Fitness | Rendement | Sharpe | Max DD | DSR |
|---|---|---|---|---|---|---|
| Echt, long-only | keltner_breakout + momentum | **+3,16** | +77% | 2,31 | 10,5% | 7,6% |
| Echt, long/short 2× | team van 8 trend/volume-agenten | **+1,72** | +103% | 1,74 | 20,8% | 0,0% |
| Ruis long-only (3×) | – | +0,06 / +0,08 / +1,06 | +6% / +4% / +19% | | | |
| Ruis long/short (3×) | – | +0,08 / −0,33 / +0,68 | +3% / −9% / +20% | | | |
| Buy & hold universum | – | | +497% | 2,34 | 28,3% | |
| Alle 70 agenten gelijk (long-only) | – | | +29,5% | 2,44 | 3,4% | |

Development (2017–2022), long-only kampioen: +339%, Sharpe 1,90, max DD 10,4%, positief in
bull (+3,3), bear (+1,2) en zijwaarts (+1,1).

## Conclusies

1. **Voor het eerst verslaan de echte kampioenen alle nultests duidelijk.** Daarmee is het
   aannemelijk dat er een echt effect in de data zit: trendvolgen en momentum, in lijn met de
   literatuur.
2. **Maar de nultest verwijdert ook de trends zelf.** Blokken van één week vernietigen trends
   die maanden duren, terwijl trendvolgers daar juist van leven. Het verschil met ruis is dus
   deels "er zijn trends in crypto" en niet per se "deze selectie is slim".
3. **Ten opzichte van eenvoudige alternatieven voegt de selectie (nog) niets toe:**
   - buy & hold had in validation een hogere Sharpe (2,34 tegen 2,31), maar wel een bijna 3×
     grotere drawdown;
   - **alle 70 agenten gelijk gewogen** had een nog hogere Sharpe (2,44) bij een max DD van 3,4%.
4. **De Deflated Sharpe faalt** (7,6% en 0%) bij nu ~4.400 cumulatieve pogingen. Statistisch is
   de kampioen niet te onderscheiden van de beste van duizenden willekeurige varianten.
5. **De validation-periode bevat geen bearmarkt** (alleen bull en zijwaarts). Over robuustheid in
   dalende markten zegt validation dus weinig; development wel, met een positieve Sharpe in bear.

## Gevolg

- **De holdout blijft dicht.** Geen enkele kandidaat haalt de vooraf gestelde criteria (DSR > 95%
  en beter dan buy & hold), en de holdout is maar één keer bruikbaar.
- De sterke prestatie van "alle agenten gelijk" ondersteunt de kern van de visie: **diversificatie
  over veel, weinig gecorreleerde agenten is waardevoller dan één kampioen.** Dat is precies fase 3
  (correlatie, clustering, marginale bijdrage, portfolio-optimalisatie).
