# Fase F0: data-integriteit (29-11-2026)

**Scope (akkoord gebruiker):** alleen F0.

**Wat er niet is gedaan:**
- geen signalen, rendementsstudies, IC-statistieken of strategieprestaties berekend;
- geen netwerkverzoeken: de run draaide met `urlopen` en `socket.create_connection` geblokkeerd;
- geen validation- of holdout-archief geopend;
- geen F1-registratie;
- geen wijziging aan alle 70, core, execution, de forward league of de kandidaten.

**Datavenster:** 2020-07-01 t/m 2022-12-31, hard afgedwongen in `flow_data`.

**Ruwe uitvoer:** `research_log/fase_f0_datakwaliteit.json` (SHA-256 `13e73998…7baf`), per asset, jaar
(2020H2 / 2021 / 2022) en universum (PIT top 20 / 40 / 60).

## 1. Gewijzigde en nieuwe bestanden

| Bestand | Wijziging | Effect op eerdere fases |
|---|---|---|
| `crypto_ai/research/flow_data.py` (nieuw) | offline loader voor alle 11 kline-velden (incl. `taker_buy_volume`, `taker_buy_quote_volume`, `count`); daily en 15m; perp en spot; funding per dag met `n_events` en `hours_covered` | – |
| | harde grens [2020-07-01, 2023-01-01); `_read_month` is de enige plek die archieven opent en weigert elke maand ≥ 2023-01 en < 2020-07 | – |
| | ontbrekend = NaN (volledig bar-rooster); funding alleen bij 24 uur dekking | – |
| | controles: `kline_checks` en `aggregation_check` (15m tegenover daily) | – |
| `crypto_ai/research/flow_quality.py` (nieuw) | het kwaliteitsrapport (alleen beschrijvend) | – |
| `crypto_ai/research/phase_d_sources.py` | `load_perps_daily(..., missing_funding="zero"\|"nan")`: met "nan" wordt een dag zonder volledige 24 uur aan events NaN | standaard "zero" = ongewijzigd (fase D/E reproduceerbaar) |
| `crypto_ai/research/carry_e.py` | nieuwe P&L-kolommen `liquidation`, `unhedged`, `delist` en `pnl`, met de identiteit `pnl = funding + basis + costs + liquidation + unhedged + delist`; `CarryConfig.missing_funding = "zero"\|"raise"` | rendementen en bestaande kolommen bitgelijk (zie §4) |
| `crypto_ai/research/xs_ls.py` | `LSConfig.pnl_identity` (False = legacy; True = kosten op de equity aan het begin van de dag, zodat ∏(1+ret) exact gelijk is aan het equity-pad); `LSConfig.missing_funding`; diagnostische kolom `equity` | standaard bitgelijk (zie §4) |
| `crypto_ai/research/fase_d_study.py` | `regimes_daily(end=None)`: optionele grens; de standaard is ongewijzigd | – |
| `tests/test_fase_f0.py` (nieuw) | 14 tests (§4) | – |

Niet aangeraakt:
- `crypto_ai/core`, `execution`, `strategies`, `agents`;
- `forward/`, `candidates/`, `league.py`;
- alle resultaatbestanden van fase D en E.

## 2. Resultaten van de datakwaliteitscontroles

### 2.1 Daily klines: perps (166 symbolen van het fase-D/E-universum) en spot (160 gekoppelde paren)

