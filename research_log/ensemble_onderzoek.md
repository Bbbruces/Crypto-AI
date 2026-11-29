# Ensemble-onderzoek: top-N, clusters, combinatieregels, dynamische selectie (29-11-2026)

Protocol vooraf vastgelegd in `ensemble_protocol.md` (registerregel `ensemble-protocol-20261129`).
- Selectie alleen op **development** (2018–2022); evaluatie op development en **validation**
  (2023–2024H1). De holdout is niet gebruikt.
- Elk model draait als één meta-agent via de ongewijzigde kern met de instellingen van de
  geregistreerde kandidaat (spot BTC/ETH/SOL, long-only, target vol 40%, band 0,15, stops 15/25%,
  kosten 10 + 5 bps).
- Een test bewijst dat het gemiddelde van alle agenten via de meta-agent exact gelijk is aan de
  huidige kern.
- **16 + 4 trials** in het register. Er is niets aan het systeem of de forward-league veranderd.

## 1. Hoeveel onafhankelijke strategieën hebben we werkelijk?

| Maat | Rendementen | Signalen |
|---|---|---|
| Effectief aantal onafhankelijke bets (eigenwaarden) | **3,9** | **6,8** |
| Clusters bij correlatie ≥ 0,5 | 15 | 29 |
| Clusters bij correlatie ≥ 0,7 | 25 | 44 |
| Clusters bij correlatie ≥ 0,9 | 59 | 65 |

- De twee grootste rendementsclusters (bij ≥ 0,7) zijn **21 agenten (17 trend + 4 volume)** en
  **15 agenten (11 trend, 2 volume, 1 volatiliteit, 1 statistisch)**.
- Het derde cluster zijn 9 reversion-agenten. De overige clusters zijn bijna allemaal losse,
  zwakke agenten.
- **Binnen de 40 beste agenten (composite-score) passen maar 10 agenten bij maximaal 2 per
  cluster.** Er zijn dus geen 15 goede én onafhankelijke strategieën; de gediversifieerde "top 15"
  telt daarom 10 leden. Daarmee is het oorspronkelijke vermoeden bevestigd: trend en volume zijn
  in deze data één weddenschap.
- Gemiddelde Sharpe op development per familie: trend 1,04, volume 1,05, volatiliteit 0,21,
  statistisch −0,57, kalender −0,80, reversion −1,18. **Alleen trend en volume zijn op zichzelf
  winstgevend.**

## 2. Wie zit er in de selecties?

| Model | Samenstelling |
|---|---|
| beste agent | keltner_breakout (trend) |
| top 15 (composite) | 12 trend + 3 volume |
| top 15 alleen op Sharpe | 11 trend + 4 volume |
| top 15 gediversifieerd (10 leden) | keltner_breakout, momentum, breakout, bollinger_breakout, abs_momentum, high_proximity (trend), turn_of_month (kalender), gains_overhang (volume), squeeze (volatiliteit), entropy (statistisch) |
| regime-specifiek | bull: obv, supertrend, momentum_crash, turn_of_month, day_of_week, … · bear: keltner_breakout, momentum, connors_rsi2, rsi_reversion, lt_reversal, … · zijwaarts: breakout, volume_breakout, squeeze, max_effect, … |

**Grootste marginale bijdrage** (hoeveel de Sharpe van het geheel daalt zonder de agent):
breakout, obv, volume_breakout, sma_cross, keltner_breakout, ma_ribbon, supertrend, pvt,
momentum_crash, turtle_55. Allemaal trend of volume.

**Meest schadelijk:** hour_of_day, ibs, cci_reversion, pivots, keltner_reversion, williams_r.

**Lagere Sharpe maar diversificerend** (gekozen door de gediversifieerde selectie):
- turn_of_month (Sharpe 1,09, correlatie met de rest 0,24)
- high_proximity (1,17 / 0,31)
- squeeze (0,88 / 0,34)
- entropy (0,50 / 0,33)

