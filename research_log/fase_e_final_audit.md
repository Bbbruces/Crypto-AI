# Fase E: definitieve audit van de development-run (29-11-2026, read-only)

**Reikwijdte:** inspectie van de bestaande code, git-historie, logs, het register, de resultaatbestanden
en de lokale ruwe datacache.

**Wat er niet is gedaan:**
- geen backtest, simulatie, nul- of strategierun, en geen development-, validation- of holdout-run;
- geen parameterwijziging;
- geen wijziging aan bestaande bestanden: dit document is het enige nieuwe bestand en
  `experiments.jsonl` is niet aangevuld.

**Gebruikte herberekeningen**, alleen in het geheugen:
- statistieken (Sharpe, DSR, p-waarden, Holm) op de **opgeslagen** reeksen;
- een **offline** reconstructie van het datapanel uit de bestaande cache, met het netwerk uitgeschakeld,
  om het panel te verifiëren.

## 1. Executive summary

- **De afwijzing van alle vijf kandidaten (E1–E5) blijft staan.**
  - Elke kandidaat zakt volgens de vooraf geregistreerde criteria op minstens twee eisen.
  - Alle resultaten zijn intern consistent en reproduceerbaar te herleiden:
    - de register-hashes kloppen;
    - de 17 configuraties en de 5 × 999 nulruns met de exacte seeds zijn aanwezig;
    - de p-waarden, Holm en DSR zijn uit de opgeslagen bestanden opnieuw berekend tot op
      machineprecisie.
- **DSR van E1:** de juiste waarde is **0,000690**. Er is geen inconsistentie voor E1. De waarde
  0,0019 is die van **E2** (zie §2).
- **Panel:** het fase-D-panel is aantoonbaar met de huidige `_build_panels`-code en dezelfde einddatum
  gebouwd. Een offline reconstructie uit de ruwe cache is **bitgelijk** voor alle 13 panelonderdelen.
- **Funding-event 2023-01-01 00:00:**
  - het event wordt correct aan 31-12-2022 toegerekend;
  - latere events zijn uitgesloten;
  - bevestigd voor alle 152 betrokken symbolen.
- **Codeversie:** de run draaide op commit `b0dc397`, met een schone working tree. Tussen `b0dc397` en
  `43dd753` zijn alleen bestanden in `research_log/` toegevoegd of gewijzigd: resultaten, ruwe
  uitvoer, rapport en register.
- **Nieuwe bevindingen** die niet in het development-rapport stonden:
  - **(a) Ontbrekende funding-bestanden:** voor 3 symbolen die lid van het universum waren (ICP, TLM,
    BNX) ontbreken maandbestanden in de cache, dus de funding is 0. Dat raakt 1,75–2,0% van de
    member-dagen van E1–E3. Of Binance die bestanden echt niet publiceert, kan niet worden aangetoond
    (§3.5): **onzekerheid**.
  - **(b) Attributie bij E4/E5:** `gross_return_sum` mist het liquidatieresultaat. Bij E1–E3 is de
    "bruto" som de prijs-P&L zonder funding. Daardoor zijn de kolommen "bruto P&L" en "waarvan
    funding" in tabel 1 van het rapport onjuist gelabeld. Rendementen, Sharpe-waarden en beslissingen
    veranderen hierdoor niet (§5).
  - **(c) Regimefunctie:** `regimes_daily()` leest BTC-koersen tot 2024-06-30 in, dus ook
    validation-data. Alle gebruikte development-labels zijn bitgelijk aan een berekening met data
    afgekapt op 2023-01-01, zodat er geen invloed op de uitkomsten is. Formeel zijn validation-koersen
    wel **ingelezen** (§6).
  - **(d) Positieomvang bij E5:** de omvang volgt een interpretatie van het protocol die niet eerder
    expliciet is gedocumenteerd (§5.4).
- **Oordeel:** fase E kan worden gearchiveerd met als besluit **"alle vijf afgewezen op
  development"**, met de onzekerheden in §8 vastgelegd. Geen van de bevindingen kan een kandidaat
  volgens de geregistreerde methodologie laten slagen: eis 5b faalt voor alle vijf ruim, en die eis
  steunt niet op de betwiste attributievelden. Onzekerheid (a) is formeel alleen op te heffen met
  een gecorrigeerde datarun, waarvoor aparte toestemming nodig is.

