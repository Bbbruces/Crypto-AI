# Fase D: hoe datagaten de dagreeks beïnvloeden (29-11-2026)

Een technische controle op de bestaande D-resultaten. Er is niets aan die resultaten of aan de
bevroren kandidaten veranderd.

## Wordt een rendement over meerdere dagen als één dagrendement geboekt?

**Ja, voor de assets die ontbraken.** Tijdens een data-uitval wordt een gehouden asset zonder koers
gewaardeerd tegen zijn laatste koers (dagrendement 0). Op de eerste dag met een koers wordt het
hele rendement over het gat in één keer geboekt. Assets die wel een koers hadden, boeken gewoon
hun dagrendement. In development gaat het om twee blokken:
- **26 februari – 1 maart 2022:** 3 gatdagen plus de dag van terugkeer;
- **1 – 3 april 2022:** 2 gatdagen plus de dag van terugkeer.

Samen 7 van de 914 dagen; ongeveer een derde van de actieve perps ontbrak.

**De benchmark zit er ook in.** Ook "alle 70 gelijk (spot)" kent zo'n inhaaldag. De 4h-reeks van
SOL (futures) heeft dezelfde gaten. Op 3 april 2022 is het dagrendement van de benchmark +2,99σ.

## Grootte van de inhaaldagen

Dagrendement gedeeld door de standaardafwijking van de reeks: de meeste trials blijven binnen
±1,9σ. De grootste uitslagen:
- T8 op 1 maart 2022: **+2,98σ**;
- T10 op 28 februari: +2,27σ;
- de benchmark op 3 april: +2,99σ.

Geen van de stressdagen valt in een gatblok.

## Effect op de statistieken (development 2020-07-01 – 2022-12-31)

Vier manieren om te rapporteren:
1. **Geboekt:** zoals in het rapport.
2. **Zonder blokken:** de 7 blokdagen niet meegeteld in de statistiek.
3. **Gespreid:** het samengestelde rendement van elk blok geometrisch gelijk verdeeld over de
   blokdagen; de eindwaarde is identiek.
4. **Wekelijks:** statistieken op weekrendementen.

| Reeks | Vol: geboekt / zonder blokken / gespreid / wekelijks | Sharpe: geboekt / zonder blokken / gespreid / wekelijks | Sortino: geboekt / gespreid | Regimes bull/bear/zijwaarts: geboekt → gespreid |
|---|---|---|---|---|
| T1 XS-momentum 7d | 28.0% / 28.0% / 27.9% / 27.8% | +0.57 / +0.56 / +0.57 / +0.56 | +0.82 / +0.82 | +1.26/-0.17/+0.31 → +1.26/-0.18/+0.31 |
| T2 XS-momentum 14d | 27.9% / 28.0% / 27.9% / 30.5% | +0.39 / +0.40 / +0.39 / +0.38 | +0.55 / +0.55 | +1.87/-1.99/+0.53 → +1.87/-2.00/+0.53 |
| T3 XS-momentum 28d | 28.0% / 28.0% / 28.0% / 27.5% | +0.68 / +0.73 / +0.68 / +0.68 | +0.98 / +0.98 | +2.14/-1.67/+0.78 → +2.14/-1.67/+0.78 |
| T4 XS-momentum 28d beta-neutraal | 28.0% / 28.1% / 28.0% / 27.6% | +0.83 / +0.87 / +0.83 / +0.83 | +1.22 / +1.22 | +2.36/-1.44/+0.76 → +2.36/-1.45/+0.76 |
| T5 pairs afstand | 9.1% / 9.1% / 9.0% / 9.5% | -0.19 / -0.24 / -0.19 / -0.17 | -0.26 / -0.26 | -1.23/+1.02/+0.32 → -1.23/+1.02/+0.32 |
| T6 pairs cointegratie | 10.3% / 10.3% / 10.3% / 10.1% | +0.19 / +0.19 / +0.19 / +0.19 | +0.27 / +0.27 | -0.62/+1.95/-0.63 → -0.62/+1.95/-0.63 |
| T7 cash-and-carry v2 | 1.7% / 1.8% / 1.7% / 3.4% | +7.30 / +7.33 / +7.30 / +3.70 | +30.02 / +30.02 | +13.13/-0.10/+5.32 → +13.13/-0.10/+5.32 |
| T8 funding-carry XS | 24.6% / 24.5% / 24.4% / 26.8% | +1.45 / +1.41 / +1.46 / +1.34 | +2.29 / +2.30 | +2.91/+1.77/-0.41 → +2.91/+1.83/-0.41 |
| T9 segment grootte | 20.3% / 20.4% / 20.3% / 18.9% | -0.60 / -0.60 / -0.60 / -0.65 | -0.81 / -0.81 | -0.45/-1.20/-0.32 → -0.45/-1.21/-0.32 |
| T10 segment majors/alts | 23.2% / 23.2% / 23.1% / 23.3% | +0.06 / +0.03 / +0.06 / +0.07 | +0.09 / +0.09 | +1.01/+0.21/-0.93 → +1.01/+0.21/-0.93 |
| T11 segment listingleeftijd | 24.2% / 24.2% / 24.1% / 23.8% | -0.36 / -0.34 / -0.36 / -0.37 | -0.48 / -0.48 | -0.27/+0.34/-0.94 → -0.27/+0.34/-0.95 |
| T12 segment BTC-beta | 22.6% / 22.7% / 22.6% / 23.6% | -0.03 / -0.08 / -0.03 / -0.02 | -0.04 / -0.04 | +0.92/-0.42/-0.86 → +0.92/-0.42/-0.86 |
| alle 70 (benchmark) | 13.0% / 13.0% / 13.0% / 15.2% | +1.15 / +1.11 / +1.15 / +1.00 | +1.85 / +1.85 | +1.75/-0.47/+1.22 → +1.75/-0.47/+1.23 |

