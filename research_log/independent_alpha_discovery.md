# Independent Alpha Discovery: research- en architectuuraudit (29-11-2026)

**Status:** voorstel ter beoordeling.

**Wat er niet is gedaan:** geen code gewijzigd, geen backtest of simulatie, geen experiment
geregistreerd, niets gedownload, en geen holdout- of validation-data ingezien.

**Wat er wel is gedaan:** de codebase, de lokale datacache (bestandsnamen en kolomkoppen), de bestaande
rapporten in `research_log/` en de registraties zijn geïnspecteerd. Er staan in dit document geen
Sharpe-schattingen; waar iets niet is geverifieerd, staat dat erbij.

**Belangrijkste conclusies:**
1. **De executable-venue is de bindende beperking**, niet het aantal ideeën.
   - Uitvoerbaar zijn alleen Jupiter Perps (BTC, ETH, SOL; borrow fee voor long én short, geen
     funding), spot op Solana via Jupiter, en het zeer dunne Velocity.
   - Elke nieuwe bron moet uiteindelijk als **tijdreekspositie op BTC/ETH/SOL**, of als
     **long-only spotselectie op Solana**, uit te drukken zijn.
   - Binance-data kan wél als **signaalbron** dienen.
2. **De 70 agenten zijn in feite 1,8 onafhankelijke weddenschappen** (Q2): trend en een rem
   (reversion).
   - Ze gebruiken **uitsluitend prijs en volume** (OHLCV) van drie assets.
   - De holdout faalde (Sharpe 0,16) in een overwegend zijwaartse markt. Een bron die in zijwaartse
     markten verdient, heeft dus de hoogste portefeuillewaarde.
3. **Er ligt een ongebruikte databron in de cache:** de **taker-buy-volume** (agressor-volume) in alle
   Binance-klines.
   - Die is er daily voor 303 perps en 439 spotparen, en op 15 minuten voor BTC, ETH en SOL.
   - Geen enkele loader of agent gebruikt die kolom. Het is de goedkoopste route naar een
     werkelijk andere informatiebron dan prijs.
4. **Beste kandidaat voor fase F:** **order-flow-onbalans die nog niet in de prijs zit**, getoetst
   als mechanisme op het Binance-universum en vertaald naar een uitvoerbare tijdreeks op Jupiter
   Perps. Daarnaast, in dezelfde datapijplijn, **ontlading van crowded positionering**.

---

## 1. Uitgangspunten en lessen uit fase D en E

| Les | Bron | Gevolg voor het nieuwe onderzoek |
|---|---|---|
| Trend draagt het rendement; volume, volatiliteit en statistical zijn vrijwel trend (corr. 0,81–0,98); reversion halveert alleen de blootstelling | `diversificatie.md` (Q2) | Een kandidaat mag geen prijsfunctie van dezelfde drie assets zijn. Toets altijd op correlatie met de trendsleeve, ook in de staarten |
| Holdout van alle 70: Sharpe 0,16, de markt 76% zijwaarts; bull +2,54, zijwaarts −0,48 | `holdout_result.md` | Een sterke eis op de **bijdrage in het zijwaartse regime** |
| XS-momentum, pairs, segmenten, carry en funding-carry afgewezen (fase D: 12 trials; fase E: 17) | fase D en E | Deze exposures niet opnieuw; funding als **rangschikking** is uitgeput |
| Funding-carry (E1–E3): Holm-significant, maar zakt op portefeuillebijdrage (max DD +0,09–0,8 procentpunt) en DSR | `fase_e_rapport_dev.md` | Standalone Sharpe en significantie zijn onvoldoende; de bijdrage beslist. Leg de DSR-variantie **per familie** vooraf vast |
| Cash-and-carry (E4/E5): liquidaties door rallies en intraday-wicks; carry niet uitvoerbaar op Jupiter | E-rapport §6, `round_diversifiers_costs.md` | Liquidatie op 15-minutendata modelleren en de executable-venue vanaf het begin meenemen |
| Ontbrekende funding stilzwijgend als 0 ingevuld (ICP, TLM, BNX) | `fase_e_final_audit.md` §3.5 | Missing = NaN; een expliciete uitsluitingsregel en een maximumpercentage ontbrekend |
| Regimehulpfunctie las validation-koersen in | audit §6 | Elke loader krijgt een harde `end`, en een test die faalt bij data ≥ grens |
| `gross_return_sum` miste het liquidatieresultaat en de funding | audit §5.3 | Een P&L-identiteit als test: componenten tellen exact op tot de netto-P&L |
| Funding-tarief en slotkoers gelijktijdig gebruikt | audit §3.6 | Signalen op t gebruiken data tot t − ε; uitvoering op de volgende bar |
| Pooled DSR-variantie over heterogene families drukt de DSR | audit §2, rapport §8 | De methode vooraf per familie kiezen en vastleggen |

**Beschikbare periodes:**
- **Development 2020-07-01 – 2022-12-31** voor perps, of vanaf 2017 voor spot van BTC en ETH.
- **Validation 2023-01-01 – 2024-06-30:** voor deze nieuwe signaalfamilies ongebruikt, maar als
  marktperiode wel bekend uit eerdere fases (ensemble, Q3, regime-audit).
- **Holdout 2024-07 – 2025-11:** verbrand.
- **Na 2025-11-28:** gezien en deels verbrand.

Het enige werkelijk onafhankelijke bewijs na validation is dus **vooruit** (paper of forward league).

## 2. Inventaris van de infrastructuur

### 2.1 Beschikbare data (lokaal, geïnspecteerd)

| Dataset | Dekking (lokaal) | Velden | Nu gebruikt |
|---|---|---|---|
| Binance USD-M perps, daily klines (`data_cache/binance/futures/um/monthly/klines/*/1d`) | 303 symbolen, inclusief gedelisteerde; 2019/2020 – 2022-12 (fase D/E-panel) | OHLC, volume, quote_volume, **count (aantal trades)**, **taker_buy_volume**, **taker_buy_quote_volume** | OHLC, volume, quote_volume; **taker en count niet** |
| Binance spot, daily klines | 439 paren | idem | idem |
| Binance 15-minuten klines | BTC/ETH/SOL perp 2020-01/09 – **2024-07**; spot 2017-08 – **2024-07** | idem, incl. taker | alleen voor intrabar-stops (Q5) |
| Binance funding (maandbestanden) | ~8.400 bestanden; events per 8 uur | calc_time, interval, rate | fase D/E |
| Binance 4h/1d CSV (BTC/ETH/SOL spot + futures + funding) | tot **2026-11** (inclusief holdout en gezien) | OHLCV | core engine, league |
| Point-in-time S3-listing (spot en futures) | alle symbolen ooit | maanden met data | universe_pit |
| GeckoTerminal (Solana-pools) | ~20 pools, 4h, ongeveer 1 jaar (gezien) | OHLCV | eerste toernooien |
| Velocity (ex-Drift) | 5 markten sinds 2026-09 | daily candles, funding, snapshot | perps-vergelijking |
| Jupiter Perps custody | 6 snapshots (collector) | utilisatie, borrow-curve | venue-kalibratie |