## 2. DSR-inconsistentie E1

| Bron | E1 | E2 | E3 | E4 | E5 |
|---|---|---|---|---|---|
| `fase_e_resultaten_dev.json` → `trials.*.dsr` | **0,000690144** | 0,001921079 | 0,001629018 | 0,184260 | 0,367472 |
| Opnieuw berekend met `stats.deflated_sharpe` op `returns_daily.csv` (n = 4.502, celvariantie 0,0024189493) | 0,000690144 | 0,001921079 | 0,001629018 | 0,184260 | 0,367472 |
| Opnieuw berekend op de cel "kosten ×1" (en mm 2,5% bij E4/E5) | 0,000690144 | 0,001921079 | 0,001629018 | 0,184260 | 0,367472 |
| Rapport, tabel 3 (regel 104), eis 5b | 0,0007 | 0,0019 | 0,0016 | 0,184 | 0,367 |

**Celvariantie:** opnieuw berekend over de 17 reeksen geeft 0,0024189493097136. In de JSON staat
0,0024189493097139, een verschil van 3·10⁻¹⁶.

**Primaire kandidaat en celreeks:** de primaire reeks van elke kandidaat is bitgelijk aan de reeks van
zijn cel "kosten ×1" (en mm 2,5% bij E4/E5). Er bestaat dus geen tweede berekening voor de primaire
configuratie.

**Rapportagevariant:** de enige andere DSR-variant in het rapport staat in §8, als niet-geregistreerde
gevoeligheid met de variantie per hypothesefamilie. Die geeft voor E1 **0,8254**, niet 0,0019.

**Waar 0,0019 vandaan komt:**
- In tabel 3, de rij "5b. DSR > 0,5", staan de kolommen E1 / E2 / E3 / E4 / E5 als 0,0007 / 0,0019 /
  0,0016 / 0,184 / 0,367. De waarde 0,0019 hoort bij **E2**.
- §4 van het rapport noemt geen DSR per kandidaat. Er staat alleen dat alle DSR's < 0,5 zijn.
- De samenvatting van het rapport, tabel 3 en het eerdere chatverslag geven voor E1 allemaal 0,0007.
- **Een inconsistentie in de bestanden is niet gevonden.** Vermoedelijk is de kolom van E2 gelezen
  als die van E1.

**Definitieve DSR van E1: 0,000690** (afgerond 0,0007). Dit volgt de geregistreerde methode:
- het cumulatieve aantal trials uit het register (4.485) plus 17;
- de Sharpe-variantie over alle 17 configuraties.

E1 zakt hiermee op eis 5b.

**Technische opmerking:** `sharpe_var_cells` gebruikt `pandas.std` (ddof = 1), terwijl
`deflated_sharpe` intern `numpy.std` (ddof = 0) gebruikt. Dit is ongewijzigd en goedgekeurd, en het
effect is verwaarloosbaar.

## 3. Datapanel en funding-event

### 3.1 Bouwcode
- **`runs/fase_d_panels.pkl`** (SHA-256 `85436f51…735e2a`) is gemaakt op 2026-11-29 11:50:10. Dat is
  vóór commit `2b9212d` (11:56:37), die de datacode van fase D wijzigde. Die code stond op dat moment
  dus nog niet als commit vast.
- **Bewijs dat het panel met de definitieve code is gebouwd:**
  - `p["ret"]` is bitgelijk aan `catchup_returns(close)` uit `2b9212d` en niet aan de oudere
    `pct_change` uit `b3fc8b5`;
  - `_build_panels` is identiek in `2b9212d` en HEAD (md5 van de functietekst `30404e27…`);
  - `phase_d_sources.py`, `universe_pit.py`, `fase_d_study.py` en `crypto_ai/data/` zijn sinds
    `2b9212d` niet meer gewijzigd.
