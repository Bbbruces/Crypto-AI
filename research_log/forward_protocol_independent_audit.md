# Onafhankelijke statistische audit van het forward-protocol "BIN ensemble gediversifieerd (10)" (30-11-2026)

**Object van de audit:**

| Bestand | SHA-256 |
|---|---|
| `forward_protocol_ensemble_div10.md` | `152c21c4…77da` |
| `forward_protocol_ensemble_div10.json` | `0dc9852d…0aa2` |
| `crypto_ai/research/forward_eval.py` | `4c9e8349…5679` |

Registratie `forward-protocol-ensemble-div10-20261130`. Alle drie de bestanden zijn ongewijzigd.

**Werkwijze:**
- **Analytisch:** een onafhankelijke herberekening. Ik gebruik een andere kwantielfunctie (Acklam met
  Newton-stappen) en een andere integratie (Gauss-Legendre met 400 knopen) dan `forward_eval.py`
  (bisectie en Simpson).
- **Simulatie:** de volledige toetsprocedure (dagelijkse HAC-z op dag 182, 365 en 730) op synthetische
  rendementsreeksen.
- **Geen marktdata, geen netwerk.**

**Auditcode en uitvoer** (`research_log/forward_audit/`):

| Bestand | SHA-256 |
|---|---|
| `forward_audit_sim.py` | `e8885302…46be6` |
| `calibration_check.py` | `bcf75217…3ac8` |
| `audit_results.json` | `1eaa1870…0bb` |
| `calibration_results.json` | `28faf596…b5c6` |
| `run.log` | |

**Reproduceerbaarheid:**
- seed 20261130, met vaste offsets per onderdeel;
- 40.000 nulpaden per scenario en 8.000 paden per powercel;
- looptijd ongeveer 62 s;
- opnieuw draaien: `python3 research_log/forward_audit/forward_audit_sim.py`.

## Executive summary

**Oordeel: PASS WITH CONDITIONS.** Het ontwerp is correct, maar het protocol garandeert in eindige
steekproeven géén type-I-fout van ten hoogste 0,05. Die garantie was expliciet gevraagd.

**Wat klopt:**
- Het alpha-spending-schema is analytisch correct: α* = 0,005575 met c₁ = 2,5380, en c₂ = 1,6621. Het
  totaal is 0,05000000, onafhankelijk gereproduceerd tot op 1e-12.
- De correlatie tussen de toetsgrootheden van de twee looks is correct gemodelleerd: gesimuleerd
  0,699–0,712, tegenover √0,5 = 0,7071.
- Het interim (futiliteit en schade) is niet bindend en kan de α niet verhogen.

**Wat niet klopt: de eindige-steekproefgrootte van de gekozen toets.** De Newey-West-z met
automatische lags en een normale referentie heeft in eindige steekproeven een te grote type-I-fout:

| Rendementsscenario | Werkelijke type-I-fout (nominaal 0,05) |
|---|---|
| iid normaal | 0,0529 |
| GARCH | 0,0522 |
| Student-t(3) | 0,0512 |
| AR(1) φ = 0,1 | 0,0569 |
| combinatie (AR 0,1 + GARCH + t(4)) | 0,0550 |
| AR(1) φ = 0,3 | **0,0627** |

De simulatiefout (1 SE) is ongeveer 0,0011.

Dat is een methodologische fout tegenover de geëiste garantie. Hij is op te lossen **vóór de eerste
forward-waarneming**: er zijn nog 0 candles.

**Voorwaarden voor PASS** (via een geregistreerd amendement, vóór enige dataverzameling of evaluatie):
- **C1:** de grenzen corrigeren voor de eindige steekproef.
- **C2:** de informatie- en timingdefinitie eenduidig maken.
- **C3:** het tellen van trades, ontbrekende bars en de schadestop operationeel en met code vastleggen.
- **C4:** de power- en futiliteitsrapportage aanvullen met de effecten van autocorrelatie.

Zonder C1 zou het oordeel op het punt van de type-I-garantie **FAIL** zijn.

## 1. Alpha-spending

### 1.1 Analytische reproductie (onafhankelijk)

