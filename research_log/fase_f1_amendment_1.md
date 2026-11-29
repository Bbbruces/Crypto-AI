# Fase F1, amendement 1 (29-11-2026, vóór enige berekening op echte data)

**Wijzigt:** `research_log/fase_f1_protocol.md` (SHA-256
`c4904038829bce81cfa1cbe4ce52b559714fabf8c5c0321f3192c8e9078eea98`, register
`fase-f1-protocol-20261129`). Dat bestand blijft byte-voor-byte ongewijzigd; bij een verschil geldt dit
amendement.

**Aanleiding:** de methodologische audit van de nulhypotheses en het akkoord van de gebruiker op
amendement F1-1, met de definitieve keuzes A (M2 voor H2-E) en exhaustief (verschuivingsnul).

**Ongewijzigd:**
- de 30 configuraties (`fase_f1_configs.json`, SHA-256
  `c7a291c1134ef976311b8f84f94e1866ed5c47a899752d021a06e7e4bf98e378`);
- de 4 primaire toetsen en de Holm-correctie over die 4;
- alle feature- en signaaldefinities, en de controleregel van H2-E;
- de toetsgrootheden T, t en D;
- M1, M3, M4, M5 en M6;
- de trialnummers 11–14 en de placebonummers 21–23, met de seedformule 100.000 × nummer + run waar
  seeds nog worden gebruikt;
- H1-XS (de permutatie binnen de dag, met 999 runs).

Registratie met n_trials = 0.

## 1. H2-E: conditionele nul (vervangt de pseudo-gebeurtenisnul uit §6)

**Nulhypothese:** gegeven een ontladingsdag met dezelfde flowrichting zegt de crowding van daarvoor
niets over het rendement daarna.

**Pool per echte gebeurtenis (asset a, dag t, teken s).** Alle evaluatiedagen d van asset a die
voldoen aan:
- lid en verhandelbaar;
- rangepercentiel_d ≥ 0,90 en volumepercentiel_d ≥ 0,90;
- het teken van OFI_1,d gelijk aan dat van de gebeurtenis (s = +1: OFI < 0; s = −1: OFI > 0);
- een eindige C_{d−1};
- (niveau 1) hetzelfde BTC-regime, dus het label van d−1 gelijk aan dat van t−1.

**Eigenschappen van de pool:**
- De echte gebeurtenisdagen horen zelf in de pool (uitwisselbaarheid).
- De pool gebruikt alleen informatie die bij de sluiting van de dag bekend is: percentielen, OFI,
  crowding, regime en membership. Geen rendementen.
- Gebeurtenissen worden gesorteerd op (asset, datum); pools op datum.

**Terugvalschema (gebaseerd op features, niet op rendementen):**
1. de pool van niveau 1 (met regime-eis) als die ≥ 5 dagen heeft;
2. anders de pool van niveau 2 (zonder regime-eis) als die ≥ 5 dagen heeft;
3. anders wordt de gebeurtenis **uitgesloten van zowel de waargenomen T als de nul**.

De waargenomen T en de nul gebruiken exact dezelfde set geschikte gebeurtenissen.

**Trekking per run** (999 runs, seed = 100.000 × 13 + run, `numpy.random.default_rng`):
- Gebeurtenissen die dezelfde pool delen (sleutel asset, s, regime of "geen") krijgen dagen via één
  `rng.permutation` van die pool, dus **zonder teruglegging**.
- Alleen als een pool minder dagen heeft dan gebeurtenissen, worden de resterende gebeurtenissen met
  teruglegging getrokken (`rng.integers`).
- De pools worden doorlopen in de volgorde van de gesorteerde sleutel. Het teken s blijft behouden.
- De controledagen volgen de geregistreerde regel en T wordt exact zo berekend als voor de echte
  gebeurtenissen.

**Power en "niet beslisbaar" (vervangt §4.1 en de H2-E-kolom van §7).** De uitkomst is "niet
beslisbaar" als een van deze grenzen wordt overschreden:
- minder dan 100 geschikte gebeurtenissen (na uitsluiting);
- minder dan 15 assets;
- meer dan 20% van de gebeurtenissen uitgesloten;
- minder dan 100 gebeurtenissen met ten minste één controle, of minder dan 15 assets met controles
  (de oorspronkelijke eis, gehandhaafd).

**Rapportage per stap:**
- het aantal gebeurtenissen;
- de aantallen op niveau 1, op niveau 2 en uitgesloten, plus het aandeel uitgesloten;
- de poolgrootte per niveau (min, mediaan, max);
- de verhouding poolomvang / aantal gebeurtenissen per pool (min, mediaan);
- het aantal gebeurtenissen met en zonder controle.

## 2. H2-E: M2 vervalt (optie A)

