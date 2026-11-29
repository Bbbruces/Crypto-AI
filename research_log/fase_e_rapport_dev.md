# Fase E: development-rapport (29-11-2026)

**Grondslag:** `fase_e_protocol.md` (SHA-256 `8cb3daf2…334d3`) + `fase_e_amendement_1.md` (SHA-256
`b681fb08…57604`, gecombineerd `0275c682…d886`).

**Periode:** uitsluitend development, 2020-07-01 t/m 2022-12-31 (914 dagen). Er is geen validation- of
holdout-run gedaan.

**Run:** commit `b0dc397`, `fase_e_study.development(workers=4)`, looptijd 5,5 min. Precies 17
configuraties en 5 × 999 nulruns.

## Uitkomst

**Alle vijf primaire kandidaten zijn afgewezen.** Er is geen onderzoekskandidaat en er volgt geen
validation-toets.

| Kandidaat | Afgewezen op eis |
|---|---|
| E1 (top 40) | 5 (DSR), 6 (overlay max DD) |
| E2 (top 20) | 5 (DSR), 6 (overlay max DD) |
| E3 (top 60) | 5 (DSR), 6 (overlay max DD) |
| E4 (1×) | 5 (DSR), 7 (22 liquidaties, kleinste afstand 0,45σ) |
| E5 (2× + buffer) | 5 (DSR), 6 (overlay max DD), 7 (9 liquidaties, kleinste afstand 0,15σ) |

Elke kandidaat zakt op minstens twee eisen. De beslissing hangt dus niet af van één grensgeval of van
de keuze in de DSR (zie §8).

## 1. Prestaties van de primaire kandidaten (netto, geboekte dagrendementen)

| | E1 | E2 | E3 | E4 | E5 |
|---|---|---|---|---|---|
| SR_dag | 1,450 | 1,624 | 1,703 | 2,653 | 3,193 |
| SR_week | 1,311 | 1,530 | 1,678 | 2,323 | 2,793 |
| SR_Lo | 1,227 | 1,519 | 1,454 | 1,922 | 2,169 |
| **Laagste (toelating)** | **1,227** | **1,519** | **1,454** | **1,922** | **2,169** |
| Lo-noemer ≤ 0 (gemarkeerd) | nee | nee | nee | nee | nee |
| CAGR | 38,6% | 50,4% | 49,6% | 10,5% | 16,1% |
| Volatiliteit (jaar) | 24,6% | 27,4% | 25,6% | 3,8% | 4,7% |
| Max drawdown | 23,9% | 18,5% | 21,0% | 3,7% | 3,2% |
| Totaal netto | +126,5% | +177,8% | +174,4% | +28,4% | +45,4% |
| Bruto exposure (gem.) | 0,91 | 0,81 | 0,96 | 0,45 | 0,52 |
| Netto exposure (gem. / max abs.) | 0,2% / 16% | 0,2% / 16% | 0,3% / 20% | 0,2% / 11% | 0,1% / 12% |
| Gerealiseerde BTC-bèta | −0,01 | 0,00 | 0,00 | – | – |
| Turnover (verhandelde notional / equity per jaar) | 49× | 45× | 52× | 4,3× | 5,3× |
| Bruto P&L (som) | 0,657 | 0,913 | 0,869 | 0,738 | 0,696 |
| waarvan funding | 0,427 | 0,371 | 0,437 | 0,386 | 0,455 |
| Transactiekosten (som) | 0,178 | 0,158 | 0,200 | 0,028 | 0,032 |
| Kosten / bruto | 27,1% | 17,3% | 23,0% | 3,8% | 4,6% |
| Afgekapte orders (2% ADV) | 0,07% | 0,13% | 0,05% | 0% | 0% |
| Delisting-verlies (som) | −0,013 | −0,010 | −0,016 | 0 | 0 |

De sommen zijn opgeteld over de dagrendementen, als fractie van de equity.

