# Protocol fase D: onafhankelijke rendementsbronnen (vastgelegd 29-11-2026, vóór data en resultaten)

Goedgekeurd plan: `fase_d_onderzoeksplan.md`. Dit protocol legt het **exacte** raster en de
toelatingseisen vast. Extra trials vragen vooraf goedkeuring.

## Grenzen
- Geen wijzigingen aan de 70 agenten, de forward-league, de bevroren kandidaten, `core/` of
  execution.
- De holdout (2024-07-01 – 2025-11-28) wordt niet gebruikt.
- Selectie alleen op **development**; voor toegelaten bronnen **één** toets op validation
  (2023-01-01 – 2024-07-01).
- Development voor perps-bronnen: **2020-01-01 – 2022-12-31**. Daarvóór zijn er te weinig perps.

## Drie lagen van bewijs (worden altijd apart gerapporteerd)
1. **Binance-proxy:** de historische klines, funding en volumes van Binance USDⓈ-M worden
   gebruikt voor het onderzoek zelf.
2. **Drift-validatie:** de historische Drift-data (marktenlijst, startdata, funding, volumes en
   liquiditeit), uit officiële bronnen. Wijken markten, funding en liquiditeit sterk af van de
   proxy?
3. **Uitvoerbaarheid op Drift:** fees, slippage en de beschikbare orderliquiditeit per markt
   voor de gebruikte ordergrootte. Historische data alleen bewijst geen live uitvoerbaarheid.
   Wat niet gemeten kan worden, wordt "onbewezen" genoemd.

## Gemeenschappelijke specificatie (vooraf vast)

**Universum** (point-in-time, Binance USDⓈ-M-perps, inclusief later gedeliste):
- stablecoins en leveraged tokens uitgesloten;
- lid als het token ≥ 60 dagen perps-historie heeft **en** een mediaan dagvolume van ≥ $5M over
  30 dagen tot en met gisteren;
- maandelijks de **top 40** op dat volume;
- dagbars;
- gedwongen exit bij delisting tegen de laatste slotkoers min 10%.

**Portefeuille (D1, D3b, D4):**
- elke 7 dagen herbalanceren;
- poten = de bovenste en onderste 20% van de leden (minimaal 3 per poot), gelijk gewogen;
- dollarneutraal: 0,5 long en 0,5 short vóór schaling;
- schaling op sleeve-niveau naar een vol van 20% per jaar, op basis van de gerealiseerde
  sleeve-vol over 60 dagen (causaal), met een bruto maximum van 2,0.

**Kosten en uitvoerbaarheid (Binance-proxy):**
- taker-fee 5 bps per poot op de perp; spot (alleen D3a) 10 bps;
- slippage = halve spread van 2 bps + impact 1,0 × σ_dag × √(order / dagvolume);
- **limiet:** de werkelijke ordergrootte per asset per herbalancering ≤ 2% van het mediane
  dagvolume over 30 dagen. Grotere orders worden afgekapt en geteld;
- uitgangspunt is een sleeve-kapitaal van $100.000; de capaciteit wordt ook gerapporteerd bij
  $1M;
- funding: de werkelijke Binance-funding per perp. Longs betalen bij positieve funding, shorts
  ontvangen die.

**Rapportage per sleeve:**
- netto en bruto rendement, Sharpe, Sortino, max DD en Calmar;
- turnover, kosten en funding;
- **netto dollar-exposure, bruto exposure en BTC-bèta** (bèta over 90 dagen rollend en over de
  hele periode). Dollarneutraal geldt niet automatisch als bètaneutraal;
- de slippage- en impactaannames, de gemiddelde ordergrootte als % van het dagvolume, en het
  aantal afgekapte orders.

## Het raster: precies 12 trials

| # | Bron | Variant |
|---|---|---|
| T1 | D1 XS-momentum, long/short | terugblik 7 dagen |
| T2 | D1 | terugblik 14 dagen |
| T3 | D1 | terugblik 28 dagen |
| T4 | D1 | terugblik 28 dagen, **bètaneutraal** (BTC-hedge op de 90-dagenbèta van beide poten) |
| T5 | D2 pairs | afstandsmethode (Gatev e.a.): formatie 180 dagen, handel 30 dagen, de 10 paren met de kleinste afstand binnen dezelfde volumetertiel; z 2,0 / 0,5 / 4,0 |
| T6 | D2 pairs | cointegratie (Engle-Granger): ADF < −3,0 en halfwaardetijd 2–30 dagen in de formatie, de 10 beste; verder als T5 |
| T7 | D3a cash-and-carry v2 | long spot / short perp per token met een spotpaar; **instap** als de funding van de laatste 7 dagen > 2 × de round-trip-kosten; **uitstap** als die funding < 0; max. 10 posities, gelijk verdeeld; perp-margin bij 2× hefboom, liquidatie geteld |
| T8 | D3b funding-carry, cross-sectioneel | short de 20% met de hoogste funding, long de 20% met de laagste (gemiddelde over 7 dagen) |
| T9 | D4 segmenten | grootte/liquiditeit: tertielen op volume |
| T10 | D4 | majors (BTC, ETH) tegenover alts (de overige leden) |
| T11 | D4 | listingleeftijd: tertielen op dagen sinds de eerste perps-candle |
| T12 | D4 | BTC-bèta: tertielen op de 90-dagenbèta |

