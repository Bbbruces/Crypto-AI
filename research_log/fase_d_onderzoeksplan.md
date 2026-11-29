# Fase D: onderzoeksplan onafhankelijke rendementsbronnen (concept 29-11-2026, ter beoordeling)

**Doel:** bronnen vinden die de bestaande portefeuille ("alle 70 gelijk (spot)") **marginaal
verbeteren**: lage correlatie, vooral in de periodes waarin het trendsysteem verliest. Er wordt
niets aan de 70 agenten, de forward-league of de bevroren kandidaten veranderd. Er wordt nog
niets geïmplementeerd.

## 1. Technische analyse van de huidige architectuur

### Wat er al is en direct herbruikbaar is

| Onderdeel | Module | Bruikbaar voor |
|---|---|---|
| Historische symbolenlijst inclusief gedeliste paren (S3) | `data/sources/binance_listing.py` | PIT-universum. **Spot is er al; futures moet worden toegevoegd** (913 USDT-perps ooit, 1.011 symbolen met funding-historie) |
| Klines, funding en checksums | `data/sources/binance_vision.py` | spot en futures, 1d/4h/15m, funding per maand |
| PIT-lidmaatschap (liquiditeit, leeftijd, geen look-ahead), gedwongen exit bij delisting | `research/universe_pit.py`, `simulate_xs(tradable=, delist_haircut=)` | XS-momentum, segmenten, pairs |
| 13 cross-sectionele factoren + `Panel` | `research/xsection.py` | XS-momentum en relatieve sterkte (scores zijn causaal) |
| Carry- en pairs-sleeves met funding en kosten | `research/sleeves.py` | carry, pairs (nu alleen BTC/ETH/SOL) |
| Nultests (joint block bootstrap) | `research/sleeves.py` | elke bron |
| Toegevoegde waarde, correlatie, LOO | `research/diversification.py` | marginale bijdrage aan de portefeuille |
| Clusters, effectief aantal bets | `research/ensembles.py` | onafhankelijkheid tegenover de 70 agenten |
| Funding per bar (getekend) | `core/funding.py` (`FundingSchedule`) | carry, en de funding op elke short |
| Perps met cross-margin, liquidatie, intrabar-stops | `core/venue.SimPerpVenue`, `core/engine` | uitvoerbaarheidscontrole van kandidaten |
| Datasplitsing, register, DSR, holdout-protocol | `research/datasets.py`, `registry.py`, `stats.py` | dezelfde borging |
| Toelatingseisen per regime (al eerder gebruikt voor carry/pairs) | `research_log/regime_protocol.md` | dezelfde lat |
| Rendementsreeks van "alle 70 gelijk (spot)" op dev en val | `runs/ensemble/returns_*.csv` (4h) | correlatie en marginale bijdrage |

### Wat ontbreekt of niet past (de kern van dit plan)

1. **De kern beslist per asset onafhankelijk.**
   - `RiskManager.decide` schaalt elke asset apart naar de target vol (doel × σ_doel / σ_asset).
   - Voor een **marktneutrale** portefeuille (long top, short bodem) breekt dat de neutraliteit:
     de longs en shorts krijgen een verschillende schaal, waardoor er onbedoeld netto beta
     ontstaat.
   - Er bestaat geen gewichtsvector met netto-/brutolimieten op portefeuilleniveau, en geen
     covariantie-gebaseerde vol-targeting.
   - **Gevolg:** in fase D worden nieuwe bronnen onderzocht als **sleeves** (gevectoriseerde
     simulatoren met exacte kosten en funding), zoals bij carry en pairs. Inbouw in de kern
     (een "cross-sectionele targetgenerator" plus een allocator tussen de 70 agenten en een
     sleeve) komt pas na een positieve evaluatie, met een eigen voorstel.
2. **Shorts vragen perps per token.**
   - Op spot kan het systeem niet shorten.
   - Jupiter Perps heeft alleen SOL, ETH en BTC: genoeg voor pairs binnen die drie, te weinig
     voor cross-sectioneel.
   - Binance heb je als handelsvenue afgewezen.
   - Uitvoerbaar op Solana is **Drift** (perps op tientallen tokens, funding per uur). Daarvan
     hebben we nog geen historische data.
   - **Gevolg:** het onderzoek gebruikt Binance-data als proxy en labelt dat zo. "Uitvoerbaar"
     vraagt een aparte controle op Drift (zie besluit 1).
3. **Futures-universum point-in-time ontbreekt.** `binance_listing` kent alleen spot. Nodig:
   - de listing van futures;
   - 1d-klines (plus 4h voor pairs) en funding van alle perps tot de start van de holdout;
   - het volume voor het liquiditeitsfilter.