**90%-betrouwbaarheidsintervallen** (blokbootstrap, informatief):

| | SR_dag | SR_week | SR_Lo | Totaal netto |
|---|---|---|---|---|
| E1 | 0,16 – 2,37 | 0,19 – 2,16 | 0,15 – 2,12 | +3% – +308% |
| E2 | 0,46 – 2,55 | 0,49 – 2,55 | 0,48 – 2,50 | +25% – +440% |
| E3 | 0,48 – 2,59 | 0,47 – 2,57 | 0,45 – 2,33 | +23% – +418% |
| E4 | 1,29 – 4,79 | 1,56 – 3,24 | 1,23 – 2,85 | +14% – +49% |
| E5 | 1,97 – 5,64 | 1,84 – 3,86 | 1,57 – 3,15 | +23% – +77% |

Bij E4 en E5 ligt de Lo-Sharpe duidelijk onder de dag-Sharpe (2,65 → 1,92 en 3,19 → 2,17). De
dagrendementen van carry zijn sterk positief geautocorreleerd.

## 2. Robuustheidscellen (alle 17)

| Cel | SR_dag | SR_week | SR_Lo | Laagste | CAGR | Vol | Max DD | Kosten | Liq. | Kleinste afstand (σ) |
|---|---|---|---|---|---|---|---|---|---|---|
| E1 kosten ×1 | 1,450 | 1,311 | 1,227 | 1,227 | 38,6% | 24,6% | 23,9% | 0,178 | 0 | – |
| E1 kosten ×2 | 1,177 | 1,067 | 1,004 | 1,004 | 29,6% | 24,6% | 25,0% | 0,347 | 0 | – |
| E1 kosten ×3 | 0,914 | 0,830 | 0,787 | 0,787 | 21,5% | 24,6% | 26,8% | 0,509 | 0 | – |
| E2 kosten ×1 | 1,624 | 1,530 | 1,519 | 1,519 | 50,4% | 27,4% | 18,5% | 0,158 | 0 | – |
| E2 kosten ×2 | 1,405 | 1,320 | 1,317 | 1,317 | 41,6% | 27,5% | 20,3% | 0,310 | 0 | – |
| E2 kosten ×3 | 1,192 | 1,117 | 1,122 | 1,117 | 33,6% | 27,5% | 23,8% | 0,456 | 0 | – |
| E3 kosten ×1 | 1,703 | 1,678 | 1,454 | 1,454 | 49,6% | 25,6% | 20,9% | 0,200 | 0 | – |
| E3 kosten ×2 | 1,411 | 1,391 | 1,214 | 1,214 | 38,8% | 25,5% | 23,3% | 0,389 | 0 | – |
| E3 kosten ×3 | 1,131 | 1,115 | 0,983 | 0,983 | 29,3% | 25,5% | 26,6% | 0,567 | 0 | – |
| E4 kosten ×1, mm 2,5% | 2,653 | 2,323 | 1,922 | 1,922 | 10,5% | 3,8% | 3,7% | 0,028 | 22 | 0,45 |
| E4 kosten ×1, mm 5% | 3,379 | 2,721 | 2,021 | 2,021 | 12,1% | 3,4% | 2,4% | 0,028 | 22 | 0,13 |
| E4 kosten ×2, mm 2,5% | 2,549 | 2,562 | 2,080 | 2,080 | 12,5% | 4,7% | 2,7% | 0,041 | 20 | 0,21 |
| E4 kosten ×2, mm 5% | 2,709 | 2,529 | 2,062 | 2,062 | 14,7% | 5,1% | 1,8% | 0,042 | 19 | 0,32 |
| E5 kosten ×1, mm 2,5% | 3,193 | 2,793 | 2,169 | 2,169 | 16,1% | 4,7% | 3,2% | 0,032 | 9 | 0,15 |
| E5 kosten ×1, mm 5% | 3,634 | 2,897 | 2,206 | 2,206 | 14,9% | 3,8% | 2,9% | 0,034 | 12 | 0,15 |
| E5 kosten ×2, mm 2,5% | 3,207 | 2,802 | 2,319 | 2,319 | 13,7% | 4,0% | 1,5% | 0,044 | 8 | 0,59 |
| E5 kosten ×2, mm 5% | 3,519 | 2,972 | 2,222 | 2,222 | 11,2% | 3,0% | 2,4% | 0,044 | 10 | 0,68 |