- **Offline reconstructie** met de huidige code, alleen uit de lokale cache en met het netwerk
  geblokkeerd:
  - **bitgelijk** voor close, high, quote_volume, funding, ret, members, adv, sigma, spot_close en
    spot_adv (1.096 × 166);
  - members_20, members_40 en members_60 opnieuw berekend met `PITConfig(top_n=N, $5M, 30 dagen,
    60 dagen historie)`: **bitgelijk**.

### 3.2 Overeenstemming met het protocol
- **Universum:** point-in-time Binance-perps, ≥ 60 dagen historie, mediaan dagvolume over 30 dagen
  ≥ $5M (vertraagd), maandelijkse top N.
  - De samenstelling verandert alleen op de 1e van de maand, plus op dagen zonder prijs, zoals het
    datagat van 26–28 februari 2022.
  - `members` (gebruikt door E4/E5) is gelijk aan `members_40`.
- **Parameters,** gecontroleerd in de code bij `b0dc397`:
  - herbalancering elke 7 dagen, vol-target 20% over 60 dagen, maximaal 2,0× bruto;
  - `CostModel` 5 / 10 / 2 bps, impact k = 1, cap 2% ADV;
  - mm 2,5% / 5%, liquidatiefee 1%, slippage 50 bps, maximaal 10 posities;
  - buffer 3σ / 6σ alleen voor E5;
  - `liq_formula = "exact"`.

### 3.3 Periode
- Alle panelonderdelen lopen van 2020-01-01 tot en met 2022-12-31. De eerste zes maanden dienen
  alleen als aanloop voor rolling-schattingen; het evaluatievenster begint op 2020-07-01.
- De ingelezen spotdata eindigen op 2022-12-31.
- De rendementsreeksen van de run lopen van 2020-07-01 tot en met 2022-12-31 (914 dagen) en bevatten
  geen NaN.

### 3.4 Fase D tegenover fase E
- `fase_e_panels_development.pkl` (SHA-256 `60ee1b6f…d135`) bevat de 10 onderdelen van het fase-D-panel
  **bitgelijk**, plus members_20, members_40 en members_60.
- Er zijn geen andere verschillen.

### 3.5 Bestanden die niet in de cache staan (nieuwe bevinding)
De offline reconstructie vraagt 327 bestanden op die niet in de cache staan: 134 met klines en 193 met
funding, verdeeld over 17 symbolen. Precies die bestanden hebben de netwerkverzoeken veroorzaakt
waarop de herbouw eerder bleef hangen. Ze ontbraken ook in fase D, want het panel is bitgelijk.

- **Klines** (bijv. LUNA en ANC vanaf 2022-06, BTT, BZRX, KEEP, NU, LEND, DOTECO, YFII, AKRO, DODO):
  dit zijn maanden na de delisting.
  - Volgens de opgeslagen S3-listing heeft het symbool daarna geen maanden meer.
  - Het ontbreken is dus verklaarbaar en past bij de delisting-regel.
- **Funding terwijl het symbool wel prijzen heeft:**
  - ICP: 2021-05 t/m 2022-08 (478 dagen met prijs zonder funding);
  - TLM: vanaf 2021-07 (534 dagen);
  - BNX: vanaf 2022-04 (270 dagen);
  - daarnaast BTCST 2022-01 en QTUM 2020-02, maar die waren in die maanden geen lid of vallen buiten
    het venster.
  - In deze dagen is de funding als 0 ingevuld.
  - **Getroffen member-dagen:**

    | Universum | Member-dagen met funding = 0 | Waarvan door deze gaten |
    |---|---|---|
    | top 20 | 2,02% | ICP 122 |
    | top 40 | 1,75% | ICP 304, TLM 62 |
    | top 60 | 1,83% | ICP 334, TLM 273, BNX 60 |

  - E4 en E5 hebben deze symbolen nooit verhandeld.
  - **Onzekerheid:** zonder netwerkcontrole kan niet worden aangetoond of Binance deze bestanden echt
    niet publiceert of dat ze bij het ophalen in fase D ontbraken. Het effect op E1–E3 is onbekend van
    teken: een score van 0 komt in een positief fundingregime eerder in het long-kwintiel terecht.

