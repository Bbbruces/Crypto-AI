# Fase F1 "Flow & Positioning": mechanismetoets op development (29-11-2026)

**Grondslag:**
- `fase_f1_protocol.md` (SHA-256 `c4904038…eea98`);
- `fase_f1_amendment_1.md` (`ab7c0aaa…15c6c`; gecombineerd `967752e7…e5e16`);
- `fase_f1_configs.json` (`c7a291c1…e378`);
- code `fase_f1.py` (`1faf02f0…578c`) en `flow_data.py` (`dc7d295b…18fd`).

**Run:** één keer uitgevoerd via `run_f1(approved=True)`, van 20:29 tot 21:24 UTC (3.303 s), met exit 0.

**Venster:** leesvenster [2020-01-01, 2023-01-01), evaluatievenster [2020-07-01, 2023-01-01) (914 dagen).

**Niet uitgevoerd:** F2, P&L, portefeuilleoverlay, validation en holdout.

## Uitkomst

| Primaire trial | Beslissing | Gefaalde criteria |
|---|---|---|
| H1-XS (`L3\|h3\|top40`) | **AFGEWEZEN** | M2 (placebo "volume zonder kant": p = 0,035, terwijl > 0,20 vereist is) |
| H1-TS (`L3\|h3`) | **AFGEWEZEN** | M1 (Holm-p = 1,00), M6 |
| H2-E (`q0.80\|h3\|top40`) | **AFGEWEZEN** | M1 (Holm-p = 0,096), M6 (2022 negatief) |
| H2-R (`q0.80\|h5\|top40`) | **AFGEWEZEN** | M1 (Holm-p = 1,00), M4, M6 |

- **Geen enkele trial gaat door naar F2.**
- **Geen enkele trial is "niet beslisbaar":** alle power-eisen zijn gehaald.
- **Uitzonderingen:** geen, ook niet achteraf.

## A. Datakwaliteit

**Panel:**
- 1.096 dagen (2020-01-01 t/m 2022-12-31) × 160 perps. Dat is het fase-D/E-universum van 166 min de
  6 instrumenten op de vaste uitsluitingslijst.
- Er zijn 36 verschillende maandarchieven geopend (2020-01 t/m 2022-12), in 17.280 leesacties.
- Geen enkel archief is geopend vanaf 2023-01 of vóór 2020-01.

**Universum (evaluatiedagen):**

| | Assets | Member-dagen | Gemiddeld aantal leden per dag |
|---|---|---|---|
| top 20 | 74 | 18.218 | 19,9 |
| top 40 | 113 | 34.861 | 38,1 |
| top 60 | 134 | 49.775 | 54,5 |
| TS (BTC, ETH, SOL) | 3 | 2.662 | SOL vanaf september 2020 |

**Uitsluitingen:**
- **Vaste lijst:** BTCDOM, DEFI, FOOTBALL, BLUEBIRD, DOTECO en BTCST zijn niet geladen.
- **Zombieregel:** 835 asset-dagen met een prijs maar volume 0 zijn op evaluatiedagen niet
  verhandelbaar. Ze zijn uitgesloten van membership en van alle features.

**Ontbrekende waarden op member-dagen van top 40:**

| Jaar | Taker-quote-volume | Funding | Spot |
|---|---|---|---|
| 2020H2 | 0 / 5.739 | 0 / 5.739 | 0 / 5.739 |
| 2021 | 0 / 14.600 | 185 / 14.600 (1,27%) | 0 / 14.600 |
| 2022 | 0 / 14.522 | 224 / 14.522 (1,54%) | 17 / 14.522 (0,12%) |

- De funding-gaten (ICP, TLM, BNX) zijn niet ingevuld, conform het protocol.
- Eén asset in de evaluatieperiode heeft helemaal geen spot: LUNA2. Die valt daardoor buiten H2.
- **M5 (≤ 5% per jaar):** gehaald voor alle trials.

**Afwijkingen en waarschuwingen:**
- De run gaf een `RuntimeWarning: divide by zero in log` in het abnormaal-volume-feature van placebo
  PL2. Die komt van dagen met volume 0; de waarden zijn al door het geldigheidsmasker op NaN gezet.
  Er is geen effect op de uitkomst.
- **Serialisatie-artefact:** sommige criteriumwaarden (M6) staan in de JSON als de tekst `"True"` of
  `"False"`, omdat ze als numpy-booleans zijn opgeslagen. Dat raakt de beslissing niet: die is vóór de
  serialisatie berekend en de beslissingsvelden zijn correct.
- Er zijn geen andere dataproblemen gevonden.

