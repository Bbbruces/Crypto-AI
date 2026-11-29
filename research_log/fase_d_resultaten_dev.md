# Fase D: resultaten op development (29-11-2026)

**Binance-proxy, development 2020-07-01 – 2022-12-31.** De 12 vooraf geregistreerde trials
(`fase_d_protocol.md` + aanvulling) zijn uitgevoerd, elk met 20 nultests. Registerregels:
`fase-d-dev-12-trials-20261129` (12) en `fase-d-dev-nulls-20261129` (240, nul).
- Geen validation, geen holdout.
- Geen wijziging aan de 70 agenten, de league, de bevroren kandidaten, de kern of execution.

> **Geen uitvoerbaarheid op de eigen infrastructuur.** Velocity heeft 5 markten en een mediaan
> dagvolume van $226–$6.306 per markt; Jupiter heeft geen alts. Een positieve uitkomst hier zou
> alleen een **onderzoekskandidaat** opleveren.
>
> **D3 (carry):** de funding op Binance wijkt sterk af van die op Velocity (BTC +6% tegenover
> +27% per jaar, ETH +4% tegenover +31%, HYPE met omgekeerd teken; zie `fase_d_datakwaliteit.md`).
> De D3-resultaten zeggen **niets** over carry op Velocity.

## Besluit volgens het protocol: **geen enkele bron toegelaten**

| Trial | 1 Sharpe > 0,5 | 2 geen regime < −0,5 | 3 corr. < 0,3 | 4 > null p90 | 5 combinatie beter | 6 uitvoerbaar (proxy) | Toegelaten |
|---|---|---|---|---|---|---|---|
| T1 XS-momentum 7d | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | **nee** |
| T2 XS-momentum 14d | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ | **nee** |
| T3 XS-momentum 28d | ✅ | ❌ | ✅ | ❌ | ✅ | ✅ | **nee** |
| T4 XS-momentum 28d beta-neutraal | ✅ | ❌ | ✅ | ❌ | ✅ | ✅ | **nee** |
| T5 pairs afstand | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | **nee** |
| T6 pairs cointegratie | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ | **nee** |
| T7 cash-and-carry v2 | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | **nee** |
| T8 funding-carry XS | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | **nee** |
| T9 segment grootte | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | **nee** |
| T10 segment majors/alts | ❌ | ❌ | ✅ | ❌ | ❌ | ✅ | **nee** |
| T11 segment listingleeftijd | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | **nee** |
| T12 segment BTC-beta | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ | **nee** |

Omdat geen bron alle zes de eisen haalt, gaat er **niets naar validation**.

## Rendement, kosten en funding (werkelijk, netto, $100k sleeve)

| Trial | CAGR | Sharpe | Sortino | Max DD | Vol | Bruto rendement | Kosten | Funding | Kosten / bruto |
|---|---|---|---|---|---|---|---|---|---|
| T1 XS-momentum 7d | +12.7% | +0.57 | +0.82 | 27.4% | 28.0% | +61.7% | -22.1% | +0.5% | 36% |
| T2 XS-momentum 14d | +7.2% | +0.39 | +0.55 | 27.3% | 27.9% | +41.7% | -15.9% | +1.5% | 38% |
| T3 XS-momentum 28d | +16.3% | +0.68 | +0.98 | 24.3% | 28.0% | +57.0% | -13.1% | +4.1% | 23% |
| T4 XS-momentum 28d beta-neutraal | +21.3% | +0.83 | +1.22 | 23.8% | 28.0% | +68.8% | -13.7% | +3.6% | 20% |
| T5 pairs afstand | -2.1% | -0.19 | -0.26 | 17.7% | 9.1% | -0.3% | -4.5% | +0.7% | n.v.t. (bruto ≤ 0) |
| T6 pairs cointegratie | +1.4% | +0.19 | +0.27 | 15.6% | 10.3% | +8.3% | -3.8% | +0.3% | 46% |
| T7 cash-and-carry v2 | +13.6% | +7.30 | +30.02 | 0.6% | 1.7% | +39.8% | -3.7% | +39.8% | 9% |
| T8 funding-carry XS | +38.6% | +1.45 | +2.29 | 23.9% | 24.6% | +65.7% | -17.8% | +42.7% | 27% |
| T9 segment grootte | -13.2% | -0.60 | -0.81 | 41.7% | 20.3% | -15.3% | -15.4% | +1.2% | n.v.t. (bruto ≤ 0) |
| T10 segment majors/alts | -1.2% | +0.06 | +0.09 | 31.4% | 23.2% | +18.0% | -7.1% | -6.8% | 40% |
| T11 segment listingleeftijd | -10.9% | -0.36 | -0.48 | 38.7% | 24.2% | -6.8% | -12.5% | -1.4% | n.v.t. (bruto ≤ 0) |
| T12 segment BTC-beta | -3.2% | -0.03 | -0.04 | 46.7% | 22.6% | +15.7% | -16.4% | -0.1% | 105% |