Bij D4 wordt per segment een gelijk gewogen index gemaakt. Long het segment met het hoogste
rendement over 28 dagen, short het segment met het laagste; elke 7 dagen herbalanceren.

## Stressbars (gelijk voor alle kandidaten)
- De dagrendementen van "alle 70 gelijk (spot)" (de engine-run uit het ensemble-onderzoek,
  4h-rendementen samengevoegd per dag).
- **Stressbars** = de slechtste 10% van de dagen in **2020-01-01 – 2022-12-31**, één keer berekend
  en opgeslagen. Voor validation geldt dezelfde definitie op de validation-dagen.
- Stresscorrelatie = de correlatie tussen sleeve en portefeuille op uitsluitend die dagen.

## Toelatingseisen op development (allemaal vereist)
1. Netto Sharpe > 0,5, na alle kosten en funding.
2. Geen regime (bull, bear, zijwaarts; de causale BTC-90-dagenregel) met een Sharpe < −0,5.
3. Correlatie met "alle 70" < 0,3, **en** de stresscorrelatie < 0,3.
4. Sharpe boven het 90e percentiel van 20 nultests (joint block bootstrap op de dagrendementen en
   funding, blokken van 21 dagen, de drift eruit gehaald).
5. **Bijdrage aan de portefeuille:**
   - de combinatie is w × alle 70 + (1 − w) × de sleeve, met w = σ_sleeve / (σ_70 + σ_sleeve)
     (risicopariteit, één keer bepaald op development);
   - geschaald naar de vol van alle 70;
   - die combinatie moet een **hogere Sharpe** hebben en **geen hogere max DD** dan alle 70 alleen.
6. **Uitvoerbaarheid:**
   - alle orders ≤ 2% van het dagvolume (na afkappen; het aandeel afgekapte orders < 10%);
   - de kosten ≤ 50% van het bruto rendement;
   - bij hefboom een liquidatieafstand ≥ 3 dag-sigma's.

Ook rapporteren: de deflated Sharpe met het cumulatieve aantal trials.

**Validation:** één keer per toegelaten bron, met dezelfde eisen. Daarna volgt pas een voorstel
voor inbouw en registratie, met akkoord van de gebruiker.

## Stoppunt
Na de data, de modules en de tests (neutraliteit en kostenmodel) komt eerst een
datakwaliteitsrapport ter beoordeling, vóór D1–D4 worden gedraaid.

## Aanvulling 29-11-2026 (besluit van de gebruiker vóór de resultaten; het raster is ongewijzigd)
- **Startdatum van de evaluatie: 2020-07-01** (vanaf dan ≥ 20 leden). Daarvóór is de sleeve inactief.
  De development-evaluatie loopt van 2020-07-01 tot en met 2022-12-31. De stressdagen worden
  beperkt tot dat venster, voor alle kandidaten gelijk.
- D3a en D3b gaan door als **Binance-proxy**. Binance-funding is geen proxy voor de funding op
  Velocity; een positieve D3-uitkomst leidt alleen tot verder onderzoek naar een venue.
- Een toegelaten bron is een **onderzoekskandidaat**, niet uitvoerbaar zolang er geen venue is.
- **Datagaten:** ontbrekende candles zijn gaten. Op verouderde prijzen worden geen signalen of
  transacties gebaseerd. Het rendement wordt bij terugkeer over de hele periode geboekt. Een
  **gelijktijdig** gat (≥ 50% van de assets met een koers op de vorige dag ontbreekt) is een
  data-uitval en telt niet mee voor de delistingregel (3 ontbrekende dagen).
- **Bijgesteld na de datagatcontrole (nog steeds vóór de resultaten):** de drempel van 50% herkende
  het gat van 26–28 februari 2022 niet (34,5% van de actieve perps, 3 dagen). De drempel voor
  data-uitval is daarom: **≥ 10% van de assets met een koers in de laatste 5 dagen én ≥ 5 assets
  op dezelfde dag**. Echte delistings op Binance raken een paar tokens tegelijk.