## 3. Resultaten: alle modellen onder dezelfde instellingen

### Development 2018–2022 (selectieperiode, statische selecties dus in-sample)

| Model | Agenten | CAGR | Sharpe | Sortino | Max DD | Calmar | Gem. expo | Turnover/jr | Kosten | Harde stop geraakt |
|---|---|---|---|---|---|---|---|---|---|---|
| M1 beste agent | 1 | +74.0% | 2.03 | 1.56 | 25.5% | 2.90 | 20% | 42× | $24,536 | ja |
| M2 top 5 | 5 | +64.1% | 1.74 | 1.51 | 26.7% | 2.40 | 25% | 27× | $11,885 | ja |
| M3 top 10 | 10 | +58.7% | 1.58 | 1.40 | 26.5% | 2.22 | 28% | 25× | $9,498 | ja |
| M4 top 15 | 15 | +60.9% | 1.66 | 1.48 | 26.7% | 2.29 | 27% | 29× | $11,947 | ja |
| M5 top 20 | 20 | +56.4% | 1.71 | 1.43 | 25.6% | 2.20 | 22% | 23× | $8,207 | ja |
| **M6 alle 70** | 70 | +16.4% | 1.29 | 0.93 | 15.1% | 1.09 | 9% | 10× | $1,298 | nee |
| M7 top 15 alleen Sharpe | 15 | +53.9% | 1.57 | 1.36 | 25.3% | 2.13 | 25% | 23× | $7,714 | ja |
| M8 top 15 gediversifieerd | 10 | +42.6% | 1.79 | 1.40 | 21.6% | 1.98 | 15% | 16× | $3,881 | nee |
| M9 gediversifieerd mediaan | 10 | +44.4% | 1.67 | 1.10 | 17.9% | 2.49 | 14% | 31× | $8,373 | nee |
| M10 gediversifieerd trimmed mean | 10 | +50.8% | 1.83 | 1.45 | 19.7% | 2.58 | 18% | 24× | $7,123 | nee |
| M11 gediversifieerd clusterstem | 10 | +32.5% | 1.70 | 1.17 | 19.2% | 1.70 | 11% | 14× | $2,635 | nee |
| M12 gediversifieerd prestatie+diversificatie | 10 | +44.3% | 1.85 | 1.43 | 15.6% | 2.84 | 15% | 16× | $4,010 | nee |
| M13 clusters gelijke stem | 69 | -0.1% | -0.02 | -0.01 | 7.4% | -0.02 | 1% | 7× | $548 | nee |
| M14 clusters kwaliteitsgewogen | 69 | +33.4% | 1.72 | 1.19 | 16.4% | 2.03 | 10% | 11× | $2,091 | nee |
| M15 dynamisch top 15 | ≤15 | +7.3% | 0.63 | 0.43 | 22.1% | 0.33 | 8% | 31× | $2,863 | nee |
| M16 regime-specifiek | 11–13 | +46.1% | 1.81 | 1.56 | 25.5% | 1.81 | 19% | 20× | $5,465 | ja |

### Validation 2023–2024H1 (out-of-sample)