**Waarom hogere kosten bij E4 en E5 soms een hoger rendement geven:** de instapregel (7-daagse
funding > 2 × round-trip-kosten) hangt af van de kosten. Bij kosten ×2 is de drempel hoger, dus
ontstaan andere en minder posities, en daarmee minder liquidaties (20 en 19 tegenover 22). Dit is
geen simulatorfout, maar het volgt rechtstreeks uit de ongewijzigde T7-regel.

## 3. Toelatingseisen, per kandidaat

| Eis | E1 | E2 | E3 | E4 | E5 |
|---|---|---|---|---|---|
| 1. Laagste Sharpe > 0,5 | ✔ 1,23 | ✔ 1,52 | ✔ 1,45 | ✔ 1,92 | ✔ 2,17 |
| 2. Mediaan laagste Sharpe van de cellen > 0,5, geen cel < 0 | ✔ 1,00 (min 0,79) | ✔ 1,32 (min 1,12) | ✔ 1,21 (min 0,98) | ✔ 2,04 (min 1,92) | ✔ 2,21 (min 2,17) |
| 3. Geen regime met SR_dag < −0,5 (bull / bear / zijwaarts) | ✔ 2,91 / 1,77 / −0,41 | ✔ 3,72 / 0,83 / 0,15 | ✔ 3,03 / 1,83 / −0,05 | ✔ 4,54 / 0,15 / 1,42 | ✔ 4,87 / 0,74 / 6,41 |
| 3b. Netto > 0 in ≥ 2 van 2020H2 / 2021 / 2022, waaronder 2022 | ✔ +37,5 / +55,9 / +5,7% | ✔ +48,4 / +84,9 / +1,3% | ✔ +43,1 / +79,6 / +6,7% | ✔ +8,0 / +18,9 / +0,04% | ✔ +12,5 / +29,2 / +0,05% |
| 4. Correlatie en stresscorrelatie met alle 70, absoluut < 0,3 | ✔ −0,06 / −0,04 | ✔ −0,03 / 0,05 | ✔ −0,06 / −0,03 | ✔ 0,08 / −0,02 | ✔ 0,10 / 0,14 |
| 5a. Holm-gecorrigeerde p < 0,05 | ✔ 0,005 | ✔ 0,006 | ✔ 0,005 | ✔ 0,006 | ✔ 0,006 |
| 5b. DSR > 0,5 | ✘ 0,0007 | ✘ 0,0019 | ✘ 0,0016 | ✘ 0,184 | ✘ 0,367 |
| 6. Overlay 25%: hogere SR_dag | ✔ 1,489 > 1,150 | ✔ 1,521 | ✔ 1,552 | ✔ 1,728 | ✔ 1,846 |
| 6. Overlay 25%: max DD ≤ 14,93% (alle 70) | ✘ 15,02% | ✘ 15,47% | ✘ 15,73% | ✔ 14,23% | ✘ 15,41% |
| 6. Overlay 25%: stressdagen ≥ −63,8% | ✔ −61,5% | ✔ −60,9% | ✔ −61,2% | ✔ −60,4% | ✔ −60,8% |
| 7. Afgekapt < 10%, kosten ≤ 50% van bruto | ✔ | ✔ | ✔ | ✔ | ✔ |
| 7. 0 liquidaties en kleinste afstand ≥ 3σ | ✔ (n.v.t.) | ✔ | ✔ | ✘ 22 / 0,45σ | ✘ 9 / 0,15σ |
| **Toegelaten** | **nee** | **nee** | **nee** | **nee** | **nee** |

