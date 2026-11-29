# Fase D: datakwaliteitsrapport, neutraliteits- en kostenmodeltests (29-11-2026)

Stoppunt volgens het protocol (`fase_d_protocol.md`, registerregel `fase-d-protocol-20261129`).
**D1–D4 zijn nog niet gedraaid.** Er is nog niets aan resultaten bekeken.

## Laag 1: Binance USDⓈ-M-perps (onderzoeksproxy)

| Controle | Uitkomst |
|---|---|
| Perps ooit (USDT, zonder stable- en leveraged tokens) | 913, waarvan **302** genoteerd vóór de holdout; alle 302 geladen (1d-klines en funding, met checksum) |
| Gedelist (geen data meer na 2026-10) | 29 van de 302 |
| Prijzen ≤ 0 | 0 |
| Dagbewegingen > 50% | 186 in totaal, waarvan 22 bij leden van het universum. Gecontroleerd: echte gebeurtenissen (bijv. SOL −51% / +51% rond FTX, 9–10 november 2022), geen datafouten |
| Gaten | 52 symbolen. Bij leden gaat het vrijwel alleen om **één ontbrekende dag (26-02-2022) bij tientallen perps tegelijk**; buiten het lidmaatschap ook langere gaten (TLM 29, BNX 26, ICP 26 dagen) |
| Funding-dekking | mediaan 100% van de dagen |
| Development (2020–2022) | mediaan 40 leden; 114 ooit lid, 5 gedelist tijdens de periode (o.a. LUNA, BZRX, LEND); mediaan dagvolume van leden $149M (10e percentiel $24M) |
| Opbouw van het universum | ≥ 6 leden vanaf **2020-04-01**, ≥ 20 vanaf 2020-07-01, 40 vanaf 2020-12-01. Een poot van 3 is dus pas vanaf april 2020 mogelijk; tot dan is de sleeve vlak |
| Validation (2023–2024H1) | altijd 40 leden; 123 ooit lid, 2 gedelist (COCOS, TOMO); mediaan dagvolume $179M |
| Leden met een spotpaar (nodig voor D3a) | 111 van de 114 |

**Correctie vóór gebruik (geen resultaten bekeken):**
- De simulator behandelde een ontbrekende koers bij een gehouden asset meteen als delisting,
  met 10% haircut. Door het gat van 26-02-2022 zou dat tientallen valse delistings geven.
- Nu wordt een gehouden asset tijdens een datagat tegen de laatste koers gewaardeerd, en wordt
  het rendement na het gat ingehaald. Pas na **3 opeenvolgende ontbrekende dagen** volgt de
  gedwongen exit. Dat is causaal en geldt ook voor carry.
- Test: `test_one_day_data_gap_is_not_a_delisting_and_the_move_is_caught_up`.
- Daarnaast leest de Binance-loader nu ook maandbestanden met een eigen kopregel (`count` in
  plaats van `trades`). De kolommen worden op positie benoemd, volgens de vaste Binance-indeling.

**Stressdagen (vastgelegd in `fase_d_stress_days.json`):** de slechtste 10% van de dagen van
"alle 70 gelijk (spot)":
- development: 110 dagen, drempel −0,44% per dag;
- validation: 55 dagen, drempel −0,58%.

Dezelfde dagen gelden voor alle kandidaten.

## Laag 2: Velocity (de herstart van Drift) tegenover Binance

**Drift bestaat niet meer.** `docs.drift.trade` stuurt door naar Velocity; de oude Drift Data API
(`data.api.drift.trade`) bestaat niet meer, en de pre-hack-historie ook niet. Bron: de
officiële Velocity Data API (`data.velocity.exchange`, alleen GET, geen key). De `POST /tx/*`-endpoints
zijn niet gebruikt.

| Markt | Velocity sinds | Taker / maker | Max. hefboom | Mediaan dagvolume Velocity | Mediaan dagvolume Binance | Verhouding | Max. order bij 2% van het dagvolume | Funding Velocity (p.j.) | Funding Binance, zelfde dagen (p.j.) | Prijsverschil (mediaan) | Correlatie dagrendement |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SOL-PERP | 2026-07-06 | 2.0 / -0.25 bps | 20× | $6,306 | $1,429M | 4.4e-06 | **$126** | +10.9% | +3.5% | 0.045% | 0.9996 |
| BTC-PERP | 2026-07-07 | 2.0 / -0.25 bps | 20× | $1,084 | $9,497M | 1.1e-07 | **$22** | +26.7% | +6.0% | 0.039% | 0.9997 |
| ETH-PERP | 2026-07-07 | 2.0 / -0.25 bps | 20× | $306 | $7,551M | 4.1e-08 | **$6** | +30.8% | +4.4% | 0.044% | 0.9997 |
| HYPE-PERP | 2026-07-07 | 2.0 / -0.25 bps | 10× | $227 | $500M | 4.5e-07 | **$5** | -2.9% | +6.6% | 0.050% | 0.9998 |
| ZEC-PERP | 2026-09-22 | 2.0 / -0.25 bps | 10× | $732 | $1,760M | 4.2e-07 | **$15** | +67.5% | +7.4% | 0.046% | 0.9999 |

**Wat dit betekent:**
- **5 perp-markten** (SOL, BTC, ETH, HYPE, ZEC), met historie vanaf juli 2026 (ZEC vanaf
  september). **Geen overlap met development of validation.** Laag 2 vergelijkt daarom alleen de
  marktkenmerken over juli–november 2026, niet de strategieën.