**Let op (holdout-risico):**
- De 15-minutencache bevat juli 2024 (holdout).
- De 4h-CSV's lopen tot en met de gezien/verbrande periode.
- De bestaande loaders kappen op de holdoutgrens, maar **niet op de validation-grens**.
- Een development-proces moet dus expliciet en getest `end = 2023-01-01` meekrijgen. Het voorbeeld
  van de regimehulpfunctie in de audit laat zien dat dit nu niet vanzelf gaat.

### 2.2 Ontbrekende data

De beschikbaarheid hieronder komt uit publieke documentatie en is **niet geverifieerd** (geen
download toegestaan).

| Ontbrekend | Waarvoor | Mogelijke bron | Opmerking |
|---|---|---|---|
| Open interest, long/short-ratio's (top traders, accounts), taker-long/short-ratio | liquidatie en positionering, sentiment | Binance Vision `futures/um/daily/metrics` | Volgens de documentatie pas vanaf ongeveer eind 2021 → korte development-periode; te verifiëren |
| Premium-index, mark- en indexprijs-klines | basis, liquidatie op markprijs | Binance Vision `premiumIndexKlines`, `markPriceKlines`, `indexPriceKlines` | Een basisproxy is nu al te maken uit perp-close min spot-close |
| Orderboek (diepte, bid/ask) | echte microstructuur | Binance `bookTicker`/`bookDepth` (beperkte periodes); Tardis (betaald) | Niet in bezit; zonder dit is echte microstructuur niet te toetsen |
| Trades en aggTrades | order-flow-onbalans op tickniveau | Binance Vision `aggTrades` (zeer groot) | Taker-volume per bar is een aggregaat hiervan en volstaat voor een eerste toets |
| Liquidatie-events | cascades | Binance (beperkte historie); derde partijen | Proxy: wick, volume, OI-daling |
| Opties (IV, skew, term structure) | VRP, skew | Deribit (DVOL-index; volledige historie bij betaalde leveranciers) | Geen uitvoerbare optievenue voor ons |
| On-chain (exchange-flows, whales) | on-chain-alpha | Glassnode/CryptoQuant (betaald); Dune/Flipside | Licentie en kosten; vaak look-ahead door revisies |
| Stablecoin-supply | liquiditeitsimpuls | DefiLlama (gratis API, daily) | Weinig onafhankelijke observaties |
| Historie van Solana-DEX's (veel tokens, meerdere jaren) | long-only selectie, DEX-liquiditeit | eigen indexering, Dune of Flipside; Birdeye (key niet bruikbaar, niet opgeslagen) | Groot gat; GeckoTerminal levert maar ongeveer 1 jaar |
| Historie van Jupiter borrow fee en utilisatie | uitvoerbaarheid van elke Jupiter-strategie | eigen collector (vanaf nu) | Historisch alleen te benaderen (onzekerheid) |

### 2.3 Herbruikbare researchmodules

| Module | Hergebruik |
|---|---|
| `research/universe_pit.py` | point-in-time membership (top N, $-volume, leeftijd), zonder survivorship bias |
| `research/costs.py` (`CostModel`) | fee, halve spread, √-impact, ADV-cap; te kalibreren voor Jupiter |
| `research/xs_ls.py` (`simulate_ls`, `catchup_returns`, `quintile_ls`, `rolling_beta`) | daily long/short met regels voor datagaten; voor mechanismetoetsen op het Binance-universum |
| `research/carry_e.py` | liquidatiemodel met trace; de P&L-attributie moet nog worden gerepareerd (audit (b)) |
| `research/stats_e.py`, `research/stats.py` | Sharpe (dag, week, Lo), Holm, Newey-West, blokbootstrap, DSR, overlay met bevroren k en c |
| `research/registry.py`, `research/league.py` | cumulatieve telling van trials, bevriezen met code- en spec-hash, forward league |
| `research/fase_d_study.py` | vaste stressdagen; regimelabels (alleen na reparatie van de `end`-grens) |
| `core/` (engine, risk, execution, `JupiterPerpVenue`, intrabar-stops op 15m) | uitvoerbare vertaling op 4h; borrow, keeper-vertraging en isolated margin al gemodelleerd |
| `research/phase_d_data_quality.py` | sjabloon voor de datakwaliteitsrapportage |
| `data/sources/binance_vision.py` | download met checksum en cache; `_read_zip` kan de taker-kolommen lezen, maar de loaders laten ze nu vallen |

### 2.4 Beperkingen van de simulatoren

1. **Barresolutie.**
   - De research-simulatoren rekenen met dagen (`simulate_ls`, `carry_e`), de kern met 4 uur.
   - Intraday-effecten zijn alleen benaderend te zien, via de 15m-stops van de kern.
2. **Geen orderboek**, geen wachtrijen, geen maker-fills, geen latentie behalve de optionele
   keeper-vertraging.
   - De √-impact is niet gekalibreerd op Solana-DEX's.
3. **De liquidatie gebruikt de last-price-high** (Binance) en niet de markprijs. Isolated margin;
   de Binance-engine is niet gemodelleerd.
4. **De P&L-attributie is niet sluitend** (audit (b)).
   - De netto-P&L klopt wel.
   - Een identiteitstest is nodig voordat er rapportage plaatsvindt.
5. **Ontbrekende funding wordt als 0 ingevuld** in `load_perps_daily` (`fillna(0.0)`). Dat moet NaN
   worden, met een uitsluitingsregel.
6. **Funding wordt gelijktijdig met de slotkoers gebruikt** (latentie nul).
7. **De research-simulatoren zijn Binance-proxy's** (één venue). Er is geen multi-venue-model voor
   cross-exchange-strategieën.
8. **Short gaan in spot is niet mogelijk.** Een long-only Solana-selectie kan alleen worden
   gehedged met een SOL-perp-short op Jupiter, en die betaalt borrow fee.