| Controle | Perp | Spot |
|---|---|---|
| Aanwezige bars in het venster | 105.015 | 119.623 |
| Ontbrekende bars binnen de looptijd (tussen eerste en laatste aanwezige bar) | 273 (2022; de marktbrede storing eind februari, 51 asset-jaren) | 20 (BTCST 3, LUNA 17) |
| `taker_buy_volume` / `count` ontbrekend op een aanwezige bar | **0 / 0** | **0 / 0** |
| taker-volume > volume; taker-quote > quote_volume | 0; 0 | 0; 0 |
| Negatieve waarden; OHLC-inconsistent (high < max(open, close) of low > min(open, close)) | 0; 0 | 0; 0 |
| Taker-aandeel op de grens (0 of 1) | 0 | 0 |
| Mediaan taker-aandeel per asset-jaar | 0,45 – 0,51, op één uitschieter na (DOTECO 2021: 0,087, 31 bars) | 0,45 – 0,53 |
| Bars met **nul volume** (en nul trades) | **1.494** (zombiecontracten, §2.4) | 0 |
| Duplicaten / niet op het rooster / afwijkende `close_time` | 0 / 0 / 0 | 0 / 0 / 12 (de laatste, gedeeltelijke bar op de delistingdag van 12 symbolen) |

### 2.2 15m-klines (BTC, ETH, SOL)

| | Bars aanwezig / ontbrekend | Ontbrekende maanden | Afwijkende `close_time` | Som 15m tegenover daily (volume, taker, count) |
|---|---|---|---|---|
| perp BTC | 87.744 / 0 | – | 0 | max. rel. verschil ≤ 5·10⁻⁵ (afronding) |
| perp ETH | 87.744 / 0 | – | 0 | ≤ 3·10⁻⁵ |
| perp SOL | 80.036 / 7.708 | 2020-07, 2020-08 (de perp start in september 2020) | 0 | ≤ 2·10⁻⁵ |
| spot BTC / ETH | 87.656 / 88 (9 onderhoudsdagen) | – | 5 | ≤ 2,5% (piek op 2021-01-21; verder < 0,01%) |
| spot SOL | 83.696 / 4.048 | 2020-07 | 5 | ≤ 0,4% |

Daily en 15m sluiten bij perps exact aan. Bij spot zijn er enkele dagen waarop de daily-kline niet
precies de som van de 15m-bars is.

### 2.3 Funding (166 symbolen)

**Toerekening:** een event op T wordt toegerekend aan de dag floor(T − 1 ns). Dat is in tests
aangetoond: het event van 00:00 hoort bij de vorige dag.

**Intervallen:** meestal 8 uur. Er zijn ook 4-, 2-, 6-, 7- en 6,5-uursintervallen, door
schemawijzigingen. Er zijn geen events met een onbekend interval.

**Dagen met een prijs maar zonder geldige funding** (in het venster):

| Symbool | Dagen | Toelichting |
|---|---|---|
| TLM | 534 | waarvan 205 zombiedagen |
| ICP | 479 | waarvan 82 zombiedagen |
| BNX | 270 | |
| BTCST | 69 | zombie |
| LEND | 32 | zombie |
| alle overige | ≤ 3 per symbool | |

**Gedeeltelijke dagen** (< 24 uur gedekt): vrijwel alleen **2022-12-31 (152 symbolen)**. Het event van
00:00 dat 31-12 16:00–24:00 afrekent, zit in het januari-archief, en dat wordt bewust niet geopend.
Daarnaast 53 symbool-dagen (46 verschillende dagen) met een onregelmatig schema (bijv. SOL op 2022-11-10: 11 events,
22 uur). Al deze dagen zijn **NaN**, niet 0.

**Member-dagen met funding NaN:**

| Universum | 2020H2 | 2021 | 2022 | Wie |
|---|---|---|---|---|
| top 20 | 22 | 91 | 52 | ICP 122, LEND 22, de rest het eindartefact van 31-12 |
| top 40 | 22 | 185 | 224 | ICP 304, TLM 62, LEND 22 |
| top 60 | 22 | 246 | 484 | ICP 334, TLM 273, BNX 60, LEND 22 |

### 2.4 Zombiecontracten (nieuwe bevinding)

Bij een aantal perps lopen de klines door met **nul volume en een bevroren prijs**:

| Symbool | Periode | Zombiedagen |
|---|---|---|
| BTCST | vanaf 2021-03 | 659 |
| TLM | vanaf 2022-06 | 205 |
| SC | vanaf 2022-06 | 197 |
| BTS | vanaf 2022-08 | 135 |
| ICP | 2022-06 – 2022-08 | 82 |
| FTT | vanaf 2022-11 | 47 |
| RAY, SRM | vanaf 2022-11 | 46 elk |
| CVC | vanaf 2022-11 | 32 |
| LEND | 2020-10 – 2020-11 | 32 |
| BTT | januari 2022 | 12 |

- **Dit verklaart een deel van de funding-gaten** uit de audit van fase E: op zombiedagen is er geen
  funding.
- **Niet verklaard:** voor ICP (2021-05 – 2022-06), TLM (2021-07 – 2022-06) en BNX (2022-04 –) ontbreken
  funding-maanden terwijl er wél volume was.
- **Member-dagen op zombiebars:** top 20: 22, top 40: 22 (LEND), top 60: 75 (LEND 22, TLM 21, ICP 20,
  BTT 12). Door de maandelijkse herweging blijft een ingestort contract tot het einde van de maand
  lid.

### 2.5 Spot-perp-consistentie

- **Koppeling:** de perp `1000X` hoort bij spot `XUSDT` met factor 1.000. Zonder spotpaar zijn:
  - de indexcontracten BTCDOM, DEFI, FOOTBALL en BLUEBIRD;
  - DOTECO;
  - LUNA2 (het spotsymbool LUNA is een ander instrument).
- **Tijdstempels:** de daily-bars openen bij beide om 00:00 UTC. De enige afwijkende `close_time` is de
  gedeeltelijke laatste spotbar op een delistingdag.
- **Prijsverhouding perp / (factor × spot):** de mediaan is bij alle paren 1,000 ± 0,001, met
  uitzondering van **BTCST (17,8: een ander instrument of een redenominatie, niet bruikbaar)**.
- **Dagen met een afwijking > 5%** komen vrijwel alleen in zombieperiodes voor: SC 169, TLM 204, BTS 135,
  ICP 59, RAY 48, SRM 13. Verder FIL 6.
- **Indexcontracten in het universum:** DEFI is in top 40 61 dagen en in top 60 151 dagen lid;
  FOOTBALL 31 dagen en LUNA2 31 dagen in top 60. Een mandje hoort niet in een tokenuniversum.

## 3. Datagrens en lekcontrole

- `flow_data` weigert elk venster buiten [2020-07-01, 2023-01-01) en opent geen archief van een maand
  ≥ 2023-01 of < 2020-07. Dat is aangetoond met een test waarin een nep-archief van 2023-01 en van
  2024-07 in de cache staat: dat wordt nooit geopend.
- De module bevat geen netwerkcode (test). De kwaliteitsrun draaide met geblokkeerde socket- en
  urlopen-functies.
- **Hoe het rapport is opgebouwd:**
  - het fase-D/E-panel is alleen gebruikt voor de point-in-time membership; dat eindigt op 2022-12-31;
  - membership op 2020-07-01 is berekend met historie vanaf 2020-01 (60 dagen leeftijd en 30 dagen
    volume). Dat valt binnen de development-split, maar vóór het F-venster (zie F1-voorstel, punt W).
- `regimes_daily(end=…)` kapt nu af, maar de onderliggende 4h-CSV loopt verder. De bytes worden dus
  nog wel gelezen. Voor F worden de regimelabels uit `flow_data` afgeleid (F1-voorstel).

## 4. Testresultaten

**`tests/test_fase_f0.py`: 14 tests, alle geslaagd.**
- harde venstergrenzen;
- validation- en holdout-archieven worden nooit geopend;
- de module bevat geen netwerkcode, en de echte cache laadt offline;
- een ontbrekende maand wordt NaN en headers worden op positie gelezen;
- de inconsistentiecontroles;
- funding: toerekening, completeness en het einde van het venster;
- de aggregatiecheck tussen 15m en daily;
- `load_perps_daily`: legacy ("zero") tegenover "nan";
- carry: P&L-identiteit bij liquidatie en de ongehedgede dag;
- carry: P&L-identiteit bij bufferafbouw, gaten en delisting;
- carry: de modus "raise" bij ontbrekende funding;
- `simulate_ls`: additieve identiteit (beide modi), exacte equity-identiteit (strikt), en het aangetoonde
  verschil in de legacy-modus;