- **Eis 3:** de regimes zijn het BTC-90-dagenregime van fase D, met één dag vertraging.
- **Eis 4:** de vaste stressdagen uit fase D (zie §9, punt 2).
- **Eis 6 bij E1:** de overlay-drawdown is maar 0,09 procentpunt hoger dan die van alle 70 alleen.
  Volgens het protocol is dat toch een afwijzing, zonder uitzondering achteraf.

## 4. Nultests, Holm en DSR

**Nultests:** 999 runs per primaire kandidaat, met seed = 100.000 × trialnummer + run (run 0…998).
De toetsgrootheid is dezelfde laagste Sharpe-maatstaf.
- H-A: de scores worden gepermuteerd binnen de leden van elke dag.
- H-B: timing, met dezelfde aantallen en houdduren op willekeurige data en leden.

| | Waargenomen | Null p5 | p25 | p50 | p75 | p95 | p99 | Ruwe p | Holm-p |
|---|---|---|---|---|---|---|---|---|---|
| E1 | 1,227 | −1,59 | −0,96 | −0,51 | −0,08 | 0,50 | 0,82 | 0,001 | 0,005 |
| E2 | 1,519 | −1,46 | −0,82 | −0,40 | −0,01 | 0,54 | 0,89 | 0,003 | 0,006 |
| E3 | 1,454 | −1,65 | −0,98 | −0,62 | −0,22 | 0,40 | 0,76 | 0,001 | 0,005 |
| E4 | 1,922 | −0,43 | 0,23 | 0,66 | 0,96 | 1,36 | 1,66 | 0,002 | 0,006 |
| E5 | 2,169 | −0,33 | 0,40 | 0,82 | 1,18 | 1,64 | 1,87 | 0,002 | 0,006 |

- **E1 en E3:** p = 0,001 is de kleinst mogelijke waarde; geen enkele nulrun was beter.
- **Holm:** alle vijf hypotheses worden verworpen (α = 0,05).
- **Timingnul (H-B):** de mediaan ligt rond 0,7–0,8. "Altijd wat carry hebben" levert dus al een
  positieve Sharpe op; de instapregel voegt daar significant iets aan toe.
- **De volledige nulverdelingen** staan in `fase_e_nulls_dev.json`.

**Premietoets H-B:** de gemiddelde ontvangen funding op dagen met posities is 0,07% per dag (E4) en
0,08% per dag (E5). De Newey-West t-waarde (10 lags) is 5,66 en 5,90.

**DSR (eis 5b):**
- Het aantal trials is 4.485 + 17 = 4.502.
- De Sharpe-variantie over de 17 cellen is 0,00242, in niet-geannualiseerde dag-Sharpe.
- De verwachte maximale Sharpe onder pure toeval ligt daardoor hoog: alle DSR's zijn < 0,5.

## 5. Overlay met bevroren k en c (development; vastgelegd in `fase_e_frozen.json`)

De vol van alle 70 op development is 13,05% per jaar.

| | Sleeve-vol op dev | k (25%) | c (25%) | k / c bij 10% | k / c bij 50% | Overlay SR (10 / 25 / 50%) | Overlay max DD (10 / 25 / 50%) |
|---|---|---|---|---|---|---|---|
| E1 | 24,6% | 0,1326 | 0,9842 | 0,0531 / 1,0010 | 0,2653 / 0,9168 | 1,30 / 1,49 / 1,72 | 15,07 / 15,02 / 16,03% |
| E2 | 27,4% | 0,1189 | 0,9772 | 0,0476 / 0,9981 | 0,2378 / 0,9056 | 1,31 / 1,52 / 1,78 | 15,25 / 15,47 / 15,25% |
| E3 | 25,6% | 0,1276 | 0,9848 | 0,0510 / 1,0013 | 0,2552 / 0,9178 | 1,32 / 1,55 / 1,84 | 15,36 / 15,73 / 15,71% |
| E4 | 3,8% | 0,8595 | 0,9528 | 0,3438 / 0,9874 | 1,7190 / 0,8677 | 1,40 / 1,73 / 2,15 | 14,74 / 14,23 / 13,00% |
| E5 | 4,7% | 0,6921 | 0,9475 | 0,2768 / 0,9851 | 1,3842 / 0,8598 | 1,45 / 1,85 / 2,36 | 15,22 / 15,41 / 15,20% |