4. **Kostenmodel per token ontbreekt.**
   - Nu: vaste bps.
   - Voor alts nodig: fee plus slippage die afhangt van ordergrootte ten opzichte van het
     dagvolume (square-root-impact), een maximale positie als % van het dagvolume, funding op
     elke perp-poot, en een liquidatiebuffer bij hefboom.
   - Na een positieve evaluatie volgt een pariteitstest tegen `SimPerpVenue`.
5. **Segmenten.**
   - Binance geeft geen historische sectorindeling. Categorieën van CoinGecko zijn van nu
     (look-ahead en survivorship).
   - **Voorstel:** eerst alleen PIT-berekenbare segmenten:
     - grootte op basis van het volgende volume (large, mid, small);
     - majors (BTC, ETH) tegenover de alt-mand;
     - leeftijd van de listing;
     - de 90-dagen-bèta ten opzichte van BTC.
   - Een handmatige sectorindeling (L1, DeFi, meme, …) alleen als vast, gedateerd bestand,
     met waarschuwing.

### Datasplitsing voor perps-bronnen
- **Perps-data:** BTC vanaf 2019-09, de meeste alts vanaf 2020–2021. Development is dan in de
  praktijk **2020-01 – 2022-12** (bull 2021, bear 2022, LUNA, FTX), korter dan de 5 jaar van het
  trendsysteem. Validation blijft 2023-01 – 2024-06.
- **Spot-varianten** (long-only of segmenten): development 2018–2022.
- **De holdout** (2024-07 – 2025-11) is verbrand en wordt **niet** gebruikt. Er is ook geen
  nieuwe holdout; het bewijs komt van validation (één keer) en daarna forward.

## 2. Onderzoeksvragen per bron

### D1. Cross-sectional momentum, marktneutraal
- **Theorie:** Jegadeesh & Titman (1993); in crypto Liu, Tsyvinski & Wu (2022): 1–4 weken
  momentum.
- **Opzet:**
  - PIT-perps-universum (top 30–50 op volume, ≥ 60 dagen historie, ≥ $5M per dag);
  - long het sterkste kwintiel, short het zwakste;
  - wekelijks herbalanceren, gelijk gewogen en vol-geschaald;
  - variant bèta-neutraal (gehedged met BTC).
- **Kosten:** fee en impact op beide poten, funding betaald of ontvangen per poot, gedwongen
  exit bij delisting.
- **Vooraf vastgelegd raster:** terugblik 7, 14 en 28 dagen = **3 trials** (plus 1 bèta-neutrale
  variant op de vooraf gekozen 28 dagen).
- **Bekend risico:** momentum-crashes (Daniel & Moskowitz). Rapporteren per regime.

### D2. Pairs trading over het brede universum
- **Theorie:** Gatev, Goetzmann & Rouwenhorst (2006); Engle & Granger (1987).
- **Opzet:**
  - een rollend formatievenster van 6 maanden: paren selecteren op afstand of cointegratie
    (ADF < −3,0) en halfwaardetijd van 2–30 dagen, binnen hetzelfde liquiditeitssegment;
  - daarna een handelsvenster van 1 maand met de vaste regels in/uit/stop bij een z-score van
    2,0 / 0,5 / 4,0;
  - maximaal 10 paren tegelijk.
- **Uit Q2 geleerd:** paren met SOL waren niet stationair. Selectie gebeurt nu **op het
  formatievenster**, nooit op de hele periode.
- **Raster:** afstandsmethode tegenover cointegratie = **2 trials**.

### D3. Funding/carry
- **D3a. Cash-and-carry (long spot, short perp), met een herziene instapregel.** In Q2 viel de
  carry tegen: hij stapte in op korte funding-pieken. Nieuwe regel (één variant, vooraf vast):
  - instappen alleen als de verwachte funding over 7 dagen de round-trip-kosten met een marge
    van 2× dekt;
  - de funding van 7 dagen moet zelf ook positief zijn;
  - uitstappen bij een netto 7-dagenfunding onder 0.

  De oude variant (3 dagen, 10%/5%) blijft ter vergelijking, maar is niet opnieuw geoptimaliseerd.
- **D3b. Cross-sectionele funding-carry, perps-only en marktneutraal:** short de perps met de
  hoogste funding, long die met de laagste. Theorie: Schmeling, Schrimpf & Todorov (2023).
- **Extra in het model:**
  - liquidatierisico op de shortpoot (stijgt het onderliggende met +X%, dan moet de margin
    bijgestort worden);
  - uitvoering over twee venues bij spot plus perp (overboekingskosten en vertraging).
- **Uitvoerbaarheid:** Jupiter heeft geen funding. D3 is alleen uitvoerbaar op Drift of een CEX,
  en wordt daarom gerapporteerd als "Binance-funding, proxy".
- **Raster:** **2 trials** (D3a en D3b).

### D4. Relatieve sterkte tussen segmenten
- **Opzet:** gelijk gewogen indices per PIT-segment (grootte, majors tegenover alts, bèta-tertielen).
  - **Marktneutraal:** long het sterkste segment, short het zwakste (28 dagen, wekelijks).
  - **Long-only rotatie:** het sterkste segment of cash. Dat is bewust een bèta-variant, alleen
    ter vergelijking.
