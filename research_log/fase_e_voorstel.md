# Fase E: onderzoeksvoorstel funding-carry (concept 29-11-2026, ter beoordeling; niets geïmplementeerd)

**Grenzen (ongewijzigd):**
- Alleen Binance-proxyonderzoek.
- Geen wijziging aan de 70 agenten, de forward-league, de bevroren kandidaten, `core/` of execution.
- Geen holdout.
- T7 en T8 zijn **alleen motivatie**: hun parameters worden niet bijgestuurd.
- Een positieve uitkomst betekent niet dat de strategie uitvoerbaar is op Velocity of een andere
  venue die wij kunnen gebruiken.

## 1. Hypotheses

**H-A, funding-carry cross-sectioneel.**
- *Hypothese:* perps met een hoge funding presteren na kosten en funding slechter dan perps met een
  lage funding. Een marktneutrale long/short-sleeve verdient daardoor een funding-premie die
  - niet afhangt van de precieze universumkeuze;
  - niet alleen in één fundingregime bestaat;
  - kostenverdubbeling overleeft;
  - bij een **vast, beperkt risicobudget** de portefeuille van alle 70 verbetert, zonder hogere
    drawdown.
- *Theorie:* Schmeling, Schrimpf & Todorov (2023), "Crypto Carry"; de vraag naar hefboom bij longs.

**H-B, cash-and-carry met margebeheer.**
- *Hypothese:* long spot / short perp verdient de positieve funding met een kleine bèta, **ook
  zonder het liquidatieprofiel van T7**:
  - met 1× hefboom (B1), of met 2× hefboom plus een conservatieve buffer en bijstortregel (B2);
  - met een realistisch liquidatiemodel;
  - ook buiten de uitzonderlijke funding van 2021.

## 2. Datasplitsing en evaluatieperiodes

| Periode | Gebruik |
|---|---|
| Development 2020-07-01 – 2022-12-31 | **Al gezien.** H-A en H-B zijn op basis van deze periode ontstaan, dus hier is development **in-sample**. Deze periode dient alleen om toelatingseisen af te wijzen ("noodzakelijk, niet voldoende") en voor de robuustheidsanalyses. Er wordt hier niets geselecteerd of afgestemd |
| Validation 2023-01-01 – 2024-06-30 | **Nog niet gebruikt in fase D/E.** Het enige onafhankelijke bewijs. **Eén toets** per trial die op development niet is afgewezen |
| Holdout 2024-07 – 2025-11 | Verbrand, niet gebruikt |
| Na 2025-11-28 | Gemarkeerd als "seen" in `config/datasets.toml`; niet gebruikt |

Omdat development in-sample is, krijgt validation de **zwaardere lat**: zie eis 1 in §6.

## 3. Exacte trials (vooraf vast; geen andere parameters)

**Gemeenschappelijk:**
- het point-in-time Binance-perps-universum zoals in fase D;
- dagbars, 7-daagse herbalancering, kostenmodel `CostModel()`;
- referentiekapitaal $100.000;
- de datagatregels uit fase D (uitval ≥ 10% en ≥ 5 assets; delisting na 3 dagen; inhalen na
  terugkeer);
- statistiek volgens `fase_d_datagap_rapportage.md`.

| # | Trial | Specificatie |
|---|---|---|
| **E1** | H-A primair | identiek aan T8: top 40, short het kwintiel met de hoogste en long het kwintiel met de laagste 7-daagse gemiddelde funding, sleeve-vol 20%, maximaal 2,0× bruto |
| **E2** | H-A universum | als E1, maar top **20** |
| **E3** | H-A universum | als E1, maar top **60** |
| **E4** | H-B, 1× hefboom | cash-and-carry met de **ongewijzigde** T7-instapregel (instap als de 7-daagse funding > 2 × de round-trip-kosten; uitstap als die < 0); max. 10 posities; spot-notional = perp-notional = slot / 2; perp-margin = notional (1×) |
| **E5** | H-B, 2× + buffer | als E4, maar perp-margin = notional / 2. Bijstortregel bij de dagslotkoers: is de afstand tot de liquidatieprijs < 3 × σ_dag (30 dagen), dan worden **beide poten** evenredig afgebouwd tot de afstand weer ≥ 6 × σ_dag is (de vrijgekomen spot dient als margin; kosten op beide poten) |