Alle 70 alleen: SR_dag 1,150, max DD 14,93%. Alleen de kolommen bij 25% tellen voor eis 6; 10% en
50% zijn informatief.

**Conclusie:** de overlays verhogen de Sharpe duidelijk. Bij vier van de vijf wordt de max drawdown
echter licht verhoogd. De drawdown van alle 70 valt niet samen met een periode waarin de sleeve
beschermt.

## 6. Liquidaties en margin-traces (E4 en E5)

De volledige dagelijkse traces staan in `fase_e_dev_raw/margin_trace_E4.csv.gz` (3.951 rijen) en
`margin_trace_E5.csv.gz` (4.143 rijen):
- kolommen: datum, asset, M, N0, P_entry, P_liq (exacte formule), funding van die dag, en de afstand
  P_liq / slot − 1;
- er komt geen enkele rij voor met een negatieve M;
- een negatieve afstand komt alleen voor op liquidatiedagen (gecontroleerd: 9 rijen bij E4, 6 bij E5).

**E4 (1×, geen buffer):**
- 70 episodes: 48 met de regel uitgestapt, 22 geliquideerd;
- 0 bijstortingen (E4 heeft geen buffer);
- kleinste afstand 0,45σ.

Alle 22 liquidaties vallen tussen augustus 2020 en december 2021. In elk geval steeg de perp sinds de
instap met meer dan 100%: de high lag 2,05 tot 2,71 × P_entry, bij een houdduur van 12 tot 291 dagen.
Voorbeelden:
- ETH, ingestapt 7-11-2020 tegen 435,58: P_liq 889,91, high 1.022,51 op 3-1-2021;
- XTZ: 291 dagen vastgehouden;
- LUNA: geliquideerd op 4-12-2021.

Bij 1× zonder bijstorting zakt de margin-equity bij een verdubbeling van de koers naar de
onderhoudsmarge, ook al stijgt de spotpoot evenveel mee. Dit is het gevolg van de vastgelegde regel
(de spotwinst wordt niet naar de margin overgeheveld) en **geen simulatorfout**. Daarom blijft het
rendement netto positief: de liquidatie realiseert het verlies op de short, maar de spotwinst wordt
de volgende dag, ongehedged, verkocht.

**E5 (2× + buffer):**
- 51 episodes: 42 met de regel uitgestapt, 9 geliquideerd;
- 77 afbouwacties;
- kleinste afstand 0,15σ.

De buffer zet P_entry bij elke afbouw opnieuw vast, zodat high / P_entry bij liquidatie maar 1,31 tot
1,66 is. Elke liquidatie kwam door een uitschieter binnen één dag van +22% tot +73% boven de vorige
slotkoers, bijvoorbeeld:
- ALGO op 18-11-2021: +73%;
- XLM op 24-11-2020: +50%, de dag na een afbouw;
- XRP op 21-11-2020: +43%.

Dat is meer dan de 3–6σ waarop de regel bij de slotkoers stuurt.

**Volledige lijst:** alle geliquideerde episodes, met instap, liquidatiedag, P_entry, P_liq, high en
M/N0, zijn te reconstrueren uit `episodes_E4.csv` / `episodes_E5.csv` en de traces.

## 7. Beschrijvend: fundingregimes