### 2.5 Bestaande exposures (die we niet opnieuw willen kopen)

| Mechanisme | Waar het al zit | Status |
|---|---|---|
| Tijdreekstrend en -momentum, breakouts, MA's | 30 trend-agenten, de TSMOM-league | draagt het rendement |
| Volume als bevestiging (OBV, CMF, A/D, Force, PVT) | 8 volume-agenten | corr. 0,98 met trend; voegt niets toe |
| Volatiliteitsbreakout, squeeze, vol-managed, ATR-expansie, NR7 | 5 volatility-agenten | corr. 0,88 met trend; geen toegevoegde waarde |
| Korte- en langetermijnreversal, RSI, Bollinger, OU, VWAP | 17 reversion-agenten | rem op de blootstelling, geen hedge |
| Hour-of-day, day-of-week, turn-of-month, weekend | 4 calendar-agenten | geen toegevoegde waarde (Q2) |
| AR, EMA-regressie, entropie, Hurst, variance ratio, autocorrelatie | 6 statistical-agenten | corr. 0,81 met trend |
| XS-momentum, -low-vol en -multifactor (Solana-tokens; Binance-perps T1–T4) | league, fase D | afgewezen of zwak |
| Pairs en cointegratie (ETH/BTC, SOL/BTC, Binance-paren T5/T6) | sleeves, fase D | afgewezen |
| Funding-carry (XS T8/E1–E3) en cash-and-carry (T7/E4/E5) | fase D en E | afgewezen; carry niet uitvoerbaar op Jupiter |
| Size, majors/alts, listingleeftijd, BTC-bèta-segmenten | fase D T9–T12 | afgewezen |
| Regimewisselend ensemble | fase A | niet toegelaten |

**Wat niemand gebruikt:**
- de taker-buy-flow;
- het aantal trades;
- de spot-perp-basis als signaal;
- funding of basis als **tijdreekssignaal voor timing** in plaats van als rangschikking of carry;
- open interest;
- opties;
- on-chain-data.

## 3. Scorecard per alpha-familie

**Legenda:**
- Onafhankelijkheid: verwacht ten opzichte van alle 70.
- Sharpe-potentie: kwalitatief (laag / midden / hoog), zonder getallen.
- Data:
  - **A** = te onderzoeken met de huidige lokale data;
  - **B** = extra historische data nodig;
  - **C** = realtime data of een andere exchange nodig.
- Uitvoerbaar: J = Jupiter Perps (BTC/ETH/SOL), S = Solana-spot, — = niet op onze venues.

### 3.1 Market microstructure

| Subfamilie | Rationale | Onafh. | Potentie | Data | Resolutie | Kosten en uitvoering | Complexiteit | Past in architectuur | Klasse |
|---|---|---|---|---|---|---|---|---|---|
| Orderboek-onbalans | voorspelt de mid-price over seconden tot minuten | hoog | hoog op seconden | orderboek (ontbreekt) | ms–s | vereist colocatie en maker-fills; niet op Jupiter (oracleprijs) | zeer hoog | nee | **C** |
| **Order-flow-onbalans (taker-flow)** | geïnformeerde of gedwongen agressors; prijsdruk en permanente impact (Kyle; Cont, Kukanov & Stoikov) | midden–hoog als ze **voorbij** de prijs wordt gemeten | onbekend op dag/4h; literatuur sterker op korte horizon | **taker_buy_volume (aanwezig)** | 15m – 1d | op dag/4h uitvoerbaar via J; kosten 6 bps + borrow | laag–midden | ja (nieuwe feature-loader) | **A** |
| Bid-ask-dynamiek | spread als liquiditeitsstress | midden | laag | quotes (ontbreekt) | s–min | — | hoog | nee | C |
| Liquidity provision (maker) | spread verdienen, inventory risk | hoog | hoog bij schaal | orderboek, eigen fills | ms | Jupiter is oracle-based, dus geen market making; Velocity te dun | zeer hoog | nee | C |
| Korte price impact en reversal | tijdelijke impact keert terug | midden | midden | 15m OHLCV plus taker (aanwezig) | 15m–4h | kosten per round trip zijn waarschijnlijk groter dan het effect | midden | deels | A |

### 3.2 Volatility strategies

| Subfamilie | Rationale | Onafh. | Potentie | Data | Resolutie | Uitvoering | Complexiteit | Klasse |
|---|---|---|---|---|---|---|---|---|
| Volatility risk premium | verzekeringspremie op opties | hoog (short-vol-profiel) | midden–hoog, met staartrisico | IV (ontbreekt) | daily | **geen optievenue**; alleen als signaal | midden | B, en — voor uitvoering |
| Vol-breakout, compressie en expansie | volatility clustering | **laag** (al 5 agenten, corr. 0,88) | laag incrementeel | aanwezig | 4h | J | laag | A, maar **dubbel** |
| Overgangen tussen volregimes | regimewissels | laag–midden | laag | aanwezig | daily | J | midden | A; fase A wees regimewisseling al af |
| Realized-vol-termijnstructuur (15m tegen daily) als timing | intraday-RV loopt voor op daily-RV | midden | laag–midden | aanwezig | 15m–1d | J | laag | A |

### 3.3 Cross-exchange arbitrage

| Subfamilie | Rationale | Onafh. | Potentie | Data | Uitvoering | Klasse |
|---|---|---|---|---|---|---|
| Prijsdislocaties | arbitrage tussen venues | hoog | hoog, maar beconcurreerd | meerdere venues, realtime | vereist meerdere venues met inventory; wij hebben geen CEX-toegang | **C** |
| Funding-verschillen | carry tussen venues | hoog | midden | Velocity-funding tegenover Binance | Velocity te dun; Jupiter heeft geen funding maar borrow | C |
| Basisverschillen | idem | hoog | midden | idem | idem | C |
| Lead-lag tussen exchanges | prijsontdekking op de CEX, DEX volgt | midden | onbekend | Binance 15m plus een historische DEX-reeks (ontbreekt) | Jupiter Perps handelt op de oracleprijs, dus weinig lag uit te buiten; Solana-spot mogelijk | **C/B** |

### 3.4 Liquidation dynamics

