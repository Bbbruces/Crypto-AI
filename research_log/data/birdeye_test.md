# Birdeye-test (28-11-2026, gratis tier)

Getest met de gratis tier (30.000 compute units per maand, 1 request per seconde). Er is niets
betaald en geen abonnement afgesloten. De API-key is alleen tijdens de sessie gebruikt en nergens
opgeslagen.

| Vraag | Resultaat |
|---|---|
| Werken OHLCV, prijs, token-overzicht en prijshistorie op de gratis tier? | Ja, alle vier geven HTTP 200 |
| Verdwenen of ingestorte tokens? | **Ja.** SRM, MNGO, COPE, SLIM, STEP en SBR hebben allemaal dagelijkse OHLCV met volume, ook na de instorting (−89% tot −100% vanaf de piek). Ze zijn niet uit de database verwijderd. |
| Verdwenen pools/markten? | **Ja.** Voor SRM staan 108 markten in de lijst, ook die op Serum, de DEX die na FTX stopte. Pool-OHLCV toont het uitdoven: SRM-USDC op Serum had in 2022–2023 nog maar op 322 van de 731 dagen volume. |
| Hoe ver terug? | **Tot 10-12-2021, voor alle tokens (ook SOL).** Een harde grens van de bron; de bull van 2021 vóór december ontbreekt. |
| Resolutie | 1D en 4H beschikbaar over de hele periode |
| Liquiditeit | Alleen de huidige liquiditeit getest (token-overzicht). Een liquiditeitshistorie per bar is niet getest. Volume is per bar beschikbaar. |

## Vergelijking van databronnen

| Bron | Kosten | Historie | Tokens | Verdwenen tokens |
|---|---|---|---|---|
| Binance Public Data | gratis | BTC/ETH 2017–nu, SOL 2020–nu | CEX-genoteerd | ja, gedelistte paren blijven staan |
| GeckoTerminal | gratis | ±180 dagen (1h), ±1 jaar (4h/1d) | elke DEX-pool | niet zinvol, de historie is te kort |
| **Birdeye** | gratis tier / vanaf ±$39 per maand | **dec 2021–nu** | alle Solana-tokens en pools | **ja** |

## Advies

Birdeye levert precies wat de gratis bronnen missen: **5 jaar Solana-DEX-historie inclusief
verdwenen tokens en pools**. De gratis tier volstaat voor de test, maar niet voor een volledig
universum. Bij een geschatte ~11 calls per token voor 5 jaar 4h, met de CU-kosten per call nog
niet geverifieerd, kost een universum van 100–200 tokens meer dan de 30k CU per maand.

Voorstel: **eerst het onderzoek op de Binance-majors (BTC/ETH/SOL, 6–9 jaar) afronden**. Neem
Birdeye pas af als het cross-sectionele onderzoek op Solana-tokens het volgende knelpunt wordt;
dan is één maand Lite waarschijnlijk genoeg om de historie eenmalig binnen te halen en lokaal op
te slaan.
