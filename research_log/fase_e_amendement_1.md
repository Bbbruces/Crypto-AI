# Fase E, protocolamendement 1 (29-11-2026, vóór enige development- of validation-run)

Wijzigt `research_log/fase_e_protocol.md` (SHA-256 `8cb3daf24e16fb9ad0f8757019aca85f2cf0bb72383bf748d2e9e75529c334d3`,
register `fase-e-protocol-final-20261129`). Dat bestand blijft byte-voor-byte ongewijzigd. Bij een verschil
geldt dit amendement. Het register bevat de SHA-256 van dit bestand en de gecombineerde SHA-256 van
protocol + amendement (de bytes van beide bestanden achter elkaar, in die volgorde).

Ongewijzigd:
- de 5 primaire trials en de 17 configuraties;
- alle overige parameters, drempels en seeds;
- de periodes en de bevroren k en c.

Geen extra trials en geen parameteroptimalisatie. Er zijn op het moment van registratie geen development- of
validation-resultaten.

## Amendement 1: liquidatieformule (E4 en E5)

**Primair (vervangt de formule in "Liquidatiemodel (H-B)"):**

    P_liq = P_entry × (1 + M/N) / (1 + mm)

Afleiding: de short is geliquideerd zodra de margin-equity M + N (1 − P/P_entry) daalt tot de
onderhoudsmarge mm × N × P/P_entry.

- **M** = de initiële margin
  - min het deel van de instapkosten dat op de marginpoot wordt geboekt (de helft van de round-trip-instapkosten);
  - plus alle ontvangen funding (N × P_t/P_entry × f_t per dag, ook op gatdagen);
  - min de afbouwkosten en plus de vrijgekomen spotopbrengst bij de bufferregel (E5).
- **N** = de short-notional bij P_entry.
- **Na een afbouw** worden N en P_entry opnieuw vastgezet op de huidige koers. De ongerealiseerde
  perp-P&L gaat daarbij in M op: M′ = Me + φS − kosten, N′ = (1 − φ) N, P_entry′ = P.
- **De bufferregel van E5** gebruikt dezelfde exacte formule voor de doelafstand van 6 σ_dag.

**Benadering:** P_liq = P_entry × (1 + M/N − mm), de eerste-orde benadering uit het geregistreerde
protocol.
- Blijft alleen beschikbaar voor reproductie en vergelijking (`liq_formula="protocol"`).
- Wordt niet gebruikt voor toelating.

**Reikwijdte:** de formule is exact **binnen het hier beschreven isolated-margin model**: één positie,
een vaste onderhoudsmarge mm, de trigger op de dag-high en de liquidatiefee en slippage uit het protocol.
Er wordt **niet** beweerd dat dit overeenkomt met de volledige liquidatie-engine van Binance. Die werkt
met getrapte onderhoudsmarges per notional-bracket, mark price in plaats van last price, een
verzekeringsfonds en ADL.

**Handberekening** (vlakke koers, geen kosten en geen funding, P_entry = 100, slot = 1):

| Hefboom | N | M | mm | P_liq (exact) | Benadering |
|---|---|---|---|---|---|
| 1× | 0,5 | 0,5 | 2,5% | 200 / 1,025 = 195,12 (+95,1%) | 197,50 |
| 2× | 0,6667 | 0,3333 | 2,5% | 150 / 1,025 = 146,34 (+46,3%) | 147,50 |
| 1× | 0,5 | 0,5 | 5% | 200 / 1,05 = 190,48 | 195,00 |
| 2× | 0,6667 | 0,3333 | 5% | 150 / 1,05 = 142,86 | 145,00 |

De exacte formule ligt steeds lager en is dus conservatiever.

## Amendement 2: eis 5 op validation

Vervangt de kolom "Validation" van eis 5 en "één toets" in de periodes:

- **Development:** de Holm-gecorrigeerde nultest (p < 0,05) **en** DSR > 0,5 zijn afwijzingscriteria.
  Er is geen wijziging aan de nulruns, de seeds of de Holm-correctie.
- **Validation:** één onafhankelijke toets van de volledig bevroren strategie en de bevroren k en c.
  - Eisen 1, 2, 3, 3b, 4, 6 en 7 blijven onverkort gelden, met de validation-drempels.
  - Eis 5 is op validation **geen** criterium.
- **DSR op validation:** wordt alleen ter informatie gerapporteerd. Het aantal trials en de
  Sharpe-variantie over de cellen worden op development vastgelegd.
- **Significantietoetsen op validation:** er is geen vooraf geregistreerd nulprotocol voor validation,
  dus er wordt op validation **geen** significantietoets uitgevoerd of als criterium gebruikt. Een
  dergelijke toets kan niet achteraf worden toegevoegd. Dat zou alleen kunnen via een nieuw amendement
  dat vóór de validation-run is geregistreerd.

## Implementatie

- `crypto_ai/research/carry_e.py`:
  - standaard `liq_formula="exact"`, ook in `liq_price` en `buffer_cut`;
  - `trace` legt per dag M, N, P_entry, P_liq en de funding vast, ter controle.
- `crypto_ai/research/fase_e_study.py`:
  - `trial` gebruikt expliciet `liq_formula="exact"`;
  - `evaluate` neemt `5_null_dsr` alleen op development op en vermeldt `dsr_role`;
  - `validation` rapporteert de DSR alleen ter informatie, met de trialtelling en celvariantie van
    development.
- `tests/test_fase_e.py`:
  - handberekeningen voor 1× en 2× bij mm 2,5% en 5%;
  - de M-boekhouding (instapkosten, funding bij een stijgende koers, afbouw);
  - reproduceerbaarheid van de benadering;
  - eis 5 alleen op development;
  - de registratie van dit amendement.
