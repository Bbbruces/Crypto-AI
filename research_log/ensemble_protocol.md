# Protocol ensemble-onderzoek (vastgelegd 29-11-2026, vóór evaluatie op validation)

**Vraag:** is een ensemble van meerdere agenten robuuster en beter dan één agent en dan alle 70?

**Gelijke voorwaarden voor elk model:**
- Elk model wordt verpakt als één meta-agent (`research/ensembles.EnsembleSignal`) en draait via de
  ongewijzigde kern.
- Instellingen van de geregistreerde kandidaat "alle 70 gelijk (spot)": BTC/ETH/SOL spot, long-only,
  target vol 40%, band 0,15, breaker 15%, harde stop 25%, kosten 10 + 5 bps.
- Een test bewijst dat het "mean"-ensemble van alle agenten exact gelijk is aan de huidige kern.

**Data:**
- Selectie alleen op **development** (2018-01-01 – 2023-01-01).
- Evaluatie op development (voor statische selecties in-sample, zo gelabeld) en op **validation**
  (2023-01-01 – 2024-07-01, out-of-sample).
- De holdout is verbrand en wordt niet gebruikt.

**Selectiegegevens:**
- Per-agent sleeves uit de snelle simulator (pariteit met de kern) en de signalen per agent.
- Marktregime: de causale 90-dagentrend van BTC (bull, bear, zijwaarts).

**Score per agent (composite):** het gemiddelde percentiel van:
- Sharpe;
- Sortino;
- Calmar (rendement en max DD);
- het aandeel positieve halfjaren (stabiliteit);
- de slechtste Sharpe over de regimes.

Correlatie en marginale bijdrage tellen mee in de gediversifieerde selectie.

**Clusters:** average linkage op de correlatie van de sleeve-rendementen. Een cluster heeft een
gemiddelde correlatie ≳ 0,7.

## Modellen (16 trials)

| # | Model | Selectie | Combinatie |
|---|---|---|---|
| M1 | beste individuele agent | composite #1 | – |
| M2–M5 | top 5 / 10 / 15 / 20 | composite | gemiddelde |
| M6 | alle 70 (benchmark) | – | gemiddelde |
| M7 | top 15 alleen op Sharpe (naïef) | Sharpe | gemiddelde |
| M8 | top 15 gediversifieerd | greedy: telkens de agent die de Sharpe van het geheel het meest verbetert, uit de 40 beste, max. 2 per cluster | gemiddelde |
| M9 | idem | idem | mediaan |
| M10 | idem | idem | trimmed mean (20% aan beide kanten) |
| M11 | idem | idem | stem per cluster (gemiddelde binnen het cluster, dan gemiddelde van de clusters) |
| M12 | idem | idem | gewogen gemiddelde: gewicht ∝ Sharpe × (1 − gem. correlatie met de rest), max. 20% |
| M13 | cluster-ensemble, alle 70 | – | elk cluster één gelijke stem |
| M14 | cluster-ensemble, alle 70 | – | clusterstem gewogen naar max(gem. Sharpe van het cluster, 0) |
| M15 | dynamisch top 15 | walk-forward vanaf 2020-01-01, elk kwartaal, venster 2 jaar, alleen data vóór het moment, ≥ 1 jaar actief, zittende leden blijven bij rang ≤ 25 | gemiddelde |
| M16 | regime-specifiek top 15 | gediversifieerd per regime op development; per bar de set van het actuele regime | gemiddelde |

## Beslisregels (vooraf)

- **"Beter"** betekent op validation: een hogere Sharpe **én** een max DD die hooguit 2 procentpunt
  hoger is. Daarbij wordt de p-waarde gerapporteerd van een gepaarde block-bootstrap (2000 keer,
  blokken van 42 bars) van het Sharpe-verschil.
- Met 16 modellen is een enkele p < 0,05 geen bewijs. Dat staat erbij, met het cumulatieve aantal
  trials.
- Kandidaten voor de forward-league: modellen die op validation beter zijn dan alle 70 volgens
  bovenstaande regel. Plus, ongeacht de uitkomst, het beste ensemble volgens de vooraf vastgelegde
  voorkeur (gediversifieerd top 15) als forward-toets. Registratie pas na akkoord van de gebruiker.
- **Stabiliteit:**
  - de overlap (Jaccard) van de top 15 tussen de eerste en tweede helft van development;
  - de rangcorrelatie van de composite tussen die helften;
  - de vervangingen per kwartaal in M15.