### 3.6 Funding-event van 2023-01-01 00:00
- **Economische periode:** een Binance-fundingafrekening op tijdstip T verrekent het fundinginterval
  dat op T eindigt. Bij het 8-uursinterval, dat geldt voor alle 152 symbolen rond deze datum, is dat
  31-12-2022 16:00–24:00 UTC.
- **Toerekening:** de code rekent een event op T toe aan dag `floor(T − 1 ns)`, dus aan 31-12-2022.
  `funding()` filtert op `≤ end` (2023-01-01 00:00), en het panel heeft geen index na 2022-12-31.
- **Controle op de ruwe zip-bestanden** (152 symbolen met een januaribestand en een paneelkolom):
  - het event van 00:00 is bij alle 152 aanwezig;
  - de panelwaarde van 31-12-2022 is bij alle 152 gelijk aan de som van de events in
    (31-12 00:00, 1-1 00:00];
  - met het 00:00-event weggelaten klopt die gelijkheid bij **geen enkel** symbool;
  - met de latere events van 1 januari erbij klopt die alleen bij 1 symbool, waar die events per
    saldo 0 zijn.
  - **Latere events zijn dus aantoonbaar niet meegenomen.**
- **Beschikbaarheid op het beslismoment:** de dagbar van 31-12 sluit om 2023-01-01 00:00. Het
  00:00-tarief wordt op hetzelfde moment afgerekend en vastgesteld. Een beslissing bij de slotkoers
  gebruikt dit tarief daardoor gelijktijdig, zonder latentie.
  - Dit is de algemene conventie voor alle dagen in fase D en E, niet een bijzonderheid van deze
    datum.
  - **Onzekerheid (klein):** dit veronderstelt dat het definitieve tarief op het afrekenmoment
    bekend is. Binance toont vooraf alleen een voorspeld tarief.

## 4. Commit- en codeversie

| Commit (volledig) | Tijd (UTC) | Inhoud |
|---|---|---|
| `ee87b446eaf003b2cbc365e68630c863a32aadbd` | 13:56:38 | laatste commit vóór fase E |
| `5991887…` | 14:18:04 | amendement 1 |
| `b0dc397b6f4be0e9dc6f5bdd7b120d7258cf0c11` (tree `3bc777cf…`) | 14:36:37 | rapportage-uitbreiding; **code van de run** |
| `43dd753357ab6af5c30646147f537be05cbdadfb` | 14:45:37 | resultaten, ruwe uitvoer, rapport, register |

- **De run draaide op `b0dc397`.**
  - De run is na de commit van 14:36:37 gestart; de resultaatbestanden zijn geschreven om
    14:41:57–14:42:10.
  - Direct na de run toonde `git status` alleen `experiments.jsonl` als gewijzigd en drie nieuwe
    resultaatbestanden. De working tree was dus schoon.
- **Codehashes (SHA-256):** identiek in `b0dc397` en in de huidige werkmap.

  | Bestand | SHA-256 |
  |---|---|
  | fase_e_study.py | `ed1e6c98…f693` |
  | carry_e.py | `279fa03b…05a0` |
  | stats_e.py | `e8da48ce…721c` |
  | xs_ls.py | `87676e60…ea1f` |
  | costs.py | `1850b229…6dd7` |
  | stats.py | `002b422a…d6c8` |
  | fase_d_study.py | `b2ca1b54…3382` |
  | phase_d_sources.py | `c7b9f838…7346` |
  | universe_pit.py | `028c0413…ab2` |
  | registry.py | `4b81cc81…9608` |

- **`b0dc397` → `43dd753`:** 16 bestanden, allemaal in `research_log/`:
  - `experiments.jsonl`: +2 regels;
  - `fase_e_dev_raw/*`;
  - `fase_e_frozen.json`, `fase_e_nulls_dev.json`, `fase_e_resultaten_dev.json` en
    `fase_e_rapport_dev.md`.

  Er is geen code gewijzigd.
