# Spelregel: beoordeling per marktregime (vastgelegd 28-11-2026, vóór het onderzoek naar carry en pairs)

**Regimes.** De 90-daagse trend van BTC: **bull** bij meer dan +25%, **bear** bij minder dan
−25%, anders **zijwaarts**. Deze labels dienen alleen voor de beoordeling; strategieën gebruiken
ze niet.

**Een nieuwe rendementsbron ("diversifier", zoals carry of pairs) wordt alleen toegelaten als op
development** (met funding-data vanaf 2020) **alle vijf de eisen gelden:**

1. de Sharpe na alle kosten is in het **zijwaartse** regime > 0,5;
2. de Sharpe is in geen enkel regime < −0,5;
3. de correlatie met de trend-sleeve ("alle 70 gelijk") is < 0,3;
4. de Sharpe over de hele periode na kosten is > 0,5;
5. op een gezamenlijke block bootstrap zonder drift doet hij het duidelijk slechter: de echte
   Sharpe ligt boven het 90e percentiel van 20 nulruns.

**De gecombineerde portefeuille** (trend plus toegelaten diversifiers, met een vooraf vastgelegde
verdeling op basis van gelijk risico) wordt daarna **één keer op validation** bekeken. Hij moet:
- in het zijwaartse regime een hogere Sharpe hebben dan trend alleen, én
- in bull niet meer dan 0,5 Sharpe inleveren ten opzichte van trend alleen.

**Wat telt.** Elke geteste parametervariant gaat het experimentregister in. Parameters liggen vast
vóór het testen, met waarden uit de literatuur:
- **Carry:** instappen als de funding over 3 dagen boven 10% per jaar ligt, uitstappen onder 5%
  per jaar; bij 2× leverage op de perp-poot.
- **Pairs:** log-koersverhouding met een venster van 90 dagen; instappen bij |z| > 2, uitstappen
  bij |z| < 0,5, stop bij |z| > 4.

Hoogstens drie varianten per bron.

**Uitvoerbaarheid.** Jupiter Perps rekent een borrow fee aan long én short en kent geen
funding-uitwisseling. **Carry is op Jupiter dus niet uitvoerbaar**; daarvoor is een venue met
funding nodig, zoals Velocity (minimaal 10,95% per jaar van long naar short) of een CEX. Pairs kan
wel op Jupiter, maar alleen voor SOL, ETH en BTC.