**Robuustheidscellen** (geen eigen kandidaten, wel meegeteld als trials voor de DSR):
- **H-A:** E1–E3 × kosten ×1 / ×2 / ×3 → 9 cellen.
- **H-B:** E4–E5 × onderhoudsmarge 2,5% / 5% × kosten ×1 / ×2 → 8 cellen.

**Telling:** 5 kandidaten, 17 geëvalueerde configuraties. Alle 17 tellen mee in het cumulatieve
aantal trials.

**Beschrijvend, geen trials (alleen over E1 en E4):**
- prestaties per **fundingregime**: de cross-sectioneel gemiddelde 30-daagse funding van de leden,
  met vooraf vaste absolute grenzen: laag < 5% per jaar, midden 5–20%, hoog > 20%;
- per **kalenderjaar** (2020H2, 2021, 2022);
- de **funding-attributie**: ontvangen funding, prijs/basis en kosten.

## 4. Kosten- en liquidatiemodel

- **Kosten:** fee (perp 5 bps, spot 10 bps), halve spread 2 bps en √-impact (k = 1, σ_dag en
  dagvolume over 30 dagen, beide bekend vóór de dag). Orders ≤ 2% van het dagvolume per asset, voor
  elke poot (spot tegen het spot-dagvolume). Afgekapte orders worden geteld.
- **Funding:** de werkelijke Binance-funding per perp. Een short ontvangt positieve funding. Ook op
  gatdagen wordt funding geboekt.
- **Liquidatie (H-B), realistischer dan T7:**
  - liquidatieprijs van de short: P_liq = P_entry × (1 + M/N − mm), met M de margin inclusief
    ontvangen funding en min betaalde kosten, N de notional en mm de onderhoudsmarge (2,5% primair,
    5% als gevoeligheid);
  - wordt elke dag bijgewerkt;
  - de trigger is de **dag-high** (de conservatieve volgorde uit Q5);
  - bij liquidatie: de hele margin min de onderhoudsmarge gaat verloren, plus een liquidatiefee van
    1% van de notional en 50 bps slippage;
  - de spotpoot blijft **één dag ongehedged** en wordt pas op de volgende slotkoers verkocht (met
    kosten).
- **Rapportage per trial:**
  - het aantal liquidaties;
  - de kleinste liquidatieafstand in dag-σ;
  - het aantal keren bijstorten of afbouwen;
  - de kosten daarvan.

## 5. Nultests en correctie voor meervoudig testen

- **H-A, permutatienul (100 runs):** per herbalancering worden de fundingscores willekeurig over de
  leden van die dag gepermuteerd. Al het andere blijft gelijk: universum, kosten, funding-cashflows
  en vol-schaling. Dit toetst of **de rangschikking op funding** iets toevoegt bovenop het
  willekeurig long/short zijn in hetzelfde universum.
- **H-B, timing-nul (100 runs):**
  - hetzelfde aantal posities en dezelfde houdduren, maar op willekeurige instapdata en willekeurige
    leden met een spotpaar;
  - dit toetst of de instapregel meer oplevert dan "altijd wat carry hebben";
  - daarnaast een **premietoets**: is de gemiddelde ontvangen funding > 0, met een t-toets die
    rekening houdt met autocorrelatie (Newey-West, 10 lags)?
- **p-waarde** = het aandeel nulruns met een Sharpe (de laagste van dag, week en Lo-gecorrigeerd)
  ≥ die van de kandidaat.
