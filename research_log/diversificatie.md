# Q2: diversificatie en toegevoegde waarde (28-11-2026)

Alles op **development** (2018 – 2022, BTC/ETH/SOL spot, long-only, kosten 10 + 5 bps, band
0,15, stops aan, met de gecorrigeerde kern uit Q3). Validation is niet gebruikt en de holdout is
niet aangeraakt. Twee meetniveaus:

- **De echte kern** (`run_period`, hetzelfde als paper en live). Leidend voor de conclusies.
- **Sleeves per agent** (snelle simulator; elke agent handelt apart met eigen vol-targeting en
  kosten). Die zijn nodig voor 70 × leave-one-out en de walk-forward, maar het gemiddelde van 70
  apart gehandelde sleeves is géén exacte kopie van het systeem, dat eerst de signalen middelt en
  dan één keer handelt. Basis-Sharpe van het sleeve-gemiddelde: 0,51; van het systeem: 1,29. De
  sleeve-cijfers zijn dus **richtinggevend**, de kerncijfers bewezen.

Registerregels: `q2-diversification-dev`, `q2-walkforward-drop-harmful` (1 regel),
`q2-engine-family-loo-dev` (13 runs), `q2-exposure-check-dev` (2 runs), `q2-sleeve-diagnosis`.

## 1. Correlatie en overlap

| Familie | Agenten | Gem. correlatie binnen de familie |
|---|---|---|
| trend | 30 | 0,69 |
| volume | 8 | 0,63 |
| reversion | 17 | 0,56 |
| volatility | 5 | 0,44 |
| statistical | 6 | 0,39 |
| calendar | 3 actief (van 4) | 0,33 |

Correlatie tussen de familie-sleeves: trend ~ volume **0,98**, trend ~ volatility 0,88,
trend ~ statistical 0,81, trend ~ reversion **0,28**. Het effectieve aantal onafhankelijke
families is **1,8**. De 70 agenten zijn in de praktijk twee weddenschappen: "trend" (trend,
volume, volatility, statistical) en "reversion". Volume-indicatoren (OBV, volume-breakout) zijn
in deze data vrijwel trendvolgers.

## 2. Toegevoegde waarde per familie, via de echte kern (bewezen)

| Variant | Agenten | Sharpe | Max DD | Calmar | CAGR | Gem. expo | Turnover/jr | Kosten |
|---|---|---|---|---|---|---|---|---|
| **alle 70** | 70 | **1,29** | 15,1% | 1,09 | +16,4% | 9% | 10× | $1.298 |
| zonder trend | 40 | −0,66 | 14,7% | −0,21 | −3,0% | 3% | 8× | $597 |
| zonder reversion | 53 | 1,77 | 19,3% | 2,28 | +44,0% | 18% | 28× | $7.182 |
| zonder volume | 62 | 1,33 | 13,1% | 1,14 | +14,9% | 8% | 9× | $1.115 |
| zonder statistical | 64 | 1,40 | 14,6% | 1,26 | +18,3% | 9% | 12× | $1.485 |
| zonder volatility | 65 | 1,35 | 15,2% | 1,10 | +16,8% | 9% | 10× | $1.317 |
| zonder calendar | 66 | 1,18 | 15,3% | 1,01 | +15,4% | 10% | 11× | $1.361 |
| alleen trend | 30 | 1,65 | 25,6% | 1,83 | +46,8% | 20% | 32× | $9.034 |
| alleen volume | 8 | 1,60 | 22,2% | 2,12 | +47,0% | 22% | 42× | $11.530 |
| alleen reversion | 17 | −0,78 | 25,1% | −0,22 | −5,6% | 1% | 4× | $227 |
| alleen statistical / volatility / calendar | 6 / 5 / 4 | −0,30 / −0,63 / −0,31 | ±25% | < 0 | < 0 | | | |
| zonder reversion, target vol 0,20 | 53 | 1,25 | **11,5%** | 1,08 | +12,4% | 6% | 8× | $911 |
| alleen trend, target vol 0,20 | 30 | 1,44 | 18,0% | 1,08 | +19,4% | 9% | 13× | $1.747 |

Wat dit laat zien:
1. **Trend draagt het rendement.** Zonder trend wordt het systeem verliesgevend; alle andere
   families zijn op zichzelf verliesgevend.
