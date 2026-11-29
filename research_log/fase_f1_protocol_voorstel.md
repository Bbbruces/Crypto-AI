# Fase F1: voorstel voor het definitieve protocol "Flow & Positioning" (concept, 29-11-2026)

**Status:** dit is nog geen registratie.
- Niets uit dit voorstel is berekend.
- De definitieve tekst wordt pas na jouw akkoord geregistreerd (SHA-256 in `experiments.jsonl`),
  vóór de eerste signaalberekening.
- Dit voorstel verwerkt jouw besluiten over de reikwijdte (H1 + H2) en over P4, de F0-bevindingen, en
  de gevraagde verduidelijking van de richting van H1.

## A. Verduidelijking van H1: twee mechanismen

**Waarneming:** OFI_t = (2 · taker_buy_volume_t − volume_t) / volume_t ∈ [−1, 1].

Het residu na het eruit halen van het gelijktijdige rendement is **agressieve flow die de prijs niet
heeft verplaatst**.

| | **Mechanisme L: latente vraag (vertraagde verwerking)** | **Mechanisme A: absorptie (geïnformeerd passief aanbod)** |
|---|---|---|
| Wie is geïnformeerd | de agressor (taker) | de passieve kant (limietorders, iceberg-verkopers) |
| Waarom de prijs niet beweegt | diepte en slow-moving capital; orders worden gesplitst over dagen (de flow is persistent) | een grote partij verdeelt tegen de vraag in; de vraag wordt geabsorbeerd |
| Theorie | Kyle (1985) met graduele informatieverwerking; Chordia & Subrahmanyam (2004): imbalances zijn persistent en voorspellen positief | Kaniel & Liu (2006): geïnformeerde handelaren gebruiken ook limietorders; distributie en absorptie |
| Voorspelling voor het teken van het residu-IC | **positief** (continuatie) | **negatief** (omkering) |
| Toetsbare nevenvoorspelling | (L1) de autocorrelatie van de residu-OFI is > 0; (L2) het effect is sterker als de OFI persistent is (3 van 3 dagen hetzelfde teken) | (A1) het effect concentreert zich op dagen met hoog volume en een klein absoluut rendement; (A2) daarna gevolgd door hogere gerealiseerde volatiliteit |

**Specifiek voor crypto-perps:** de taker-kant bestaat voor een groot deel uit hefboom-retail en
momentum. Dat pleit tegen geïnformeerde takers (en dus voor A). Maar de makers zijn grotendeels
inventory-neutrale market makers die elders hedgen, en die zijn niet geïnformeerd (dat pleit voor L).

**Oordeel:** de richting is vooraf **niet overtuigend te bepalen**.

**Voorstel: een tweezijdige primaire toets.**
- **Toetsgrootheid:** de gemiddelde dagelijkse Spearman-rank-IC tussen de residu-OFI (lookback
  3 dagen) en het rendement over de komende 3 dagen, met een Newey-West t-toets (lags = 10). Tweezijdig
  met α = 0,05. Dat staat gelijk aan twee eenzijdige toetsen op 0,025, dus de keuze van het teken is
  in de toets ingeprijsd.
- **Multipliciteit:** de tweezijdige p-waarde gaat de Holm-correctie in over alle primaire trials van
  fase F (§E).
- **Vastleggen van de richting:** de regel ligt vooraf vast. Is H1 op development tweezijdig
  significant, dan wordt het **teken van het IC op development** bevroren en in het register
  vastgelegd vóór F2. F2 en validation toetsen daarna **eenzijdig in die richting**. Een ander teken
  kiezen of het teken omdraaien is daarna niet meer toegestaan.
- **De nevenvoorspellingen L1, L2, A1 en A2** worden gerapporteerd om het mechanisme te duiden. Ze zijn
  geen toelatingseis en kunnen het teken niet veranderen.
- **Alternatief** (alleen als je liever één richting vooraf kiest): eenzijdig L (positief) op
  α = 0,05. Dat geeft meer power, maar vraagt dat je de economische redenering van L zwaarder laat
  wegen. **Advies: tweezijdig.**

**H2-richting** (vooraf eenzijdig, want economisch duidelijker):
- Gedwongen flow zonder informatie (fire sales, liquidity spirals; Coval & Stafford 2007, Brunnermeier
  & Pedersen 2009) geeft **omkering**.