## Exposure, bèta en uitvoerbaarheid op de proxy

| Trial | Netto $-exposure (gem.) | Bruto exposure (gem.) | BTC-bèta ex-ante | BTC-bèta gerealiseerd | Max. order % dagvolume | Afgekapte orders | Liquidaties |
|---|---|---|---|---|---|---|---|
| T1 XS-momentum 7d | +0.000 | 0.81 | -0.022 | -0.035 | 0.42% | 0.00% | – |
| T2 XS-momentum 14d | +0.000 | 0.79 | -0.024 | -0.028 | 0.33% | 0.00% | – |
| T3 XS-momentum 28d | +0.001 | 0.79 | -0.032 | -0.035 | 0.20% | 0.00% | – |
| T4 XS-momentum 28d beta-neutraal | +0.035 | 0.85 | +0.002 | -0.001 | 0.20% | 0.00% | – |
| T5 pairs afstand | +0.000 | 0.27 | -0.000 | +0.013 | 0.14% | 0.00% | – |
| T6 pairs cointegratie | +0.000 | 0.17 | +0.004 | +0.007 | 0.13% | 0.00% | – |
| T7 cash-and-carry v2 | +0.000 | 0.57 | – | – | 0.52% | – | 61 |
| T8 funding-carry XS | +0.002 | 0.91 | +0.016 | -0.014 | 0.29% | 0.07% | – |
| T9 segment grootte | -0.001 | 1.07 | -0.012 | -0.020 | 0.16% | 0.05% | – |
| T10 segment majors/alts | -0.000 | 0.95 | -0.031 | -0.008 | 0.05% | 0.04% | – |
| T11 segment listingleeftijd | -0.001 | 0.93 | -0.025 | -0.029 | 0.16% | 0.05% | – |
| T12 segment BTC-beta | +0.001 | 1.00 | -0.060 | -0.024 | 0.54% | 0.05% | – |

- Bèta's zijn ten opzichte van BTC: ex-ante uit de 90-dagenbèta's van de posities, gerealiseerd
  uit de sleeverendementen.
- Dollarneutraal is niet automatisch bètaneutraal. De gewone momentum-sleeves hebben een kleine
  negatieve bèta (−0,02 à −0,03). T4 brengt die naar 0, maar heeft daardoor een netto
  dollar-exposure van +3,5%.
- **Aannames voor slippage en impact:** halve spread 2 bps, impact 1,0 × σ_dag × √(order/dagvolume),
  fee 5 bps per perp-poot (spot 10 bps), referentiekapitaal $100.000. De grootste order was ≤ 0,55%
  van het dagvolume, dus de grens van 2% is nergens bereikt (afgekapt < 0,1%).

## Marginale bijdrage aan alle 70