- **`5991887` → `b0dc397`** (de enige codewijziging tussen het goedgekeurde amendement en de run):
  - nieuwe diagnostische velden: turnover, exposure en de margin-trace, die alleen naar `rec` worden
    geschreven en niet naar rendement of equity;
  - rapportage-uitvoer: nulverdelingen, ruwe bestanden en fundingregimes;
  - de bron van het panel (§3.1);
  - de tekst van de registernotities.

  Verwijderde regels zijn alleen vervangen door uitgebreide versies. Berekeningslogica, parameters,
  seeds, `CELLS`, `N_NULL`, `evaluate`-criteria en drempels zijn niet gewijzigd. De volledige
  testsuite (464 tests) slaagde vóór de run.
- **Reproduceerbaarheid zonder nieuwe run:**
  - De berekening is deterministisch: vaste seeds, en `ProcessPoolExecutor.map` behoudt de volgorde.
  - De omgeving was Python 3.13.18, numpy 2.5.3 en pandas 3.0.5.
  - De inputs zijn eenduidig vastgelegd: de pkl-hashes hierboven, `runs/ensemble/returns_development.csv`
    (SHA-256 `ede61ee9…f0c`), `fase_d_stress_days.json` (`391d2bf5…6c5`), `listing_futures.json`
    (`5929fc5d…1c3`) en `listing_spot.json` (`8389f5ca…7b3`).
  - Binnen de run is de primaire reeks bitgelijk aan de bijbehorende cel, die afzonderlijk is
    berekend.
  - **Beperking:** `runs/` en `data_cache/` staan in `.gitignore`. Het panel en de ruwe cache zitten
    dus niet in git of in de Drive-bundle. Reproduceren kan alleen in deze container of met een nieuwe
    download, met de onzekerheid uit §3.5. De benchmarkreeks is wel bitgelijk gearchiveerd, als
    kolom `alle70` in `returns_daily.csv`.

## 5. Resultaten en register

### 5.1 Register (`experiments.jsonl`)

| Run | n_trials | Null | Opmerking |
|---|---|---|---|
| `fase-e-protocol-final-20261129` | 0 | – | protocol |
| `fase-e-amendement-1-20261129` | 0 | – | amendement |
| `fase-e-dev-20261129` (14:42:09) | 17 | false | |
| `fase-e-dev-nulls-20261129` | 4.995 | true | |

- Het cumulatieve aantal niet-null trials vóór de dev-registratie is **4.485**, en nu **4.502**.
  Dat is consistent met de n = 4.502 in de DSR.

**Hashes (SHA-256)**, die in het register kloppen met de huidige bestanden:

| Bestand | SHA-256 |
|---|---|
| fase_e_protocol.md | `8cb3daf24e16fb9ad0f8757019aca85f2cf0bb72383bf748d2e9e75529c334d3` |
| fase_e_amendement_1.md | `b681fb08a572098e764cb4f003a4fb0f5022959d5eb2e3c9717f1abf74457604` |
| protocol + amendement (gecombineerd) | `0275c6829f19438419bca447de31ef3ae3c1371545d67d98258e06017012d886` |
| fase_e_resultaten_dev.json | `7cdb388c905515382fb43290bcfd8a559afb754939a97ce5754e777e9b7d7c6a` ✔ |
| fase_e_nulls_dev.json | `e07bdb108266a76111de7597bf8e3d1357c2b203474274f46bed0a2257ca9715` ✔ |
| fase_e_frozen.json | `1f223201d084fc95994c88c2cdafc9257e144ff10e215170345c3e6fdf756813` |
| fase_e_rapport_dev.md | `977173cd02a27dee9c57281b956c1af0df5691a6ce25125c7b388aab870f40e1` |
| episodes_E4.csv | `fb7c65c525a913ebbf4f538b48d4d102094edb64048014cdcb314f60a61a85c4` |
| episodes_E5.csv | `6b98c03c63150c82aa7e63ff4746045e426fe9ab0721a94987464e8d175407de` |
| frame_E1.csv.gz | `3d7c8186fdd3eea0890061f121bec9387c26a42c4768b8969e8f62de020511f1` |
| frame_E2.csv.gz | `b303fa2c869ac8dcd5af33ee213fd18bcbe5c889f2e536c7d04c9b7074768dc6` |
| frame_E3.csv.gz | `7015603b630287f07347d6394aca6bc7c678e224f183835d7006e3ff404ba3d3` |
| frame_E4.csv.gz | `b94d0c2a3b2c0a10f02fff0f5ff22bb24be7febee6b0ffd274b8ef832b51abc7` |
| frame_E5.csv.gz | `b7726fc8c9ba7f42a917dd839290d1709c9ec0c627deff158be47222e219b306` |
| margin_trace_E4.csv.gz | `943103eab127563a790201dd3de188f7b5d2b8bee116ac7bc646896c23def045` |
| margin_trace_E5.csv.gz | `728bf1ee7ff547326ee5ef39972bc830935f454105732f977193a3bc68a8bf40` |
| returns_daily.csv | `23b979be65d6eae67fc3e7b697d502188487b8adbd41d6cf822c337919057645` |
| run.log | `b89fbbefd0f47858158795ec486cc4c0ada8525ea00a06aa3344786300eefbc3` |