- **Prijzen zijn een goede proxy:** een mediaan verschil van ±0,04% en een correlatie van de
  dagrendementen van 0,9996+.
- **Funding is géén goede proxy:**
  - BTC +26,7% op Velocity tegenover +6,0% op Binance; ETH +30,8% tegenover +4,4%; ZEC +67% tegenover +7%;
  - HYPE −2,9% tegenover +6,6% (andere richting).
  - Een carry-onderzoek op Binance-funding zegt dus weinig over carry op Velocity.
- **Volume:** 10⁻⁷ tot 4×10⁻⁶ van Binance. Een mediane dag op Velocity is $226 (HYPE) tot $6.306
  (SOL).

## Laag 3: uitvoerbaarheid op Velocity

- **Universum:** van de 123 tokens die op validation lid
  waren van het Binance-universum, staan er **3** op Velocity
  (BTC, ETH, SOL). D1 (momentum over 40 tokens), D3b
  (cross-sectionele carry) en D4 (segmenten) zijn daar **niet uitvoerbaar**: de markten bestaan
  er niet.
- **Ordergrootte:** de afgesproken grens van 2% van het dagvolume geeft op Velocity orders van
  **$5–$126** per markt. Een sleeve van $100.000 kan daar dus niet worden uitgevoerd, ook niet
  voor pairs binnen BTC, ETH en SOL.
- **Fees:** taker 2 bps en maker −0,25 bps, lager dan de Binance-proxy (5 bps). De kosten zitten
  daar niet in de fee maar in het ontbreken van orderliquiditeit.
- **Conclusie laag 3:** bij het huidige Velocity-volume is **geen enkele D-bron live uitvoerbaar
  op Solana**. Jupiter heeft geen alts en geen shorts op alts. Historische Binance-data bewijst
  hier niets over; dat blijft gescheiden.

## Neutraliteitstests (`tests/test_phase_d.py`, 11 tests, alle geslaagd)

- Bij elke herbalancering zijn de quintielpoten exact +0,5 / −0,5 en is de netto
  dollar-exposure 0 (< 10⁻⁹). Alleen leden worden gekozen.
- **Dollarneutraal is niet bètaneutraal:** een dollarneutrale sleeve heeft in de test een
  duidelijke ex-ante BTC-bèta. Met de BTC-hedge (T4) is de ex-ante bèta 0, maar de netto
  dollar-exposure dan juist niet. Beide worden per sleeve gerapporteerd.
- De segmentpoten zijn neutraal (netto 0, bruto 1,0).
- Pairs zijn dollarneutraal per paar. De selectie verandert niet als data na de formatieperiode
  wordt herschreven (geen look-ahead).
- De vol-schaling gebruikt alleen eerdere rendementen: als de toekomst verandert, blijft het
  verleden identiek.

## Kostenmodeltests

- **Formule:** fee + halve spread + 1,0 × σ_dag × √(order / dagvolume). Perp 5 bps, spot 10 bps,
  halve spread 2 bps. Exact nagerekend.
- **Limiet van 2% van het dagvolume per order:** grotere orders worden afgekapt en geteld. Een
  onbekend of nul dagvolume geeft geen trade. In de simulatie blijft de maximale order ≤ 2% van
  het dagvolume, ook met een dunne markt erbij.
- **Funding:** longs betalen positieve funding, shorts ontvangen die; poten die elkaar opheffen
  saldo 0.
- **Delisting** pas na 3 ontbrekende dagen, met 10% haircut. Een datagat van 1 dag kost niets en
  het rendement wordt ingehaald.
- **Carry v2:**
  - instap als de funding over 7 dagen boven 2 × de round-trip-kosten (fee + spread, beide poten,
    in en uit = 0,76%) komt;
  - de short-perp ontvangt funding;
  - uitstap pas bij een negatieve 7-dagenfunding;
  - liquidatie op de dag-high bij +45% (2× hefboom, onderhoudsmarge 5%);
  - de limiet van 2% van het dagvolume geldt voor beide poten (spot tegen het spot-dagvolume).

**Aannames voor slippage en impact (zo gerapporteerd per sleeve):**
- halve spread 2 bps;
- √-impact met k = 1 op de dag-volatiliteit over 30 dagen en het mediane dagvolume over 30 dagen,
  beide bekend vóór de dag;
- referentiekapitaal $100.000, capaciteit ook bij $1M.

## Beslissingen voor de gebruiker vóór D1–D4

1. **Doorgaan op de Binance-proxy?** Laag 3 zegt nu al dat geen bron op Velocity uitvoerbaar is.
   Het onderzoek op Binance kan wel aantonen of er een **onafhankelijke bron** bestaat. Dat is
   relevant voor een latere venue-keuze (bijv. als Velocity groeit, of een andere venue). Een
   toegelaten bron zou dan alleen een **onderzoekskandidaat** worden, niet registreerbaar als
   uitvoerbare kandidaat zolang er geen venue is.
2. **D3 (carry):** de Binance-funding wijkt sterk af van die op Velocity. Doorgaan als zuivere
   Binance-proxy, met die kanttekening, of D3 laten vallen?
3. **Startdatum voor perps:** het protocol zegt 2020-01-01. Het universum heeft pas vanaf
   2020-04-01 genoeg leden (6); tot dan is de sleeve vlak. Geen protocolwijziging nodig, tenzij je
   de start liever op 2020-07-01 legt (≥ 20 leden).
