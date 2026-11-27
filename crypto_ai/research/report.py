"""Human-readable tournament reports (terminal + Markdown, in Dutch)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..strategies import REGISTRY

CHECKS = {
    "test_return_positive": "Rendement op ongeziene testdata > 0",
    "test_sharpe_positive": "Sharpe op testdata > 0",
    "beats_buy_and_hold_risk_adjusted": "Betere Sharpe dan buy & hold (test)",
    "validation_survives_deflation": "Validatie overleeft correctie voor aantal pogingen (DSR > 95%)",
    "test_significant_5pct": "Testresultaat statistisch significant (p < 0,05)",
    "test_period_independent": "Testperiode is nog onafhankelijk (niet verbrand)",
}


def _fmt(m: dict) -> str:
    return (f"rendement {m.get('ret', 0):+.1%} | Sharpe {m.get('sharpe', 0):+.2f} | "
            f"max DD {m.get('maxdd', 0):.1%} | blootstelling {m.get('exposure', 0):.0%}")


def print_summary(t, final: dict) -> None:
    champ = final["champion"]
    sel = "walk-forward CV" if t.sel == "cv" else "train"
    print(f"\n=== Generaties (selectie op {sel}) ===")
    for h in t.history:
        print(f"gen {h['generation']:>2}: {h['evaluated_total']:>5} geteste varianten | "
              f"kampioen fitness {h['champion_val']:+.2f}  {h['champion'][:80]}")
    theories = pd.read_csv(t.out / "theories.csv")
    print("\n=== Top 10 theorieën (standaardparameters, selectieperiode) ===")
    for _, r in theories.head(10).iterrows():
        print(f"  {r['agent']:<20} fitness {r['val_fitness']:+.2f}  Sharpe {r['val_sharpe']:+.2f}  — {r['theory'][:70]}")
    print("\n=== Kampioen ===")
    print(f"  {champ['label']}")
    for p in ("train", "val", "test"):
        print(f"  {p:<5}: {_fmt(champ['scores'][p])}")
    if "cv" in champ["scores"]:
        cv = champ["scores"]["cv"]
        print("  folds: " + " ".join(f"{x:+.1f}" for x in cv["fold_sharpes"]) +
              f"  (Sharpe per periode, {cv['folds_positive']:.0%} positief)")
    base = final["baseline_all_agents"]["scores"]["test"]
    print(f"  ter vergelijking, test: alle 70 agenten gelijk gewogen: {_fmt(base)}")
    print(f"                          buy & hold universum:          {_fmt(final['buy_and_hold']['test'])}")
    if final.get("test_views", 1) > 1:
        print(f"\n  LET OP: deze testperiode is nu {final['test_views']} keer bekeken; "
              "elke herhaling maakt het testresultaat minder betrouwbaar.")
    print(f"\n  {final.get('run_trials', final['n_trials'])} varianten deze run, {final['n_trials']} cumulatief getest | Deflated Sharpe (val): {final['deflated_sharpe_val']:.1%} | "
          f"p-waarde test: {final['test_pvalue']:.3f}")
    print("\n=== Oordeel ===")
    for k, label in CHECKS.items():
        if k in final["verdict"]:
            print(f"  [{'x' if final['verdict'][k] else ' '}] {label}")
    print("  => WINSTGEVEND SYSTEEM GEVONDEN" if final["verdict"]["profitable_system"]
          else "  => NOG GEEN BEWEZEN WINSTGEVEND SYSTEEM")


def write_markdown(t, final: dict, path: Path) -> None:
    champ = final["champion"]
    lines = [f"# Toernooirapport", "",
             f"Universum: {', '.join(f'{s} ({len(d)} bars)' for s, d in t.universe.items())}  ",
             f"Train tot {t.cuts[0]:%Y-%m-%d}, validatie tot {t.cuts[1]:%Y-%m-%d}, daarna test.  ",
             f"Kosten {t.sim.cost_bps:.0f} bps per trade, vol-target {t.sim.target_vol:.0%}, "
             f"no-trade band {t.sim.band:.0%}, {'long/short' if t.sim.allow_short else 'long-only'}.", "",
             "## Kampioen", "", f"**{champ['label']}**", "", "| Periode | Rendement | Sharpe | Max DD | Blootstelling |",
             "|---|---|---|---|---|"]
    rows = [("train", champ["scores"]["train"]), ("validatie", champ["scores"]["val"]),
            ("**test**", champ["scores"]["test"]),
            ("test: alle agenten gelijk", final["baseline_all_agents"]["scores"]["test"]),
            ("test: buy & hold", final["buy_and_hold"]["test"])]
    for name, m in rows:
        lines.append(f"| {name} | {m['ret']:+.1%} | {m['sharpe']:+.2f} | {m['maxdd']:.1%} | {m['exposure']:.0%} |")
    lines += ["", "Leden:", ""]
    for m in champ["members"]:
        lines.append(f"- `{m['name']}` {m['params'] or ''} — {REGISTRY[m['name']].theory}")
    lines += ["", "## Oordeel", "",
              f"{final['n_trials']} varianten getest. Deflated Sharpe (validatie): {final['deflated_sharpe_val']:.1%}. "
              f"p-waarde op testdata: {final['test_pvalue']:.3f}.", ""]
    for k, label in CHECKS.items():
        if k in final["verdict"]:
            lines.append(f"- [{'x' if final['verdict'][k] else ' '}] {label}")
    lines += ["", "## Generaties", "", "| Gen | Getest | Beste train | Kampioen val | Kampioen |", "|---|---|---|---|---|"]
    for h in t.history:
        lines.append(f"| {h['generation']} | {h['evaluated_total']} | {h['best_train']:+.2f} | "
                     f"{h['champion_val']:+.2f} | {h['champion'][:80]} |")
    theories = pd.read_csv(t.out / "theories.csv")
    lines += ["", "## Alle theorieën (standaardparameters)", "",
              "| Agent | Categorie | Train Sharpe | Val Sharpe | Theorie |", "|---|---|---|---|---|"]
    for _, r in theories.iterrows():
        lines.append(f"| {r['agent']} | {r['category']} | {r['train_sharpe']:+.2f} | {r['val_sharpe']:+.2f} | {r['theory']} |")
    path.write_text("\n".join(lines) + "\n")