### 5.2 Configuraties, nulruns en seeds
- **17 cellen:** E1, E2 en E3 × kosten 1 / 2 / 3 (9 cellen), en E4 en E5 × kosten 1 / 2 × mm 2,5% / 5%
  (8 cellen). Precies volgens het protocol.
- **Nulruns:** 999 waarden per kandidaat, zonder NaN.
  - De seeds zijn exact `100000·k + 0…998`, voor k = 1…5.
  - De waargenomen laagste Sharpe is gelijk aan de herberekening uit de CSV.
- **p-waarden, opnieuw berekend:**

  | | Aantal nulruns ≥ waargenomen | p |
  |---|---|---|
  | E1 | 0 | 0,001 |
  | E2 | 2 | 0,003 |
  | E3 | 0 | 0,001 |
  | E4 | 1 | 0,002 |
  | E5 | 1 | 0,002 |

- **Holm:** de herberekening is identiek aan de JSON.

### 5.3 Consistentie tussen JSON, CSV en rapport
- **Sharpe-waarden:** dag, week en Lo voor de 5 kandidaten en de 17 cellen, herberekend uit
  `returns_daily.csv`; het maximale verschil met de JSON is 1,4·10⁻¹³.
- **Dagframes:** `frame_E*.ret` is gelijk aan `returns_daily`.
- **Liquidaties:** in de frames, `episodes_*.csv` en de JSON hebben E4 er 22 en E5 er 9.
- **De sommen sluiten aan:** voor E1–E3 is Σ ret = prijs + funding + delisting + kosten (bijv. E1:
  0,8932 = 0,6569 + 0,4266 − 0,0127 − 0,1777).
- **Inconsistentie (b): attributie in het rapport.**
  - Bij E1–E3 is `gross_return_sum` de prijs-P&L **zonder** funding. Tabel 1 van het rapport zegt
    "Bruto P&L 0,657 / waarvan funding 0,427"; dat moet zijn "prijs-P&L 0,657, plus funding 0,427".
  - Bij E4/E5 telt `gross_return_sum` (= funding + basis) het liquidatieresultaat **niet** mee. Dat is
    het verlies op de perp-poot, de fee en de slippage op de liquidatiedag, plus de ongehedgede
    spotdag:

    | | Totaal P&L | Funding + basis + kosten | Niet-geattribueerd | Waarvan op liquidatiedagen | Waarvan de dag erna |
    |---|---|---|---|---|---|
    | E4 | 0,2844 | 0,7104 | −0,426 | −0,413 | −0,013 |
    | E5 | 0,4536 | 0,6642 | −0,211 | −0,241 | +0,031 |

    Bedragen in eenheden van het startkapitaal. "Bruto 0,738" (E4) en "0,696" (E5) in het rapport
    overschatten de bruto P&L dus.
  - **Gevolg voor eis 7 (kosten ≤ 50% van bruto):**

    | | Kosten / bruto zoals geïmplementeerd | Met gecorrigeerde bruto |
    |---|---|---|
    | E1 | 27% | 16% |
    | E2 | 17% | 12% |
    | E3 | 23% | 15% |
    | E4 | 4% | 9% |
    | E5 | 5% | 7% |

    Bij E1–E3 telt de gecorrigeerde bruto de funding mee; bij E4/E5 is het de P&L vóór kosten. In
    alle gevallen geldt **ruim ≤ 50%**, dus de beslissing verandert niet. De rendementen en
    Sharpe-waarden zelf zijn correct: dit is uitsluitend een attributie- en labelkwestie.
  - **Ook in het rapport:** de zin in §6 over E4 ("Daarom blijft het rendement netto positief…") is
    onvolledig. Het liquidatieverlies van −0,41 is substantieel en wordt gecompenseerd door de
    eerder opgebouwde spotwinst en de funding.

