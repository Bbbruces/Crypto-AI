# Protocol fase F1 "Flow & Positioning": mechanismetoets (DEFINITIEF, 29-11-2026, vóór enige berekening op echte data)

**Basis:**
- `independent_alpha_discovery.md` en `fase_f1_protocol_voorstel.md`;
- de besluiten van de gebruiker over H1 (tweezijdig), W-a, de zombieregel, de uitsluitingslijst,
  geen invulling van ontbrekende funding, en P4.

**Code:** `crypto_ai/research/fase_f1.py` en `crypto_ai/research/flow_data.py`. Hun SHA-256 staat in het
register. **Configuraties:** `research_log/fase_f1_configs.json` (door de code gegenereerd; de test
eist gelijkheid). Bij een verschil tussen tekst en code geldt deze tekst; een verschil is een fout die
alleen via een geregistreerd amendement vóór de run mag worden hersteld.

## 0. Grenzen
- **Uitsluitend de F1-mechanismetoets.** Geen P&L, backtest, F2, validation of holdout.
- **Leesvenster [2020-01-01, 2023-01-01).** De maanden vóór 2020-07 alleen als warm-up voor
  membership en rolling features.
- **Evaluatievenster [2020-07-01, 2023-01-01).** Elke toetsgrootheid, IC, gebeurtenis en bootstrap
  gebruikt alleen evaluatiedagen. Waarden buiten dat venster leveren een fout op (getest).
- **Geen archief geopend** van maand ≥ 2023-01 of < 2020-01 (`flow_data._read_month`).
- **Geen netwerk.**
- **Geen wijziging** aan alle 70, core, execution, de forward league of de kandidaten.
- **De run vereist een expliciet akkoord** (`run_f1(approved=True)`), een geregistreerde
  protocol- en confighash en een lege run-ledger. Er wordt één keer gedraaid.

## 1. Data, universum en regels
- **Bron:** Binance USD-M-perps en spot, daily klines (alle 11 velden), funding-events, via
  `flow_data` (offline, NaN bij ontbreken).
- **Symbolen:** elk perp-symbool met ten minste één daily-archief in het leesvenster. Dat wordt
  bepaald uit de bestandsnamen; er wordt niets geopend.
- **Uitsluitingslijst X** (vast): BTCDOM, DEFI, FOOTBALL, BLUEBIRD, DOTECO, BTCST. Die worden niet in
  het panel geladen.
- **Spot-koppeling:** perp `1000X` ↔ spot `XUSDT` × 1.000 (`1000000X` × 10⁶); anders `XUSDT`. Zonder
  spot is de basis NaN.
- **Verhandelbaar (zombieregel Z):** een prijs is aanwezig **en** het perp-volume is > 0. Een niet
  verhandelbare dag zet membership en alle features van dat instrument die dag uit.
- **Membership:** point-in-time top N (20/40/60), met de membershipregels van fase D/E
  (`universe_pit.membership`):
  - mediaan van het dagelijkse quote-volume over 30 dagen ≥ $5M, met één dag vertraging;
  - ≥ 60 dagen historie;
  - herweging op de 1e van de maand.

  Daarna **AND verhandelbaar**. Het wordt berekend over het leesvenster.
- **Funding:** de som van de events van een dag. Een event op T hoort bij dag floor(T − 1 ns). De dag
  telt alleen als de events samen 24 uur dekken, anders NaN.
  - Er wordt niets ingevuld (ICP, TLM en BNX blijven NaN).
  - 2022-12-31 is voor alle symbolen NaN, want het januari-archief wordt niet geopend.
  - Het NaN-aandeel wordt gerapporteerd (§6, D2).
- **BTC-regime:** trend = ln(C_t / C_{t−90}) van de daily close van BTCUSDT-perp. Bull > 0,25,
  bear < −0,25, anders zijwaarts; bekend bij de sluiting van t.

