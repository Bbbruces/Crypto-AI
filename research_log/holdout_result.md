# Final holdout: "alle 70 gelijk (spot)" (geëvalueerd 28-11-2026)

Vooraf geregistreerd in commit `8d33187`: specificatie-hash
`f77b10a5a6b2e8e43ec0da65d9e1ba00d55757b4c1a4d31dd72e5dc94b7757fb`, code `15133d9`.
Eén evaluatie: opwarmen tot 30-06-2024, daarna handelen tot 27-11-2025, met de exacte
live-configuratie (stops aan). Volledige uitkomst: `holdout_registry.json`.

| | Rendement | CAGR | Sharpe | Sortino | Calmar | Max DD |
|---|---|---|---|---|---|---|
| **Systeem** | +1,8% | +1,3% | 0,16 | 0,15 | 0,11 | **11,9%** |
| Buy & hold BTC/ETH/SOL | +14,1% | +9,8% | 0,46 | 0,62 | 0,19 | 51,5% |

| Criterium (vooraf vastgelegd) | Uitkomst |
|---|---|
| Netto rendement > 0 | ✔ |
| Sharpe > 0,5 | ✘ (0,16) |
| Max drawdown < 25% | ✔ (11,9%) |
| Calmar ≥ buy & hold | ✘ (0,11 tegen 0,19) |

**Uitkomst: NIET GESLAAGD.** p-waarde 0,42; 4.375 cumulatieve pogingen. De holdout is nu
verbrand (`config/datasets.toml`).

## Analyse achteraf (verklaring, geen selectie)

- **Het regime:** de holdout was 76% zijwaarts, 23% bull en 1% bear. Daarbinnen won BTC 46%,
  terwijl ETH 12% en SOL 4% verloren. Het systeem had in bull een Sharpe van +2,54 en zijwaarts
  −0,48. Validation (2023–24) was een sterke trendmarkt en overschatte daardoor de verwachting.
- **Kosten:** zonder kosten +7,1% en Sharpe 0,42. De 226 trades kostten ongeveer 5 procentpunt.
- **Blootstelling:** gemiddeld 18%. Het gemiddelde van 70 deels tegenstrijdige signalen levert
  een kleine positie op.
- **Risicobeheer werkte:** de drawdown was ruim 4× kleiner dan bij buy & hold.

## Wat dit zegt over de theorie

1. Het systeem is in de kern **één factor: trend/momentum** (39 van de 69 agenten in één cluster,
   ~4 effectief onafhankelijke strategieën). Trendvolgen verdient in trends en verliest in
   zijwaartse markten. Dat is precies wat de literatuur voorspelt, en de holdout bevestigt het.
2. De agenten die zijwaarts zouden moeten verdienen (mean reversion) verliezen **na kosten**. Er
   ontbreekt een echte tweede edge die werkt als trends ontbreken.
3. Een validation-periode met één dominant regime is een zwakke toets. Selectie en evaluatie moeten
   **per regime** bekeken worden, met een vooraf bepaalde verwachting per regime.

## Gevolg

- Er is nu nog één onafhankelijke toets over: de **forward-league** (data vanaf 27-11-2026).
- De volgende modelstap is niet meer van hetzelfde, maar **een andere bron van rendement** die in
  zijwaartse markten werkt, en minder kosten per trade.