| Subfamilie | Rationale | Onafh. | Potentie | Data | Resolutie | Uitvoering | Klasse |
|---|---|---|---|---|---|---|---|
| Liquidatie-cascades | gedwongen verkoop of aankoop zonder informatie, daarna herstel | **hoog** (contrair op extreme dagen, terwijl trend juist meeloopt) | midden | proxy aanwezig (wick, volume, taker); echte liquidaties ontbreken | 15m–1d | J (BTC/ETH/SOL) | **A (proxy) / B (echt)** |
| OI-schokken | het afbouwen van hefboom voorspelt de volatiliteit en het herstel | hoog | midden | OI (ontbreekt; Binance metrics, mogelijk pas vanaf eind 2021) | 5m–1d | J | B |
| Gedwongen ontlading van posities | crowding wordt ontladen | hoog | midden | funding, basis, taker (aanwezig); OI (ontbreekt) | daily | J | **A/B** |
| Onbalans tussen long- en shortpositionering | contrair sentiment | midden | laag–midden | L/S-ratio's (ontbreekt) | daily | J | B |

### 3.5 Options-derived signals

| Subfamilie | Rationale | Onafh. | Potentie | Data | Uitvoering | Klasse |
|---|---|---|---|---|---|---|
| Implied tegenover realized | VRP als timing van risico | midden | onbekend | Deribit-IV (ontbreekt) | alleen als signaal op J | B |
| Skew | vraag naar crashbescherming | midden | onbekend | idem | idem | B |
| Termijnstructuur | stress (backwardation) | midden | onbekend | idem | idem | B |
| Optiepositionering (gamma) | dealer-hedging | midden | onbekend | OI per strike (betaald) | idem | B/C |

**Kanttekening:** de optiehistorie voor crypto is kort (DVOL vanaf ongeveer 2021) en sterk
geconcentreerd (Deribit). Opties kunnen we niet zelf verhandelen.

### 3.6 On-chain alpha

| Subfamilie | Rationale | Onafh. | Potentie | Data | Risico's | Klasse |
|---|---|---|---|---|---|---|
| Exchange in- en outflows | verkoopdruk door deposits | midden | laag–midden | betaald | labelrevisies, dus look-ahead | B |
| Whale-activiteit | geïnformeerde grote spelers | midden | laag | betaald of zelf indexeren | survivorship en labels | B |
| Stablecoin-flows | liquiditeitsimpuls | laag–midden (macro, valt samen met trend) | laag | DefiLlama (gratis) | weinig onafhankelijke cycli | B |
| Netwerkactiviteit | adoptie | laag (traag, valt samen met trend) | laag | gratis | lage frequentie | B |
| DEX-liquiditeit (Solana) | liquiditeitsschokken en LP-uittocht voorspellen de spread en het rendement op de executable-venue | **hoog** | onbekend | Solana-DEX-historie (ontbreekt; eigen indexering) | data-engineering groot | **C/B** |

### 3.7 Statistical arbitrage

| Subfamilie | Rationale | Onafh. | Potentie | Data | Status | Klasse |
|---|---|---|---|---|---|---|
| Relative value en cointegratie | mean reversion van een spread | hoog | laag in crypto (fase D T5/T6 afgewezen; SOL-paren −73 tot −80%) | aanwezig | **al getoetst** | A, maar dubbel |
| Mean reversion tussen gerelateerde assets | idem | idem | idem | aanwezig | al getoetst | A, maar dubbel |
| Residual-momentum (XS) | momentum ná bèta en sector | midden | laag–midden (T4 bèta-neutraal: Sharpe 0,83, afgewezen) | aanwezig | grotendeels getoetst | A |
| XS-kortetermijnreversal als **liquiditeitspremie** | liquidity provision via het tegenovergestelde van flow | midden–hoog | onbekend | aanwezig | niet getoetst (wel single-asset ST-reversal) | A, maar **niet uitvoerbaar** (XS op 3 assets) |

### 3.8 Calendar- en gedragseffecten

| Subfamilie | Rationale | Onafh. | Potentie | Data | Status | Klasse |
|---|---|---|---|---|---|---|
| Effecten rond de funding-afrekening (00/08/16 UTC) | posities worden vóór de afrekening gesloten of verlegd, afhankelijk van het teken van de funding | hoog (intraday, conditioneel) | onbekend; kosten waarschijnlijk dominant | 15m plus funding (aanwezig) | **niet getoetst** (hour-of-day is onconditioneel) | A |
| Weekend | lage liquiditeit | laag | laag | aanwezig | agent bestaat; geen toegevoegde waarde | dubbel |
| Maandeinde | rebalancing | laag | laag | aanwezig | turn-of-month-agent bestaat | dubbel |
| Event-driven (listings, unlocks, delistings) | voorspelbare verkoopdruk | hoog | midden | listing-data deels aanwezig (S3-listing); unlocks ontbreken | niet getoetst | B; uitvoering op S/J beperkt |

### 3.9 Sentiment en positionering

| Subfamilie | Rationale | Onafh. | Potentie | Data | Klasse |
|---|---|---|---|---|---|
| Long/short-ratio's | contrair op retail-crowding | midden | laag–midden | ontbreekt (metrics) | B |
| Veranderingen in OI | hefboomopbouw | midden–hoog | midden | ontbreekt | B |
| **Funding-extremen (tijdreeks, contrair)** | crowding; dure hefboom voorspelt een ontlading | midden–hoog (in bull-toppen tegen trend in) | onbekend | **aanwezig** | **A** |
| Crowded positionering (combinatie van funding, basis, taker en volume) | idem | midden–hoog | onbekend | aanwezig (zonder OI) | **A** |

### 3.10 Overzicht per dataklasse

| Klasse | Families en subfamilies |
|---|---|
| **A: huidige data** | order-flow-onbalans (taker), korte impact en reversal, funding-afrekening intraday, funding- en basis-extremen als tijdreeks, cascade-proxy (wick + taker + volume), RV-termijnstructuur, XS-reversal als liquiditeitspremie (alleen als mechanismetoets) |
| **B: extra historische data** | OI en L/S-ratio's, echte liquidaties, premium/mark-klines, opties (IV, skew, termijnstructuur), stablecoin-supply, on-chain-flows, unlocks |
| **C: realtime of andere venue** | orderboek, liquidity provision, cross-exchange-arbitrage, lead-lag naar Solana-DEX's, DEX-liquiditeit (eigen indexering) |

**Overgeslagen, omdat ze in essentie dezelfde exposure hebben als een bestaande agent of sleeve:**
vol-breakout en -compressie, weekend, maandeinde, cointegratie en pairs, XS-momentum en
residual-momentum, en funding-carry.

## 4. Rangschikking: vijf onderzoekshypotheses

