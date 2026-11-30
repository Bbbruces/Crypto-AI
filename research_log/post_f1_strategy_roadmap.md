# Post-F1: strategie, bewaking van de forward test en onderzoeksroadmap (30-11-2026)

**Status:** voorstel ter beoordeling.

**Wat er is gedaan:** de forward league, de registratie, de configuratie, de datacache, de geplande
taken en de bestaande protocollen zijn alleen-lezend geïnspecteerd.

**Wat er niet is gedaan:**
- geen backtest, geen herberekening van de stand en geen download;
- geen wijziging aan de kandidaat, agents, core, portefeuille, execution of registers;
- geen commit.

---

## 1. Executive summary

- **De forward test is geregistreerd en bevroren, maar draait niet.**
  - De kandidaat "BIN ensemble gediversifieerd (10)" en de benchmark "BIN alle 70 gelijk (spot)" zijn
    intact: `verify_entry` geeft voor beide `spec_unchanged` en `code_unchanged`.
  - Er is geen geplande taak, cron of updater (`list_triggers` is leeg).
  - Er zijn sinds de start **0 forward-candles** verzameld. De laatste 4h-candle in de cache is
    2026-11-28 20:00 UTC, precies het startmoment. De laatste leaderboard-update was 2026-11-29 09:29
    UTC (0 bars).
  - De forward league wordt alleen bijgewerkt als iemand `crypto-ai league show|update` start, en dat
    vereist netwerktoegang tot Binance Public Data.
- **Er bestaan geen vooraf geregistreerde succes- of stopcriteria voor de forward test.** Vastgelegd
  zijn alleen "geen wijzigingen tijdens de forward test", de rapportagemaatstaven en een richtwaarde
  voor significantie (`required_days`). Ontbrekend:
  - een primaire toets;
  - een evaluatiedatum;
  - een minimale periode;
  - stop- en pauzeregels.
- **Gunstige uitgangssituatie:** omdat er nog geen enkele forward-waarneming is, kunnen de criteria
  **nu nog volledig blind** worden vastgelegd. Dat is de belangrijkste aanbeveling.
- **De statistische realiteit:** bij een werkelijke Sharpe van 1,5 is voor p < 0,05 (eenzijdig) al
  ongeveer 439 dagen nodig bij 50% power, en ongeveer 1.003 dagen bij 80% power. Bij een Sharpe van 1,0
  is dat 988 en ongeveer 2.258 dagen. **Binnen 3–6 maanden kan de forward test geen bewijs leveren**;
  hij kan alleen operationele problemen en grote ontsporingen aan het licht brengen.
- **De onderzoeksbalans:**
  - fase D (12 trials), fase E (17) en F1 (30) hebben geen enkele onafhankelijke bron toegelaten;
  - de cumulatieve teller staat op 4.532 trials, dus nieuwe DSR-drempels liggen hoog;
  - alle historische periodes tot 2026-11-26 zijn gezien of verbrand.

  Nieuw, onafhankelijk bewijs kan alleen nog uit **data die vanaf nu ontstaat**.

## 2. Status van de forward test (fase 1, alleen-lezend)

