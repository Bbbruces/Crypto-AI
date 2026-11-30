# Forward-evaluatieprotocol: "BIN ensemble gediversifieerd (10)" (preregistratie 30-11-2026)

**Geregistreerd vóór de eerste forward-waarneming.** De lokale cache bevat geen enkele 4h-candle met
een opentijd na het startmoment (BTC, ETH en SOL, spot en futures: de laatste opentijd is
2026-11-28 20:00 UTC). Er is geen netwerk gebruikt. De forward test is niet bijgewerkt.

**Wijzigt niets** aan de bevroren kandidaat, de benchmark of hun registratie in `forward/league.json`.
`forward_registratie_ensemble.md` blijft geldig; dit protocol voegt alleen de evaluatiecriteria toe.

**Bestanden:**
- `research_log/forward_protocol_ensemble_div10.json`: de getallen, die door
  `crypto_ai/research/forward_eval.criteria_dict()` worden gegenereerd (de test eist gelijkheid);
- `crypto_ai/research/forward_eval.py`: pure statistiek. Het bestand valt buiten het codemanifest van
  de league, dus de code-hash van de kandidaat verandert niet (getest).

## 1. Object
| | |
|---|---|
| Kandidaat | BIN ensemble gediversifieerd (10); code-hash `c5aa5a7e…99ac3`, spec-hash `8e02e51a…c420` (moeten bij elke evaluatie ongewijzigd zijn, via `verify_entry`) |
| Benchmark (alleen secundair) | BIN alle 70 gelijk (spot), over dezelfde candles |
| Start | forward = 4h-bars met een opentijd **strikt na** 2026-11-28 20:00 UTC (zoals `standings`: `ret.index > registered_at`) |
| Rendementen | **netto** rendementen van de bevroren engine-run: fee 10 bps en slippage 5 bps per trade, spot long-only (geen funding of borrow). Per UTC-dag samengesteld uit de 4h-barrendementen tot één dagrendement |
| Startkapitaal | **$10.000** (spec `initial_cash`). Zie §8 |

## 2. Primaire hypothese en toets (één toets)

**H_FW:** de netto Sharpe van de kandidaat over de forward-periode is groter dan 0. Met een risicovrije
rente van 0 is dat gelijk aan: het verwachte netto dagrendement is groter dan 0.

**Toets:** eenzijdige z-toets met de HAC-standaardfout (Newey-West):
- z = gemiddelde(r_d) / SE_NW;
- Bartlett-kernel; lags L = ⌊4 · (T/100)^(2/9)⌋ (de automatische regel van Newey-West 1994): 5 bij
  T = 365 en 6 bij T = 730;
- referentieverdeling: standaardnormaal.

**Waarom HAC en niet de bestaande `sharpe_pvalue`:**
- `sharpe_pvalue` is een t-toets die onafhankelijke, gelijk verdeelde waarnemingen veronderstelt.
- Rendementen van een trendvolgend systeem met band-rebalancing hebben autocorrelatie (posities
  blijven dagen staan) en sterke heteroskedasticiteit (volatility clustering in crypto, en blootstelling
  die in de tijd varieert).
- Onder positieve autocorrelatie geeft de iid-toets een te kleine standaardfout, en dus te veel valse
  successen.
- De Newey-West-schatter is consistent onder beide verschijnselen.
- **Dagaggregatie** beperkt de afhankelijkheid tussen 4h-bars binnen een dag en de microstructuur-ruis.
  Met de automatische lagregel blijft de HAC-schatting stabiel bij T = 365–730.

**Sharpe (beschrijvend, en voor de economische classificatie):**
- SR = gemiddelde(r_d) / std(r_d, ddof = 1) × √365;
- crypto handelt elke dag, dus annualisatie met 365;
- risicovrije rente = 0, omdat kas in de simulatie (USDT) niets oplevert. Een rendement boven een
  dollarrente wordt alleen beschrijvend gerapporteerd.

**Ontbrekende candles:**
- De engine waardeert posities op de laatst bekende prijs en haalt een gemist rendement bij terugkeer in.
- Een dag zonder enige bar levert geen dagrendement op en wordt niet ingevuld.
- T is het aantal dagen met ten minste één bar.
- Het aandeel ontbrekende 4h-bars wordt per evaluatie gerapporteerd. Is het **meer dan 5%**, dan is
  die look **niet beslisbaar**.

## 3. Groepssequentieel schema (totale eenzijdige α = 0,05)