- Na een ontladingsdag bij long-crowding wordt een positief rendement verwacht; bij short-crowding een
  negatief. De twee worden met tekenuitlijning gepoold.

## B. Look-ahead bij residualisatie en orthogonalisatie

| Stap | Waar geschat | Waarom geen look-ahead |
|---|---|---|
| Residu-OFI, XS (H1-XS) | cross-sectionele regressie **per dag t** van de OFI op het rendement van dag t | gebruikt alleen informatie die bekend is bij de sluiting van t; geen coëfficiënt over meerdere dagen |
| Residu-OFI, TS (H1-TS) | rolling regressie per asset over **[t − 90, t − 1]**, toegepast op t | de coëfficiënt komt strikt uit het verleden (out-of-sample voor t) |
| Orthogonalisatie op momentum (1/7/28 dagen) en funding (gemiddelde 7 dagen), XS | projectie per dag t over de cross-sectie | alleen informatie van t; daarna rangschikken per dag |
| Orthogonalisatie, TS | rolling coëfficiënten over [t − 90, t − 1] | strikt verleden |
| Standaardisatie en z-scores | rolling over het verleden ([t − 90, t − 1]) | nooit gepoold over de hele periode |
| Evaluatie (Fama-MacBeth: het toekomstige rendement op het signaal plus controles) | per dag, gemiddeld | dit is een **toetsgrootheid** en geen signaal; de coëfficiënten worden nooit teruggevoerd in een signaal |

**Verboden:** coëfficiënten, kwantielen of z-scores die over de hele development-periode zijn
geschat, gebruiken in een signaal.

**Test:** een signaalfunctie die op data tot en met t is berekend, moet identiek zijn aan dezelfde
functie op data die na t is afgekapt. Dit is een **truncatie-invariantietest**; hij wordt per signaal
gebouwd vóór F1.

**Tijdstempels:**
- Features op dag t gebruiken de bar die om 00:00 van dag t + 1 sluit.
- Het F1-rendement loopt van de slotkoers van t naar die van t + h.
- Robuustheid: dezelfde toets met één dag overgeslagen (t + 1 → t + 1 + h).
- In F2 wordt uitgevoerd na de keeper-vertraging (de eerste 15m-bar na 00:15 op t + 1).
- Funding van dag t telt alleen als de dag volledig is (24 uur).

## C. Universum en dataregels (uit F0)

- **Basis:** het point-in-time Binance-USD-M-universum, top 40 primair (top 20 en top 60 als
  robuustheidscellen), met de membershipregels van fase D/E.
- **Bijkomende regels:**
  - **Z (zombie):** een dag met perp-volume = 0 is niet verhandelbaar. Membership en features staan
    die dag uit.
  - **X (uitsluitingslijst, vast):** BTCDOM, DEFI, FOOTBALL, BLUEBIRD, DOTECO, BTCST. LUNA2 en andere
    contracten zonder spotpaar worden alleen uitgesloten van features die spot nodig hebben (de basis
    in H2).
  - **N (NaN):** een feature waarvoor een invoer NaN is, is NaN. Het asset valt die dag weg uit de
    cross-sectie. Er wordt niets ingevuld.
- **Aanvullende datavereisten:**
  - **D2:** per jaar ≤ 5% van de member-dagen NaN voor de gebruikte kolommen, anders wordt die cel
    afgewezen. Op basis van F0 haalt taker-flow dat ruim (0%). Funding in top 60 2022 zit op ongeveer
    2,2%.
  - **TS:** BTC, ETH en SOL; SOL vanaf september 2020.
- **W (warm-up), besluit van de gebruiker nodig:**
  - **(W-a)** Rolling features (tot 90 dagen) en membership mogen historie vanaf 2020-01-01 lezen. Dat
    valt binnen de vergrendelde development-split; het evaluatievenster blijft 2020-07-01 –
    2022-12-31. De loadergrens wordt dan [2020-01-01, 2023-01-01) voor het lezen, met een aparte
    evaluatiegrens.
  - **(W-b)** Geen lezen vóór 2020-07-01. De eerste 90 dagen dienen als burn-in, zodat de evaluatie
    pas vanaf ongeveer 2020-09-29 begint.
  - **Advies: W-a.** Er lekt niets uit validation, en W-b kost ongeveer 10% van een al korte periode.
  - De membership van fase D/E gebruikt feitelijk al historie vanaf 2020-01.