De **stresscorrelatie is in alle varianten identiek**: er vallen geen stressdagen in de blokken.

## Conclusies

1. **Het effect van het inhalen is verwaarloosbaar.**
   - Vol: ≤ 0,2 procentpunt.
   - Sharpe en Sortino: ≤ 0,01 bij spreiden en ≤ 0,05 bij weglaten. Weglaten haalt ook gewone
     dagen weg, en daardoor ontstaat dat iets grotere verschil.
   - Regime-Sharpe: ≤ 0,06.
   - Geen enkele toelatingsbeslissing van fase D verandert, in geen van de varianten.
2. **Dagwaardering:** tijdens een gat is de dagwaarde voor de ontbrekende assets een **verouderde
   waardering** (laatste koers). De dagreeks is op die dagen te glad en op de inhaaldag te ruw.
   Netto heft dat elkaar bijna op, zoals de tabel laat zien.
3. **Wat wél uitmaakt, is autocorrelatie.** Wekelijks gemeten valt de Sharpe van T7 (cash-and-carry)
   van 7,3 naar 3,7; de dagreeks is sterk positief geautocorreleerd (vloeiende funding-inkomsten).
   Ook de benchmark daalt van 1,15 naar 1,00. Een Sharpe op dagbasis overschat dus gladde
   strategieën. Dit is groter dan het effect van de datagaten.

## Voorstel voor statistisch correcte rapportage (vanaf het volgende protocol)

- **Gatblokken markeren** (data-uitval plus inhaaldag) en de NAV op die dagen als "verouderd"
  labelen.
- **Hoofdstatistieken (vol, Sharpe, Sortino, regimes):** op de **gespreide** reeks. De eindwaarde
  blijft gelijk en er zijn geen kunstmatige pieken. Daarnaast de geboekte reeks als controle.
- **Sharpe naast de dagwaarde ook:**
  - op **weekrendementen**;
  - **gecorrigeerd voor autocorrelatie** (Lo 2002: SR × √(q / (q + 2 Σ (q−k) ρ_k)), voor de eerste
    10 lags).

  De **laagste** van de drie telt voor de toelatingseisen.
- **De nultests** worden op dezelfde manier gemeten (dezelfde maatstaf voor kandidaat en nul).