| Grootheid | `forward_eval` | Audit (Gauss-Legendre / Acklam) |
|---|---|---|
| α*(0,5) = 2 − 2Φ(z₀,₉₇₅/√0,5) | 0,005575 | 0,0055746 |
| c₁ = Φ⁻¹(1 − α*(0,5)) | 2,5379876 | 2,5379876 |
| c₂: P(Z₁ < c₁, Z₂ ≥ c₂) = 0,044425, ρ = √0,5 | 1,6621066 | 1,6621066 |
| Totale α | 0,05 | 0,0500000000 |
| c₂ als look 1 niet wordt gehouden (z₀,₉₅) | 1,6449 | 1,6448537 |

Monte Carlo (zonder HAC; de standaardnormale structuur zelf), uit de eerdere controle: 10⁷ trekkingen
geven een type-I-fout van 0,05006 ± 0,00007. De grenzen zijn dus exact voor **bekende variantie en
normaliteit**.

### 1.2 Relatie tussen de looks

| Situatie | Bevinding |
|---|---|
| Look 1 significant | succes; look 2 is beschrijvend ("bevestigd" of "niet"). De beslissing bij α = 0,05 staat dan al vast. Correct |
| Look 1 beslisbaar, niet significant | look 2 met c₂ = 1,6621. De incrementele α is 0,044425. Correct: P(Z₁ < c₁, Z₂ ≥ c₂) = 0,044425 |
| Look 1 niet beslisbaar | look 2 met de volle α en c₂ = 1,6449. Er is niets besteed, dus correct. **Voorwaarde:** "niet beslisbaar" mag niet afhangen van de uitkomst. Dagen en ontbrekende bars zijn daar onafhankelijk van; het aantal trades hangt hooguit zwak samen met de activiteit van de strategie, niet met het teken van het rendement. Aanvaardbaar, maar het moet worden benoemd |
| Totale garantie ≤ 0,05 | **asymptotisch ja; in eindige steekproeven met HAC nee** (§1.4) |

### 1.3 Correlatie tussen Z₁ en Z₂

- **Theoretisch:** onder stationariteit geldt corr(Z₃₆₅, Z₇₃₀) = √(I₁/I₂) = √(365/730) = 0,7071.
- **Gesimuleerd** (nulpaden, Newey-West automatisch): 0,7034 (iid), 0,7101 (AR 0,1), 0,7055 (AR 0,3),
  0,7077 (GARCH), 0,7018 (t3) en 0,7007 (combinatie). **Correct gemodelleerd.**
- **Gevoeligheid** voor een verkeerde ρ (bij de geregistreerde c₁ en c₂):

| ρ | Totale α |
|---|---|
| 0,55 | 0,0513 |
| 0,60 | 0,0509 |
| 0,65 | 0,0505 |
| 0,71 | 0,0500 |
| 0,80 | 0,0492 |
| 0,85 | 0,0488 |

  Robuust.
- **Datagaten:**
  - Een kortere eindperiode (T₂ = 690–710 in plaats van 730) geeft α 0,0498–0,0499, dus conservatief.
  - Een simulatie met 5% weggevallen dagen geeft 0,0511 (iid) en 0,0529 (GARCH). Dat is hetzelfde
    niveau als zonder gaten; de overschrijding komt dus van de HAC-toets, niet van de gaten.

### 1.4 Methodologische fout: eindige-steekproefgrootte van de HAC-z (C1)

**Realiseerde type-I-fout van de groepssequentiële procedure** (nominaal 0,05; 40.000 nulpaden):

| Scenario | Newey-West automatisch (geregistreerd) | Lag 0 (iid-SE) | Lag 10 | Lag 20 |
|---|---|---|---|---|
| iid | 0,0529 | 0,0509 | 0,0547 | 0,0586 |
| AR(1) 0,1 | 0,0569 | 0,0709 | 0,0571 | 0,0605 |
| AR(1) 0,3 | **0,0627** | 0,1189 | 0,0604 | 0,0614 |
| GARCH(1,1) | 0,0522 | 0,0507 | 0,0537 | 0,0570 |
| Student-t(3) | 0,0512 | 0,0491 | 0,0526 | 0,0561 |
| Combinatie | 0,0550 | 0,0707 | 0,0549 | 0,0571 |

**Interpretatie:**
- De HAC-variantie is in eindige steekproeven neerwaarts vertekend (Bartlett-gewichten, geschatte
  autocovarianties), en de normale referentie houdt geen rekening met de onzekerheid in de schatter.
  Gevolg: te vaak een vals succes.
