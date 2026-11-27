# Perpetuals op Solana: Jupiter Perps vs. Velocity (voorheen Drift)

*Onderzoek 27-11-2026. Alleen read-only: documentatie, publieke API's en on-chain/aggregatordata.
Er zijn geen wallets gekoppeld, geen keys gebruikt en geen transacties ondertekend. Dit is geen juridisch advies.*

## Samenvatting

| | **Jupiter Perps** | **Velocity** (voorheen Drift) |
|---|---|---|
| Status | Live sinds 2023, **geen exploit gevonden** | **Drift gehackt op 1 april 2026** (~$285–295M, admin-keys via social engineering); fork en relaunch als Velocity, **bèta sinds eind september 2026** |
| Nederland | Niet uitgesloten | Niet uitgesloten |
| Liquiditeit SOL | **Diep**: ~$60M open interest (totaal); posities tot $2,5M | **Zeer dun**: SOL-PERP ~$49k volume/24u, OI ~1.864 SOL (~$134k) |
| Kosten round trip | 0,06% + 0,06% + price impact (~0,01% per kant bij < $375k) | 0,06% + 0,06% taker (+ spread/slippage op een dun boek) |
| Doorlopende kosten | Borrow fee per uur op de volledige positie, long én short (utilisatiecurve; voorbeeld 0,0016%/u ≈ 14%/jr) | Funding per uur; vloer 10,95%/jr in vaste richting + premie |
| Max leverage | 250× (protocollimiet 500×) | 20× (op SOL, BTC, ETH) |
| Margin | Per positie (geïsoleerd); collateral van een long = het asset zelf, met vaste USD-waarde | Cross-margin, multi-collateral (USDT, SOL, wBTC, wETH) |
| Liquidatie | Hele resterende collateral weg | Gedeeltelijk, in stappen, tot de account weer gezond is |
| Automatisering | Geen officiële REST-trading-API; on-chain programma (Anchor IDL) + Jupiter CLI | TypeScript- en Rust-SDK, DLOB-websocket, keeper-bots, Data API zonder key |
| Historische data | **Geen officiële borrow-rate-historie**; zelf on-chain indexeren | Funding, candles en trades per dag **vanaf de relaunch (sep 2026)**; oude Drift-historie niet meer bereikbaar |
| Paper/testnet | Geen devnet genoemd → alleen eigen simulatie | **Devnet beschikbaar** (dUSDT) |
| Afwikkeling | Long: asset zelf; short: USDC | USDT |

**Advies:** kies **Jupiter Perps** als eerste perps-execution-engine, voor SOL, ETH en BTC. Herbeoordeel
Velocity over ongeveer 6 maanden. De doorslag geven liquiditeit en de recente beveiligingsgeschiedenis:
op Velocity zou zelfs een kleine bot een merkbaar deel van het dagvolume zijn, en het protocol is net
na een grote hack herstart. Dat dit samenvalt met jouw voorkeur is toeval; zie de afweging per criterium.

---

## 1. Beschikbaarheid in Nederland