### 5.4 Interpretatie van de positieomvang bij E5 (inconsistentie (d))
- **Protocol:** E4 heeft "spot-notional = perp-notional = slot / 2; perp-margin = notional". Voor E5
  staat er: "als E4, maar perp-margin = notional / 2".
- **Code** (zoals T7 en `carry_v2`): n = slot / (1 + 1/hefboom), dus bij E5 is de notional
  slot / 1,5 en de margin slot / 3. Het slot wordt volledig ingezet.
- **Letterlijke lezing:** notional slot / 2, margin slot / 4, met een kwart van het slot ongebruikt.
- **Effect:**
  - de posities van E5 zijn ongeveer 1,33× zo groot; CAGR en volatiliteit schalen mee;
  - de verhouding M/N0 is in beide gevallen 0,5, en de buffer- en liquidatielogica hangt alleen van
    verhoudingen af. Daardoor is het aantal liquidaties gelijk;
  - eis 6 normaliseert met k naar 25% van de vol en is dus vrijwel schaalonafhankelijk.
- **Beslissing:** de afwijzing van E5 op eis 7 en 5b hangt hier niet van af.
- Deze interpretatie was in de goedgekeurde code aanwezig, maar is in het protocol niet expliciet
  vastgelegd. Ze is hier gedocumenteerd.

### 5.5 Afwijzing per kandidaat
- `passed` is voor elke kandidaat gelijk aan `all(criteria)`.
- **Gefaalde criteria (JSON):**

  | Kandidaat | Gefaalde criteria |
  |---|---|
  | E1 | 5_null_dsr, 6_overlay_25 |
  | E2 | 5_null_dsr, 6_overlay_25 |
  | E3 | 5_null_dsr, 6_overlay_25 |
  | E4 | 5_null_dsr, 7_executable_proxy |
  | E5 | 5_null_dsr, 6_overlay_25, 7_executable_proxy |

- Eis 5 faalt bij alle vijf op de DSR; het Holm-deel slaagt.
- Eis 7 faalt bij E4 en E5 op het aantal liquidaties en de liquidatieafstand, niet op de
  kostenverhouding. De attributiekwestie uit §5.3 raakt deze afwijzing dus niet.

## 6. Geen validation- of holdout-data

**Aangetoond:**
- `validation()` is niet aangeroepen. Er bestaan geen `fase_e_validation_ledger.json`,
  `fase_e_resultaten_val.json` of `fase_e_panels_validation.pkl`.
- `system_returns("development")` leest alleen `returns_development.csv`, die eindigt op
  2022-12-31 20:00. De gearchiveerde reeks `alle70` is daaraan bitgelijk (914 dagen).
- Alle panels eindigen op of vóór 2022-12-31. `data_cache` heeft geen bestanden van na het
  amendement, dus er is niets gedownload.
- `forward/league.json` en `candidates/*.json` zijn md5-gelijk aan de staat vóór de run.
- In `crypto_ai/core`, `strategies`, `agents`, `execution`, `forward`, `candidates`, `config`,
  `league.py` (met `V2_FROZEN_DEFAULTS`) en `phase_d_sources.py` zit geen wijziging sinds `ee87b44`.

**Inconsistentie (c): de regimefunctie.**
- `evaluate` (eis 3) roept het ongewijzigde fase-D-hulpmiddel `regimes_daily()` aan. Dat leest de
  4-uurs BTC-data tot de holdoutgrens in, tot en met 2024-06-30 20:00, dus ook de validation-periode.