- `simulate_ls`: de modus "raise" bij ontbrekende funding;
- `regimes_daily(end)`.

**Volledige suite: 478 geslaagd** (464 eerder + 14 nieuw).

**Legacy bitgelijk:** de oude `carry_e.py` en `xs_ls.py` (commit `7519095`) zijn naast de nieuwe versies
gedraaid, op synthetische invoer: liquidatie, buffer, gaten met ontbrekende funding en delisting, en
drie seeds voor de L/S-simulator. Alle oude kolommen zijn **identiek**. Op echte data is geen run
gedaan.

**De P&L-identiteiten**, nu aangetoond:
- carry: `pnl` = de som van de zes componenten, exact (≤ 10⁻¹²);
- carry: de oude "bruto" (funding + basis) mist precies liquidatie + ongehedged + delisting;
- `simulate_ls`: in strikte modus is ∏(1+ret) gelijk aan de equity (≤ 10⁻¹²);
- `simulate_ls`: in de legacy-modus wijkt het af met het kruisterm-effect kosten × dagrendement.
  Dat geldt dus voor alle eerdere fase-D/E-cijfers van `simulate_ls`. Het is tweede orde en de
  beslissingen veranderen er niet door.

## 5. Resterende dataproblemen

1. **Funding-gaten met volume** bij ICP, TLM en BNX. Het blijft onzeker of de archieven bij Binance
   bestaan; dat is alleen met een netwerkcontrole op te lossen, waarvoor apart akkoord nodig is.
   Voorstel voor F1: geen invulling. Funding-afhankelijke features zijn NaN, het asset wordt die dag
   uitgesloten van H2, en het uitgesloten aandeel wordt gerapporteerd.
2. **Zombiebars** (nul volume, bevroren prijs) staan nu als aanwezige prijs en kunnen lid zijn (tot 75
   member-dagen). Voorstel: een dag met volume = 0 telt als niet verhandelbaar. Membership en alle
   features worden die dag uitgezet, net als bij een delisting.
3. **Instrumenten die niet passen:**
   - indexcontracten (DEFI, BTCDOM, FOOTBALL, BLUEBIRD);
   - DOTECO;
   - LUNA2 zonder spot;
   - BTCST (spot-mismatch).

   Voorstel: een vaste uitsluitingslijst, vóór F1 te registreren.
4. **Het eindartefact van de funding op 2022-12-31** (NaN voor alle symbolen) en 53 symbool-dagen
   met een onregelmatig schema (46 verschillende dagen): NaN volgens de regel. Een feature die funding van de laatste dag nodig heeft,
   start of stopt daar.
5. **Spot 15m:** 88 ontbrekende bars (9 dagen) en enkele dagen met een afwijking van 15m tegenover
   daily tot 2,5%. Voor H1 en H2 op daily niet relevant; bij intraday-gebruik moet de 15m-som worden
   gebruikt, niet de daily.
6. **SOL** heeft perp-data pas vanaf september 2020.
7. **De gedeeltelijke laatste spotbar** op een delistingdag (12 symbolen) wordt als onvolledig
   gemarkeerd (`close_time`).
8. **De legacy-kostenboeking in `simulate_ls`:** F gebruikt `pnl_identity=True` en
   `missing_funding="raise"`.
9. **De regimelabels** van fase D lezen een CSV die verder loopt. F leidt ze af uit BTCUSDT-daily via
   `flow_data`.
10. **Het stressdagenbestand** bevat ook validation-datums. F leest alleen de sleutel `development`.
11. **Warm-up:** membership en rolling features hebben historie vóór 2020-07-01 nodig. Dat vraagt een
    besluit (F1-voorstel, punt W).