- **Raster:** **3 trials** (grootte, majors/alts, bèta-tertielen; marktneutraal) + 1 long-only.

**Totaal: ±12 trials.** Elke run komt in het register; de deflated Sharpe telt mee met het
cumulatieve totaal (nu 4.433 + de ensemble-ronde).

## 3. Beoordeling: marginale bijdrage, niet de losse Sharpe

**Toelatingseisen** (vooraf vast; zelfde lat als het regimeprotocol, aangevuld met
portefeuille-eisen):
1. Netto Sharpe over development > 0,5, na alle kosten en funding.
2. Geen regime (bull, bear, zijwaarts) met een Sharpe < −0,5.
3. Correlatie met de 70-agent-portefeuille < 0,3, **ook in de slechtste 10% bars van de
   portefeuille** (stress-correlatie).
4. Sharpe boven het 90e percentiel van 20 nultests (joint block bootstrap, met de drift
   eruit gehaald).
5. **Portefeuille-eis:** "alle 70" met de sleeve erbij, op risicopariteit (gewicht vooraf vast,
   geen optimalisatie), moet op development een hogere Sharpe hebben **en** geen hogere max DD
   dan alle 70 alleen.
6. Uitvoerbaarheid:
   - de gemiddelde positie is maximaal 2% van het dagvolume;
   - de kosten zijn maximaal 50% van het bruto rendement;
   - de liquidatieafstand is ≥ 3 dag-sigma's.

**Rapportage per bron:**
- netto rendement, Sharpe, Sortino, max DD en Calmar;
- turnover, kosten en funding;
- per regime;
- correlatie (gewoon en in stress) met de 70-agent-portefeuille, de toegevoegde waarde
  (ΔSharpe, ΔMDD, ΔCalmar) en de nultests.

**Procedure:**
1. Alleen op development wordt geselecteerd.
2. De bronnen die toegelaten worden, krijgen **één** toets op validation, met dezelfde eisen.
3. Pas daarna volgt een voorstel voor inbouw in de kern en registratie als nieuwe kandidaat
   (met jouw akkoord). Bronnen die afvallen, worden met de reden gerapporteerd.

## 4. Benodigde data en wijzigingen (alleen research-code, niets in de kern)

| # | Wat | Hoe | Omvang |
|---|---|---|---|
| 1 | Listing van futures (ook gedeliste) | `binance_listing.futures_listing()`, dezelfde S3-host | 913 USDT-perps |
| 2 | 1d-klines en funding van alle perps tot de holdout | `BinanceVision("futures")` (bestaat) | ±10–15k maandbestanden, ±15 min download |
| 3 | 4h-klines voor kandidaat-paren | idem, alleen geselecteerde symbolen | klein |
| 4 | PIT-perps-universum | `universe_pit` uitbreiden met de perps-listing en minimumvolume in dollars | – |
| 5 | Kostenmodel per token | nieuw `research/costs.py`: fee, √-impact op het dagvolume, cap op % van het dagvolume, funding per poot | – |
| 6 | Long/short cross-sectionele simulator | nieuw `simulate_xs_ls` naast `simulate_xs` (die blijft ongewijzigd voor de bevroren kandidaten) | – |
| 7 | Pairs over het universum | `sleeves.pairs_sleeve` hergebruiken plus een rollende formatie/handels-wrapper | – |
| 8 | Carry v2 en cross-sectionele carry | `sleeves.carry_sleeve` hergebruiken; nieuwe instapregel als aparte functie | – |
| 9 | Segmentindices | nieuw `research/segments.py` (PIT-berekenbaar) | – |
| 10 | Portefeuillecombinatie en marginale bijdrage | nieuw `research/portfolio_combo.py`, bovenop `diversification.added_value` | – |
| 11 | Studie en rapport | `research/fase_d_study.py`, `research_log/fase_d_*.md` | – |
| 12 | Tests | causaliteit (geen look-ahead in selectie en lidmaatschap), kosten, neutraliteit van gewichten, delisting, funding-teken | – |

**Niet geraakt:** `core/`, `forward/`, `V2_FROZEN_DEFAULTS`, de bevroren kandidaten, de golden
tests en de 70 agenten.

## 5. Volgorde
1. Protocol vastleggen (deze eisen + raster) in het register.
2. Data: listing van futures, klines, funding, PIT-perps-universum; kwaliteitsrapport.
3. Kostenmodel en de long/short-simulator, met tests.
4. D1 → D2 → D3 → D4 op development, telkens met nultests en marginale bijdrage.
5. Rapport, en jouw beoordeling van welke bronnen naar validation gaan.
6. Eén toets op validation per toegelaten bron.
7. Pas daarna: een voorstel voor inbouw in de kern en registratie.