| Trial | Corr. met alle 70 | Stresscorr. (dezelfde dagen) | Bull / bear / zijwaarts | Null p90 | DSR | Δ Sharpe combinatie | Δ max DD combinatie |
|---|---|---|---|---|---|---|---|
| T1 XS-momentum 7d | +0.03 | -0.08 | +1.26 / -0.17 / +0.31 | +0.86 | 0.00 | +0.04 | -5.4% |
| T2 XS-momentum 14d | -0.03 | -0.08 | +1.87 / -1.99 / +0.53 | +1.34 | 0.00 | -0.05 | +0.2% |
| T3 XS-momentum 28d | -0.09 | -0.07 | +2.14 / -1.67 / +0.78 | +1.06 | 0.00 | +0.20 | -0.2% |
| T4 XS-momentum 28d beta-neutraal | -0.07 | -0.06 | +2.36 / -1.44 / +0.76 | +1.11 | 0.00 | +0.30 | -0.6% |
| T5 pairs afstand | -0.02 | +0.07 | -1.23 / +1.02 / +0.32 | +0.38 | 0.00 | -0.46 | +1.7% |
| T6 pairs cointegratie | +0.04 | +0.07 | -0.62 / +1.95 / -0.63 | -0.10 | 0.00 | -0.22 | -0.6% |
| T7 cash-and-carry v2 | +0.02 | +0.04 | +13.13 / -0.10 / +5.32 | +6.45 | 0.44 | +4.78 | -4.6% |
| T8 funding-carry XS | -0.06 | -0.04 | +2.91 / +1.77 / -0.41 | +0.96 | 0.00 | +0.75 | +1.9% |
| T9 segment grootte | -0.05 | -0.12 | -0.45 / -1.20 / -0.32 | +0.50 | 0.00 | -0.75 | +9.2% |
| T10 segment majors/alts | +0.02 | +0.11 | +1.01 / +0.21 / -0.93 | +0.52 | 0.00 | -0.30 | +4.0% |
| T11 segment listingleeftijd | -0.09 | -0.00 | -0.27 / +0.34 / -0.94 | +1.23 | 0.00 | -0.56 | +1.9% |
| T12 segment BTC-beta | -0.05 | -0.12 | +0.92 / -0.42 / -0.86 | +0.71 | 0.00 | -0.34 | +2.8% |

- **Stresscorrelatie:** de correlatie op dezelfde stressdagen (de slechtste 10% van alle 70,
  binnen het venster vanaf 2020-07-01) voor alle kandidaten.
- **Combinatie:** risicopariteit tussen alle 70 en de sleeve, geschaald naar de vol van alle 70.
  Het gewicht is één keer bepaald op development.
- **De regimes** gebruiken het vooraf bekende label (BTC-trend over 90 dagen, vorige dag).

## Wat de resultaten zeggen

**Bewezen (binnen de proxy en deze periode):**
1. **Alle bronnen zijn vrijwel ongecorreleerd met alle 70** (−0,09 tot +0,04), ook op de
   stressdagen (−0,12 tot +0,11). Diversificatie is er dus wel. Wat ontbreekt, is een
   **betrouwbare, positieve premie**.
2. **XS-momentum (T1–T4)** verdient in bullmarkten (Sharpe 1,3–2,4) en verliest in bear (tot
   −2,0). Geen variant komt boven het 90e percentiel van de nultests. Het effect is niet te
   onderscheiden van wat een willekeurige blokvolgorde ook oplevert.
3. **Pairs (T5, T6) en segmenten (T9–T12)** halen geen netto Sharpe > 0,5. Segmenten op grootte,
   listingleeftijd en bèta verliezen zelfs bruto, wat bij kosten van 12–15% tot een negatief
   netto resultaat leidt.
4. **Funding-carry cross-sectioneel (T8)** heeft de sterkste losse premie:
   - netto Sharpe 1,45, boven null-p90 (0,96), CAGR +39% bij 25% vol;
   - geen correlatie (−0,06; stress −0,04);
   - **twee derde van het bruto rendement is ontvangen funding.**
   - Hij **faalt op eis 5**: de combinatie met alle 70 heeft een hogere Sharpe (+0,75) maar een
     max DD die **1,9 procentpunt hoger** is.
   - Zijwaarts −0,41 (net boven de grens van −0,5).