| Model | Agenten | CAGR | Sharpe | Sortino | Max DD | Calmar | Gem. expo | Turnover/jr | Kosten | Harde stop geraakt |
|---|---|---|---|---|---|---|---|---|---|---|
| M1 beste agent | 1 | +56.1% | 1.60 | 1.31 | 17.9% | 3.13 | 29% | 79× | $2,711 | nee |
| M2 top 5 | 5 | +68.9% | 1.74 | 1.77 | 22.3% | 3.09 | 45% | 59× | $2,076 | nee |
| M3 top 10 | 10 | +58.6% | 1.55 | 1.54 | 19.4% | 3.03 | 45% | 49× | $1,664 | nee |
| M4 top 15 | 15 | +53.8% | 1.49 | 1.51 | 23.3% | 2.30 | 44% | 58× | $1,883 | nee |
| M5 top 20 | 20 | +2.4% | 0.23 | 0.11 | 25.3% | 0.09 | 9% | 15× | $351 | ja |
| **M6 alle 70** | 70 | +54.7% | 2.43 | 2.36 | 8.3% | 6.57 | 21% | 27× | $846 | nee |
| M7 top 15 alleen Sharpe | 15 | +55.3% | 1.48 | 1.47 | 22.5% | 2.46 | 46% | 48× | $1,596 | nee |
| M8 top 15 gediversifieerd | 10 | +48.0% | 1.56 | 1.52 | 22.8% | 2.10 | 36% | 46× | $1,344 | nee |
| M9 gediversifieerd mediaan | 10 | +35.7% | 1.26 | 1.08 | 20.2% | 1.76 | 29% | 70× | $1,999 | nee |
| M10 gediversifieerd trimmed mean | 10 | +48.1% | 1.50 | 1.47 | 22.7% | 2.12 | 36% | 58× | $1,765 | nee |
| M11 gediversifieerd clusterstem | 10 | +39.6% | 1.51 | 1.34 | 18.2% | 2.18 | 30% | 46× | $1,313 | nee |
| M12 gediversifieerd prestatie+diversificatie | 10 | +40.8% | 1.44 | 1.38 | 21.4% | 1.91 | 35% | 43× | $1,263 | nee |
| M13 clusters gelijke stem | 69 | +2.2% | 0.37 | 0.28 | 11.3% | 0.19 | 8% | 42× | $961 | nee |
| M14 clusters kwaliteitsgewogen | 69 | +40.7% | 1.55 | 1.37 | 17.8% | 2.28 | 30% | 38× | $1,060 | nee |
| M15 dynamisch top 15 | ≤15 | -5.2% | -0.43 | -0.32 | 25.1% | -0.21 | 13% | 43× | $946 | ja |
| M16 regime-specifiek | 11–13 | +71.7% | 2.08 | 2.18 | 16.0% | 4.47 | 39% | 42× | $1,415 | nee |

Gepaarde block-bootstrap op validation (eenzijdig; een lage p betekent dat het model aantoonbaar
beter is). Met 20 trials is één p < 0,05 geen bewijs.

| Model | p (beter dan alle 70) | p (beter dan beste agent) |
|---|---|---|
| M1 beste agent | 0.97 | 1.00 |
| M2 top 5 | 0.97 | 0.37 |
| M3 top 10 | 0.99 | 0.54 |
| M4 top 15 | 1.00 | 0.59 |
| M5 top 20 | 0.98 | 0.90 |
| M6 alle 70 | 1.00 | 0.03 |
| M7 top 15 alleen Sharpe | 0.99 | 0.59 |
| M8 top 15 gediversifieerd | 0.99 | 0.52 |
| M9 gediversifieerd mediaan | 1.00 | 0.76 |
| M10 gediversifieerd trimmed mean | 0.99 | 0.59 |
| M11 gediversifieerd clusterstem | 0.97 | 0.56 |
| M12 gediversifieerd prestatie+diversificatie | 1.00 | 0.62 |
| M13 clusters gelijke stem | 0.99 | 0.90 |
| M14 clusters kwaliteitsgewogen | 0.96 | 0.55 |
| M15 dynamisch top 15 | 0.99 | 0.96 |
| M16 regime-specifiek | 0.80 | 0.15 |

Sharpe per regime op validation (er was geen bear-regime in deze periode):