| Controle | Bevinding |
|---|---|
| 1. Actief? | **Geregistreerd en bevroren, maar niet in uitvoering.** Geen geplande taak, geen proces, geen cron. Het bijwerken gebeurt alleen handmatig, en dan met netwerk |
| 2. Hashes | Code `c5aa5a7e…99ac3` en spec `8e02e51a…c420` zijn **ongewijzigd** (`verify_entry`). De code-hash dekt 29 bestanden (core, strategieën, orchestrator, config, agents, league). De research-wijzigingen uit D, E, F0 en F1 vallen daarbuiten, dus de kandidaat wordt door dezelfde code doorgerekend |
| 3. Verzamelde data | 4h-klines (spot en futures) van BTC, ETH en SOL: 28 daily-archieven, het laatste van **2026-11-28**. De start is "de eerste candle na 2026-11-28 20:00". **0 forward-bars voor de kandidaat.** De benchmark staat sinds 2026-11-27 20:00 op 6 bars, maar daarvan vallen er 0 na de start van de kandidaat |
| 4. Fouten en afwijkingen | Geen fouten in de opgeslagen stand. Opmerkingen: (a) `config_snapshot.execution.initial_cash = 1000`, terwijl de spec $10.000 aangeeft; `engine_config` gebruikt de waarde uit de spec, dus dit is geen fout, wel een documentatiepunt; (b) het leaderboard toont voor kortlopende deelnemers extreme CAGR- en Sharpe-waarden op 4–6 bars (bijvoorbeeld 422.164% CAGR voor buy & hold). Dat is ruis van annualisatie op een paar candles en geen bevinding |
| 5. Benchmark alle 70 | Geregistreerd, met ongewijzigde hashes. Hij wordt **net zo min** bijgewerkt als de kandidaat. De vergelijking is ontworpen over dezelfde candles vanaf de start van de kandidaat; dat is correct, maar er zijn nog geen candles |
| 6. Criteria en monitoringregels | **Ontbreken grotendeels** (§3). Wel aanwezig: het verbod op wijzigingen (via de hashes), de rapportagemaatstaven (werkelijk tegenover de naar volatiliteit genormaliseerde vergelijkingsmaat) en `required_days` als informatieve richtwaarde |

**Uitvoerbaarheid van de kandidaat:**
- De simulatie rekent met **spot long-only, een fee van 10 bps en 5 bps slippage**.
- Er zit geen funding of borrow fee in, want het is geen perp.
- De echte uitvoering zou via spot op Solana (Jupiter) lopen, met andere kosten: swapfee, price
  impact, wrapped BTC/ETH en transactiekosten. Dat is niet gemeten.

**Multipliciteit in de league:** er staan 19 deelnemers in de league. Een "winnaar" achteraf aanwijzen
zou een nieuwe selectie zijn. Alleen een vooraf aangewezen primaire vergelijking telt.

## 3. Ontbrekende monitoringregels (niet vooraf vastgelegd)

| Ontbreekt | Gevolg |
|---|---|
| Primaire hypothese en toets van de forward test (absoluut, relatief ten opzichte van alle 70, of beide) | elke latere keuze zou een keuze achteraf zijn |
| Evaluatiedatum of -data, en tussentijdse momenten met een α-bestedingsregel | het risico op "kijken tot het significant wordt" |
| Minimale observatieperiode en minimaal aantal trades | geen grens voor een beslissing |
| Stopregels: futiliteit, schade, operationeel | geen objectieve grond om te pauzeren of te stoppen |
| Een regel voor de dataverzameling (frequentie, controle op gaten, append-only opslag) | er wordt nu niets verzameld |
| Een tweede kostenscenario voor de echte venue | uitvoerbaarheid onbekend |
| De status van de forward-periode in `config/datasets.toml` | de periode vanaf 2026-11-27 is niet formeel als "forward, niet gebruiken voor development" gemarkeerd |

**Al wel geregeld:** de kandidaat zelf heeft risicolimieten (breaker 15%, harde stop 25%,
high-vol-haircut 0,5). Die werken op het niveau van de strategie, niet als evaluatiecriterium.

## 4. Aanbevolen monitoringplan (voorstel voor preregistratie; nog niets toegepast)

**4.1 Dataverzameling (operationeel):**
- **Dagelijks** een geplande taak die de league bijwerkt (`crypto-ai league update`).
  - Dat vraagt netwerk naar `data.binance.vision` en jouw akkoord voor die taak.
  - Elke run schrijft een **append-only** snapshot: datum, aantal bars, metrics, en de uitkomst van
    `verify_entry`. Daarbij komen de SHA-256 van de snapshot en een ledger.
- **Integriteit per run:**
  - verwachte tegenover aanwezige candles (6 per dag);
  - gaten en dubbele bars;
  - de tijdstempels;
  - de hashes van spec en code;
  - de afstemming tussen kandidaat en benchmark op dezelfde candles.
  - Elke afwijking wordt gelogd als incident.

**4.2 Metrics:**
- **Maandelijks, alleen beschrijvend:** de bestaande set werkelijke maatstaven (rendement, CAGR,
  Sharpe, max DD, gerealiseerde volatiliteit, exposure, turnover en kosten), voor de kandidaat en de
  benchmark.