## D. Trials (primair)

| # | Trial | Definitie (een parameter staat tussen haakjes) | Toets in F1 |
|---|---|---|---|
| F-H1-XS | residu-OFI, cross-sectioneel, mechanisme | residu van de OFI (som over [3] dagen, quote-gewogen) na het gelijktijdige rendement en de controles; top 40 | tweezijdige NW-t op de gemiddelde rank-IC, horizon [3] dagen |
| F-H1-TS | residu-OFI, tijdreeks, BTC/ETH/SOL | dezelfde residu-OFI, TS-variant (rolling, verleden); gepoolde panel-IC over de 3 assets | tweezijdige NW-t (gepoold, met clustering per tijd), horizon [3] dagen |
| F-H2-E | ontladingsdag bij crowding | crowding = gemiddelde van de percentielen (verleden 90 dagen) van funding (7 dagen), basis (perp/spot − 1) en OFI (7 dagen); extreem bij ≥ [95e] of ≤ [5e] percentiel; ontladingsdag = range (high − low)/close_{t−1} ≥ 95e percentiel (verleden 90 dagen) **en** volume ≥ 95e percentiel **en** het teken van de OFI tegengesteld aan de crowding | eenzijdig: het tekengecorrigeerde gemiddelde rendement over [3] dagen na de gebeurtenis min dat van gematchte controles (zelfde asset, range- en volumepercentiel, crowding niet extreem); blokbootstrap |
| F-H2-R | crowding als risicobegrenzer | extreme crowding zonder ontlading voorspelt een hogere neerwaartse staart | eenzijdig: de gerealiseerde neerwaartse semivariantie over de komende 5 dagen is hoger bij extreme crowding dan zonder (gepaard per asset, blokbootstrap) |

**Robuustheidscellen** (geen eigen kandidaten; tellen allemaal mee in het register):
- H1-XS en H1-TS: lookback {1, 3, 7} × horizon {1, 3, 5} = 9 per trial, dus 18;
- H1-XS bovendien: universum top 20 en top 60, dus 2;
- H2-E: percentiel {95, 97,5} × horizon {1, 3, 5} = 6;
- H2-R: percentiel {95, 97,5} × horizon {3, 5} = 4.

Totaal **4 primaire trials en 30 configuraties.** De cellen die de primaire configuratie bevatten,
tellen één keer.

## E. Statistiek en multipliciteit

- **Nulruns:** 999 per primaire trial, met seed = 100.000 × trialnummer + run (run 0…998), via
  `numpy.random.default_rng`. De trialnummers zijn: H1-XS = 11, H1-TS = 12, H2-E = 13, H2-R = 14.
- **Soorten nul:**
  - H1-XS: OFI gepermuteerd binnen de dag over de leden;
  - H1-TS: een circulaire blokverschuiving van de OFI per asset (blokken van 21 dagen);
  - H2: willekeurige pseudo-gebeurtenisdagen met hetzelfde aantal per asset en dezelfde verdeling
    over de regimes.
- **Verplichte placebo's** (rapportage plus eis M2):
  - de flow +5 dagen in de toekomst verschoven;
  - volume zonder kant in plaats van OFI;
  - het teken van de OFI omgedraaid (moet het tegengestelde IC geven);
  - H2: dezelfde range- en volumedagen zonder crowding.