- Meer lags verergert het in de iid-situatie.
- Zonder HAC (`sharpe_pvalue`, lag 0) loopt de fout op tot 0,119 bij AR 0,3. **De keuze voor HAC was
  dus juist, maar niet voldoende.**

**Kalibratie** (zelfde nulpaden; alleen de nominale α in hetzelfde spending-schema verlaagd):

| Nominale α | c₁ / c₂ | Slechtste scenario | Werkelijke fout |
|---|---|---|---|
| 0,05 (geregistreerd) | 2,538 / 1,662 | AR 0,3 | 0,0627 |
| 0,045 | 2,606 / 1,711 | AR 0,3 | 0,0571 |
| 0,040 | 2,680 / 1,764 | AR 0,3 | 0,0508 |
| **0,035** | **2,763 / 1,824** | **AR 0,3** | **0,0453** (iid 0,0373; combinatie 0,0386) |

## 2. Futiliteit en schade (interim, dag 182)

| Vraag | Bevinding |
|---|---|
| Is het conditional power? | **Ja**, de B-waardemethode: CP = 1 − Φ((c₂ − z√t − θ(1 − t))/√(1 − t)), onder het **ontwerpalternatief** (niet onder de huidige trend). De look op 12 maanden wordt genegeerd, dus het is een ondergrens. Onafhankelijk gereproduceerd: z = −1 → 0,10216; 0 → 0,24414; +1 → 0,45353; −1,5 → 0,05968 (gelijk aan `forward_eval` tot 1e-12) |
| Geobserveerde informatie correct gebruikt? | Ja: t = 182/730 en B(t) = z·√t. **Onduidelijk:** of t uit kalenderdagen of uit waargenomen dagen komt (C2) |
| Sharpe 1,0 correct vertaald? | Ja onder iid: θ = E[Z(1)] = SR · √(730/365) = 1,414, dus een dagelijkse Sharpe van 1/√365 = 0,0523. **Bij positieve autocorrelatie** is de werkelijke drift van de HAC-z kleiner (de langetermijnvariantie is groter dan de variantie), zodat θ te hoog is. CP wordt dan overschat en de futiliteitsstop triggert minder snel. Conservatief voor "doorgaan", maar het moet worden benoemd (C4) |
| Autocorrelatie en volatility clustering? | Niet in θ. Wel in de toetsgrootheid via HAC |
| Stopgrens 10% correct? | Ja (`conditional_power < 0,10`) en niet bindend. Valse futiliteitsstop bij een werkelijke Sharpe van 1,0 (gesimuleerd): 4,5% (iid) tot 7,2% (AR 0,3); bij 1,5: 1,6–4,4%. De groepssequentiële power in §3 bevat deze stops **niet**; wordt de futiliteitsregel toegepast, dan is de effectieve power tot ongeveer 5–7 procentpunt lager |
| Schadegrens z ≤ −2,326 | **Statistisch:** stoppen zonder H₀ te verwerpen verhoogt de type-I-fout niet. De valse-schade-kans onder H₀ is echter 1,1–2,0% met de automatische lags (nominaal 1%), om dezelfde eindige-steekproefreden. Bij een werkelijke Sharpe ≥ 1 is dat 0,0–0,4%. Aanvaardbaar. **Operationeel:** de harde stop van 25% verwijst naar `RiskManager.halted`, maar de evaluatie heeft nog geen vastgelegde manier om die te lezen (C3) |

## 3. Power

**Theoretisch** (iid, asymptotisch, zonder futiliteit en zonder eindige-steekproefeffecten):

| Netto Sharpe | P(succes op 12 m) | P(succes ≤ 24 m) | Dagen voor 80% (één look, α 0,05) |
|---|---|---|---|
| 1,0 | 0,062 | 0,406 | 2.257 |
| 1,5 | 0,150 | 0,680 | 1.003 |
| 2,0 | 0,295 | 0,880 | 564 |

**Gesimuleerd** (de volledige procedure, Newey-West automatisch, nominale grenzen 0,05; 8.000 paden):