- **Spending-functie:** Lan-DeMets, van het O'Brien-Fleming-type:
  α*(t) = 2 − 2 Φ(z_{1−α/2} / √t), met α = 0,05 eenzijdig.
- **Informatiefractie:** t = dagen / 730.
- **Correctie van het eerdere voorstel:** het rapport na F1 noemde 0,02 na 12 maanden en 0,045 na
  24 maanden. Samen is dat 0,065, en dus te veel. Het correcte schema:

| Look | Dag | t | Bestede α | Kritieke z | Nominale p |
|---|---|---|---|---|---|
| Interim (alleen schade en futiliteit) | 182 | 0,25 | **0** (niet bindend) | – | – |
| 1: primaire evaluatie | 365 | 0,5 | 0,005575 | **c₁ = 2,538** | 0,00557 |
| 2: bevestigende evaluatie (de laatste look) | 730 | 1,0 | 0,044425 (incrementeel) | **c₂ = 1,6621** | 0,0482 |
| Totaal | | | **0,050000** | | |

- **Berekening:** c₂ lost P(Z₁ < c₁, Z₂ ≥ c₂ | H₀) = 0,05 − α*(0,5) op, met een correlatie van
  √0,5. Dat gebeurt met numerieke integratie, en is gecontroleerd met een Monte Carlo-simulatie van
  10⁷ trekkingen: een type-I-fout van 0,05006 ± 0,00007.
- **Wordt look 1 niet gehouden** (niet beslisbaar, §4), dan wordt er niets besteed en gebruikt look 2
  de volle α: c₂ = 1,6449. Valt een look op een ander aantal dagen, dan worden de grenzen herberekend
  voor de werkelijke informatiefractie (de Lan-DeMets-flexibiliteit), met dezelfde spending-functie.
- **Uitkomst per look:**
  - **Look 1:** z ≥ c₁ betekent "statistisch geslaagd". Anders: doorgaan.
  - **Look 2:** z ≥ c₂ betekent "statistisch geslaagd". Anders: "niet geslaagd".
- **Geen vroeg stoppen wegens succes:**
  - De forward test loopt na een succes op look 1 gewoon door tot 24 maanden.
  - Look 2 wordt dan als bevestiging gerapporteerd: de puntschatting en z. Dat verandert de
    α-gecontroleerde beslissing niet.
  - Het is wel een expliciete melding: "bevestigd" of "niet bevestigd".
- **Een negatief resultaat op look 1 is geen eindbeslissing.** Alleen de interim-regels kunnen de test
  beëindigen.

## 4. Minimale beslisbaarheid tegenover power

- **Beslisbaar (vereist voor elke formele look):**
  - ≥ 365 dagen aan forward-data;
  - ≥ 30 trades, dat wil zeggen fill-events van de venue na de start, geteld zoals in `engine_run`
    met een snapshot bij de start;
  - ≤ 5% ontbrekende bars.
- **Dat is een ondergrens, geen garantie voor power.** De power (iid-benadering, zonder HAC-inflatie):

| Werkelijke netto Sharpe | Succes op 12 maanden | Succes binnen 24 maanden | Eén look op 12 maanden (ter vergelijking) | Dagen nodig voor 80% power (één look) |
|---|---|---|---|---|
| 0,5 | 2% | 17% | 13% | ~9.000 |
| 1,0 | 6% | 41% | 26% | ~2.260 |
| 1,5 | 15% | 68% | 44% | ~1.000 |
| 2,0 | 30% | 88% | 64% | ~560 |

- **Conclusie:**
  - Het schema heeft pas bij een werkelijke Sharpe van ≥ 2 een behoorlijke power.
  - Een "niet geslaagd" na 24 maanden is daarom **zwak bewijs** tegen een bescheiden echte Sharpe.
    Zo wordt het ook gerapporteerd.
  - De minimale periode garandeert beslisbaarheid, geen power.

## 5. Interim na 6 maanden (dag 182): alleen schade en futiliteit

**Niet bindend, en zonder bestede α.** Het interim kan nooit tot een succesuitspraak leiden en kan geen
criterium, grens of hypothese aanpassen.

| Uitkomst | Voorwaarde |
|---|---|
| **Stop: schade** | de kandidaat heeft zijn eigen harde stop geraakt (`halt_drawdown` 0,25), **of** z₁₈₂ ≤ −2,326 (eenzijdig 1%-bewijs van een netto Sharpe < 0) |
| **Stop: futiliteit** | voorwaardelijke power < 10% |
| **Doorgaan** | in alle andere gevallen |

