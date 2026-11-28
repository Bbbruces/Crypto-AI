# Ronde: tweede rendementsbron en kosten (28-11-2026)

Spelregel vooraf vastgelegd in `regime_protocol.md`. Alles op **development**: de perp-periode
vanaf 2020-09-14 tot en met 2022, met de werkelijke funding.

## Nieuwe rendementsbronnen

| Eis | Carry (long spot / short perp) | Pairs (ETH/BTC, SOL/BTC, SOL/ETH) |
|---|---|---|
| Sharpe zijwaarts > 0,5 | ✔ 1,61 | ✘ −1,89 |
| Geen regime < −0,5 | **✘ bear −3,40** | ✘ |
| Correlatie met trend < 0,3 | ✔ −0,04 | ✔ 0,02 |
| Sharpe totaal > 0,5 | ✔ 4,28 (+22,5%, DD 2,9%) | ✘ −1,26 (−61%, DD 71%) |
| Boven het 90e percentiel van de nultests | ✔ 4,28 > 3,52 | ✘ |
| **Toegelaten?** | **Nee** (één eis gefaald) | **Nee** |

- **Pairs:** SOL had in deze periode een eigen trend ten opzichte van BTC en ETH. De koersverhouding
  keerde niet terug naar het gemiddelde, en de SOL-paren verloren 73–80%.
- **Carry:** verdient in bull en zijwaarts en is ongecorreleerd met trend. In bear stapte hij
  7–12 keer in op korte funding-pieken en verloor −1,5% tot −2,9% per munt. Dat is in absolute zin
  klein, maar door de lage volatiliteit een sterk negatieve Sharpe. Volgens de vooraf vastgelegde
  regel wordt carry niet toegelaten. **Carry is bovendien niet uitvoerbaar op Jupiter Perps**: daar
  betalen long én short een borrow fee, er is geen funding.
- Omdat geen enkele bron is toegelaten, vervalt volgens het protocol de gecombineerde
  validation-toets.

## Kosten van de trend-sleeve (no-trade band, development 2018–2022)

| Band | Rendement | Sharpe | Max DD | Trades | Fees | Bull | Bear | Zijwaarts |
|---|---|---|---|---|---|---|---|---|
| 0,15 | +114% | 0,94 | 19,6% | 355 | $984 | 3,01 | −0,29 | 0,41 |
| **0,25** | +102% | **1,44** | **11,8%** | 103 | $383 | 2,57 | **+0,41** | **+1,03** |
| 0,35 | +35% | 1,14 | 5,3% | 29 | $107 | 2,55 | +0,85 | 0,35 |

Gekozen: **0,25**, dat nu de standaard is in `config/default.toml`. Een onafhankelijke toets volgt
alleen nog via de forward-league: "BIN alle 70 gelijk band 0.25 (spot)" is bevroren vanaf
2026-11-27 20:00.

## Borging
- De league-deelnemers van engine v2 rekenen met de instellingen van 27-11-2026
  (`V2_FROZEN_DEFAULTS`). Een latere wijziging van de standaardconfiguratie verandert hun score
  dus nooit; de golden test bewaakt dat.
- In het experimentregister zijn 48 pogingen bijgekomen (2 sleeves, 40 nulruns, 3 banden, 3
  vergelijkingen).

## Wat er nu staat
De enige toegelaten bron blijft trend/momentum, nu goedkoper. Een echte tweede bron is er nog
niet. De beste kandidaat (carry) is theoretisch sterk, maar faalt de vooraf gestelde eis in
bearmarkten en is niet uitvoerbaar op Jupiter.
