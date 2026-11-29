# Protocol fase E: funding-carry (DEFINITIEF, 29-11-2026, vóór code en runs)

Gebaseerd op `fase_e_voorstel.md`, met de vier aanpassingen van de gebruiker. Bij een verschil geldt
dit document. De SHA-256 van dit bestand staat in het register (`fase-e-protocol-final-20261129`).

## Grenzen
- Alleen Binance-proxyonderzoek.
- Geen wijziging aan de 70 agenten, de forward-league, de bevroren kandidaten, `core/` of execution.
- Geen holdout. Geen parameteroptimalisatie op development of validation.
- T7 en T8 zijn alleen motivatie.
- Een positieve uitkomst is hooguit een **onderzoekskandidaat** met het label "Binance-proxy, niet
  uitvoerbaar op onze venues". Integratie alleen met een apart akkoord.

## Hypotheses
- **H-A, funding-carry cross-sectioneel:** de funding-premie is robuust voor de universumkeuze,
  fundingregimes en kosten, en verbetert alle 70 bij een vast, beperkt risicobudget.
- **H-B, cash-and-carry met margebeheer:** het rendement blijft overeind met 1× hefboom (of 2× met
  een buffer), bij een realistisch liquidatiemodel, en ook buiten de funding van 2021.

## Periodes
- **Development 2020-07-01 – 2022-12-31:** in-sample; dient **alleen om af te wijzen**.
- **Validation 2023-01-01 – 2024-06-30:** de enige onafhankelijke toets, **één keer** per trial die
  op development niet is afgewezen.
- **Holdout en alles na 2025-11-28:** niet gebruikt.

## Trials (5 primaire kandidaten, 17 configuraties voor de DSR)

**Gemeenschappelijk:**
- point-in-time Binance-perps (≥ 60 dagen historie, mediaan dagvolume over 30 dagen ≥ $5M,
  maandelijkse top N);
- dagbars, herbalancering elke 7 dagen vanaf 2020-07-01, `CostModel()`;
- $100.000 referentiekapitaal;
- datagatregels uit fase D: uitval bij ≥ 10% en ≥ 5 assets, delisting na 3 dagen, inhalen bij
  terugkeer tot 5 dagen.

| # | Specificatie |
|---|---|
| E1 | H-A: identiek aan T8. Top 40; short het kwintiel met de hoogste en long het kwintiel met de laagste 7-daagse gemiddelde funding; interne vol-targeting 20% per jaar op de gerealiseerde sleeve-vol over 60 dagen (causaal, onderdeel van de strategie); maximaal 2,0× bruto |
| E2 | E1 met top 20 |
| E3 | E1 met top 60 |
| E4 | H-B, 1×: ongewijzigde T7-regels voor in- en uitstap (instap als de 7-daagse funding > 2 × de round-trip-kosten; uitstap als die < 0); max. 10 posities; spot-notional = perp-notional = slot / 2; perp-margin = notional |
| E5 | H-B, 2× + buffer: als E4, maar perp-margin = notional / 2. Bij de dagslotkoers: is de afstand tot de liquidatieprijs < 3 σ_dag (30 dagen), dan worden **beide poten** evenredig afgebouwd tot de afstand ≥ 6 σ_dag is; kosten op beide poten |

**Robuustheidscellen:**
- H-A: E1–E3 × kosten ×1 / ×2 / ×3 → 9 cellen.
- H-B: E4–E5 × onderhoudsmarge 2,5% / 5% × kosten ×1 / ×2 → 8 cellen.

Alle **17** configuraties tellen mee in het cumulatieve aantal trials voor de DSR. De primaire
configuratie heeft kosten ×1 en een onderhoudsmarge van 2,5%.

**Liquidatiemodel (H-B):**
- P_liq = P_entry × (1 + M/N − mm), met M de margin plus ontvangen funding min betaalde kosten,
  en N de notional;
- elke dag bijgewerkt; trigger op de dag-high;
- bij liquidatie: verlies van de margin tot de onderhoudsmarge, plus 1% liquidatiefee en 50 bps
  slippage op de notional;
- de spotpoot blijft **één dag ongehedged** en wordt op de volgende slotkoers verkocht, met kosten.

## Aanpassing 1: risicobudget, exact en bevroren
- **Sleeve-schaal k:** de standalone sleeve-vol op development wordt **25% van de benchmark-vol op
  development**.
  - k = 0,25 × σ_70,dev / σ_sleeve,dev;
  - σ = de standaardafwijking van de geboekte dagrendementen × √365;
  - dezelfde periode 2020-07-01 – 2022-12-31.
- **Combinatie:** combinatie_t = r70_t + k × sleeve_t. Daarna een schaal c = σ_70,dev /
  σ_combinatie,dev, zodat de combinatie op development de vol van de benchmark heeft.
- **k en c worden één keer op development berekend, vastgelegd en bevroren.** Op validation worden
  **exact dezelfde k en c** gebruikt: geen nieuwe volatiliteitsschatting en geen aanpassing van de
  positieomvang. De interne vol-targeting van E1–E3 is een causaal onderdeel van de strategie zelf
  en geen herschatting.
- 10% en 50% risicobudget zijn alleen informatief (met hun eigen bevroren k en c).