## 2. Gemeenschappelijke bouwstenen (alle causaal; de waarde op t gebruikt data tot en met de sluiting van t)

| Naam | Definitie |
|---|---|
| `all_tradable(n)` | verhandelbaar op elk van de dagen t−n+1 … t |
| OFI_L | Σ_{t−L+1..t}(2 · taker_buy_quote_volume − quote_volume) / Σ_{t−L+1..t} quote_volume. **Quote-weging:** dit is gelijk aan het met het quote-volume gewogen gemiddelde van de dagelijkse OFI's. NaN tenzij `all_tradable(L)` en de noemer > 0 |
| r_k | ln(C_t / C_{t−k}), NaN tenzij `all_tradable(k + 1)` |
| fund7 | het gemiddelde van de dagelijkse funding over t−6 … t (7 volledige dagen; één NaN maakt het NaN); t verhandelbaar |
| AV_L (abnormaal volume) | ln(Σ_{L dagen} qv / (L · mediaan(qv_{t−L−29 … t−L}))), met ≥ 20 dagen in de basis; `all_tradable(L)` |
| fwd_h (alleen **doelvariabele**) | ln(C_{t+h} / C_t), NaN tenzij verhandelbaar op t … t+h. Het panel eindigt op 2022-12-31, dus de laatste h dagen hebben geen doel |
| σ_t | standaardafwijking (ddof = 1) van r_1 over t−89 … t, met ≥ 60 waarnemingen |
| Rolling OLS (TS) | coëfficiënten op t uit [t−90, t−1], ≥ 60 geldige paren; residu = y_t − x_t'β |
| Percentiel uit het verleden | (#{verleden < x_t} + 0,5 · #{verleden = x_t}) / n, over t−90 … t−1, n ≥ 60 |
| z uit het verleden | x_t / std(x_{t−90 … t−1}), met ≥ 60 waarnemingen, ddof = 1 |

## 3. H1: order-flow-onbalans

**Mechanismen** (tweezijdige toets, besluit van de gebruiker):
- **latente vraag:** het residu-IC is > 0;
- **absorptie door geïnformeerd passief aanbod:** het residu-IC is < 0.

De richting wordt **niet** vooraf gekozen.

**Vastleggen van de richting:**
- Is H1 op development significant (M1–M6 gehaald), dan wordt het teken van de primaire
  toetsgrootheid bevroren en vóór F2 in het register gezet.
- F2 en validation toetsen daarna eenzijdig in die richting. Het teken omdraaien is daarna niet
  toegestaan.
- De nevenvoorspellingen (de persistentie van de residu-OFI; concentratie op dagen met veel volume en
  weinig koersbeweging) worden alleen beschrijvend gerapporteerd en hebben geen invloed op de
  beslissing of het teken.

**Belangrijk:** de residu-OFI is **niet** automatisch onafhankelijk van momentum of funding. Alleen
het gelijktijdige rendement over hetzelfde venster is eruit gehaald. Onafhankelijkheid wordt getoetst
met M3, op een vaste en reproduceerbare manier.

### 3.1 H1-XS (cross-sectioneel, PIT top N; primair top 40)
- **Primair signaal:** per dag t een OLS van OFI_L,i op [1, r_L,i] over de leden i waarvoor alle
  invoer eindig is.
  - Gelijk gewogen, met intercept, minimaal N = 10, anders NaN voor die dag.
  - Een ontbrekende waarde betekent dat het asset die dag wordt uitgesloten.
  - Het signaal is het residu e_i,t.
- **Orthogonaal signaal (M3):** per dag een OLS van e_i,t op [1, r_1, r_7, r_28, fund7], met dezelfde
  regels en minimaal N = 15. Het residu is het orthogonale signaal.
- **Placebo PL2 (volume zonder kant):** AV_L, per dag geresidualiseerd op [1, r_L] zoals het primaire
  signaal (N ≥ 10).
- **Toetsgrootheid:** de dagelijkse Spearman-IC tussen het signaal en fwd_h over de leden met beide
  eindig (N ≥ 10), op evaluatiedagen. T = de Newey-West t-waarde van het gemiddelde IC, met
  lags = max(10, h).
- **M3-steekproef:** het IC van het primaire en van het orthogonale signaal op **dezelfde** asset-dagen
  (beide eindig, N ≥ 15).

### 3.2 H1-TS (tijdreeks, BTC, ETH, SOL; gepoold)
- **Primair signaal per asset:** e_t = OFI_L,t − (a + b · r_L,t), met (a, b) uit een rolling OLS over
  [t−90, t−1]. Daarna z_t = e_t / std(e_{t−90 … t−1}).
- **Orthogonaal signaal (M3):** hetzelfde, maar dan rolling geregresseerd op
  [1, r_L, r_1, r_7, r_28, fund7], en daarna z-gescoord.
- **Placebo PL2:** AV_L, rolling geresidualiseerd op [1, r_L], daarna z-gescoord.
- **Toetsgrootheid:**
  - x_a,t = z_a,t · fwd_a,t,h / (σ_a,t √h);
  - m_t = het gemiddelde over de beschikbare assets;
  - T = de Newey-West t-waarde van het gemiddelde van m_t over de evaluatiedagen, met lags = max(10, h).
- **M3:** op de dagen waarop beide signalen eindig zijn.
- **Power (gerapporteerd, met een harde ondergrens):**
  - Er zijn maar 3 assets en die zijn sterk onderling gecorreleerd, dus het effectieve aantal is
    nauwelijks meer dan 1. Over ongeveer 914 dagen met overlappende horizonnen gaat het om naar
    schatting 300–450 effectief onafhankelijke waarnemingen.
  - De minimaal detecteerbare correlatie bij 80% power en een tweezijdige toets op 5% is dan ongeveer
    2,8 / √N_eff ≈ 0,13–0,16. Dat is een ontwerpaanname, niet uit data berekend.
  - **Een negatieve uitkomst is daarom zwak bewijs. Uit H1-TS worden geen sterke conclusies
    getrokken.**
  - Ondergrens: ≥ 100 tekenwissels van z in totaal over de 3 assets, anders "niet beslisbaar".

## 4. H2: crowded positionering en ontlading

- **Crowding C_t** (per asset), het gemiddelde van drie percentielen uit het verleden (90 dagen,
  n ≥ 60):
  - fund7_t;
  - basis_t = perp-close / (factor × spot-close) − 1;
  - OFI_7,t.

  Alle drie zijn vereist; geen spot betekent NaN, en dan valt het asset weg.
- **Ontladingsdag t:** het percentiel uit het verleden van range_t = (H_t − L_t) / C_{t−1} is ≥ 0,90
  **en** het percentiel van het quote-volume_t is ≥ 0,90. Het lid moet verhandelbaar zijn (op t en
  t−1 voor de range).

### 4.1 H2-E (gebeurtenisstudie, top 40; primair q = 0,80, h = 3)
- **Gebeurtenis (asset i, dag t):** de crowding wordt **vóór** de dag gemeten.
  - Long-crowded (s = +1): C_{t−1} ≥ q en OFI_1,t < 0.
  - Short-crowded (s = −1): C_{t−1} ≤ 1 − q en OFI_1,t > 0.
  - In beide gevallen moet t een ontladingsdag zijn. Een event op dag t telt alleen als het een
    evaluatiedag is.
- **Declustering:** per asset de eerste gebeurtenis houden en elke gebeurtenis binnen de volgende
  5 dagen laten vallen. Gebeurtenissen bestaan alleen op evaluatiedagen, dus een warm-updag kan geen
  gebeurtenis onderdrukken.
- **Controledagen** (vooraf vast; gekozen **zonder enige informatie over toekomstige rendementen**,
  alleen met informatie die bij de sluiting van de controledag bekend is):
  - zelfde asset, lid en verhandelbaar;
  - |C_{d−1} − 0,5| < 0,30, dus de crowding is niet extreem;
  - hetzelfde BTC-regime (het label van d−1 gelijk aan dat van t−1);
  - |rangepct_d − rangepct_t| ≤ 0,05 en |volpct_d − volpct_t| ≤ 0,05;
  - |d − t| > 10 dagen, en d ligt niet binnen 5 dagen van een echte gebeurtenis van dat asset;
  - maximaal 5 per gebeurtenis: de dichtstbijzijnde op √(Δrange² + Δvol²), bij gelijke afstand op de
    afstand in datum, en daarna de vroegste datum;
  - controledagen zijn uitsluitend evaluatiedagen (dus nooit warm-updagen), en hun fwd_h moet bestaan;
  - gebeurtenissen zonder controle vallen af; hun aantal wordt gerapporteerd.
- **Toetsgrootheid:** T = het gemiddelde over de gebeurtenissen met ≥ 1 controle van
  [s · fwd_h,t − gemiddelde_c(s · fwd_h,c)]. Eenzijdig: groter dan 0 (omkering na gedwongen ontlading).
- **Power (vooraf; een gebeurtenisfrequentie kan zonder data niet betrouwbaar worden geschat):**
  ≥ 100 gedeclusterde gebeurtenissen met controles **en** ≥ 15 verschillende assets. Anders "niet
  beslisbaar": dan volgt geen F2 en ook geen herhaling met andere drempels.

### 4.2 H2-R (risicobegrenzer, top 40; primair q = 0,80, h = 5)
- **z_f** = fwd_h / (σ_t √h); de neerwaartse waarde is min(z_f, 0)².
- **E** = lid-evaluatiedagen met C_{t−1} ≥ q die **geen** ontladingsdag zijn. Alleen long-crowding,
  omdat alle 70 overwegend long is.
- **N** = lid-evaluatiedagen met |C_{t−1} − 0,5| < 0,30.
- **D** = gemiddelde_E[min(z_f, 0)²] − gemiddelde_N[min(z_f, 0)²]. Eenzijdig: groter dan 0.
- **Power:** ≥ 300 dagen in E en ≥ 15 assets, anders "niet beslisbaar".

## 5. Configuraties (exact 30, waarvan 4 primair; ook afzonderlijk geregistreerd)

| Trial | Configuraties | Primair |
|---|---|---|
| H1-XS (11) | L ∈ {1, 3, 7} × h ∈ {1, 3, 5} op top 40 (9); daarnaast L3, h3 op top 20 en op top 60 (2) | `H1-XS\|L3\|h3\|top40` |
| H1-TS (9) | L ∈ {1, 3, 7} × h ∈ {1, 3, 5} | `H1-TS\|L3\|h3` |
| H2-E (6) | q ∈ {0,80, 0,90} × h ∈ {1, 3, 5}, top 40 | `H2-E\|q0.80\|h3\|top40` |
| H2-R (4) | q ∈ {0,80, 0,90} × h ∈ {3, 5}, top 40 | `H2-R\|q0.80\|h5\|top40` |

- **Families (DSR-variantie, later in F2):** H1 = 20 configuraties, H2 = 10. Er wordt niet gepoold
  over families.
- **Registratie:** de 30 configuraties gaan het register in met n_trials = 0 ("geregistreerd, niet
  gedraaid"). Bij de run worden de 30 als trials geteld, plus de nulruns als null-trials.
- **Robuustheidscellen** worden volledig gerapporteerd maar zijn geen toelatingseis.
- Na registratie wordt er **niets** toegevoegd, verwijderd of gewijzigd.

## 6. Nulruns, placebo's en multipliciteit

- **Seeds:** seed = 100.000 × trialnummer + run, met run = 0 … 998 en `numpy.random.default_rng`.
  - Primaire trials: H1-XS = 11, H1-TS = 12, H2-E = 13, H2-R = 14.
  - Placebo's: H1-XS = 21, H1-TS = 22, H2-E = 23.
  - De seeds zijn disjunct van die van fase E (getest).
- **999 nulruns per primaire trial:**

  | Trial | Nul |
  |---|---|
  | H1-XS | per evaluatiedag de signaalwaarden permuteren over de assets die die dag in het IC zitten (rang-equivalent); T opnieuw berekenen |
  | H1-TS | per run en asset (in de volgorde BTC, ETH, SOL) het signaal over de evaluatiedagen circulair verschuiven met k ∈ {21, …, T−21} (uniform); doelvariabelen blijven ongewijzigd |
  | H2-E | elke gebeurtenis wordt een pseudo-gebeurtenis op een willekeurige evaluatiedag van hetzelfde asset, met hetzelfde regime (label t−1), lid, met bekende percentielen, en niet binnen 5 dagen van een echte gebeurtenis. Het teken s blijft; de controles volgen dezelfde regel; T opnieuw berekenen |
  | H2-R | per run en asset de waarden van C **op evaluatiedagen** circulair verschuiven over de evaluatiedagen, met k ∈ {21, …, T−21}; warm-upwaarden komen nooit in het evaluatievenster; D opnieuw berekenen |

- **p-waarde:** (1 + #(nul ≥ waargenomen)) / 1.000. Tweezijdig (H1) op absolute waarden, eenzijdig
  (H2) op de waarde zelf.
- **Placebo's (999 runs, met hun eigen seeds en dezelfde nulmethode):**
  - H1-XS en H1-TS: PL2, het volume zonder kant (§3). Tweezijdig.
  - H2-E: ontladingsdagen **zonder** crowding (|C_{t−1} − 0,5| < 0,30), met s = −teken(OFI_1,t),
    dezelfde controleregel en dezelfde declustering. Eenzijdig.
  - H2-R: geen afzonderlijke placebo; de verschuivingsnul is de controle.
- **Deterministische pijplijncontroles** (geen toelatingseisen, wel tests): het IC van −signaal is
  gelijk aan −IC (exact); de truncatie-invariantie van elke feature; uitsluiting van de warm-up.
- **Holm-Bonferroni** over de **4 primaire** p-waarden, met α = 0,05.
- **Bootstrap** (M4): een moving-block-bootstrap op kalenderdagen van het evaluatievenster.
  - Blokken van 21 dagen, 2.000 resamples, seed 20261130.
  - Alle waarnemingen met een datum in een getrokken blok gaan mee, zodat de afhankelijkheid tussen
    assets op dezelfde dag behouden blijft.
  - Dit geeft een 90%-interval.

## 7. Toelatingscriteria F1 (per primaire trial; alle vereist om naar F2 te mogen)

| # | H1-XS / H1-TS | H2-E | H2-R |
|---|---|---|---|
| Power | – / ≥ 100 tekenwissels | ≥ 100 gebeurtenissen en ≥ 15 assets | ≥ 300 E-dagen en ≥ 15 assets |
| M1 | Holm-p < 0,05 (tweezijdig) | Holm-p < 0,05 (eenzijdig > 0) | Holm-p < 0,05 (eenzijdig > 0) |
| M2 | placebo PL2 p > 0,20 | placebo p > 0,20 | – |
| M3 | \|orthogonaal\| ≥ 0,5 · \|primair\| op dezelfde steekproef, met hetzelfde teken | – | – |
| M4 | – | ondergrens van het 90%-CI van de gebeurtenisverschillen > 0 | ondergrens van het 90%-CI > 0 |
| M5 (D2) | NaN-aandeel ≤ 5% per jaar van de member-dagen op evaluatiedagen voor taker-quote-volume (H1-XS: top 40; H1-TS: de verhandelbare dagen van BTC, ETH en SOL) | idem voor taker-quote-volume, funding en spot (top 40) | idem als H2-E |
| M6 | het teken van het gemiddelde per periode (2020H2, 2021, 2022) gelijk aan het totale teken in ≥ 2 van de 3 periodes, waaronder 2022 | gemiddeld verschil > 0 in ≥ 2 van de 3 periodes, waaronder 2022 | D > 0 in ≥ 2 van de 3 periodes, waaronder 2022 |

- **Uitkomst per primaire trial:**
  - "niet beslisbaar" als de power-ondergrens niet wordt gehaald;
  - "door naar F2" als alle criteria zijn gehaald;
  - anders "afgewezen".
- **Grenzen aan de uitkomst:**
  - Geen uitzonderingen achteraf.
  - Geen F2 zonder een afzonderlijk akkoord.
  - F2 gebruikt de criteria P1–P10 uit het voorstel, met P4 zoals besloten: max drawdown ≤ die van
    alle 70 + 0,5 procentpunt, en het 95%-CI van het Sharpe-verschil (gepaarde blokbootstrap, 21
    dagen, 2.000 resamples, seed 20261130) volledig boven 0.

## 8. Afwijkingen ten opzichte van `fase_f1_protocol_voorstel.md` (vóór registratie; met reden)

1. **H2-drempels.** In het voorstel stond een percentiel van 95 / 97,5 voor de afzonderlijke
   onderdelen. Hier: een crowding-score (gemiddelde van drie percentielen) van ≥ q, met
   q ∈ {0,80, 0,90}, en een ontladingsdag bij percentielen ≥ 0,90.
   - **Reden:** het gemiddelde van drie percentielen haalt extreme waarden veel zeldzamer dan elk
     onderdeel apart. Onder onafhankelijkheid geldt P(gemiddelde ≥ 0,95) ≈ 0,0006.
   - Met de oorspronkelijke drempels zou de power-ondergrens vrijwel zeker niet worden gehaald.
   - Deze keuze is gemaakt **zonder data**, alleen op basis van de verdelingsrekenkunde. Het aantal
     configuraties (6 + 4) blijft gelijk.
2. **Minimumaantal gebeurtenissen voor H2-E:** 100 gebeurtenissen met controles en ≥ 15 assets, in
   plaats van 300.
   - **Reden:** ongeveer 100 onafhankelijke gebeurtenissen geven ongeveer 80% power voor een effect van
     0,3 σ van het h-daagse rendement, en 300 is met realistische frequenties niet haalbaar.
   - Wordt het minimum niet gehaald, dan is de uitkomst "niet beslisbaar", zoals de gebruiker eist.
3. **De placebo "flow in de tijd verschoven" vervalt als criterium.**
   - **Reden:** onder het latente-vraagmechanisme is de residu-OFI persistent, dus een in de tijd
     verschoven signaal zou mechanisch hetzelfde teken tonen. Het zou H1 afwijzen juist wanneer H1
     waar is.
   - Lekcontrole gebeurt in plaats daarvan deterministisch: de truncatie-invariantie van elke feature
     en de uitsluiting van de warm-up, beide getest.
   - Het teken-omkeren is een exacte pijplijncontrole.
4. **H2-R** gebruikt alleen long-crowding: de overlay is bedoeld voor de overwegend long-gerichte
   alle 70. H2-R heeft geen afzonderlijke placebo.
5. **Leesvenster [2020-01-01, 2023-01-01)** volgens het besluit W-a, met een strikt evaluatievenster.

## 9. Volgorde
1. Registratie (dit document, de configuraties en de codehashes). **Gebeurt nu.**
2. Wachten op het expliciete akkoord van de gebruiker voor de F1-run.
3. De F1-run:
   - het panel;
   - de 30 configuraties;
   - de nulruns en placebo's van de 4 primaire trials;
   - Holm;
   - de criteria;
   - het rapport;
   - en de registratie van de 30 trials en de nulruns in het register.
4. Beoordeling door de gebruiker. F2 alleen na een afzonderlijk akkoord.
