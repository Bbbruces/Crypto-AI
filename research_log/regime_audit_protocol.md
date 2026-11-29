# Protocol fase A: controle van het regime-specifieke ensemble (vastgelegd 29-11-2026, vóór de runs)

## Regimedefinitie (baseline, ongewijzigd)
- BTC-slotkoers, log-rendement over 90 dagen (540 bars van 4h).
- Boven +25% bull, onder −25% bear, daartussen zijwaarts. De eerste 90 dagen onbekend: dan alle
  70 agenten.
- Het label op bar t gebruikt alleen koersen tot en met bar t. De set van regime(t) bepaalt het
  ensemblesignaal op t; de kern handelt op de slotkoers van t, dus de positie draait vanaf bar
  t+1.

## Correctie van de selectie (verplicht)
- In het eerdere onderzoek werd het rendement van bar t gekoppeld aan het label van bar t. Dat
  label bevat dat rendement al: een look-ahead in de selectie.
- **Baseline-selectie nu:** het rendement van bar t telt bij het regime van bar t−1, het vooraf
  bekende regime. Verder dezelfde regel als M16:
  - de gediversifieerde selectie per regime op development;
  - een composite-score van Sharpe, Sortino, Calmar en stabiliteit;
  - een pool van de 40 beste agenten, maximaal 2 per cluster (correlatie ≥ 0,7), maximaal 15 leden;
  - combinatie: het gemiddelde.

## Risiconiveau
- De target vol wordt op development vastgesteld, zodat de gemiddelde blootstelling van de
  baseline gelijk is aan die van "alle 70 gelijk" (0,40 × blootstelling van alle 70 / blootstelling
  van het model, beide bij 0,40).
- Alle robuustheidsruns gebruiken die target vol. De overige risk- en execution-instellingen zijn
  die van "alle 70 gelijk (spot)".

## Verstoringen voor de mediaan (16 runs, vooraf vastgelegd)

| # | Verstoring |
|---|---|
| 1 | baseline (90 dagen, ±25%) |
| 2–4 | labels 1, 3 en 10 dagen vertraagd |
| 5–8 | 10% en 20% van de regimeperiodes willekeurig fout gelabeld (seeds 0 en 1) |
| 9–16 | parameterraster: venster 60/90/120 dagen × drempel 15/25/35%, zonder de baseline. Per combinatie draait de selectie opnieuw op development, met de nieuwe labels |

**Apart gerapporteerd, niet in de mediaan:**
- tegenstrijdige sets (de set van een ander regime gebruiken, twee rotaties);
- hysterese (in- en uitstap met een marge van 5 of 10 procentpunt rond de drempel).

De hysterese is alleen een gevoeligheidsanalyse; de baseline blijft 90 dagen en ±25%.

## Toelatingseisen (allemaal vereist)

1. **Causaliteit.** Expliciete tests:
   - het label op t verandert niet als koersen na t veranderen;
   - het ensemblesignaal op t verandert niet als labels na t veranderen;
   - de selectie gebruikt het label van t−1.
2. **Regimeduur over 2018 – juni 2024:**
   - een gemiddelde duur van minstens 14 dagen;
   - een mediane duur van minstens 7 dagen;
   - hooguit 12 wisselingen per jaar.

   Het heen-en-weer springen rond de drempel (een wissel die binnen 3 of 7 dagen terugkeert) wordt
   apart gerapporteerd.
3. **Prestaties:**
   - de mediane Sharpe op validation over de 16 runs is hoger dan 1,5;
   - de baseline zelf haalt op validation ook een Sharpe hoger dan 1,5;
   - in geen van de 16 runs wordt een harde risicolimiet geraakt (harde stop van 25% of
     liquidatie), op development én op validation;
   - de vergelijking met alle 70 gebeurt bij vergelijkbare gerealiseerde volatiliteit: de
     werkelijke cijfers en een naar volatiliteit genormaliseerde maat, apart van elkaar
     gerapporteerd.

De gevoeligheidsanalyses tonen alleen de robuustheid. Er worden achteraf geen parameters
gekozen. Voldoet het model niet aan alle eisen, dan gaat het niet de forward-league in.