5. **Cash-and-carry v2 (T7)** haalt alle rendementseisen (Sharpe 7,3, max DD 0,6%, DSR 0,44), maar
   **faalt op uitvoerbaarheid**: 61 liquidaties van de short-perp (2× hefboom, geen bijstorting).
   Vooral in de bull van 2021, toen alts meer dan 45% stegen terwijl de positie openstond.
   - Het model sluit dan beide poten met 1% liquidatiekosten. De hoge Sharpe hangt sterk af van
     dat eenvoudige model en van de uitzonderlijk hoge Binance-funding in 2021.
   - De Δ Sharpe van +4,8 in de combinatie is **niet realistisch**: door de risicopariteit krijgt
     een sleeve met 1,7% vol een heel groot gewicht.

**Hypotheses (niet bewezen; alleen met een nieuw protocol en jouw akkoord):**
- **Carry met margebeheer:** een cash-and-carry met 1× perp-hefboom, of een vaste regel voor
  bijstorten. Liquidatie is dan onwaarschijnlijk.
- **Funding-carry XS met een vooraf vastgelegd kleiner gewicht in de portefeuille:** het
  drawdown-probleem van eis 5 komt door het risicopariteitsgewicht, niet door de bron zelf.
- **Beide zijn Binance-premies.** Of iets vergelijkbaars bestaat op een venue die wij kunnen
  gebruiken, is een aparte vraag. Velocity laat nu andere funding zien en heeft geen liquiditeit.

## Controle van het datagat (vóór de runs uitgevoerd)

- **Twee gaten, geen 50%:** het "gat van 26-02-2022" blijkt **3 dagen** (26–28 februari) te
  duren en **34,5%** van de actieve perps te raken (14 van de 40 leden). Op 1–2 april 2022 is er een
  tweede gat (34%).
- **Drempel bijgesteld:** met de eerste drempel (50%) zou de delistingregel na 3 dagen ten
  onrechte ingrijpen bij 4–8 van de 16 open momentumposities. De drempel is vóór de runs
  bijgesteld naar ≥ 10% en ≥ 5 assets op dezelfde dag. Precies deze 5 dagen worden nu als
  data-uitval herkend.
- **Echte delistings blijven delistings:** de 10 delistings van eind mei 2024 vallen onder de
  drempel en komen niet meer terug.
- **Signalen en transacties:** op een gatdag is er geen koers, dus geen signaal (de score is NaN
  op de gatdag en op de lag-dag), geen rangschikking en geen transactie. Geen herbalancering van
  T1–T4 gebruikte een koers van een gatdag.
- **Rendement:** wordt geboekt bij terugkeer, over het hele gat (gaten tot 5 dagen).
- **Vol en segmenten:** gat-rendementen gaan niet meer verloren in de segmentindices en bèta's. De
  segmentrangschikking op de 4 herbalanceringen met het gat in het venster is **ongewijzigd**.
- **Tests:**
  - `test_partial_simultaneous_gap_like_feb_2022_is_an_outage`
  - `test_market_wide_gap_is_a_data_outage_not_a_delisting`
  - `test_no_signal_or_trade_on_a_stale_price`
  - `test_catchup_returns_book_the_gap_on_return_but_never_on_the_gap_day`
  - `test_one_day_data_gap_is_not_a_delisting_and_the_move_is_caught_up`

## Conclusie

**Diversificatie ja, een betrouwbare winstgevende bron (nog) niet.** De onderzochte bronnen zijn
onafhankelijk van alle 70, maar:
- momentum, pairs en segmenten verdienen netto niet genoeg, of niet meer dan toeval;
- de twee carry-bronnen verdienen wel, maar falen op uitvoerbaarheid (T7) of op drawdown in de
  combinatie (T8), en zijn Binance-specifiek.

Volgens het protocol wordt niets toegelaten en gaat er niets naar validation.


## Afsluiting fase D (29-11-2026, besluit van de gebruiker)
- Alle 12 trials blijven definitief geregistreerd (`fase-d-dev-12-trials-20261129`). Geen enkele gaat
  naar validation.
- Resultaten, parameters en toelatingseisen worden achteraf niet aangepast. Er gaat niets naar de
  kern of de forward-league.
- De resultaten en redenen van afwijzing blijven bewaard als onderzoeksreferentie.
- Controle van de datagaten in de dagreeks: zie `fase_d_datagap_rapportage.md` (verwaarloosbaar;
  de autocorrelatie is belangrijker).