| Model | Bull | Zijwaarts |
|---|---|---|
| M1 beste agent | 1.58 | 1.63 |
| M2 top 5 | 1.38 | 2.05 |
| M3 top 10 | 0.78 | 2.28 |
| M4 top 15 | 0.60 | 2.30 |
| M5 top 20 | -1.36 | 1.35 |
| M6 alle 70 | 1.85 | 2.93 |
| M7 top 15 alleen Sharpe | 0.68 | 2.28 |
| M8 top 15 gediversifieerd | 1.53 | 1.67 |
| M9 gediversifieerd mediaan | 1.33 | 1.24 |
| M10 gediversifieerd trimmed mean | 1.42 | 1.65 |
| M11 gediversifieerd clusterstem | 1.60 | 1.48 |
| M12 gediversifieerd prestatie+diversificatie | 1.14 | 1.82 |
| M13 clusters gelijke stem | 0.88 | -0.07 |
| M14 clusters kwaliteitsgewogen | 1.71 | 1.45 |
| M15 dynamisch top 15 | -0.49 | -0.37 |
| M16 regime-specifiek | 1.59 | 2.75 |

### Risicogelijke vergelijking

De ensembles draaien met 2–4× zoveel blootstelling als alle 70 en lopen daardoor tegen de stops
aan. Voor een eerlijke vergelijking is de target vol geschaald zodat de blootstelling **op
development** gelijk is aan die van alle 70 (alleen op development bepaald). Daarna volgde één
toets op validation:

| Model (risicogelijk) | Target vol | Dev Sharpe | Dev max DD | Val CAGR | Val Sharpe | Val max DD | Val Calmar | Val expo |
|---|---|---|---|---|---|---|---|---|
| M1 beste agent | 0.18 | 1.69 | 14.0% | +40.0% | 1.68 | 16.0% | 2.50 | 19% |
| M4 top 15 | 0.14 | 1.22 | 15.2% | +29.1% | 1.90 | 10.6% | 2.74 | 17% |
| M8 top 15 gediversifieerd | 0.25 | 1.59 | 10.2% | +41.2% | 1.82 | 15.5% | 2.66 | 24% |
| M16 regime-specifiek | 0.19 | 1.16 | 12.7% | +33.4% | 2.17 | 7.6% | 4.40 | 17% |
| **M6 alle 70** (ter vergelijking) | 0,40 | 1,29 | 15,1% | +54.7% | 2.43 | 8.3% | 6.57 | 21% |

## 4. Antwoorden

**Is top 15 beter dan één agent?**
- Nee. Op validation: top 15 Sharpe 1,49 tegenover 1,60 voor de beste agent; risicogelijk 1,90
  tegenover 1,68.
- Het verschil is in beide richtingen niet significant (p 0,59).
- Top 15 heeft wel minder turnover (58× tegenover 79× per jaar) en minder kosten.

**Is top 15 beter dan alle 70?**
- Nee, op geen enkele maat behalve rendement in development.
- Op validation: Sharpe 1,49 tegenover 2,43, max DD 23,3% tegenover 8,3%, Calmar 2,3 tegenover 6,6.
- Ook risicogelijk (1,90 tegenover 2,43) wint alle 70.
- Geen enkel model haalt de vooraf gestelde lat "beter dan alle 70".

**Welke combinatie heeft de beste risico-rendementsverhouding?**
- **Alle 70 gelijk gewogen**: de hoogste Sharpe, Sortino en Calmar op validation, en de enige
  zonder harde stop in beide periodes.
- Op afstand tweede: **regime-specifiek** (Sharpe 2,08 met de hoogste CAGR, +71,7%; risicogelijk
  2,17 met de laagste max DD, 7,6%).
- Kanttekening: de regime-selectie is per regime op development geoptimaliseerd en raakte daar
  de harde stop. Dit is een hypothese, geen bewijs.

**Welke combinatieregel werkt het best?**
- Bij dezelfde 10 gediversifieerde agenten liggen gemiddelde (1,56), trimmed mean (1,50),
  clusterstem (1,51) en gewogen gemiddelde (1,44) dicht bij elkaar.
- De mediaan is duidelijk slechter (1,26, met de meeste turnover).
- Een gelijke stem per cluster over alle 70 werkt **niet** (Sharpe ±0): de vele kleine
  verliesgevende clusters krijgen evenveel stem als het trendcluster.
- Weegt de clusterstem naar kwaliteit, dan herstelt het (1,55).