**Integriteit tijdens de run** (`fase_f1_integrity.json`):
- 0 aanroepen van P&L- of portefeuillecode (`simulate_ls`, `carry_e` en `Engine.step` waren
  geblokkeerd).
- Het netwerk was geblokkeerd.
- De warm-upcontroles zijn geslaagd in 44 IC-reeksen, 2.005 H2-E-statistieken en 877
  H2-R-statistieken: geen enkele datum vóór 2020-07-01.
- Exhaustieve verschuivingen:
  - H1-TS en H2-R hebben elk K = 873 (= T − 41, met T = 914);
  - de reeks k is gelijk aan {21, …, 893}, en elke k komt precies één keer voor;
  - elke aanroep verschuift alle kolommen met één k (2.619 aanroepen, over 2 verschillende
    kolomsets: de 3 TS-assets en het volledige panel);
- H2-E: alle 999 nulruns gebruiken exact de 116 geschikte gebeurtenissen.

## B. H1: order-flow-onbalans

### B.1 H1-XS (primair `L3|h3|top40`)

| | Waarde |
|---|---|
| Gemiddelde dagelijkse rank-IC | **+0,0567** (911 dagen) |
| Newey-West t (lags 10) | **5,94** |
| Nul (999 permutaties binnen de dag): 2,5% / 50% / 97,5% | −2,06 / −0,02 / 1,84 |
| p (tweezijdig) / Holm-p | 0,001 (geen enkele nulrun ≥ \|5,94\|) / **0,004** |
| M3: IC op dezelfde steekproef, primair → orthogonaal (momentum 1/7/28, fund7) | +0,0577 → +0,0495 (86%; t = 5,57) |
| Placebo PL2 (abnormaal volume, zonder kant): IC / t / p | **−0,0248 / −2,24 / 0,035** |
| IC per periode (2020H2 / 2021 / 2022) | +0,092 / +0,053 / +0,043 |

| Criterium | Resultaat |
|---|---|
| M1 | ✔ |
| **M2** | **✘** |
| M3 | ✔ |
| M5 | ✔ |
| M6 | ✔ |
| **Beslissing** | **AFGEWEZEN** |

- **De richting:** het teken is positief. Dat past bij het mechanisme van latente vraag (agressieve
  koopdruk die nog niet in de prijs zit, gaat vooraf aan een hoger relatief rendement). Volgens het
  protocol wordt dit teken alleen bevroren bij een gehaalde F1, dus het blijft hier alleen
  beschrijvend.
- **De placebo faalt met het tegengestelde teken:** abnormaal volume zonder kant voorspelt zelf een
  **lager** relatief rendement (p = 0,035). Volgens de vooraf vastgelegde regel (p > 0,20 vereist)
  betekent dat afwijzing, zonder uitzondering. Of de OFI-informatie onafhankelijk is van de
  volume-informatie, is in dit protocol niet getoetst: M3 orthogonaliseert alleen op momentum en
  funding.

**Robuustheidscellen** (beschrijvend; tellen mee in het aantal trials):

| Cel | IC | t | Orthogonaal IC | Placebo-IC (t) |
|---|---|---|---|---|
| L1 h1 / h3 / h5 | 0,035 / 0,049 / 0,062 | 5,54 / 6,09 / 6,62 | 0,029 / 0,044 / 0,053 | −0,026 (−3,49) / −0,026 (−2,43) / −0,024 (−1,89) |
| L3 h1 / h3 / h5 | 0,032 / 0,057 / 0,066 | 4,75 / 5,94 / 5,68 | 0,028 / 0,050 / 0,059 | −0,022 (−3,20) / −0,025 (−2,24) / −0,030 (−2,22) |
| L7 h1 / h3 / h5 | 0,039 / 0,062 / 0,070 | 5,71 / 5,98 / 5,38 | 0,032 / 0,051 / 0,056 | −0,019 (−2,66) / −0,025 (−2,18) / −0,028 (−2,04) |
| L3 h3, top 20 / top 60 | 0,081 / 0,047 | 7,17 / 5,52 | 0,074 / 0,041 | −0,016 (−1,19) / −0,030 (−3,00) |

Het IC is positief in alle 11 cellen en in alle periodes. De placebo is in alle 11 cellen negatief.

### B.2 H1-TS (primair `L3|h3`, BTC/ETH/SOL)

