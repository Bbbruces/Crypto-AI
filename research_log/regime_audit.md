# Fase A: controle van het regime-specifieke ensemble (29-11-2026)

Protocol vooraf vastgelegd: `regime_audit_protocol.md` (registerregel
`regime-audit-protocol-20261129`). Alleen development en validation. Er zijn geen parameters
gekozen op basis van validation.

## Besluit: **niet toegelaten tot de forward-league**

| Eis | Uitkomst | Gehaald |
|---|---|---|
| Geen look-ahead (label, signaal, selectie) | causaliteitstests slagen; de selectie is gecorrigeerd naar het vooraf bekende regime | ✅ |
| Gemiddelde regimeduur ≥ 14 dagen | 6.8 dagen | ❌ |
| Mediane regimeduur ≥ 7 dagen | 0.7 dagen (4 bars) | ❌ |
| ≤ 12 wisselingen per jaar | 54 per jaar | ❌ |
| Mediane Sharpe op validation > 1,5 (16 runs) | 2.11 | ✅ |
| Baseline-Sharpe op validation > 1,5 | 2.14 | ✅ |
| Geen harde risicolimiet geraakt | geen enkele run, op development en op validation | ✅ |

Het model is stabiel in zijn prestaties, maar faalt op alle drie de eisen voor de regimeduur.
Het regimesignaal springt bijna constant heen en weer.

## 1. Causaliteit (bewezen met tests, `tests/test_regime_audit.py`)

- **Label:** als koersen na bar t veranderen, of de historie na t wordt afgekapt, blijven alle
  labels tot en met t gelijk.
- **Signaal:** als labels na bar t veranderen, blijft het ensemblesignaal tot en met t gelijk. De
  kern handelt op de slotkoers van t, dus de positie draait vanaf bar t+1.
- **Selectie:** het rendement van bar t telt bij het regime van bar t−1. Dit was in het eerdere
  onderzoek **fout**: daar telde het rendement bij het label van dezelfde bar, dat dat rendement al
  bevatte.
  - Na de correctie verandert de selectie: van de oude sets blijven 10 (bull), 8 (bear) en 6
    (zijwaarts) leden over. De nieuwe sets tellen 12, 10 en 10 leden.
  - De labels zelf waren identiek aan die in het onderzoek.

## 2. Wisselfrequentie en heen-en-weer springen

| Variant | Gem. duur (dagen) | Mediane duur (dagen) | Wisselingen/jaar | Terug binnen 3 dagen | Terug binnen 7 dagen |
|---|---|---|---|---|---|
| baseline | 6.8 | 0.7 | 53.8 | 263 / 350 | 297 / 350 |
| hyst_0.05 | 19.1 | 5.5 | 19.0 | 42 / 124 | 69 / 124 |
| hyst_0.1 | 28.9 | 10.8 | 12.5 | 15 / 82 | 28 / 82 |

- Bij de baseline is 75% van de regimeperiodes binnen 3 dagen weer voorbij.
- De 90-dagentrend van BTC ligt 8.7% van de tijd binnen 2,5
  procentpunt van een drempel. Elke kleine beweging daar geeft een nieuwe wissel.
- Op development is het erger (62 wisselingen per jaar) dan op validation (25).
- **Hysterese** (alleen gevoeligheidsanalyse; de baseline blijft ongewijzigd):
  - met een marge van 10 procentpunt daalt het aantal wisselingen naar 12,5 per jaar, met een
    mediane duur van 10,8 dagen;
  - de prestaties blijven vrijwel gelijk (val Sharpe 2,05).
  - Dat zou de eisen bijna halen, maar die keuze is pas na deze analyse zichtbaar geworden en mag
    volgens het protocol niet achteraf worden ingevoerd.

## 3. Robuustheid van de prestaties

Target vol vastgesteld op development: 0.224, zodat de blootstelling
gelijk is aan die van alle 70 (9%).