Het regime is de cross-sectioneel gemiddelde 30-daagse funding van de leden, geannualiseerd, met één
dag vertraging. De grenzen staan vooraf vast. Aantal dagen: laag (< 5%) 517, midden (5–20%) 112, hoog
(> 20%) 285.

| | Laag: SR_dag / totaal | Midden: SR_dag / totaal | Hoog: SR_dag / totaal |
|---|---|---|---|
| E1 | 1,11 / +33,9% | −0,95 / −9,8% | 2,97 / +87,6% |
| E2 | 0,74 / +24,4% | 0,88 / +6,7% | 3,20 / +109,4% |
| E3 | 1,08 / +31,1% | −0,58 / −6,2% | 3,30 / +123,0% |
| E4 | 0,13 / +0,2% | 5,22 / +6,7% | 3,88 / +20,2% |
| E5 | 3,63 / +1,4% | 4,88 / +8,5% | 4,76 / +32,2% |

**Interpretatie:**
- Bij H-B komt vrijwel het hele rendement uit de dagen met hoge funding.
- In 2022, met overwegend lage funding, is het rendement van E4 en E5 ≈ 0 (+0,04% en +0,05%).
- Dat bevestigt de zorg uit de hypothese: het rendement hangt sterk af van de uitzonderlijke funding
  van 2020–21.

## 8. Gevoeligheidsanalyses (informatief; veranderen geen beslissing)

- **Gespreide reeks** voor de 5 dagen met verouderde waardering (E1–E3): de laagste Sharpe wijzigt
  hooguit 0,002 (E1 1,228, E2 1,520, E3 1,452). E4 en E5 hebben geen dagen met verouderde waardering.
- **Kosten ×2 en ×3:** zie §2.
  - H-A blijft boven 0,78 laagste Sharpe.
  - Bij kosten ×3 is de kostenpost van E1 77% van het bruto rendement. Kosten ×3 is alleen een
    robuustheidscel; eis 7 geldt voor de primaire configuratie.
- **DSR per hypothesefamilie in plaats van over alle 17 cellen.** Dit is niet geregistreerd en
  telt niet mee.
  - De geregistreerde variantie over alle 17 cellen (0,00242) mengt de H-A-cellen (dag-SR ≈ 0,05–0,09)
    met de H-B-cellen (≈ 0,13–0,19). Binnen H-A is de variantie 0,000154, binnen H-B 0,000416.
  - Met de familievariantie en n = 4.502 zou de DSR 0,83 / 0,89 / 0,92 / 0,92 / 0,99 zijn
    (E1 … E5).
  - Dit staat hier alleen om transparant te zijn over hoe gevoelig eis 5b is voor de geregistreerde
    keuze. Het protocol telt alle 17 cellen mee, en daarbij blijft het.
  - Ook mét een geslaagde eis 5b zou geen enkele kandidaat zijn toegelaten:
    - E1–E3 zakken op eis 6;
    - E4 zakt op eis 7;
    - E5 zakt op eis 6 en eis 7.

## 9. Afwijkingen, waarschuwingen en simulatorpunten