| | Waarde |
|---|---|
| Toetsgrootheid (gemiddelde van m_t) / Newey-West t | −0,0033 / **−0,076** |
| Per asset: BTC / ETH / SOL | +0,028 / +0,023 / −0,095 |
| Exhaustieve nul (K = 873): 2,5% / 50% / 97,5% | −2,20 / 0,25 / 2,03 |
| p (tweezijdig) / Holm-p | **0,953 / 1,00**. De minimaal bereikbare p is 1/874 = 0,00114 |
| M3: primair → orthogonaal (t) | 0,16 → 0,72, met hetzelfde teken |
| Placebo PL2: t / p | −0,004 / 0,997 |
| Per periode (2020H2 / 2021 / 2022) | +0,014 / −0,018 / +0,002 |
| Power: tekenwissels | 343 (≥ 100 vereist) ✔ |

| Criterium | Resultaat |
|---|---|
| **M1** | **✘** |
| M2 | ✔ |
| M3 | ✔ |
| M5 | ✔ |
| **M6** | **✘** |
| Power | ✔ |
| **Beslissing** | **AFGEWEZEN** |

- Alle 9 cellen hebben een |t| ≤ 0,81.
- **Kanttekening (protocol §3.2):** dit gaat over 3 sterk samenhangende assets. Een negatieve uitkomst
  is daarom zwak bewijs: er is geen aanwijzing voor een tijdreekseffect, maar ook geen sterke
  weerlegging.

## C. H2: crowded positionering en ontlading

### C.1 H2-E (primair `q0.80|h3|top40`)

| | Waarde |
|---|---|
| Gebeurtenissen (gedeclusterd) | 118 |
| Niveau 1 / niveau 2 / uitgesloten | 106 / 10 / 2 (1,7%) |
| Geschikt / assets | 116 / 42 |
| Met / zonder controle | 112 / 4; assets met controles: 40 |
| Poolgrootte, niveau 1 (min / mediaan / max) | 5 / 21 / 41 |
| Poolgrootte, niveau 2 | 5 / 9 / 53 |
| Verhouding pool / gebeurtenissen (min / mediaan) | 3,0 / 8,0, over 63 pools |
| Waargenomen T (tekengecorrigeerd h3-rendement minus controles) | **+0,0515** |
| Conditionele nul (999): 2,5% / 50% / 97,5% | −0,006 / **+0,024** / +0,052 |
| p (eenzijdig) / Holm-p | 0,032 / **0,096** |
| 90%-CI (blokbootstrap op data, 21 dagen, 2.000 trekkingen, seed 20261130) | [+0,011, +0,088] |
| Per periode (2020H2 / 2021 / 2022) | +0,045 / +0,073 / **−0,010** |
| Power | ✔ (116 ≥ 100, 42 ≥ 15, 1,7% ≤ 20%, 112 met controles) |

| Criterium | Resultaat |
|---|---|
| **M1** | **✘** |
| M4 | ✔ |
| M5 | ✔ |
| **M6** | **✘** |
| Power | ✔ |
| **Beslissing** | **AFGEWEZEN** |

- **Wat de conditionele nul laat zien:** de nulverdeling ligt duidelijk boven 0 (mediaan +0,024).
  Ontladingsdagen met dezelfde flowrichting laten dus ook zonder crowding al herstel zien ten opzichte
  van de controles. Het crowding-specifieke deel is kleiner dan T, en dat deel haalt Holm niet.
- **Placebo (alleen beschrijvend, optie A):** 950 placebogebeurtenissen, waarvan 719 geschikt en 709
  met controle. T_pl = +0,0036, met een beschrijvende p van 0,807 tegen een gematchte nul (999 runs).
- **Cellen:**
  - q0,80, h1 / h5: T = +0,008 / +0,070, met CI [−0,013, 0,026] / [0,023, 0,114]; 2022 negatief in
    beide;
  - q0,90 (26 geschikt, 25 met controle, 20 assets) h1 / h3 / h5: T = +0,033 / +0,067 / +0,066.

### C.2 H2-R (primair `q0.80|h5|top40`)

| | Waarde |
|---|---|
| D (neerwaartse semivariantie bij crowding minus neutraal) | **−0,189**, dus het **tegengestelde** van de hypothese |
| E-dagen / N-dagen / assets in E | 880 / 31.971 / 73 |
| Exhaustieve nul (K = 873): 2,5% / 50% / 97,5% | −0,236 / −0,044 / +0,347 |
| p (eenzijdig > 0) / Holm-p | **0,903 / 1,00**. De minimaal bereikbare p is 0,00114 |
| 90%-CI | [−0,296, −0,062], volledig onder 0 |
| Per periode (2020H2 / 2021 / 2022) | −0,246 / −0,263 / −0,117 |
| Effectief aantal crowding-episodes (beschrijvend) | 361 kalenderdagen met ten minste één E-dag, samen **26 episodes** (een onderbreking van meer dan 5 dagen scheidt episodes); maximaal 13 assets op dezelfde dag (2021-02-14) |
| Power | ✔ (880 ≥ 300, 73 ≥ 15) |