| Scenario | SR 1,0: 12 m / ≤ 24 m | SR 1,5: 12 m / ≤ 24 m | SR 2,0: 12 m / ≤ 24 m |
|---|---|---|---|
| iid | 0,067 / 0,406 | 0,163 / 0,683 | 0,314 / 0,880 |
| AR 0,1 | 0,065 / 0,373 | 0,141 / 0,625 | 0,265 / 0,825 |
| AR 0,3 | 0,054 / 0,300 | 0,108 / 0,498 | 0,192 / 0,695 |
| GARCH | 0,079 / 0,425 | 0,176 / 0,699 | 0,321 / 0,890 |
| t3 | 0,074 / 0,436 | 0,175 / 0,705 | 0,352 / 0,889 |
| Combinatie | 0,071 / 0,408 | 0,181 / 0,670 | 0,325 / 0,850 |

**Dagen tot 80% power** (gesimuleerd, één eenzijdige look bij α 0,05, Newey-West automatisch; de
eerste waarde op het raster 365 / 548 / 730 / 1095 / 1460 / 1825 / 2190 / 2555 / 2920 / 3650):

| Scenario | SR 1,0 | SR 1,5 | SR 2,0 |
|---|---|---|---|
| iid | 2.555 (2.190: 0,79) | 1.095 | 730 |
| AR 0,1 | 2.920 | 1.460 | 730 |
| AR 0,3 | **> 3.650** (3.650: 0,76) | 1.825 | 1.095 |
| GARCH | 2.555 | 1.095 | 730 |
| t3 | 2.190 | 1.095 | 730 |
| Combinatie | 2.920 | 1.460 | 730 |

**Conclusies:**
- **Bevestigd:** binnen 24 maanden is er pas bij een netto Sharpe rond 2 een redelijke power.
- **Autocorrelatie verlaagt de power duidelijk.**
- **Eindige-steekproefeffect:** de gesimuleerde power bevat de iets te hoge type-I-fout, dus is licht
  optimistisch. Met de gecorrigeerde grenzen (C1) daalt hij verder.
- **Een "niet geslaagd" is zwak bewijs.** Het protocol zegt dat al.

## 4. Beslisbaarheid en datagaten

| Punt | Bevinding |
|---|---|
| 365 dagen | Een ondergrens voor beslisbaarheid, geen power (zie §3). Consistent |
| 30 trades | De toets werkt op dagrendementen, dus het aantal trades is statistisch geen informatiemaat. Het is een zinnige operationele ondergrens (blijkt de strategie echt te handelen?). **Gat:** het protocol zegt "geteld zoals in `engine_run`", maar `engine_run` houdt het aantal trades niet bij. `SimSpotVenue.trades` bestaat wel. Er is een extractiedefinitie en code nodig (C3) |
| ≤ 5% ontbrekende bars | **De noemer is niet gedefinieerd.** Welke symbolen? Wordt per symbool geteld, of alleen dagen zonder enige bar? Tegen welk verwacht rooster? Voorstel in C3 |
| Dagen met minder dan 6 candles | De engine waardeert op de laatst bekende prijs en haalt gemiste rendementen in. Het dagrendement wordt uit de aanwezige bars samengesteld. Dat geeft af en toe rendementen over meerdere dagen, dus wat extra heteroskedasticiteit. HAC vangt dat op; de grootte-effecten zijn gering (§1.3) |
| Effect op informatie en toetsgrootheid | Weggevallen dagen verkleinen T. ρ = √(T₁/T₂) blijft dan ≈ 0,7 (gesimuleerd 0,7076 en 0,7046). De registratie zegt "t = dagen/730" en "look op dag 365", maar niet of het kalenderdagen of waargenomen dagen zijn (C2) |

## 5. Methodologische fouten en onduidelijkheden

1. **Fout (C1, noodzakelijk):** "totale type-I-fout ≤ 0,05" geldt alleen asymptotisch. In eindige
   steekproeven ligt de fout met de geregistreerde Newey-West-z bij 0,051–0,063.
2. **Onduidelijk (C2):** de informatiefractie en de timing van de looks (kalenderdagen of waargenomen
   dagen) staan niet vast. Er is ook geen herberekening van c₂ voor de werkelijke ρ = √(T₁/T₂) bij de
   laatste look vastgelegd. Het effect is klein en meestal conservatief, maar het moet vastliggen.
3. **Gaten in de implementatie (C3):**
   - het tellen van trades;
   - de noemer voor ontbrekende bars;
   - de detectie van de schadestop.

   Ze zijn alle drie niet in code of exacte tekst vastgelegd.