## Aanpassing 2: Sharpe-maatstaven en autocorrelatie
Alle maatstaven gebruiken de **werkelijk geboekte** dagrendementen. Deze conventie geldt voor
kandidaten en nultests gelijk.

- **Dag-Sharpe (geannualiseerd):** SR_dag = mean(r) / std(r) × √365. Crypto handelt 365 dagen;
  std met ddof = 1.
- **Week-Sharpe (geannualiseerd):** dagrendementen samengesteld per kalenderweek (maandag t/m
  zondag), alleen volledige weken; SR_week = mean / std × √52.
- **Lo-gecorrigeerde Sharpe (Lo 2002, geannualiseerd):**
  - uitgangspunt is de **niet-geannualiseerde** dag-Sharpe s = mean(r) / std(r);
  - SR_Lo = s × η, met η = q / √(q + 2 Σ_{k=1}^{q−1} (q − k) ρ_k), q = 365;
  - ρ_k zijn de autocorrelaties van de dagrendementen voor k = 1…10, en ρ_k = 0 voor k > 10;
  - zonder autocorrelatie geldt η = √365, en dan is SR_Lo = SR_dag;
  - is de noemer ≤ 0, dan geldt SR_Lo = SR_dag (gemarkeerd).
- **Toelating:** de **laagste van de drie** (SR_dag, SR_week, SR_Lo). De drie worden apart
  gerapporteerd.
- **Gespreide reeks:** alleen een gevoeligheidsanalyse en nooit een vervanging. Dagen met een
  verouderde waardering (uitvaldagen plus de inhaaldag) worden apart gemarkeerd.

## Aanpassing 3: nultests
- **H-A (E1–E3), permutatie:** per herbalancering worden de fundingscores willekeurig verdeeld
  **binnen de leden van die dag**. Al het andere blijft gelijk.
- **H-B (E4–E5), timing:**
  - dezelfde aantallen posities en dezelfde houdduren, maar op willekeurige instapdata en
    willekeurige leden met een spotpaar;
  - zelfde P&L-, kosten- en liquidatiemodel;
  - daarnaast een premietoets: gemiddelde ontvangen funding > 0, met een Newey-West t-toets
    (10 lags).
- **999 nulruns per primaire kandidaat**, met vaste seeds: seed = 100.000 × (nummer van de trial)
  + run, met `numpy.random.default_rng`. De runs zijn volledig reproduceerbaar.
- **p-waarde** = (1 + #(nul ≥ kandidaat)) / (1 + 999), op dezelfde laagste Sharpe-maatstaf.
- **Holm-Bonferroni** over de 5 primaire kandidaten, met α = 0,05.
- **DSR:** het cumulatieve aantal trials uit het register (4.485 vóór fase E) plus 17.

## Aanpassing 4: halfjaren op validation
Validation bestaat uit **2023H1, 2023H2 en 2024H1**. Eis: een **positief netto rendement in alle
drie**.

## Toelatingseisen (allemaal vereist)

| # | Eis | Development | Validation |
|---|---|---|---|
| 1 | Laagste Sharpe-maatstaf | > 0,5 | > 0,7 |
| 2 | Robuustheid: mediane laagste Sharpe over de cellen > 0,5, geen cel < 0 | ✔ | ✔ |
| 3 | Geen marktregime (BTC-regel, vooraf bekend) met SR_dag < −0,5 | ✔ | ✔ |
| 3b | Kalenderperiodes | netto > 0 in ≥ 2 van 2020H2/2021/2022, waaronder 2022 | netto > 0 in 2023H1, 2023H2 én 2024H1 |
| 4 | Correlatie en stresscorrelatie met alle 70 < 0,3 (vaste stressdagen: dev 110, val 55) | ✔ | ✔ |
| 5 | Holm-gecorrigeerde p < 0,05 **en** DSR > 0,5 | ✔ | ✔ (alleen ter informatie bij validation; de nulls draaien op dev) |
| 6 | Overlay met 25% risicobudget, bevroren k en c: hogere SR_dag, geen hogere max DD en geen slechter rendement op de stressdagen dan alle 70 alleen | ✔ | ✔ (dezelfde k en c) |
| 7 | Afgekapte orders < 10%; kosten ≤ 50% van het bruto rendement; **0 liquidaties** in de primaire configuratie; kleinste liquidatieafstand ≥ 3 σ_dag | ✔ | ✔ |

## Aanvullende rapportage (verandert de eisen niet)
- **Betrouwbaarheidsintervallen van 90%:** moving-block bootstrap (blokken van 21 dagen, 2.000
  keer, seed 20261129) voor SR_dag, SR_week, SR_Lo, CAGR en het totale netto rendement. Voor de
  week-Sharpe wordt geresampled in blokken van 3 weken.
- **Beschrijvend:** per fundingregime (vaste grenzen: < 5%, 5–20% en > 20% per jaar, cross-sectioneel
  gemiddelde 30-daagse funding van de leden, vooraf bekend), de funding-attributie, het aantal
  liquidaties en bijstortingen, en de kleinste liquidatieafstand.

## Volgorde
1. **Dit protocol registreren (gebeurt nu).**
2. Code en tests; de gebruiker controleert.
3. Pas na akkoord: development-runs en rapport.
4. Beoordeling door de gebruiker; daarna één toets op validation per trial die niet is afgewezen.