- **p-waarden:** (1 + #(nul ≥ obs)) / 1.000 op dezelfde grootheid. Bij de tweezijdige H1-toetsen op
  |obs|.
- **Holm:** over de 4 primaire trials, α = 0,05.
- **DSR** (vanaf F2, op P&L):
  - n = het cumulatieve aantal trials uit het register plus de 30;
  - de Sharpe-variantie wordt **per familie** geschat (H1-cellen apart, H2-cellen apart). Dit is nu
    vooraf vastgelegd, en volgt uit de les van de audit van fase E.
- **Power:**
  - H2-E vereist ≥ 30 gebeurtenissen per asset op TS-niveau, of ≥ 300 in het XS-universum. Wordt dat
    niet gehaald, dan is de uitkomst "niet beslisbaar", wat afwijzing betekent.
  - H1-TS vereist ≥ 100 onafhankelijke tekenwissels van het signaal.

## F. Criteria

**F1: mechanisme (alle vereist voor een trial om naar F2 te mogen):**

| # | Eis |
|---|---|
| M1 | Holm-gecorrigeerde p < 0,05 (H1 tweezijdig; H2 eenzijdig in de vooraf vastgelegde richting) |
| M2 | Elke placebo p > 0,20, en het IC met omgedraaid teken is significant tegengesteld |
| M3 | H1: \|IC\| na orthogonalisatie op momentum (1/7/28 dagen) en funding is ≥ 50% van het onorthogonale \|IC\|, met hetzelfde teken |
| M4 | H2-E: de ondergrens van het 90%-CI (blokbootstrap) van het tekengecorrigeerde overrendement ligt > 0. H2-R: de ondergrens van het 90%-CI van het verschil in semivariantie ligt > 0 |
| M5 | Datavereiste D2 gehaald en de truncatie-invariantietest geslaagd |
| M6 | Per kalenderperiode (2020H2, 2021, 2022) hetzelfde teken van het effect in ≥ 2 van de 3 periodes, waaronder 2022 |

**F2: uitvoerbaar en portefeuille** (pas na een apart akkoord; hier vooraf vastgelegd):

| # | Eis |
|---|---|
| P1 | Laagste van SR_dag, SR_week en SR_Lo > 0,5 netto, na Jupiter-fee en -impact, borrow fee (basis-scenario) en keeper-vertraging |
| P2 | Netto rendement > 0 in het hoge borrow-scenario |
| P3 | Overlay met 25% risicobudget en k en c bevroren op development: een bijdrage > 0 in het **zijwaartse regime** (BTC-90-dagenregel, uit `flow_data`) |
| **P4** | **(jouw besluit)**: (1) de max drawdown van de combinatie is ≤ die van alle 70 + 0,5 procentpunt; (2) het 95%-betrouwbaarheidsinterval van SR_dag(combinatie) − SR_dag(alle 70) ligt volledig boven 0. Berekend met een gepaarde moving-block-bootstrap op dezelfde handelsdagen (blokken van 21 dagen, 2.000 resamples, seed 20261130). Gerapporteerd worden: de puntschatting, het volledige interval en de verdeling van het drawdownverschil over de resamples. Beide voorwaarden zijn vereist. Dit geldt alleen voor fase F |
| P5 | Correlatie en stresscorrelatie met alle 70 < 0,3; rendement op de stressdagen niet slechter (alleen de sleutel `development`) |
| P6 | Geen regime met SR_dag < −0,5; netto > 0 in ≥ 2 van de 3 periodes, waaronder 2022 |
| P7 | 0 liquidaties bij de vooraf vastgelegde hefboom, met intrabar-stops en liquidatie op 15m |
| P8 | Positie ≤ 1% van de open interest per asset op Jupiter (capaciteitsaanname vooraf vast) |
| P9 | Kosten ≤ 50% van de bruto P&L, met een sluitende attributie (identiteitstest; `pnl_identity=True`, `missing_funding="raise"`) |
| P10 | DSR > 0,5 (familievariantie) en Holm p < 0,05 op development. Op validation geen significantietoets tenzij vooraf een validation-nul is geregistreerd (les uit amendement 2) |

**Data en proces (doorlopend):**
- **D1:** geen ingelezen waarde ≥ 2023-01-01 in development (wordt afgedwongen door `flow_data`).
- **D2:** ontbrekend aandeel ≤ 5%.
- **D3:** uitvoering na het signaal; geen gelijktijdigheid.

**Afwijzing:** één gefaalde eis betekent afwijzing, zonder uitzonderingen achteraf. Zakt een trial op
F1, dan volgt er geen P&L.

## G. Volgorde en wat er vóór de F1-run nog moet

1. **Jouw besluiten:**
   - H1 tweezijdig (advies) of eenzijdig L;
   - warm-up W-a (advies) of W-b;
   - akkoord op de uitsluitingslijst X en de zombieregel Z.
2. **Code** (alleen `research/`, met tests; nog geen signaalwaarden op echte data):
   - signaalfuncties voor OFI, residu, crowding en ontladingsdag, met truncatie-invariantietests op
     synthetische data;
   - nul- en placebogeneratoren;
   - regimelabels uit `flow_data`;
   - een stressdagenloader met alleen de sleutel `development`.
3. **Registratie** van het definitieve F1-protocol (SHA-256) en een lijst van de 30 configuraties.
4. **Pas daarna, na jouw toestemming:** de F1-run en het F1-rapport.