De volgorde is gebaseerd op de verwachte **onderzoekswaarde**:
- nieuwe informatie;
- falsifieerbaar met de huidige data;
- uitvoerbaar op onze venues;
- lage kosten van een negatief antwoord.

De volgorde is niet gebaseerd op een theoretische Sharpe.

### H1: Order-flow-onbalans die nog niet in de prijs zit ("flow ahead of price")

- **Strategiegedachte:**
  - Definieer per asset en bar de onbalans OFI = (2 × taker_buy_volume − volume) / volume, in
    [−1, 1].
  - Regresseer, rollend en causaal, de OFI op het gelijktijdige rendement. Het **residu** is flow die
    nog niet in de prijs zit.
  - Hypothese: een positief residu (aanhoudende koopdruk zonder bijbehorende prijsstijging, dus
    absorptie door limietorders) voorspelt het rendement over de volgende 1–5 dagen.
  - Twee vertalingen:
    - **(a) mechanismetoets:** cross-sectioneel op het point-in-time Binance-perps-universum,
      marktneutraal; research-only, met het label "Binance-proxy, niet uitvoerbaar";
    - **(b) uitvoerbaar:** een tijdreekspositie op BTC/ETH/SOL via Jupiter Perps, met het signaal uit
      de Binance-flow.
- **Waarom dit onafhankelijk kan zijn:**
  - De informatiebron (de kant van de agressor) zit in geen enkele agent: OBV en CMF gebruiken de
    richting van de prijs, niet die van de taker.
  - Door het prijsrendement eruit te regresseren, is het signaal per constructie orthogonaal op de
    gelijktijdige prijsbeweging.
  - De bewering is precies dat het iets voorspelt wat trend niet ziet.
- **Data:** taker_buy_volume en volume (daily: aanwezig; 15m BTC/ETH/SOL: aanwezig), plus close en
  funding. Geen download nodig.
- **Falsifieerbaar:**
  - **Primaire toets:** de rank-IC (Spearman) van het residu op het toekomstige rendement over 1, 3
    en 5 dagen, met een Newey-West t-toets. Toetsen worden over de horizonnen gecorrigeerd met Holm.
  - **Placebotoetsen:**
    - de flow k dagen naar de toekomst verschuiven, waarna de IC moet verdwijnen (lekcontrole);
    - permutatie binnen de dag (XS);
    - de flow vervangen door het volume zonder kant: daarmee toets je of het om de **kant** gaat.
  - **Orthogonaliteit:** de IC moet blijven bestaan na het eruit regresseren van het 1-, 7- en
    28-daagse momentum en van de funding.
  - **Afwijzen** als een van deze toetsen faalt.
- **Ontwikkelwerk:**
  - een loader voor de taker-kolommen (spot en perp), met NaN bij ontbreken;
  - een datakwaliteitsrapport: aandeel ontbrekend, of taker ≤ volume, consistentie tussen spot en
    perp;
  - een IC- en placebomodule;
  - de vertaling naar tijdreekspositie in de kern (4h of daily), met `JupiterPerpVenue`.
- **Waarschijnlijke redenen voor falen:**
  - (1) De taker-flow is op dagniveau al volledig in de prijs verwerkt, dus het residu is ruis.
  - (2) Het effect zit op minuten, niet op dagen.
  - (3) Het werkt XS, maar op drie assets is er te weinig onafhankelijke informatie.
  - (4) Wash trading en incentives voor makers vertekenen de taker-data bij kleine perps. Beperken
    tot point-in-time liquide leden.
  - (5) De borrow fee van Jupiter vreet een zwak signaal op. Volgens de custody-snapshots is die
    10%/jr bij nul utilisatie, 20–35%/jr bij de doelutilisatie van BTC en SOL, en tot 100–150%/jr
    aan het maximum, op de notional.

### H2: Ontlading van crowded positionering (contrair op dagen met gedwongen ontlading)

- **Strategiegedachte:**
  - Een **crowding-score** per asset (BTC/ETH/SOL, en als mechanismetoets het hele universum),
    uitsluitend uit huidige data:
    - het funding-percentiel (30–90 dagen);
    - de spot-perp-basis (perp-close ÷ spot-close − 1);
    - de taker-onbalans.
  - Een **ontladingsdag** = een extreme intraday range plus een volumepiek plus een omslag in
    taker-flow tegen de crowding in. Dat is een proxy voor een cascade.
  - Hypothese: na een ontladingsdag bij hoge crowding volgt herstel over 1–5 dagen (de cascade is
    niet informatief). Zonder ontlading voorspelt hoge crowding een verhoogd neerwaarts staartrisico.
    Dat is bruikbaar als **risicobegrenzer** voor alle 70.
- **Waarom dit onafhankelijk kan zijn:**
  - Het signaal wordt getriggerd door gebeurtenissen en is contrair.
  - Het is actief juist rond toppen en crashes, waar trend te laat is.
  - Het gebruikt funding en basis als **timing**, niet als carry of rangschikking. Dat is een andere
    exposure dan E1–E5.
- **Data:** funding, close, high en low, spot-close en taker (allemaal aanwezig). Uitbreiding: OI en
  L/S-ratio's uit Binance metrics (B, met mogelijk korte historie).
- **Falsifieerbaar:**
  - Een gebeurtenisstudie met een vooraf vaste definitie: rendement na de gebeurtenis tegenover
    gematchte niet-gebeurtenissen (zelfde volatiliteit, zelfde regime). Bootstrap per blok.
  - Bij een toereikend aantal gebeurtenissen: minimaal 30 per asset in development, anders
    **"niet beslisbaar = afgewezen"**.
  - Placebo: dezelfde ranges en volumes zonder voorafgaande crowding.
- **Ontwikkelwerk:**
  - een basisreeks met juiste tijdsaansluiting tussen spot en perp;
  - een detector voor gebeurtenissen;
  - een module voor de gebeurtenisstudie;
  - liquidatie- en stoprisico op 15m in de kern (bestaat al).
- **Waarschijnlijke redenen voor falen:**
  - te weinig gebeurtenissen (statistische power);
  - "catching falling knives" in echte bearmarkten (LUNA, FTX);
  - de gebeurtenissen vallen samen met reversion-agenten, en zijn dan dus dubbel;
  - de definitie wordt snel overgefit: daarom precies één definitie vooraf.

### H3: Effect rond de funding-afrekening, intraday

- **Strategiegedachte:**
  - In de 15–60 minuten vóór 00, 08 en 16 UTC sluiten of verleggen hefboomhouders posities om
    funding te ontlopen. Dat geeft een prijsdruk tegen de kant die de funding betaalt.
  - Ná de afrekening volgt een gedeeltelijke omkering.
  - De richting is afhankelijk van het teken en de grootte van de lopende funding.