- De labels zijn een terugkijkende 90-dagentrend en worden met één dag vertraging naar de
  development-index gezet.
- **Controle:** de labels voor alle development-dagen zijn **bitgelijk** aan een berekening met BTC-data
  die op 2023-01-01 is afgekapt (sideways 365, bull 286, bear 263 dagen).
- Validation-koersen zijn dus in het geheugen ingelezen, maar hebben aantoonbaar geen invloed op enig
  development-resultaat.
- Ook `fase_d_stress_days.json` bevat de lijst met validation-stressdagen (alleen datums). Die wordt
  meegeladen, maar alleen de sleutel `development` is gebruikt.

**Beperking:** de atime van `returns_validation.csv` (08:45, vóór fase E) is onder `relatime` geen
sluitend bewijs dat het bestand niet is gelezen. Het bewijs steunt op de codepaden en de uitkomsten.

## 7. Definitieve conclusie over de vijf kandidaten

E1, E2, E3, E4 en E5 zijn **definitief afgewezen op development** volgens het vooraf geregistreerde
protocol en amendement 1. Er volgt geen validation-toets.

**De afwijzing is robuust voor alle bevindingen van deze audit:**
- **Eis 5b (DSR)** faalt voor alle vijf, met 0,0007 tot 0,37 tegenover de drempel 0,5. Dat steunt
  uitsluitend op de opgeslagen rendementsreeksen, die intern consistent zijn.
- **Eis 7 bij E4/E5** steunt op het aantal liquidaties (22 en 9) en de liquidatieafstand (0,45σ en
  0,15σ), die in frames, episodes en traces consistent zijn.
- **Eis 6 bij E1–E3/E5** steunt op kleine overschrijdingen van de max drawdown (0,09–0,80
  procentpunt). Bij E1–E3 is die eis gevoelig voor onzekerheid (a), maar eis 5b blijft ook dan
  falen.

## 8. Openstaande onzekerheden en beperkingen

1. **(a) Funding-gaten bij ICP, TLM en BNX** (1,75–2,0% van de member-dagen van E1–E3, ingevuld als 0).
   - Niet aantoonbaar of de bestanden bij Binance ontbreken.
   - Effect op E1–E3 onbekend; de DSR-afwijzing blijft met zeer grote marge staan.
   - **Op te heffen met:**
     - een netwerkcontrole: HEAD-verzoeken voor 193 bestanden op data.binance.vision;
     - en daarna, als de bestanden bestaan, een gecorrigeerde run.

     Beide vereisen jouw afzonderlijke toestemming.
2. **Gelijktijdigheid van het funding-tarief en de slotkoers** (§3.6): de conventie van latentie nul
   geldt voor heel fase D en E.
3. **(b) Attributievelden** `gross_return_sum` en `funding_sum` in de JSON en het rapport: de labels
   zijn onjuist, maar het effect op beslissingen is nul. Ze zijn hier gecorrigeerd en niet in de
   bronbestanden.
4. **(c) Ingelezen validation-koersen van BTC** in de regimefunctie, zonder effect (aangetoond).
5. **(d) De interpretatie van de positieomvang bij E5**, nu gedocumenteerd.
6. **Bewaring van inputs:** `runs/` en `data_cache/` zitten niet in git of de Drive-bundle; ze bestaan
   alleen in deze container.
7. **Stressdagen:** van de 110 vallen er 90 in het venster. Dit stond al in het rapport, §9 punt 2.
8. **Modelbeperkingen** volgens het protocol:
   - de liquidatie gebruikt de last price en niet de mark price;
   - de buffer reageert alleen op de dagslotkoers;
   - het isolated-margin model geeft de Binance-engine niet weer.

## 9. Archiveringsoordeel

Fase E kan **definitief worden gearchiveerd** met:
- het besluit "alle vijf kandidaten afgewezen op development";
- dit auditdocument als correctie op de rapportage (§2, §5.3 en §5.4);
- de onzekerheden uit §8.

De oorspronkelijke resultaat- en rapportbestanden zijn ongewijzigd gebleven, en `experiments.jsonl`
is niet aangevuld.