1. **Panelbron.**
   - **Probleem:** het opnieuw opbouwen van het panel bleef hangen op netwerkverzoeken voor
     funding-bestanden die niet in de lokale cache stonden (vermoedelijk 404's via de proxy).
   - **Oplossing:** `panels("development")` gebruikt nu de bestaande `runs/fase_d_panels.pkl`. Die
     is met dezelfde `_build_panels` en dezelfde einddatum (2023-01-01) gebouwd. Er is niets
     gedownload; `data_cache` heeft geen nieuwe bestanden.
   - **Controle:** het panel loopt van 2020-01-01 tot en met 2022-12-31 (166 perps).
   - **Funding-randgeval:** de laatste funding komt uit het maandbestand van januari 2023, maar
     alleen het event van 2023-01-01 00:00. Dat betaalt voor 31-12-2022 16:00–24:00 en wordt aan
     31-12-2022 toegerekend; latere events worden weggegooid. Er is dus geen validation-informatie
     gebruikt.
2. **Stressdagen.** De vaste lijst van fase D telt 110 development-stressdagen, vanaf 2020-01-08.
   Daarvan vallen er 90 in het evaluatievenster vanaf 2020-07-01; alleen die zijn gebruikt. De lijst
   is niet opnieuw gedefinieerd.
3. **Rapportage-uitbreiding vóór de run** (commit `b0dc397`): turnover, exposure, margin-traces,
   ruwe reeksen, nulverdelingen, de premietoets en fundingregimes. Dit zijn alleen diagnostische
   velden; de bestaande 464 tests slaagden ongewijzigd. Er is geen parameter of beslisregel gewijzigd.
4. **Seeds:** run 0…998 per trial, dus seeds 100.000 – 100.998, …, 500.000 – 500.998.
5. **Waarschuwingen uit de run:**
   - E1–E3 hebben elk 5 dagen met verouderde waardering (datagaten);
   - E4 heeft 22 en E5 9 liquidaties in de primaire configuratie;
   - alle H-B-cellen hebben 8 tot 22 liquidaties;
   - er zijn geen Lo-markeringen;
   - er zijn geen fouten of NaN's in de uitkomsten.
6. **Simulatorproblemen:** geen gevonden. De liquidaties zijn per geval nagelopen (§6).
7. **Modelbeperkingen, ongewijzigd volgens het protocol:**
   - E4 verplaatst geen spotwinst naar de margin;
   - de buffer van E5 reageert alleen op de dagslotkoers;
   - de liquidatie gebruikt de last-price-high, niet de mark price;
   - de exacte formule geldt binnen het isolated-margin model en is geen weergave van de Binance-engine.

## 10. Controle na afloop

- **Geen validation- of holdout-data geraadpleegd.**
  - Alle panels en reeksen eindigen op of vóór 2022-12-31.
  - Er bestaat geen `fase_e_panels_validation.pkl`, `fase_e_resultaten_val.json` of
    `fase_e_validation_ledger.json`.
  - `validation()` is niet aangeroepen.
- **De benchmark (alle 70)** komt uit `runs/ensemble/returns_development.csv` en is afgekapt tot de
  development-periode.
- **Ongewijzigd, bitgelijk (md5 vóór en na de run):** `forward/league.json` en alle bestanden in
  `candidates/`.
- **Geen wijzigingen sinds `ee87b44`** (git diff) in `crypto_ai/core`, `strategies`, `agents`,
  `execution`, `forward`, `candidates`, `config`, `league.py` (met `V2_FROZEN_DEFAULTS`) en
  `phase_d_sources.py`.
- **Register** (`experiments.jsonl`):
  - `fase-e-dev-20261129`: 17 trials, met de SHA-256 van `fase_e_resultaten_dev.json`;
  - `fase-e-dev-nulls-20261129`: 4.995 nulruns, met de SHA-256 van `fase_e_nulls_dev.json`;
  - het cumulatieve aantal trials is nu 4.502.

## Bestanden

- `research_log/fase_e_resultaten_dev.json`: alle uitkomsten, criteria, cellen, CI's, regimes en
  waarschuwingen.
- `research_log/fase_e_nulls_dev.json`: 5 × 999 nulwaarden met seeds.
- `research_log/fase_e_frozen.json`: k en c, op development bevroren.
- `research_log/fase_e_dev_raw/`:
  - `returns_daily.csv`: 5 primaire kandidaten + 17 cellen + alle 70;
  - `frame_E*.csv.gz`: dagframes;
  - `episodes_E4.csv` / `episodes_E5.csv`;
  - `margin_trace_E4.csv.gz` / `margin_trace_E5.csv.gz`;
  - `run.log`.

**Vervolg:** fase E stopt hier. Er is geen kandidaat voor validation, dus er komt geen validation-run.
Er zijn geen nieuwe strategieën aangemaakt.