4. **Ontbrekende vermelding (C4):** onder autocorrelatie overschatten de conditional power en de
   ontwerp-power de werkelijke kansen. De valse-futiliteitskans (5–7% bij SR 1) en de
   valse-schadekans (tot 2% onder H₀) worden niet gerapporteerd.

## 6. Aanbevelingen (voorstellen voor een amendement; **niet uitgevoerd**)

Alles vóór de eerste dataverzameling, met een nieuwe registerregel en een amendementbestand. Het
oorspronkelijke protocol blijft ongewijzigd.

- **C1 (noodzakelijk):** een correctie voor de eindige steekproef. Kies vooraf één van de volgende:
  - **(a) Aanbevolen:** dezelfde Lan-DeMets-spending, maar met een **nominale α van 0,035**:
    c₁ = 2,763 en c₂ = 1,824. De werkelijke type-I-fout is dan ≤ 0,0453 in alle zes geauditeerde
    scenario's, inclusief AR 0,3. Is look 1 niet beslisbaar, dan geldt c₂ = z₀,₉₆₅ = 1,812.
    De auditcode reproduceert dit.
  - **(b)** fixed-b-kritieke waarden (Kiefer-Vogelsang 2005) voor de Bartlett-kernel met b = L/T.
    Theoretisch netter, maar er zijn nog geen tabellen of code.
  - **(c)** grenzen die door simulatie worden gekalibreerd over een vooraf vastgelegde set scenario's
    (zoals hier), zodat het slechtste geval ≤ 0,05 is.

  Prijs: een lagere power. Analytisch (iid) is de kans op succes binnen 24 maanden:

  | Netto Sharpe | Nominale α 0,05 | Nominale α 0,035 |
  |---|---|---|
  | 1,0 | 0,406 | 0,344 |
  | 1,5 | 0,680 | 0,619 |
  | 2,0 | 0,880 | 0,844 |
- **C2:** de definities vastleggen:
  - een look valt op kalenderdag 365 en 730 na de start;
  - T is het aantal waargenomen dagen met ten minste één bar;
  - t₁ = T₁ / T₂(gepland 730);
  - bij de laatste look wordt c₂ herberekend met de werkelijke ρ = √(T₁/T₂_waargenomen), met dezelfde
    spending (Lan-DeMets);
  - de futiliteit gebruikt t = T₁₈₂ / 730.
- **C3:** de operationele definities, met code en tests:
  - **Trades** = het aantal `venue.trades` na de start, minus het aantal bij de start. Snapshot via een
    `on_step` die gelijk is aan die van `engine_run`. Dat vraagt een evaluatiefunctie buiten
    `league.py`, zodat de code-hash ongewijzigd blijft.
  - **Ontbrekende bars:** de noemer is 3 symbolen × 6 bars × het aantal kalenderdagen sinds de start,
    voor de spot-symbolen van de spec.
  - **Schade:** `orch.risk.halted` wordt gelezen op de evaluatiedag, of er staat een `risk_event`
    "HARD STOP" in de run.
- **C4:** rapportage:
  - de valse-futiliteits- en valse-schadekansen uit deze audit;
  - optioneel een conditional power onder de huidige trend, alleen beschrijvend;
  - de schatting van de autocorrelatie van de dagrendementen bij elke evaluatie (beschrijvend), zodat
    de interpretatie van de power realistisch is.
- **Optioneel:** een test `test_forward_protocol` die de gekalibreerde grenzen en de grootte onder
  AR(0,3) bewaakt (een korte simulatie met een vaste seed).

## 7. Oordeel

**PASS WITH CONDITIONS.**
- **Correct:** het groepssequentiële ontwerp, de alpha-spending, de correlatie tussen de looks, de
  conditional power en de niet-bindende interim-regels.
- **Fout:** de gekozen toetsgrootheid haalt in eindige steekproeven de gegarandeerde α van 0,05 niet.
- **Voorwaarden:** C1 (noodzakelijk) en C2–C4 moeten via een geregistreerd amendement worden opgelost
  **vóór de eerste forward-data** worden verzameld of geëvalueerd.

## Bevestiging

**De forward test staat nog steeds op 0 candles.** De nieuwste 4h-candle in de lokale cache opent op
2026-11-28 20:00 UTC, gelijk aan het startmoment.
- Geen netwerk, geen update.
- Het protocol, de JSON, `forward_eval.py`, het register, de kandidaat en de benchmark zijn
  ongewijzigd.
- Geen commit.