- **Waarom dit onafhankelijk kan zijn:**
  - Het is een intraday effect van een paar kwartieren, conditioneel op funding, en staat los van
    de trend op 4h.
  - `hour_of_day` leert alleen een onconditioneel seizoenspatroon op 4h-bars.
- **Data:** 15m-perp- en spotklines plus funding-events (aanwezig voor BTC/ETH/SOL tot en met
  juni 2024; de rest is holdout en wordt niet gebruikt).
- **Falsifieerbaar:**
  - Het gemiddelde 15m-rendement in vaste vensters rond de afrekening, gesplitst naar funding-tercielen.
  - Verschiltoets met Newey-West; dezelfde vensters op niet-afrekeningsuren als placebo.
  - **Kostenkruis:** het bruto effect moet groter zijn dan 2 × (6 bps + impact) plus het
    keeper-risico. Anders afwijzen als niet uitvoerbaar, ook als het statistisch bestaat.
- **Ontwikkelwerk:**
  - een 15m-loader met een harde `end`;
  - een module voor de gebeurtenisvensters;
  - uitvoering op 15m in de kern of een aparte intraday-simulator, inclusief keeper-vertraging.
- **Waarschijnlijke redenen voor falen:**
  - het effect is kleiner dan de kosten (zeer waarschijnlijk);
  - het effect is Binance-specifiek en zit niet in de oracleprijs van Jupiter;
  - het is in de loop van de tijd wegge-arbitreerd (het effect neemt af). Daarom moet het per
    jaar worden gerapporteerd.

**Waarde:** zelfs bij een negatief resultaat levert H3 harde kennis op over onze
uitvoeringsgrens op intradayniveau.

### H4: OI-schokken en liquidatie-dynamiek (met echte OI-data)

- **Strategiegedachte:** een abrupte OI-daling (deleveraging) samen met een prijsdaling voorspelt
  herstel. Een OI-opbouw samen met stijgende funding voorspelt fragiliteit. Uitvoerbaar als
  tijdreekspositie of als risicobudget op BTC/ETH/SOL.
- **Waarom dit onafhankelijk kan zijn:** OI is informatie over **hefboom**, die niet uit de prijs
  volgt. In de literatuur verklaart OI de staarten (deleveraging) beter dan de trend.