- **Aanvullend voorgesteld:**
  - het aantal trades of rebalances;
  - de kosten als aandeel van het bruto rendement;
  - het verschil in rendement en de correlatie ten opzichte van alle 70;
  - de verdeling over BTC-regimes sinds de start;
  - het aandeel dagen met datagaten.

**4.3 Evaluatieschema** (de getallen zijn een voorstel, vast te leggen vóór de eerste forward-bar):
- **Primaire hypothese H_FW** (één toets): de Sharpe van de kandidaat is groter dan 0 over de
  forward-periode. Eenzijdig, α = 0,05, met de bestaande `sharpe_pvalue`, of een Newey-West-variant
  die vooraf wordt gekozen.
- **Secundair** (geen beslissing, alleen rapportage): het verschil ten opzichte van alle 70, met een
  gepaarde blokbootstrap op dezelfde candles. Dat is de lijn van P4 uit fase F (blokken van 21 dagen,
  2.000 resamples, met een vaste seed).
- **Evaluatiemomenten:**
  - na **6 maanden** alleen een tussentijdse toets op futiliteit en schade;
  - **na 12 maanden** de primaire evaluatie;
  - na 24 maanden een bevestiging.
  - α wordt verdeeld met een O'Brien-Fleming-achtige grens: 12 maanden α ≈ 0,02 en 24 maanden α ≈ 0,045.
  - Vroeg stoppen wegens succes is niet toegestaan.
- **Minimum voor een beslissing:** ≥ 365 dagen **en** ≥ 30 rebalance-trades. Wordt dat niet gehaald,
  dan is de uitkomst "niet beslisbaar" en wordt er verlengd.
  - Ter context: met 80% power is bij een werkelijke Sharpe van 1,5 ongeveer 2,7 jaar nodig.
  - Een uitkomst na 12 maanden is dus vaak "niet beslisbaar". Dat is eerlijk.

**4.4 Kosten:**
- **Primair blijven de bevroren aannames:** 10 bps fee en 5 bps slippage; er zijn geen borrow-kosten,
  want het is spot.
- **Een tweede kostenscenario, alleen beschrijvend:** op basis van read-only Jupiter-quotes, zonder
  wallet en zonder trades, voor de werkelijke swapkosten en impact bij de handelsomvang. Dat vraagt
  netwerk en akkoord.
- Een eventuele latere perps-variant krijgt het Jupiter-borrow-scenario (de bestaande
  `JupiterPerpVenue`), maar dat is geen onderdeel van deze kandidaat.

**4.5 Anti-overfitting:**
- Geen enkele wijziging aan de kandidaat, de benchmark of de code (bewaakt door de hashes).
- Geen herselectie tussen de 19 deelnemers op basis van forward-resultaten. Alleen de vooraf aangewezen
  primaire toets telt.
- Geen nieuwe deelnemers toevoegen met een "terugwerkende" start.
- Maandrapporten zijn alleen beschrijvend. Beslissingen vallen uitsluitend op de geregistreerde data.
- Forward-resultaten zijn **geen** development-data voor nieuwe hypotheses (zie §6.3).

**4.6 Pauzeren en beëindigen:**

| Situatie | Actie |
|---|---|
| Een hash wijkt af | **stoppen en onderzoeken.** De forward-periode tot dat moment blijft geldig; daarna geldt hij alleen nog na herregistratie |
| Meer dan 2% ontbrekende candles in een maand, of een datagat van meer dan 3 dagen | **pauzeren en vastleggen** (de runs die het gat raken, worden gemarkeerd) |
| De kandidaat raakt zijn harde stop (drawdown 25%) | **beëindigen als forward-kandidaat** (schade) |
| Futiliteit na 6 maanden | **beëindigen**, mits vooraf vastgelegd, bijvoorbeeld bij een voorwaardelijke power van minder dan 10% |
| De venue blijkt niet uitvoerbaar (kosten > 50% van het bruto rendement in het tweede kostenscenario) | **markeren als "niet uitvoerbaar"**; de toets op het papier gaat door |

## 5. Toekomstige databronnen