| Run | In de mediaan | Dev Sharpe | Dev max DD | Val Sharpe | Val CAGR (werkelijk) | Val max DD | Val gerealiseerde vol | Val gem. expo | Harde limiet |
|---|---|---|---|---|---|---|---|---|---|
| baseline | ja | 1.15 | 15.0% | 2.14 | +40.9% | 12.6% | 16.6% | 21% | nee |
| delay_1 | ja | 1.14 | 15.6% | 2.20 | +42.6% | 12.8% | 16.8% | 21% | nee |
| delay_3 | ja | 1.02 | 16.7% | 2.13 | +40.8% | 12.6% | 16.7% | 21% | nee |
| delay_10 | ja | 1.06 | 15.7% | 2.16 | +42.2% | 13.6% | 17.0% | 21% | nee |
| mislabel_0.1_0 | ja | 1.12 | 16.8% | 2.14 | +40.9% | 12.6% | 16.6% | 21% | nee |
| mislabel_0.1_1 | ja | 1.05 | 16.7% | 2.23 | +43.9% | 12.6% | 17.0% | 22% | nee |
| mislabel_0.2_0 | ja | 1.23 | 15.4% | 1.85 | +34.4% | 13.7% | 16.8% | 21% | nee |
| mislabel_0.2_1 | ja | 1.24 | 13.4% | 2.04 | +38.1% | 12.0% | 16.5% | 21% | nee |
| grid_60_0.15 | ja | 1.41 | 13.1% | 2.23 | +54.7% | 13.8% | 20.5% | 27% | nee |
| grid_60_0.25 | ja | 1.29 | 11.8% | 1.84 | +36.8% | 14.2% | 17.9% | 22% | nee |
| grid_60_0.35 | ja | 0.99 | 9.1% | 2.10 | +38.9% | 9.8% | 16.3% | 21% | nee |
| grid_90_0.15 | ja | 1.44 | 8.7% | 2.31 | +48.1% | 14.6% | 17.7% | 23% | nee |
| grid_90_0.35 | ja | 0.99 | 14.5% | 1.78 | +34.3% | 14.5% | 17.4% | 21% | nee |
| grid_120_0.15 | ja | 1.66 | 10.5% | 1.77 | +35.5% | 12.5% | 18.0% | 22% | nee |
| grid_120_0.25 | ja | 1.67 | 13.9% | 1.56 | +30.5% | 14.0% | 18.1% | 22% | nee |
| grid_120_0.35 | ja | 1.50 | 17.3% | 1.95 | +38.0% | 11.6% | 17.3% | 20% | nee |
| rotate_1 | nee (apart) | 1.06 | 12.8% | 1.26 | +19.9% | 12.8% | 15.3% | 19% | nee |
| rotate_2 | nee (apart) | 1.12 | 15.3% | 1.91 | +38.5% | 13.8% | 17.9% | 22% | nee |
| hyst_0.05 | nee (apart) | 1.12 | 16.2% | 2.14 | +40.5% | 13.9% | 16.6% | 21% | nee |
| hyst_0.1 | nee (apart) | 1.10 | 18.2% | 2.05 | +38.8% | 14.6% | 16.6% | 22% | nee |

**Ter vergelijking, alle 70 gelijk** (validation, eigen instellingen): Sharpe 2.43,
CAGR +54.7%, max DD 8.3%, gerealiseerde vol 18.7%.

**Genormaliseerd naar de vol van alle 70** (een vergelijkingsmaat, **geen** werkelijk resultaat):
de baseline zou op validation een CAGR van
+46.7% halen bij een max DD
van 14.1%, tegenover
+54.7% en 8.3% voor alle 70. Ook bij gelijke volatiliteit is alle 70
beter.

## 4. Wat de foute-classificatietests laten zien

- **Vertraging** (1, 3 of 10 dagen) en **10–20% foute labels** veranderen de Sharpe op validation
  nauwelijks (1,85–2,23).
- **Zelfs de set van het verkeerde regime** geeft nog een Sharpe van 1,26–1,91.
- **De gedeelde trendkern doet het werk.** De sets per regime overlappen sterk, dus de
  regimeclassificatie voegt weinig toe. Het model is robuust **omdat** het regime er nauwelijks
  toe doet, niet omdat de regimes goed worden herkend.
- **Parameterraster** (60–120 dagen × 15–35%, met een nieuwe selectie op development): op
  validation een Sharpe van 1,56–2,31, en op development 0,99–1,67. Er is geen consistente
  "beste" instelling; de rangorde verschilt per periode.

## 5. Conclusie

**Bewezen:**
- Het model is causaal na de correctie.
- De prestaties zijn robuust onder verstoringen: mediane Sharpe 2,11, geen enkele harde limiet
  geraakt.
- Het regimesignaal wisselt veel te vaak (mediaan 0,7 dag, 54 wisselingen per jaar) en voegt
  weinig toe.
- Ook bij gelijke volatiliteit is het model zwakker dan alle 70.

**Gevolg:** volgens de afgesproken regel wordt het **niet** toegelaten. Alleen het
gediversifieerde ensemble (10 leden) gaat in fase C de forward-league in.

**Hypothese voor later** (vereist een nieuw, vooraf vastgelegd protocol): een regimedetector met
hysterese, of op een langzamere maatstaf, zou de wisselfrequentie binnen de eisen brengen. Gezien
punt 4 is de verwachte meerwaarde echter klein.