2. **Reversion werkt als rem, niet als hedge.** Reversion-signalen heffen de trendsignalen
   gedeeltelijk op: de blootstelling halveert (18% → 9%), de turnover daalt van 28× naar 10× en de
   kosten van $7.182 naar $1.298. Dat verlaagt de drawdown. Maar zonder reversion en met de
   halve target vol krijg je **hetzelfde** risico-rendementsprofiel (Calmar 1,08 tegen 1,09, Sharpe
   1,25 tegen 1,29) met een lagere drawdown (11,5% tegen 15,1%). De toegevoegde waarde van
   reversion is dus ongeveer gelijk aan "minder blootstelling". In slechte bars betaalt reversion
   ook niet uit (gemiddeld −19 bps in de slechtste 10% bars van de rest).
3. **Een lagere Sharpe kan waardevol zijn, maar hier niet duidelijk.** Statistical, volatility en
   calendar voegen niets toe: zonder hen is de Sharpe gelijk of iets hoger. Volume is overbodig
   naast trend (correlatie 0,98); zonder volume daalt de max DD naar 13,1% bij dezelfde Sharpe.
4. **Concentratie op trend alleen raakt de harde stop** (max DD 25,6%). Dat het gemiddelde van 70
   de stop nooit raakt, komt door de lage blootstelling, niet door diversificatie.

## 3. Toegevoegde waarde per agent (sleeves, richtinggevend)

Per agent: wat er met het gelijk gewogen geheel gebeurt **zonder** deze agent (Sharpe, Calmar,
max DD), correlatie met de rest en het rendement in de slechtste 10% bars van de rest.

| Label | Aantal | Families |
|---|---|---|
| voegt rendement toe én verlaagt drawdown | 30 | trend 19, volume 7, volatility 2, statistical 1, calendar 1 |
| voegt rendement toe, verhoogt drawdown | 9 | trend 8, statistical 1 |
| diversifier (verlaagt drawdown, kost Sharpe) | 7 | reversion 6, volume 1 |
| geen toegevoegde waarde | 23 | reversion 11, statistical 4, volatility 3, trend 3, calendar 2 |

Volledige tabel per agent: `research_log/diversification_dev.json`. Grootste drawdown-verlagers:
entropy, momentum, turn_of_month, high_proximity, ad_line. Meest schadelijk: hour_of_day,
ibs, cci_reversion, pivots, keltner_reversion, williams_r. Geen enkele agent heeft een positief
hedge-rendement in de slechtste bars van de rest: in deze data is er **geen echte crisis-hedge**
onder de 70.

## 4. Walk-forward-selectie binnen development (geen adoptie)

Vooraf vastgelegde regel: verwijder een agent alleen als het geheel in het trainingsvenster
**zowel** een hogere Sharpe **als** een lagere max DD heeft zonder hem. Train 2 jaar, test 6
maanden, vijf vensters binnen development. Adopteren alleen als de regel in ≥ 75% van de
vensters beter is op Sharpe en niet slechter op max DD, en ook gemiddeld.

| Testvenster | Sharpe selectie | Sharpe alle 70 | Max DD selectie | Max DD alle 70 |
|---|---|---|---|---|
| 2020H1 | 1,74 | 1,31 | 8,0% | 10,5% |
| 2020H2 | 3,91 | 3,62 | 7,4% | 6,5% |
| 2021H1 | 2,49 | 2,47 | 6,0% | 5,5% |
| 2021H2 | 1,96 | 1,75 | 8,5% | 7,7% |
| 2022 | −2,79 | −3,54 | 13,4% | 15,6% |

De Sharpe was in alle vijf vensters hoger (gemiddeld +0,34), maar de max DD was in drie vensters
hoger. Winstpercentage 40% < 75%, dus volgens de regel **blijft gelijk wegen de standaard**. De
validation-toets wordt niet uitgevoerd; validation blijft daardoor onaangeroerd.

## 5. Waarom carry, pairs en cross-sectioneel tegenvallen

**Carry** (long spot, short perp; development vanaf 2020-09, echte funding):

| Asset | Funding verdiend | Basis | Kosten | Instappen | Waarvan in bear |
|---|---|---|---|---|---|
| BTC | +24,3% | +0,5% | −7,5% | 23 | 10 (funding +0,7%, kosten −3,8%) |
| ETH | +30,4% | −0,0% | −4,8% | 15 | 7 (+0,7%, −2,5%) |
| SOL | +24,8% | +1,8% | −8,3% | 25 | 7 (+1,3%, −2,5%) |