| Criterium | Resultaat |
|---|---|
| **M1** | **✘** |
| **M4** | **✘** |
| M5 | ✔ |
| **M6** | **✘** |
| Power | ✔ |
| **Beslissing** | **AFGEWEZEN** |

- **De episodes:** E bestaat uit maar ongeveer 26 marktbrede episodes. Dat bevestigt dat de
  gemeenschappelijke verschuivingsnul nodig was (amendement F1-1).
- **De cellen** (q0,80 h3, q0,90 h3 en h5): D is in alle vier negatief of het CI bevat 0. Er is nergens
  steun voor de hypothese.

## D. Beslissingen per trial

| Trial | Power | M1 | M2 | M3 | M4 | M5 | M6 | Beslissing |
|---|---|---|---|---|---|---|---|---|
| H1-XS | n.v.t. | ✔ (0,004) | **✘ (0,035)** | ✔ | n.v.t. | ✔ | ✔ | **AFGEWEZEN** |
| H1-TS | ✔ | **✘ (1,00)** | ✔ | ✔ | n.v.t. | ✔ | **✘** | **AFGEWEZEN** |
| H2-E | ✔ | **✘ (0,096)** | n.v.t. (beschrijvend) | n.v.t. | ✔ | ✔ | **✘** | **AFGEWEZEN** |
| H2-R | ✔ | **✘ (1,00)** | n.v.t. | n.v.t. | **✘** | ✔ | **✘** | **AFGEWEZEN** |

**Holm-correctie over de 4 primaire toetsen:**

| Trial | Ruwe p | Holm-p |
|---|---|---|
| H1-XS | 0,001 | 0,004 |
| H2-E | 0,032 | 0,096 |
| H2-R | 0,903 | 1,00 |
| H1-TS | 0,953 | 1,00 |

**Gevolg:** geen trial door naar F2. Er volgen geen automatische vervolgstappen.

## E. Reproduceerbaarheid

**Code en hashes:**
- **Code:** commit `98542e0` (geregistreerde code). De run is gestart vanuit commit `ba53854`
  (`98542e0` + ledger + wrapper).
- **Hashes vóór de run:** alle geregistreerde hashes klopten (protocol, amendement, gecombineerd,
  configuraties, `fase_f1.py`, `flow_data.py`). Ook `_registered()` was geslaagd.
- **Run-ledger** (`fase_f1_run_ledger.json`, SHA-256 `a2fbff08…d7d1`): de start om 20:29:19 UTC en de
  vier hashes.
- **Wrapper** (alleen I/O en instrumentatie): `fase_f1_dev_raw/run_wrapper.py`, SHA-256 `3e4c0714…30d6`.

**Resultaatbestanden:**

| Bestand | SHA-256 |
|---|---|
| `fase_f1_resultaten_dev.json` (alle 30 configuraties, alle nul- en placebowaarden, alle k-waarden) | `f9010fe2…87fb` |
| `fase_f1_integrity.json` | `f0fbd323…6cbe` |
| `fase_f1_dev_raw/run.log` | `d2de2f28…03d0` |
| Panel `runs/fase_f1_panel.pkl` (development, niet in git) | `948008db…6155` |

**Seeds en nulruns:**

| Trial | Nulruns |
|---|---|
| H1-XS | 999 permutaties (seeds 1.100.000–1.100.998) + 999 placebo (2.100.000–2.100.998) |
| H2-E | 999 conditioneel (1.300.000–1.300.998) + 999 beschrijvende placebo (2.300.000–2.300.998) |
| H1-TS | 2 × 873, exhaustief (primair en placebo; geen seeds) |
| H2-R | 873, exhaustief (geen seeds) |

Totaal 6.615 nulruns.

**Register:**
- `fase-f1-dev-20261129`: 30 trials, met de hashes van resultaten, integriteit en ledger.
- `fase-f1-dev-nulls-20261129`: 6.615 nulruns.
- Het cumulatieve aantal trials gaat van 4.502 naar **4.532**.

**Tests:** 515 geslaagd vóór de run. De volledige suite opnieuw na de run: zie het commitbericht.

**Niet geraakt:** validation (2023-01 – 2024-06), de holdout en alles na 2022-12-31. De 70 agents,
core, execution, `config/`, `league.py`, de forward league en de kandidaten zijn ongewijzigd
(md5-gelijk en geen git-diff).

## Stop

F1 is afgerond. Ik wacht op de beoordeling door de gebruiker. Zonder een afzonderlijk akkoord komt er
geen F2, geen vervolgonderzoek en geen nieuwe hypothese.
