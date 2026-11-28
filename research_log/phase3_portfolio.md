# Fase 3: portfolio intelligence (28-11-2026)

Universum: BTC, ETH en SOL, long-only spot, 4h. Alle keuzes zijn gemaakt op **development**
(2018–2022). Validation (2023 – juni 2024) is gebruikt als controle en geregistreerd in het
experimentregister. De final holdout is niet aangeraakt.

## 3.1 Agentanalyse (development)
- 69 actieve agenten, maar **effectief ~3,9 onafhankelijke strategieën** (eigenwaarden van de
  correlatiematrix); de gemiddelde paarcorrelatie is 0,43.
- **De grootste cluster telt 39 trend-agenten**; daarnaast een mean-reversion-cluster van 11
  agenten. 180 paren correleren 0,8 of meer (bijv. mean_reversion ~ vwap_reversion 0,95).
- **Grootste marginale bijdrage:** breakout, obv, sma_cross, keltner_breakout, volume_breakout.
  **Schadelijkst solo:** hour_of_day, cci_reversion, ibs, keltner_reversion, williams_r, pivots.
- Rapport: `agent_analysis_longonly.json` (`crypto-ai analyze-agents`).

## 3.2 Portfolio Managers vergeleken (via de echte rekenkern, stops uit voor de vergelijking)

| Methode | Development | Validation |
|---|---|---|
| **Alle 70 gelijk gewogen** | +114%, Sharpe 0,94, DD 19,6% | **+92%, Sharpe 2,43, DD 8,3%** |
| Robuuste PM (HRP, shrinkage, bewijsdrempel, caps) | +35%, Sharpe 0,67, DD 15,6% | niet getest (viel al af op development) |
| Pure HRP (eerste versie) | Sharpe −0,54 | – |
| Geschoond: 41 agenten met positieve marginale bijdrage, gelijk | +570%, Sharpe 1,11, DD 41,6% | +81%, Sharpe 1,51, DD 18,5% |
| Toernooikampioen (2 agenten) | +1.102%, Sharpe 1,59, DD 32,7% | +101%, Sharpe 1,67, DD 21,4% |
| Buy & hold (gelijk gewogen) | +179%, Sharpe 0,68, DD 88,1% | +497%, Sharpe 2,34, DD 28,3% |

## Lessen

1. **1/N is moeilijk te verslaan** (DeMiguel, Garlappi & Uppal 2009). Met deze agenten is de
   schattingsfout in hun prestaties groter dan de echte verschillen ertussen. Elke "slimme" weging
   presteerde slechter dan gelijk wegen.
2. **Risicopariteit zonder rendementsbewijs (HRP) verplaatst gewicht naar zwakke eenlingen.**
   Diversificatie loont alleen tussen bronnen met elk een eigen positieve edge.
3. **De PM moet agenten beoordelen op wat echt handelbaar is**: alleen long op spot, genormaliseerd
   voor volatiliteit en **na transactiekosten**. Zonder kosten lijken agenten die steeds wisselen
   goed, terwijl ze verliezen. Alle drie de correcties zitten nu in de RobustPortfolioManager.
4. **Schrappen op development is overfitting.** Het verbetert development en verslechtert
   validation (de Sharpe zakt van 2,43 naar 1,51 en de drawdown verdubbelt). Agenten die solo
   verliezen, dempen in combinatie het risico, want ze staan vaak tegen de trend in.
5. **De meest robuuste keuze is nu "alle 70 gelijk gewogen"**: beste Sharpe op validation (2,43),
   kleinste drawdown (8,3%) en ongeveer de Sharpe van buy & hold met een ruim 3× kleinere drawdown.
   Er zijn geen parameters gekozen op data, dus de kans op overfitting is het kleinst.

## Wat er gebouwd is (blijft beschikbaar)
- `core/hrp.py`: clustering en HRP (numpy), haalbaarheidsbewuste caps per agent en per cluster.
- `RobustPortfolioManager` (`portfolio.weighting = "robust"`): observatieperiode, shrinkage,
  bewijsdrempel, caps, geleidelijke aanpassing, kosten en long-only-bewust.
- Toernooidoel `--objective marginal`: beloont kandidaten die de kernportefeuille verbeteren.
- `crypto-ai analyze-agents`: de agentanalyse.