- Bijna al het rendement komt uit **twee tot acht lange posities in de bullmarkt** (ETH: één positie
  van 1.528 bars verdiende 26%).
- In bear en zijwaarts stapt hij in op korte funding-pieken die direct terugvallen. De mediane
  funding in de 3 dagen na instappen is 0,07%, terwijl een round-trip ±0,33% kost. In 96–100%
  van de gevallen dekt de funding na instap de kosten niet.
- Oorzaak: de instapdrempel (trailing 3 dagen > 10% per jaar) is te gevoelig voor ruis ten
  opzichte van de kosten. Dat is een **hypothese**: de parameters liggen vast in het
  regimeprotocol en zijn niet aangepast.
- **Op Jupiter is carry onmogelijk**: daar is geen funding, alleen borrow die long én short
  betalen. Carry vraagt een venue met funding (Drift of een CEX).

**Pairs** (ETH/BTC, SOL/BTC, SOL/ETH): de voorwaarde van de theorie, een stationaire
log-koersverhouding, was niet vervuld.

| Paar | ADF over de hele periode | Vensters stationair (5%) | Halfwaardetijd |
|---|---|---|---|
| ETH/BTC | −1,41 | 0 van 9 | 140 bars (23 dagen) |
| SOL/BTC | −0,99 | 1 van 9 | 353 bars (59 dagen) |
| SOL/ETH | −0,92 | 1 van 9 | 356 bars (59 dagen) |

Kritieke waarde −2,86. De koersverhoudingen trendden, vooral die met SOL, dus "terugkeer naar het
gemiddelde" was een verkeerde aanname. Met drie munten is er ook geen ruimte om alleen
gecointegreerde paren te kiezen.

**Cross-sectioneel** is alleen getest op het korte Solana-jaar (GeckoTerminal), met tokens die nú
bestaan:
- De kampioen had een deflated Sharpe van 0,62, maar één van de acht nultests (op ruis) scoorde
  even hoog (0,63). Niet te onderscheiden van toeval.
- top_k = 1: in feite één token tegelijk, dus geen spreiding.
- De CV-vensters liepen uiteen van −3,3 tot +14,3. Dat is instabiel.
- Survivorship bias: verdwenen tokens ontbreken, wat vooral momentum flatteert.
- Op BTC/ETH/SOL alleen (3 munten) heeft rangschikken geen zin.

Een eerlijke toets vraagt het point-in-time universum van Q6.

## 6. Conclusies

**Bewezen** (echte kern, development):
- Het systeem bestaat in feite uit één bron (trend), afgeremd door reversion. Het effectieve aantal
  onafhankelijke families is 1,8.
- De drawdown-verlaging van reversion is ongeveer gelijk aan het verlagen van de target vol;
  echte diversificatie (positief rendement als trend verliest) is er niet.
- Statistical, volatility, calendar en volume voegen naast trend weinig tot niets toe.

**Niet geadopteerd:** een walk-forward-selectie verbeterde de Sharpe consequent maar niet de
drawdown, en haalde de vooraf gestelde lat niet. Gelijk wegen blijft de standaard. Er is niets
afgedwongen.

**Hypotheses (niet bewezen; alleen forward of na Q4 en Q6 te toetsen):**
1. Een kleinere kern van trend, met een lagere target vol, is net zo goed als alle 70 tegen minder
   complexiteit. In de forward-league zit dit al als "BIN TSMOM (spot)".
2. Echte diversificatie vraagt een andere bron, niet meer indicatoren op dezelfde drie munten:
   cross-sectioneel op een breed point-in-time universum (Q6), of carry op een venue met funding
   en een robuustere instapregel.
3. De turnover verschilt per variant 4–42× per jaar. Kosten en de band (Q4) bepalen mee welke
   combinatie het beste is.

## Bestanden
- `crypto_ai/research/diversification.py`: correlatiestructuur, toegevoegde waarde (LOO), walk-forward-selectie
  met vooraf vastgelegde lat, carry-decompositie, ADF en halfwaardetijd. Tests: `tests/test_diversification.py`.
- `research_log/engine_family_loo_dev.json`, `diversification_dev.json`, `sleeves_diagnosis_dev.json`.