**Voorwaardelijke power** wordt berekend met de B-waardemethode:
- CP = 1 − Φ((c₂ − z₁₈₂·√t − θ(1 − t)) / √(1 − t)), met t = 182/730 en θ = 1,0 · √2;
- de vooraf vastgelegde ontwerpalternatief is een netto Sharpe van 1,0;
- de 12-maandenlook wordt genegeerd, dus dit is een ondergrens.
- Voorbeelden: z₁₈₂ = −1 → CP 0,10; 0 → 0,24; +1 → 0,45.

**Een stop** wordt vastgelegd met de reden. Daarna wordt de kandidaat niet meer formeel geëvalueerd;
de forward-data blijft wel beschrijvend gerapporteerd.

## 6. Drie aparte oordelen

Ze worden nooit samengevoegd tot één claim.

1. **Statistisch succes:** alleen volgens §2–§3, met α = 0,05 groepssequentieel.
2. **Economische relevantie** (een beschrijvende classificatie, vooraf vast). Relevant als:
   - de netto Sharpe (puntschatting) ≥ 0,5;
   - de netto CAGR > 0;
   - de max drawdown ≤ 25%.

   Dit is geen toets en kan het statistische oordeel niet veranderen.
3. **Uitvoerbaarheid op de venue:**
   - de bevroren simulatie (10 + 5 bps, Binance-prijzen) is **geen** bewijs van uitvoerbaarheid op
     de venue die we feitelijk gebruiken (spot op Solana via Jupiter);
   - het oordeel is "**niet beoordeeld**" totdat er een afzonderlijk goedgekeurde kostenstudie is (met
     read-only quotes);
   - wanneer die beschikbaar is: uitvoerbaar als de netto Sharpe > 0 en de kosten ≤ 50% van het
     bruto rendement, onder dat kostenscenario.

**Een claim "verhandelbaar"** vereist alle drie de oordelen.

## 7. Secundair, rapportage en discipline

- **Secundair (alleen beschrijvend, geen beslissing):** de kandidaat tegenover alle 70, op dezelfde
  dagen:
  - het verschil in Sharpe en in max drawdown;
  - het 95%-interval met een gepaarde moving-block-bootstrap (blokken van 21 dagen, 2.000 resamples,
    seed 20261130);
  - de correlatie.
- **Maandrapporten:** alleen beschrijvend. Ze bevatten:
  - de metrics van `league show` (werkelijk tegenover de vergelijkingsmaat, apart gelabeld);
  - het aantal trades;
  - het aandeel ontbrekende bars;
  - de verdeling over regimes;
  - `verify_entry`.

  Er staan geen z-waarden of p-waarden in buiten de vastgelegde momenten.
- **Geen wijzigingen** aan de kandidaat of de benchmark. Een hash-afwijking betekent: de evaluatie
  stoppen en onderzoeken. Data van daarna geldt alleen na herregistratie.
- **Geen herselectie** tussen de 19 deelnemers van de league. Alleen H_FW voor deze kandidaat is
  bevestigend.
- **Reproduceerbaarheid per evaluatie:**
  - de commit;
  - de hashes van de code, de spec, dit protocol en de JSON;
  - de dagrendementen (CSV met SHA-256);
  - z, T, L, de grenzen en de beslissing;
  - een registerregel (n_trials = 0; de forward-evaluatie zelf voegt geen trials toe).

## 8. Startkapitaal: $1.000 tegenover $10.000

- `config_snapshot.execution.initial_cash` is $1.000. Dat is de standaardwaarde uit `config.py`.
- De spec noemt $10.000.
- **Interpretatie, op basis van de code:**
  - `league.engine_run` bouwt de venue met `cap = spec["initial_cash"]` = **$10.000**
    (`SimSpotVenue(cap, …)`) en geeft die als `venue` aan de orchestrator door;
  - de orchestrator maakt wel een `PaperBroker` met $1.000, maar gebruikt die alleen als er geen venue
    is meegegeven (`self.venue = venue or BrokerVenue(...)`). Hier is die dus ongebruikt.
- **De forward-resultaten worden dus berekend met $10.000.** De $1.000 in de snapshot is een niet
  gebruikte standaardwaarde, geen inconsistentie in de berekening.
- De bevroren registratie is niet gewijzigd.
- Rendementen zijn vrijwel schaalonafhankelijk, omdat fee en slippage proportioneel zijn.
