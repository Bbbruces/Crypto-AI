# Q6: historisch (point-in-time) tokenuniversum (28-11-2026)

## Wat er gebouwd is

- **`data/sources/binance_listing.py`**: leest de publieke S3-listing van Binance Public Data
  (`s3-ap-northeast-1.amazonaws.com`, read only) en vindt zo **alle USDT-spotparen die ooit
  bestonden**, inclusief verdwenen paren, met de maanden waarin er data is. Stablecoins, fiat,
  wrapped tokens en leveraged tokens (UP/DOWN/BULL/BEAR) worden uitgesloten.
  - Resultaat: **698 paren** ooit; **439** genoteerd vóór de start van de holdout; **190** daarvan
    hebben geen data meer (gedelist). Wie alleen de huidige symbolenlijst gebruikt, mist die
    allemaal.
  - De dagdata van alle 439 (±15.300 maandbestanden, met checksum) staat in de lokale cache.
- **`research/universe_pit.py`**, de regels per bar, alleen met informatie van vóór die bar:
  - een token bestaat pas vanaf zijn eerste candle; er wordt niets ingevuld, ook niet terug in de tijd;
  - verhandelbaar zijn alleen tokens met ≥ 60 dagen historie **en** een mediaan dagvolume
    (30 dagen, tot en met gisteren) van ≥ $1M; illiquide tokens nooit;
  - lidmaatschap = de top 30 op dat volume, vastgesteld op de eerste dag van elke maand en een
    maand vastgehouden; zonder koers op dag t is een token op dag t niet verhandelbaar;
  - alles vanaf de start van de holdout wordt afgesneden.
- **Delisting:** `simulate_xs(..., tradable=, delist_haircut=)`. Een gehouden token waarvan de
  koers verdwijnt, wordt gedwongen verkocht tegen de laatste slotkoers min 10% (plus kosten).
  - Oud gedrag (nog steeds de standaard, voor de bevroren XS-deelnemers): het dode token bleef
    tegen een bevroren koers in de portefeuille staan, zonder verlies.
  - Ook ging bij een datagat de koersbeweging over dat gat verloren. De PIT-modus verkoopt daar
    conservatief.
- **Tests** (`tests/test_universe_pit.py`, 5):
  - instap pas na de notering en de opwarming;
  - illiquide tokens nooit lid;
  - geen look-ahead: toekomstige data veranderen, waarna het lidmaatschap tot dat moment gelijk
    blijft;
  - niets wordt ingevuld vóór de notering;
  - gedwongen verkoop bij delisting, met het exacte verlies;
  - het parsen van de S3-listing en de filters.

## Overlevers tegenover point-in-time (development 2018–2022, dagdata)

Dezelfde 13 factoren uit de literatuur met vooraf vastgelegde dagparameters (geen tuning),
top 5, maandelijks herbalanceren, kosten 15 bps, target vol 40%. Registerregel:
`q6-pit-vs-survivors-dev-20261128` (26 trials).

- **PIT:** 356 tokens geladen, 120 ooit lid,
  10 leden gedelist binnen de periode (o.a.
  ANC, BCC, BCHABC, BCHSV, BTT, ERD, FTT, LEND).
- **Alleen overlevers:** 189 tokens, 100 ooit lid.

| Factor | PIT Sharpe | PIT rendement | PIT max DD | Overlevers Sharpe | Overlevers rendement | Verschil Sharpe (overlevers − PIT) |
|---|---|---|---|---|---|---|
| xs_momentum | +0.26 | +16% | 58% | +0.12 | -6% | -0.13 |
| xs_reversal | +0.13 | -5% | 50% | +0.12 | -7% | -0.01 |
| xs_low_vol | +0.70 | +180% | 52% | +0.70 | +182% | +0.00 |
| xs_bab | +0.78 | +206% | 54% | +0.73 | +178% | -0.05 |
| xs_max | +0.58 | +112% | 53% | +0.57 | +108% | -0.01 |
| xs_skew | +0.21 | +3% | 54% | +0.24 | +9% | +0.03 |
| xs_illiquidity | +0.24 | +12% | 51% | +0.24 | +11% | -0.00 |
| xs_attention | +0.22 | +9% | 53% | -0.02 | -27% | -0.24 |
| xs_sharpe_mom | +0.38 | +41% | 44% | +0.24 | +14% | -0.14 |
| xs_frog | +0.31 | +27% | 45% | +0.30 | +25% | -0.01 |
| xs_52w_high | +0.43 | +57% | 53% | +0.61 | +108% | +0.17 |
| xs_residual_mom | +0.46 | +61% | 44% | +0.48 | +64% | +0.02 |
| xs_rel_strength | +0.38 | +42% | 44% | +0.44 | +54% | +0.06 |
| **gelijk gewogen universum (benchmark)** | +0.45 | +23% | 83% | +0.52 | +57% | +0.07 |

## Conclusies

**Bewezen:**
1. **Survivorship bias is echt, maar bij liquide top-30-tokens kleiner dan verwacht.** De
   gelijk gewogen marktbenchmark komt met alleen overlevers op +57%, point-in-time op +23%:
   34 procentpunt flattering over vijf jaar. Per factor is het beeld wisselend: 52-weeks-high
   +0,18 Sharpe geflatteerd, relative strength +0,06; momentum en attention scoren met overlevers
   juist **slechter**. Met een volumefilter van $1M en een top 30 vallen in deze periode maar 10
   leden weg.
2. **De oude XS-simulatie zonder delisting-afhandeling was optimistisch**: een gedelist token
   werd tegen een bevroren koers meegenomen. Dat is nu op te lossen met de PIT-modus. De bevroren
   kandidaten zijn ongewijzigd.
3. **Long-only cross-sectioneel is geen tweede rendementsbron.**
   - De beste factoren (BAB 0,78, low-vol 0,70) correleren 0,74–0,76 met BTC en 0,39–0,43 met
     het trendsysteem: vooral marktbeta.
   - Een 50/50-risicopariteitscombinatie van systeem en low-vol haalt een Sharpe van
     1.14, het systeem alleen 1.22.
   - Geen factor komt duidelijk boven de gelijk gewogen benchmark uit (0,45). Na 26 trials is
     0,78 niet significant.

**Hypothese (niet bewezen):** een **marktneutrale** XS-sleeve (long de top, short de bodem) zou de
beta wegnemen. Dat vraagt shorts op alts, dus perps per token. Op Jupiter kan dat niet (alleen
SOL, ETH en BTC); op Drift of een CEX wel. Low-vol en BAB zijn daarvoor de logische kandidaten,
met een eigen pre-registratie en nultest vóór een validation-toets.

## Hergebruik
- Het nieuwe universum is een gewone `Panel` met een `tradable`-masker, dus `xs_tournament`
  kan het direct gebruiken. Gebruik voor nieuwe XS-rondes altijd `tradable=` en `delist_haircut=`.
- Bestanden: `research_log/pit_universe_study.json`, `research_log/pit_xs_correlation_dev.json`.