- **Correctie:**
  - Holm-Bonferroni over de **5 kandidaten** op α = 0,05;
  - daarnaast de **deflated Sharpe** met het cumulatieve aantal trials uit het register (nu 4.485)
    plus de 17 nieuwe.

## 6. Toelatingseisen (allemaal vereist, op development én daarna op validation)

1. **Netto Sharpe** (de laagste van dag, week en Lo-gecorrigeerd): > 0,5 op development, > 0,7
   op validation.
2. **Robuustheid:** de mediane Sharpe over de robuustheidscellen van de trial > 0,5, en geen cel
   < 0.
3. **Regimes en jaren:**
   - geen marktregime (de BTC-90-dagenregel, vooraf bekend) met een Sharpe < −0,5;
   - een positief netto rendement in ≥ 2 van de 3 kalenderjaren op development, waaronder **2022**;
   - op validation in beide halfjaren ≥ 0.
4. **Onafhankelijkheid:** correlatie met alle 70 < 0,3 en een stresscorrelatie < 0,3 (dezelfde
   vastgelegde stressdagen; voor validation de 55 validation-stressdagen).
5. **Nultest:** p < 0,05 na Holm-correctie, en een DSR > 0,5.
6. **Marginale bijdrage aan de portefeuille, bij een vast en beperkt risicobudget:**
   - de sleeve wordt toegevoegd als **overlay** met een vol van **25% van de vol van alle 70**
     (vooraf vast, één getal);
   - de combinatie wordt geschaald naar de vol van alle 70;
   - die moet een **hogere Sharpe** hebben, **geen hogere max DD**, en **geen slechter rendement op
     de stressdagen** dan alle 70 alleen;
   - ter informatie ook 10% en 50% risicobudget (geen beslissing).
7. **Uitvoerbaarheid op de proxy:**
   - het aandeel afgekapte orders < 10%;
   - de kosten ≤ 50% van het bruto rendement;
   - **nul liquidaties** in de primaire configuratie, en een kleinste liquidatieafstand ≥ 3 dag-σ.

**Besluitvorming:**
1. Trials die op development alle eisen halen, krijgen **één** toets op validation.
2. Haalt een trial ook daar alle eisen, dan wordt hij een **onderzoekskandidaat**, met de vermelding
   "Binance-proxy, niet uitvoerbaar op onze venues".
3. Registratie in de league of inbouw in de kern alleen met een apart akkoord van de gebruiker.

## 7. Wat er nodig is (pas na akkoord)

- **`phase_d_sources.carry_v2` uitbreiden:**
  - parameters voor hefboom, onderhoudsmarge en liquidatiefee;
  - de nieuwe liquidatieprijs en de bijstort/afbouwregel;
  - het ongehedgede spotrisico na een liquidatie.

  De bestaande T7-run blijft met de oude standaardwaarden reproduceerbaar.
- **Nieuw `research/fase_e_study.py`:**
  - trials, robuustheidscellen, fundingregimes en kalenderjaren;
  - de permutatie- en timing-nullen;
  - Holm-correctie, Newey-West, Lo-Sharpe en weekstatistieken;
  - de overlay-combinatie.
- **Tests:**
  - de liquidatieprijs en de trigger op de dag-high;
  - de bijstortregel;
  - het ongehedgede dagrisico na een liquidatie;
  - permutatie binnen de leden van de dag;
  - de Holm-correctie;
  - de Lo-correctie tegen een bekende AR(1);
  - reproductie van T7 met de oude parameters.
- **Data:** geen nieuwe; de Binance-perps-, spot- en fundingdata uit fase D zijn al compleet tot
  de holdout.

## 8. Volgorde na akkoord
1. Dit protocol definitief registreren (vóór enige run).
2. Code en tests, ter beoordeling als je dat wilt.
3. Development: E1–E5 met de robuustheidscellen en nullen; rapport.
4. Jouw beoordeling, daarna één toets op validation voor de trials die op development niet zijn
   afgewezen.