- M2 is voor H2-E **geen toelatingscriterium** meer.
- De placebo (ontladingsdagen zonder crowding, |C_{t−1} − 0,5| < 0,30, s = −teken(OFI_1,t)) wordt
  uitsluitend **beschrijvend** gerapporteerd, met een eigen gematchte nul:
  - per placebo-gebeurtenis een pool van evaluatiedagen van hetzelfde asset, lid en verhandelbaar;
  - hetzelfde regime (t−1);
  - |Δrangepercentiel| ≤ 0,05 en |Δvolumepercentiel| ≤ 0,05;
  - geen crowding- of OFI-eis;
  - een pool van minder dan 5 dagen betekent dat de gebeurtenis uit zowel de placebo-T als de
    bijbehorende nul gaat.
- Per run en placebo-gebeurtenis wordt één dag getrokken (seed = 100.000 × 23 + run, 999 runs).
- De placebo-T, het aantal gebeurtenissen, een beschrijvende p-waarde en de volledige nulverdeling
  worden gerapporteerd.
- **De placebo kan de primaire beslissing niet veranderen.**

## 3. H1-TS en H2-R: exhaustieve gemeenschappelijke verschuiving (vervangt de verschuivingsnullen uit §6)

- **Per verschuiving:** één verschuivingsafstand k voor **alle** assets tegelijk. Daarmee blijven de
  afhankelijkheid tussen assets, de clustering van episodes, de autocorrelatie binnen elk asset en het
  ontbrekende-datapatroon van elke reeks intact.
- **Exhaustief:** alle toegestane verschuivingen k ∈ {21, …, T − 21} worden elk precies één keer
  uitgevoerd, met T het aantal evaluatiedagen. Er worden **geen willekeurige seeds** meer gebruikt;
  de 999 runs uit het protocol vervallen voor deze twee trials.
  - Er zijn K = T − 41 nulwaarden.
  - p = (1 + #(nul ≥ waargenomen)) / (1 + K). Bij H1-TS (tweezijdig) op de absolute waarde.
  - De minimaal bereikbare p is 1 / (1 + K).
- **H1-TS:** de signaalwaarden (primair en de placebo PL2) op evaluatiedagen worden circulair met k
  verschoven over de evaluatiedagen. Doelvariabelen, σ en hun geldigheidsmaskers blijven op hun plaats.
  Ontbrekende waarden schuiven mee met hun reeks. Dezelfde k geldt ook voor een asset met een
  ontbrekend datablok, zoals SOL vóór september 2020.
- **H2-R:** de crowdingwaarden C op evaluatiedagen worden voor alle assets met dezelfde k verschoven
  over de evaluatiedagen.
  - Warm-uprijen worden nooit verplaatst.
  - Net als in de waargenomen toetsgrootheid gebruikt de eerste evaluatiedag C_{t−1} van de laatste
    warm-updag. Dat is een feature volgens W-a, en die waarde zit niet in de verschoven data.
- **Rapportage:** K, alle k-waarden met hun nulwaarde (de volledige verdeling) en de minimaal
  bereikbare p.

## 4. Gevolgen

- **Configuraties, primaire aanwijzingen, Holm en trialtelling:** ongewijzigd. De 30 trials worden
  pas bij de run geteld.
- **Seeds:**
  - nog in gebruik: H1-XS (11, placebo 21) en H2-E (13; placebo 23, beschrijvend);
  - niet meer in gebruik: H1-TS (12, placebo 22) en H2-R (14), want die nullen zijn exhaustief en
    deterministisch.
- **Het aantal null-trials bij de run** wordt zo vastgelegd:
  - H1-XS: 999 + 999;
  - H2-E: 999 + 999 (de placebo beschrijvend);
  - H1-TS: 2 × K;
  - H2-R: K.
- **Code:** `crypto_ai/research/fase_f1.py`. Gewijzigde onderdelen:
  - `ts_shift_null`, `h2r_shift_null`, `common_shift` en `shift_range`;
  - `h2e_eligibility`, `h2e_conditional_null`, `pseudo_events` en `h2e_placebo_matched`;
  - de H2-E-tak van `evaluate_config`;
  - `evaluate_all` en `criteria`;
  - de registratiecontrole.

  `flow_data.py` is ongewijzigd. De nieuwe code-hash staat in de registerregel van dit amendement;
  `run_f1` weigert te starten als de huidige code-hash daar niet in staat.
- **Tests** (synthetisch), in `tests/test_fase_f1.py`:
  - **pools:** de selectievoorwaarden; de pools hangen niet af van rendementen; dezelfde geschiktheid
    voor T en de nul;
  - **trekking:** zonder teruglegging; het terugvalschema; de 20%-grens en de minimumaantallen;
    reproduceerbaarheid per seed;
  - **verschuiving:** dezelfde k voor alle assets, de correlatie tussen assets en het ontbrekende-
    datapatroon blijven behouden; geen warm-up in de verschoven data; alle k precies één keer; de
    exhaustieve p-waarde;
  - **registratie:** de hashes in de nieuwste registerregel.

## 5. Volgorde
1. Registratie van dit amendement (n_trials = 0). **Gebeurt nu.**
2. Wachten op het expliciete akkoord van de gebruiker voor de F1-run.