**Werkt dynamische selectie?**
- Nee. Het is het slechtste model: development 0,63, validation −0,43, met de harde stop geraakt.
- Elk kwartaal kiezen op de laatste 2 jaar jaagt de vorige winnaars na. De selectie na de bear
  van 2022 paste slecht bij 2023.
- De vervangingen liepen op van 0–2 per kwartaal (2020–2021) naar 3–5 (2022–2024), ondanks de
  hysterese.

**Hoe stabiel is de selectie?**
- De rangorde is redelijk stabiel: rangcorrelatie 0,82 tussen de eerste en tweede helft van
  development.
- Maar de **samenstelling van de top 15 is dat niet**: overlap (Jaccard) 0,43; voor de
  gediversifieerde selectie 0,42. De top bestaat uit uitwisselbare trendvarianten; welke er net
  in valt, is grotendeels toeval.

**Welke families domineren?**
- Trend en volume: alle positieve marginale bijdragen, 15 van de top 15, en 36 van de 70 agenten
  in de twee grootste clusters.

## 5. Waarom wint "alle 70"?

**Bewezen:**
- **Concentratie op trend maakt het systeem zwaarder.** Een top-N-ensemble is in feite één
  trendsignaal met meer overtuiging. De blootstelling stijgt van 9–21% naar 25–45%, de drawdown
  naar 18–27%, en in development raakten alle top-N-modellen de harde stop.
- **Bij alle 70 werken de verliesgevende families als rem.** Reversion, kalender en statistisch
  dempen de positie, waardoor het systeem ver van de stops blijft en minder handelt (26× tegenover
  46–79× per jaar op validation).
- **Ook risicogelijk is alle 70 op validation iets beter.** De rem heeft dus naast "minder risico"
  nog enige waarde. Op development (Q2) was dat effect neutraal.
- **Selectie op development generaliseert slecht.** De beste agenten van development scoren op
  validation lager dan het brede gemiddelde (keltner_breakout: 2,03 → 1,60). Dat is het bekende
  winnaarseffect.

**Conclusie:** je voorkeur voor een ensemble van meerdere onafhankelijke strategieën klopt in
principe. "Alle 70 gelijk" **is** al zo'n ensemble, met effectief 4–7 onafhankelijke bets. Maar
de data laat niet zien dat een **selectie** van 15 beter is. Er zijn eenvoudigweg niet genoeg
onafhankelijke, winstgevende strategieën op deze drie munten. Meer varianten van trend voegen
niets toe. Echte verbetering vraagt nieuwe, onafhankelijke bronnen (marktneutraal
cross-sectioneel of carry; zie Q2 en Q6), niet een andere selectie uit dezelfde 70.

## 6. Voorstel (niet uitgevoerd, wacht op akkoord)

1. **Standaard blijft "alle 70 gelijk".** Geen wijziging aan de kern.
2. **Forward-league** (volgens het protocol): twee nieuwe deelnemers, met de vermelding
   "toegevoegd na het ensemble-onderzoek; validation gezien":
   - "BIN ensemble gediversifieerd (10) risicogelijk": de vooraf vastgelegde voorkeur, als
     forward-toets van je hypothese;
   - "BIN ensemble regime-specifiek risicogelijk": het beste ensemble op validation, als hypothese.
3. **Geen dynamische selectie** invoeren: die faalde in beide periodes.
4. **Optioneel, alleen als je wilt:** een `ensemble`-modus in de Portfolio Manager (mediaan,
   trimmed mean, clusterstem), zodat dit soort combinaties ook buiten de meta-agent te
   configureren is. Voor het onderzoek was dat niet nodig.

## Bestanden
- `research/ensembles.py`: scores, clusters, selectieregels, combinatieregels, meta-agent,
  dynamische en regime-schema's. Tests: `tests/test_ensembles.py` (5).
- `research/ensemble_study.py`: de evaluatie.
- Resultaten: `research_log/ensemble_selection_dev.json`, `ensemble_results.json` en
  `ensemble_riskmatched.json`.