- **Jupiter:** de voorwaarden sluiten de VS, China, Singapore, Myanmar, Ivoorkust, Cuba, de Krim,
  DR Congo, Iran, Irak, Libië, Mali, Nicaragua, Noord-Korea, Somalië, Soedan, Syrië, Jemen, Zimbabwe
  en gesanctioneerde gebieden uit. **Nederland wordt niet genoemd.** Wel geldt: geen gebruik als dat
  in strijd is met lokale wetgeving; KYC/AML is voorbehouden; Panamees recht, LCIA-arbitrage.
  [Bron](https://developers.jup.ag/docs/legal/terms-of-use)
- **Velocity:** uitgesloten zijn o.a. het VK, Canada, de VS (voor bepaalde functies), Rusland,
  Wit-Rusland, Iran, Noord-Korea en FATF-hoogrisicolanden; VPN-gebruik om dat te omzeilen is
  verboden. **Nederland wordt niet genoemd.**
  [Bron](https://docs.velocity.exchange/protocol/legal-and-regulations/terms-of-use)
- **Kanttekening:** "niet uitgesloten" is niet hetzelfde als "gereguleerd toegestaan". Beide zijn
  ongelicentieerde DeFi-protocollen. Laat de fiscale en juridische kant (AFM/MiCA, box 3) apart
  toetsen voordat er echt kapitaal ingaat.

## 2. Kosten

**Jupiter Perps** (SOL/ETH/BTC-markten tegen de JLP-pool) [Bron](https://docs.jup.ag/user-docs/trade/perps/fees):
- **Basisfee** 0,06% bij openen en bij sluiten.
- **Price impact:**
  - *lineair:* 0,01% per begonnen ~$375k bij SOL (~$750k bij ETH, ~$1,5M bij BTC);
  - *additief:* alleen als je de onbalans in de laatste minuut vergroot boven een drempel
    ($1M bij SOL).

  Base plus impact samen maximaal 1,00%.
- **Borrow fee** per uur op de **volledige positie**, voor long én short. Het tarief volgt een
  utilisatiecurve (`jumpRateState`). Er is geen funding-uitwisseling tussen long en short op deze markten.
- **Swapfee** 0,10% als collateral omgewisseld moet worden; daarbovenop Solana-transactiekosten.
- **Liquidatie:** alle resterende collateral.

**Velocity** [Bron](https://docs.velocity.exchange/protocol/trading/trading-fees), [funding](https://docs.velocity.exchange/protocol/trading/funding-rates):
- **Taker** 6 bps (Regular, onder $5M volume per 30 dagen), dalend tot 2 bps; maker-rebate 0,25 bps.
  Tarieven zijn door de admin aan te passen.
- **Funding** per uur: (mark-TWAP − oracle-TWAP)/oracle/24, met een *dead zone* plus een **vaste
  vloer van 10,95% per jaar**. Live gemeten SOL-PERP-funding komt overeen met die vloer: ~0,00125% per uur.
- **Liquidatie:** liquidatorfee (voorbeeld 0,75%, oplopend na 600 seconden) plus een
  insurance-fund-fee (voorbeeld 0,75%). [Bron](https://docs.velocity.exchange/protocol/trading/liquidations)

**Voorbeeld voor ons gebruik** ($10k account, 2× SOL, 50 round trips per jaar, gemiddeld de helft van de tijd een positie):

| Post | Jupiter | Velocity |
|---|---|---|
| Fees per jaar ($20k × 50 × 2 kanten) | 0,07% × 2.000k = **~$1.400** | 0,06% × 2.000k = **~$1.200** + spread op een dun boek |
| Doorlopend (positie $20k, 50% van de tijd) | ~14%/jr × $10k ≈ **~$1.400** (voorbeeldtarief; varieert) | ~11%/jr × $10k ≈ **~$1.100** (vloer; premie komt erbij) |

De kosten liggen dicht bij elkaar. **Het verschil zit in de slippage:** Velocity's boek is dun.

## 3. Liquiditeit per markt

- **Jupiter:** ~**$60,4M open interest** op 26-11-2026 en ~$13,9M fees over 30 dagen
  ([DefiLlama](https://defillama.com/protocol/jupiter-perpetual-exchange)). Maximale positie
  **$2,5M** (`maxPositionUsd`). Uitvoering tegen de oracle-prijs, dus geen orderboek-slippage;
  in plaats daarvan de price-impact-fee.
  [Bron](https://developers.jup.ag/docs/perps/pool-account)
- **Velocity** (live via de Data API, 27-11-2026): SOL-PERP ~$49k volume per 24 uur en OI ~1.864 SOL
  (~$134k); BTC-PERP ~$10k; ETH-PERP ~$2,8k. DefiLlama: OI ~$0,24M (totaal, 26-11).

## 4. Historische funding- en borrow-data

- **Jupiter:** **geen officiële historische API** voor borrow rates. Historie moet zelf uit
  on-chain custody-accounts worden opgebouwd (`cumulativeInterestRate`, `assets.owned/locked`,
  `jumpRateState`). [Bron](https://developers.jup.ag/docs/perps/custody-account)
  Gevolg: voor backtests gebruiken we de **Binance-funding** (2019/2020–nu) als proxy voor de
  carry-kosten, en we bouwen vanaf nu een eigen Jupiter-borrow-historie op.
- **Velocity:** de Data API (zonder key) heeft funding rates, candles, trades, liquidaties en
  statistieken, per dag op te vragen, **vanaf de relaunch in september 2026**. Pre-hack data van de
  oude Drift Data API (`data.api.drift.trade`) is niet meer bereikbaar (502).
  [Bron](https://docs.velocity.exchange/developers/data-api)

## 5. API's en geautomatiseerd handelen

- **Jupiter:**
  - Er is geen REST-trading-API. Je opent een positie met een *request*-transactie, en een keeper
    van Jupiter voert die uit in een tweede transactie (of één transactie die de keeper mede-tekent).
    Daardoor zit er een korte vertraging tussen verzoek en uitvoering.
  - Er is een **Jupiter CLI** (`jup`, JSON-output) met ondersteuning voor perps, en het Anchor-IDL is
    gedocumenteerd.
  - TP/SL- en limietorders worden door de keeper uitgevoerd.
  - Prijzen komen van Edge (Chaos Labs) als primaire oracle, met Chainlink en Pyth als controle.

  [Bron](https://docs.jup.ag/user-docs/trade/perps/technical-reference), [CLI](https://developers.jup.ag/docs/ai/cli)
- **Velocity:**
  - Volwassen tooling uit de Drift-erfenis: een TypeScript-SDK (`@velocity-exchange/sdk`), een
    Rust-SDK, een DLOB-server met websocket en de SWIFT-API voor ondertekende orders.
  - Er zijn voorbeeld-keeper-bots, en de Data API werkt zonder key.

  [Bron](https://docs.velocity.exchange/developers/migrate-from-drift)

## 6. Leverage, margin en liquidatierisico

- **Jupiter:**
  - 1,1×–250× leverage; de onderhoudsmarge volgt uit de protocollimiet van 500×, dus 0,2%.
  - **Geïsoleerd per positie**, maximaal 6 posities (één per asset per kant).
  - Borrow fees schuiven de liquidatieprijs in de loop van de tijd op.
  - Bij liquidatie gaat **alle resterende collateral** verloren.

  [Bron](https://docs.jup.ag/user-docs/trade/perps/liquidation)
- **Velocity:**
  - Maximaal 20×.
  - **Cross-margin** met gewogen collateral en een initiële/onderhoudsmarge per markt (in het
    voorbeeld 3% onderhoud).
  - **Gedeeltelijke liquidatie** via overdracht aan een liquidator.

  [Bron](https://docs.velocity.exchange/protocol/trading/margin)

**Voor onze bot (maximaal 5× en een harde stop op −25%)** zijn beide geschikt. Ons risicomodel
liquideert nooit dicht bij de grens dankzij de buffer van 3 dag-standaardafwijkingen.

## 7. Paper trading en backtesting

- **Jupiter:** er wordt geen devnet genoemd. Paper trading kan alleen in onze eigen simulatie
  (`SimPerpVenue`). Dat model is bruikbaar, omdat de uitvoering tegen oracle-prijzen gaat:
  fee + impact + borrow is goed te modelleren.
- **Velocity:** heeft een **devnet** (dUSDT) en een Data API met historie vanaf september 2026.

## 8. Betrouwbaarheid en status

- **Jupiter Perps:**
  - Audits door Offside Labs, OtterSec en Sec3. [Bron](https://developers.jup.ag/docs/resources/audits)
  - Na de Drift-hack verklaarde Jupiter dat het niet getroffen was.
  - JLP-houders zijn de tegenpartij van alle trades.
  - Risico's: oracle-afhankelijkheid en de keeper-infrastructuur van Jupiter.
- **Velocity:**
  - Een fork van Drift v2 met een nieuw programma; er is geen state overgenomen.
  - OtterSec auditte de wijzigingen: **154 bevindingen, waarvan 41 High**, allemaal opgelost volgens de docs.
  - De oudere audits (Trail of Bits 2022, Neodyme 2024) gaan over de oude Drift-code.
  - Admin-keys kunnen marktparameters wijzigen, en de hack van april verliep juist via admin-controle.

  [Bron](https://docs.velocity.exchange/protocol/risk-and-safety/audits),
  [rebrand](https://www.cryptotimes.io/2026/07/02/drift-rebrands-to-velocity-ahead-of-private-beta-launch/),
  [relaunch](https://coinspot.io/en/cryptocurrencies/drift-protocol-relaunches-as-velocity-dex-and-receives-credit-line-from-tether/)

---

## Gevolgen voor het platform

1. **`JupiterPerpVenue` (simulatie eerst)**, gekalibreerd op Jupiter. Afwijkingen ten opzichte van de huidige `SimPerpVenue`:
   - fee 6 bps plus lineaire impact;
   - borrow fee in plaats van funding, betaald door long én short (komt overeen met onze modus `pessimistic`);
   - geïsoleerde margin per positie;
   - liquidatie neemt alle resterende collateral;
   - uitvoering met keeper-vertraging (bijvoorbeeld de open van de volgende bar).
2. **Data:** Binance-funding (2019/2020–nu) als historische proxy voor carry, met een eigen
   collector die de Jupiter-custody-accounts (borrow rate en utilisatie) elk uur vastlegt.
3. **Live-integratie later**, en alleen na jouw akkoord: via het on-chain programma of de CLI, met
   dezelfde veiligheidsrails als de spot-broker.
4. **Velocity herbeoordelen** zodra er meer liquiditeit en trackrecord is. De tooling is beter, dus
   dit blijft een sterke tweede optie.