- **Data:** Binance `futures/um/daily/metrics` (OI, L/S-ratio's); **download nodig**. De historie
  begint volgens de documentatie mogelijk pas eind 2021. Dat moet worden geverifieerd en geeft
  mogelijk minder dan 13 maanden development.
- **Falsifieerbaar:** zoals H2, maar met OI. Is er minder dan 24 maanden development, dan is H4
  alleen als **uitbreiding van H2** zinvol, niet als zelfstandige trial.
- **Ontwikkelwerk:** een downloader en loader voor metrics (alleen na toestemming), en een
  completeness- en revisiecontrole.
- **Waarschijnlijke redenen voor falen:** korte historie, weinig cycli, overlap met H2.

### H5: Liquiditeitsdynamiek van Solana-DEX's als selectiesignaal op de executable-venue

- **Strategiegedachte:**
  - Op Solana-spot (onze echte venue) voorspellen veranderingen in poolliquiditeit (TVL, LP-in- en
    uitstroom), volume per TVL en het aantal unieke traders het rendement en de spread van tokens.
  - Long-only selectie, eventueel gehedged met een short op SOL-perp via Jupiter.
- **Waarom dit onafhankelijk kan zijn:** een ander universum (Solana-tokens), een andere
  informatiebron (on-chain liquiditeit) en direct de venue waarop we handelen.
- **Data:** een meerjarige Solana-DEX-historie per pool. **Ontbreekt** en vergt eigen indexering of
  een externe leverancier. GeckoTerminal levert maar ongeveer 1 jaar, en dat jaar is al gezien.
- **Falsifieerbaar:** XS-IC op een point-in-time tokenuniversum, met survivorship-controle (dode
  tokens), placebo en kosten op basis van echte pooldiepte.
- **Ontwikkelwerk:** groot. Datapipeline, PIT-universum van Solana-tokens, en een impactmodel per pool.
- **Waarschijnlijke redenen voor falen:**
  - te korte en ruisige historie;
  - rugpulls en survivorship;
  - impact bij kleine pools;
  - de hedge kost borrow fee.

**Bewust niet in de top 5:**

| Kandidaat | Reden |
|---|---|
| Opties / VRP | geen venue, betaalde data, korte historie |
| Cross-exchange | geen CEX-toegang, Velocity te dun |
| Orderboek en market making | geen data en geen venue |
| Pairs, weekend en vol-breakout | dubbel met bestaande agenten of sleeves |
| On-chain flows (betaald) | look-ahead door revisies en licentiekosten |

## 5. Beste kandidaat

**H1 (order-flow-onbalans), samen met H2 in dezelfde datapijplijn.** Waarom:
- De data is al aanwezig. Er is geen download nodig, alleen een loader voor kolommen die we al
  hebben.
- Het is een **nieuwe informatiebron**: de kant van de agressor, en straks hefboom en crowding. Het
  is geen nieuwe transformatie van dezelfde prijs.
- Het is falsifieerbaar met harde placebo- en lektoetsen voordat er één P&L-simulatie draait.
- Er is een uitvoerbare vertaling (Jupiter Perps op BTC/ETH/SOL).
- Een negatief antwoord is goedkoop en informatief: dan weten we dat de dagelijkse taker-flow al in
  de prijs zit.

## 6. Voorstel voor fase F: "Flow & Positioning"

### 6.1 Onderzoeksvragen
1. Bevat de dagelijkse taker-flow informatie over het toekomstige rendement die **niet** in de prijs,
   het momentum of de funding zit (H1)?
2. Zijn dagen met gedwongen ontlading bij hoge crowding gevolgd door voorspelbaar herstel, of
   markeren ze staartrisico (H2)?
3. Is een eventueel effect **uitvoerbaar** op Jupiter Perps (BTC/ETH/SOL), na fee, impact,
   borrow fee en keeper-vertraging?
4. Verbetert het de portefeuille van alle 70, vooral **in het zijwaartse regime**, bij een vast
   risicobudget?

### 6.2 Opzet in fasen (elke fase heeft een eigen akkoord van de gebruiker)

| Fase | Inhoud | Uitvoer | Stopregel |
|---|---|---|---|
| **F0: data-integriteit** (geen rendementen, geen signalen) | loader voor taker en count; missing = NaN; controles op taker ≤ volume, tijdstempels (kline-sluiting), spot tegenover perp, aandeel ontbrekend per symbool en jaar; harde grens `end = 2023-01-01` met een test; reparatie van `fillna(0)` bij funding; een P&L-identiteitstest in de simulatoren | datakwaliteitsrapport | ontbreekt > 5% van de member-dagen, of zijn er inconsistenties → stoppen of de bron uitsluiten |
| **F1: mechanismetoets** (alleen development) | H1: IC, placebo, orthogonaliteit, XS op het Binance-PIT-universum; H2: gebeurtenisstudie | IC- en gebeurtenisrapport, met nulverdelingen | één vooraf vastgelegde toets per hypothese; faalt die, dan wordt de hypothese afgesloten |
| **F2: uitvoerbare vertaling** (alleen development) | tijdreeks op BTC/ETH/SOL via de kern met `JupiterPerpVenue`, intrabar 15m, borrow-scenario's | P&L met een sluitende attributie, overlay met alle 70 | de afwijzingscriteria in §6.7 |
| **F3: validation** (één keer, aparte toestemming) | alleen overlevenden, alles bevroren | validation-rapport | geen herhaling |
| **F4: forward** (aparte toestemming) | shadow-registratie in de forward league | doorlopend | vooraf vastgelegde evaluatiedatum |

### 6.3 Hypotheses en trials (vóór F1 definitief te registreren)

**H1, primair:**
- **H1-XS (mechanisme):** residu-OFI over 3 dagen, horizon 3 dagen, PIT top 40.
- **H1-TS (uitvoerbaar):** hetzelfde signaal op BTC/ETH/SOL, gelijk gewogen, daily.

**H2, primair:**
- **H2-E (gebeurtenis):** één definitie van een ontladingsdag, horizon 3 dagen.
- **H2-R (risicobegrenzer):** de crowding-score verlaagt het risicobudget van alle 70. Dit is een
  overlay en geen nieuwe positie.

**Robuustheid** (alleen cellen, geen eigen kandidaten):
- H1: lookback 1 / 3 / 7 dagen × horizon 1 / 3 / 5 dagen;
- H2: drempel (één alternatief) × horizon;
- kosten ×1 / ×2;
- borrow fee laag / basis / hoog.

Alle cellen tellen mee in het register. Een voorlopig plafond: ongeveer 4 primaire trials en
ongeveer 30 cellen, definitief te tellen bij registratie.

### 6.4 Datavereisten
- **F0–F2:** uitsluitend lokale data (daily perps en spot inclusief taker, 15m BTC/ETH/SOL tot en met
  2022-12, funding). Geen download nodig.
- **Optioneel, na apart akkoord:**
  - Binance `metrics` (OI) en `premiumIndexKlines`, als uitbreiding van H2;
  - netwerkverificatie van de 193 ontbrekende funding-bestanden uit de audit van fase E;
  - een Jupiter-borrow-collector voor de forward-fase.

### 6.5 Development en validation
- **Development 2020-07-01 – 2022-12-31** voor perps. Voor H1-TS op BTC/ETH-spot-taker kan
  development vanaf 2017-08 lopen, maar dat moet vooraf worden gekozen.
- **Validation 2023-01-01 – 2024-06-30:** precies één toets per overlevende trial, met een ledger (zoals
  in fase E). Geen significantietoets op validation, tenzij een validation-nulprotocol vooraf is
  geregistreerd. De les uit amendement 2 is hier toegepast.
- **Geen holdout.** Daarna een forward/paper-test als echte out-of-sample.

### 6.6 Anti-overfitting en multipliciteit
- Het protocol, de definities, het grid en de criteria worden vóór de eerste signaalberekening
  geregistreerd (SHA-256 in het register). Er wordt niet gezocht buiten het grid.
- De mechanismetoets (F1) komt **vóór** elke P&L-simulatie. Geen P&L voor hypotheses die F1 niet halen.
- **Placebo- en lektoetsen zijn verplicht:**
  - de flow in de tijd verschuiven;
  - permutatie binnen de dag;
  - het teken omdraaien;
  - volume zonder kant gebruiken.
- **Orthogonalisatie** op momentum (1/7/28 dagen), funding en het signaal van alle 70.
- 999 nulruns per primaire trial, met vaste seeds (seed = 100.000 × trial + run).
- Holm over de primaire trials binnen fase F.
- **DSR:** het cumulatieve aantal trials uit het register plus de trials van fase F.
  - De variantie wordt **per hypothesefamilie** (H1, H2) vooraf vastgelegd. Dat is de les uit de
    audit van fase E: niet poolen over heterogene families.
- **Minimumpower:** H2 vereist ≥ 30 gebeurtenissen per asset in development, en H1-TS ≥ 100
  onafhankelijke signaalwissels. Wordt dat niet gehaald, dan is de uitkomst "niet beslisbaar", wat
  afwijzing betekent.
- Geen tussentijdse aanpassingen; elke wijziging alleen via een geregistreerd amendement vóór de run.

### 6.7 Criteria voor toelating en afwijzing (alle vereist; vooraf te registreren)

**Mechanisme (F1):**

| # | Eis |
|---|---|
| M1 | H1: Holm-gecorrigeerde IC-toets p < 0,05 op de primaire horizon, met het teken dat vooraf is vastgelegd |
| M2 | De placebo's tonen geen effect (p > 0,2): de verschoven flow is geen ruis-artefact, en volume zonder kant doet het niet even goed |
| M3 | De IC blijft ≥ 50% van zijn grootte na orthogonalisatie op momentum en funding |
| M4 | H2: een gebeurtenisstudie met blokbootstrap; de ondergrens van het 90%-CI van het overrendement ligt boven 0 |

**Uitvoerbaar en portefeuille (F2):**

| # | Eis |
|---|---|
| P1 | Laagste van SR_dag, SR_week en SR_Lo > 0,5 netto, na Jupiter-fee, impact, borrow fee (basis-scenario) en keeper-vertraging |
| P2 | Het hoge borrow-scenario geeft een netto rendement > 0 |
| P3 | Overlay met een bevroren 25% risicobudget: hogere SR_dag dan alle 70 alleen, en een bijdrage > 0 in het **zijwaartse regime** |
| P4 | Max drawdown van de combinatie niet hoger dan die van alle 70. **Keuze voor de gebruiker vóór registratie:** zonder tolerantie (zoals in fase E), of met een vooraf vaste tolerantie (bijv. ≤ +0,5 procentpunt) en daarnaast een bootstrap-CI op het verschil in Sharpe. Dit is een principiële keuze, geen aanpassing achteraf |
| P5 | Correlatie en stresscorrelatie met alle 70 < 0,3, en een rendement op de vaste stressdagen niet slechter |
| P6 | Geen marktregime met SR_dag < −0,5; een positief netto rendement in ≥ 2 van de 3 kalenderperiodes, waaronder 2022 |
| P7 | 0 liquidaties bij de vooraf vastgelegde hefboom; liquidatie en stops op 15m binnen de candle |
| P8 | Positie ≤ 1% van de open interest per asset op Jupiter (capaciteitsaanname vooraf vast) |
| P9 | Kosten ≤ 50% van het bruto rendement, met een **sluitende** attributie: componenten tellen op tot de netto-P&L (test) |
| P10 | DSR > 0,5 en Holm p < 0,05 (op development; zoals amendement 2) |

**Data en proces (doorlopend):**

| # | Eis |
|---|---|
| D1 | Geen enkele ingelezen waarde met een tijdstempel ≥ 2023-01-01 in development-processen (getest) |
| D2 | Ontbrekend aandeel ≤ 5% van de member-dagen per gebruikte kolom; nooit ingevuld als 0 |
| D3 | Signalen op t gebruiken data tot en met de sluiting van t; uitvoering op de open van t + 1 (geen gelijktijdigheid) |

**Afwijzing:**
- Faalt één eis, dan wordt de trial afgewezen, zonder uitzondering achteraf.
- Faalt F1, dan wordt er geen P&L gemaakt.
- Een positief eindresultaat betekent hooguit "onderzoekskandidaat". Integratie alleen met een
  apart akkoord.

### 6.8 Grenzen (ongewijzigd)
- Geen wijzigingen aan de 70 agenten, de forward league, de bevroren kandidaten, `core/` of execution.
  Nieuwe code komt alleen in `research/` en `data/`, met eigen tests.
- Geen holdout. Validation één keer. Geen live trading.

---

## 7. Afsluiting

### 7.1 De vijf meest interessante hypotheses
1. **H1:** order-flow-onbalans die nog niet in de prijs zit (taker-flow; data aanwezig).
2. **H2:** ontlading van crowded positionering (funding, basis en taker-extremen plus een
   ontladingsdag; data aanwezig, OI optioneel).
3. **H3:** effect rond de funding-afrekening, intraday (15m; data aanwezig; kosten zijn de grote
   vraag).
4. **H4:** OI-schokken en deleveraging (Binance metrics; download en historie te verifiëren).
5. **H5:** liquiditeitsdynamiek van Solana-DEX's op de executable-venue (data ontbreekt; groot
   datawerk).