Het principe: **eigen collectors die vanaf nu verzamelen**, opgeslagen met het tijdstip van ontvangst.
Dat geeft geen look-ahead door latere revisies, en de data is per definitie niet eerder gezien. Elke
bron vraagt netwerk en jouw akkoord.

| Bron | Waarvoor | Opmerking |
|---|---|---|
| Binance `metrics` (OI, long/short-ratio's, taker-ratio), premium-, mark- en index-klines | positionering, liquidatiedynamiek, de basis | daily-archieven; historie vanaf ongeveer eind 2021 (niet geverifieerd) |
| Binance websocket: liquidatiestroom en orderboek-snapshots (bookTicker of diepte, per minuut) | echte liquidaties, microstructuur | realtime opslag nodig; historie bestaat niet |
| Jupiter Perps custody (borrow fee, utilisatie, OI), elk uur | de uitvoeringsdrempel van elke perps-strategie, en borrow-dynamiek als signaal | collector bestaat al (6 snapshots), niet ingepland |
| Read-only Jupiter-swapquotes voor de handelsomvang | de werkelijke kosten van spot op Solana | geen wallet, geen trades |
| Solana-DEX-poolstaat (TVL, volume, LP-stromen) | liquiditeit op de uitvoerbare venue | eigen indexer, veel werk |
| Deribit DVOL en de optieketen (publieke API) | VRP, skew, termijnstructuur als signaal | geen uitvoerbare optievenue |
| DefiLlama stablecoin-supply | macroliquiditeit | weinig onafhankelijke cycli |

## 6. Onderzoeksroadmap

### 6.1 Kennisbasis (wat níet opnieuw als kans geldt)

| Bron | Uitkomst |
|---|---|
| Trend / alle 70 | de enige bron die in het verleden rendement droeg; de holdout faalde (Sharpe 0,16, in een zijwaartse markt) |
| Afgewezen: XS-momentum, pairs en segmenten | fase D |
| Afgewezen: funding-carry XS, cash-and-carry en carry 1×/2× | fase E |
| Afgewezen: H1-XS, H1-TS, H2-E en H2-R | F1 |
| Afgewezen: het regime-ensemble | fase A |

**Afgewezen blijft afgewezen.** De sterke primaire statistiek van H1-XS (t = 5,9) is **geen** bewijs:
de toets is afgewezen op de vooraf vastgelegde placebo-eis. Elke herformulering, bijvoorbeeld een
OFI-effect waarbij vooraf wordt gecontroleerd voor abnormaal volume, is een **nieuwe** hypothese. Die
moet worden geregistreerd, telt mee in het register, mag alleen op **nieuwe** data worden getoetst, en
F1 mag niet als bevestiging dienen.

**Nog onvoldoende onderzocht:**
- de borrow- en utilisatiedynamiek van Jupiter;
- echte liquidatiestromen en OI;
- orderboekdata;
- optiesignalen;
- de liquiditeit van Solana-DEX's.

Precies voor deze bronnen bestaat geen geschikte historie. Ze vragen dus verzameling vanaf nu.

### 6.2 Zes stadia, met strikt gescheiden data

| Stadium | Data | Regels |
|---|---|---|
| 1. Exploratief | alleen al geziene historie (≤ 2026-11-26), en per nieuwe bron een **exploratievenster** van de eerste ongeveer 3 maanden verzamelde data. Daarna is dat venster "gezien" | geen inferentie, geen beslissing; alles wordt vastgelegd (ook in het register: elke variant telt) |
| 2. Hypotheseregistratie | – | protocol, definities, grid, nulruns, Holm, DSR per familie, power-berekening en criteria (de P4-lijn uit fase F), met SHA-256 in het register, **vóór** het development-venster wordt gelezen |
| 3. Development | venster A (nieuwe data na het exploratievenster) | de loader heeft een harde grens (het `flow_data`-patroon met `_read_month`), een ledger en eenmalige runs |
| 4. Validation | venster B | één toets per overlevende trial, met de richting van development bevroren en een ledger |
| 5. Onaangeroerde holdout | venster C, **nu al te registreren**, met een loader die tot de vrijgave blokkeert | één evaluatie; wordt daarna verbrand (`datasets.toml`) |
| 6. Forward | vanaf het einde van C, als paper of shadow | vooraf vastgelegde evaluatiedata (zie §4.3) |

**Voorstel voor de vensters** (vast te leggen in `datasets.toml` vóór enig gebruik):
- exploratie december 2026 – februari 2027;
- development A: maart – augustus 2027;
- validation B: september – december 2027;
- holdout C: januari – juni 2028.

Daarnaast: de forward-periode van de bestaande league (vanaf 2026-11-27) markeren als "forward;
niet gebruiken voor development".

### 6.3 Methodiek

- **Toegevoegde voorspellende waarde:**
  - geneste modellen: een basismodel (het signaal en de rendementen van alle 70, momentum, funding en
    abnormaal volume) uitgebreid met de nieuwe feature;
  - de toets is de toegevoegde IC (Fama-MacBeth per dag) of een encompassing-toets, **out-of-sample**;
  - op portefeuilleniveau de overlay met bevroren k en c, en de P4-regel (drawdown ≤ +0,5
    procentpunt, en het 95%-CI van het Sharpe-verschil boven 0).
- **Multipliciteit:**
  - de cumulatieve registerteller voor de DSR, met de variantie **per familie**;
  - Holm over de primaire toetsen per fase;
  - gatekeeping tussen de stadia (exploratief → bevestigend);
  - een **α-budget per jaar** voor bevestigende toetsen, bijvoorbeeld in totaal 0,05, verdeeld over
    vooraf geplande toetsen.
- **Bescherming van de out-of-sample-periode:**
  - vensters in `datasets.toml`;
  - loaders met een harde datumgrens en tests die falen bij overschrijding;
  - een toegangsledger;
  - een hash-registratie vóór het eerste lezen;
  - geen gebruik van forward-resultaten in development.
- **Wanneer er genoeg data is:** een bevestigende toets pas als de vooraf berekende power ≥ 80% is
  bij de geregistreerde minimale effectgrootte.
  - Een tijdreekseffect op 3 assets met een Sharpe rond 1 vraagt jaren; dat is in de praktijk niet
    bevestigbaar.
  - Cross-sectionele mechanismen met veel assets vragen typisch 6–12 maanden aan dagdata, afhankelijk
    van de IC en de spreiding.
  - Dat wordt per hypothese berekend en geregistreerd.

## 7. Concrete aanbevelingen voor de komende 3–6 maanden

Elk punt vraagt een afzonderlijk akkoord.

1. **Direct: de forward-criteria preregistreren** (§4.3–4.6), zolang er 0 forward-bars zijn. Daarbij
   horen een registerregel en een amendement bij de forward-registratie, zonder wijziging aan de
   kandidaat.
2. **Dataverzameling voor de forward league starten:** een dagelijkse geplande taak (netwerk naar
   Binance Public Data), met append-only snapshots, integriteitscontroles en een maandrapport dat
   alleen beschrijvend is.
3. **Forward-only collectors opzetten:** voor Binance metrics, mark- en premium-klines, liquidaties en
   orderboek-snapshots, Jupiter custody (elk uur) en read-only Jupiter-quotes. Alleen opslaan, niet
   analyseren.
4. **De datavensters** A, B en C en de forward-markering vastleggen in `datasets.toml`, met de loaders
   en tests volgens het `flow_data`-patroon.
5. **Een realistisch kostenmodel** voor spot op Solana, gekalibreerd op read-only quotes (beschrijvend;
   de bevroren kandidaat verandert niet).
6. **Geen nieuwe hypothesetoetsen** tot het exploratievenster is verlopen. Daarna één nieuwe, kleine
   fase (≤ 2 primaire trials) op venster A, met een registratie vooraf.
7. **Operationeel:** de GitHub-koppeling herstellen (de push geeft 403) en het back-upbeleid op Drive
   voortzetten.

**Te verwachten resultaat na 6 maanden:**
- een schone, verzamelde forward-reeks, met de integriteit bewaakt;
- de eerste exploratieve datasets van de nieuwe bronnen;
- geen bewijsclaim; de forward-evaluatie na 12 maanden staat vooraf vast.
