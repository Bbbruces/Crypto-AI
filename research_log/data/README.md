# Datadekking en -kwaliteit (27-11-2026)

Bron: Binance Public Data (gratis, data.binance.vision, met SHA-256-checksums). Alleen voor
onderzoek; er wordt niet op Binance gehandeld. Ruwe bestanden staan in `data_cache/`
(niet in git), de rapporten in deze map.

| Reeks | Vanaf | Jaren | Ontbrekende bars |
|---|---|---|---|
| Spot BTC/ETH 4h en 1d | 2017-08-17 | 9,3 | 0,08% (4h), 0% (1d) |
| Spot SOL 4h en 1d | 2020-08-11 | 6,3 | 0% |
| USDⓈ-M futures BTC/ETH 4h en 1d | 2020-01-01 | 6,9 | 0% |
| USDⓈ-M futures SOL 4h en 1d | 2020-09-14 | 6,2 | 0,22% (30 bars, feb/apr 2022, al in het bronarchief) |
| Funding BTC | 2020-01 – 2026-10 | 6,8 | gemiddeld +11,6%/jr, 14% van de tijd negatief |
| Funding ETH | 2020-01 – 2026-10 | 6,8 | gemiddeld +13,7%/jr, 13,8% negatief |
| Funding SOL | 2020-09 – 2026-10 | 6,1 | mediaan +9,1%/jr, gemiddeld −12,5% door FTX (−2% per periode, nov 2022) |

**Marktregimes** (`regime_coverage.json`): bull, bear en zijwaarts zijn alle drie ruim vertegenwoordigd,
net als de COVID-crash (BTC −39,5% op één dag), LUNA (mei 2022), FTX (SOL −42% op één dag) en
periodes met zowel hoge als lage volatiliteit.

**Survivorship:** het Binance-archief bevat ook gedelistte tokens (getest: SRM, FTT tot de delisting,
LUNA inclusief de crash, RAY). Voor het CEX-universum is dus onderzoek zonder survivorship bias
mogelijk. DEX-tokens die verdwenen zijn, ontbreken bij GeckoTerminal (gratis maximaal ±1 jaar); de
test met Birdeye staat stil (geen API-key).

**GeckoTerminal vs. Binance** (`gecko_vs_binance_SOL.json`, SOL 4h, jan–nov 2026): de tijdstempels
lopen gelijk, het koersverschil is gemiddeld 12,7 bps (deels USDT/USD en de spread tussen DEX en CEX),
de rendementen correleren voor 0,984, en de Orca-pool doet ongeveer de helft van het Binance-spotvolume.

**Gevolg voor backtests met perps:** gebruik de werkelijke funding-reeks, geen vaste aanname. Tijdens
stress kan funding extreem worden (−2% per 2 uur) en dat raakt shortposities hard.