### 7.2 Beste kandidaat voor de volgende fase
**H1, samen met H2, in fase F "Flow & Positioning".** Nieuwe informatie, al lokaal beschikbaar,
hard falsifieerbaar vóór er een P&L draait, en met een uitvoerbare vertaling op Jupiter Perps.

### 7.3 Benodigde databronnen

| Wanneer | Bron | Status |
|---|---|---|
| Direct (lokaal) | Binance daily klines met taker_buy_volume en count (303 perps, 439 spot) | aanwezig |
| Direct (lokaal) | 15m BTC/ETH/SOL perp en spot | aanwezig; alleen tot 2022-12 voor development |
| Direct (lokaal) | Binance funding-events | aanwezig |
| Direct (lokaal) | S3-listing (PIT) | aanwezig |
| Optioneel, met akkoord | Binance metrics (OI, L/S) en premiumIndexKlines | download nodig |
| Optioneel, met akkoord | verificatie van de 193 ontbrekende funding-bestanden | netwerkcontrole nodig |
| Forward | Jupiter-custody (borrow en utilisatie), elk uur | eigen collector |
| Later (H5) | Solana-DEX-poolhistorie | eigen indexering of leverancier |

### 7.4 Grootste technische obstakels
1. **Het uitvoerbare universum is klein.** Op Jupiter Perps zijn er drie assets. Een tijdreekssignaal
   heeft weinig onafhankelijke observaties, en XS-effecten zijn niet uitvoerbaar.
2. **De borrow fee van Jupiter** (long én short, afhankelijk van de utilisatie) is een hoge
   drempel. Er is geen historische borrow-reeks, dus het moet met scenario's.
3. **Geen orderboek- of tickdata.** Echte microstructuur is buiten bereik; taker-flow per bar is een
   grove proxy.
4. **Data-integriteit:**
   - funding wordt nu met nullen ingevuld;
   - de loaders hebben geen validation-grens;
   - de P&L-attributie sluit niet.

   Dit moet in F0 worden gerepareerd voordat er iets gemeten wordt.
5. **Gelijktijdigheid:** signaal en uitvoering vallen nu samen. Daarvoor is een striktere conventie
   met de open van t + 1 nodig, plus keeper-vertraging.
6. **Geen schone out-of-sample-periode na validation:** de holdout is verbrand, dus het definitieve
   bewijs moet uit een forward-test komen. Dat kost kalendertijd.
7. **Simulatorresolutie:** voor H3 en realistisch intraday-risico is een 15m-uitvoeringspad nodig.
   De kern ondersteunt 15m alleen voor stops.

### 7.5 Concreet voorstel voor fase F
1. **Akkoord op de richting** (H1 + H2) en op de keuze voor P4 (tolerantie op de max drawdown, ja
   of nee).
2. **F0-protocol en code voor data-integriteit:**
   - de taker-loader;
   - missing als NaN;
   - een harde datumgrens met een test;
   - een P&L-identiteitstest.

   Daarna een datakwaliteitsrapport. Er worden nog geen signalen of rendementen berekend.
3. **Het definitieve protocol van F1 registreren:** definities, grid, toetsen, seeds, Holm en de
   DSR-variantie per familie, met de SHA-256 in het register.
4. **F1-mechanismetoets op development**, en daarna een rapport. Alleen bij een positieve F1 volgt F2.
5. **F2, uitvoerbare vertaling** op BTC/ETH/SOL via `JupiterPerpVenue`, met de criteria uit §6.7.
6. **Validation** één keer, en een forward-registratie alleen na een apart akkoord.

Elke stap vraagt een afzonderlijke goedkeuring. Er is nu niets geïmplementeerd of getoetst.
