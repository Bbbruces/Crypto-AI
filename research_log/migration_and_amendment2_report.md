# Migration and Amendment 2 report (30-11-2026)

## Verdict: **PASS WITH CONDITIONS**

| Phase | Result |
|---|---|
| 0. Environment | Established: Claude Code **cloud** container (details in §1) |
| 1. Backup | **Verified**. A restore test reproduced all 276 working-tree files and all 32,624 data-cache files byte-identically |
| 2. GitHub | **Fixed and verified by real pushes**: `a559fda` (new branch), then `89285ce` |
| 3. Amendment 2 | R1–R9 implemented, append-only, registered |
| 4. Tests and validation | **555 passed** (532 previous + 23 new). Rule R type-I upper bound ≤ 0.0453; real-structure size ≤ 0.0317; production parity 3,600/3,600 |
| 5. Anchoring | Commit `89285ce` pushed. A fresh GitHub clone matches all 27 pinned hashes; the protocol tests pass there (40/40) |
| 6. Migration | **Prepared, not complete.** It needs your actions on the laptop (§12). Not yet verified locally |

**The conditions:**
1. The migration is complete only after you run §12 on the laptop and the local test run passes.
2. Two local-only archives (`data_cache`, 110 MB; `runs/` + `dashboard/`, 41 MB) could **not** be uploaded to Drive from this session. Each connector call is capped at about 3.1 MB of files. They still exist only inside this cloud container (§2, §13).

## 1. Initial cloud environment

| Item | Value |
|---|---|
| Where | Claude Code **cloud** session (container, not your laptop); Claude Code 2.1.332; session `session_01BAaJsuJjmLKpsanjJWaxh4` |
| OS | Ubuntu 24.04.5 LTS (Linux 6.18) |
| Working directory | `/home/user/Crypto-AI` |
| Tools | git 2.43.0; Python 3.13.18; numpy 2.5.3; pandas 3.0.5; pytest 9.1.1; gh 2.89.0 |
| Branch | `claude/crypto-trading-ai-agents-gk3rel`; start HEAD `a559fda` |
| Remote | `origin https://github.com/Bbbruces/Crypto-AI` |
| GitHub auth | git uses HTTPS through the session's agent proxy, which injects the credentials of the Claude GitHub connection; no credential helper or token is stored in git config. `gh auth status`: the `GH_TOKEN` in the container is **invalid**. It is not used by git |
| Teleport | `claude --teleport [session]` is present in this CLI version; documented in the official cloud docs (§12) |

**Cloud vs laptop.** Every command in this report ran **in the cloud container**. None of the
installations here (git, Python, packages, data) exist on your laptop. §12 lists what you must run
locally.

## 2. Backups

| Location | Content |
|---|---|
| `backup/20261130-pre-amendment2/` (container; gitignored) | Complete pre-edit state |
| Same, copied to the session scratchpad | Second container copy |
| `backup/20261130-post-amendment2/` | Bundle of the anchored commit |
| `backup/parts-20261130/` | The two large archives in 9 MB parts with `PARTS_SHA256SUMS` (the parts recombine to the exact hashes) |
| **Google Drive** folder `crypto-ai-migration-20261130` ([link](https://drive.google.com/drive/folders/1s8nxiJXNf1LC0ATPZVTvAD8v7iniNNgX)) | Both bundles and the pre-amendment work-tree archive (sizes verified) |
| GitHub | `origin/claude/crypto-trading-ai-agents-gk3rel` = full committed history including Amendment 2 |
| Earlier bundle (not touched) | `crypto-ai-20261130-a559fda.bundle` in the scratchpad; your earlier Drive upload |

**Archive SHA-256:**

| Archive | SHA-256 | On Drive |
|---|---|---|
| `crypto-ai-20261130-a559fda-allrefs.bundle` (git history at `a559fda`) | `ddf42fcd8fd0c8affe787d8e018291fc957f58a5c22f4f90f47c35b9462dea6a` | **Yes** |
| `worktree-tracked-untracked.tar.gz` (all tracked + untracked files before editing: 276 files) | `bec479a33f018a2c4b844f5eec36cb70198d558f5d676b05fae827f34fc33573` | **Yes** |
| `crypto-ai-20261130-89285ce.bundle` (git history including Amendment 2) | `8515fcf4b1f1bf402ed7fa5d0beb736332c2b0b749d9a067c1bf98ca3fb2e9c2` | **Yes** |
| `local-ignored-state.tar.gz` (`runs/`, `dashboard/`, `forward/leaderboard.csv`, old bundles) | `858c1a2d8ec452827d4a23c26223c10bc885f9c50fa4a4ae4ac88ef947c04944` | **No (too large)** |
| `data_cache.tar.gz` (207 MB unpacked, 32,624 files; local market data) | `2f61feb132e860cfec9dc5b67adb0edd3a26cc4227ad459fb7eb8a53be63312c` | **No (too large)** |
| `uncommitted.diff` (the registry change before Amendment 2) | `aaa5564fd6ab3b536a2e9478ea7ed269ca9acefe5b4635c84002884c4c93b4b4` | – |
| `protocol-and-integrity-inventory.txt` (all protocol hashes, candidate/benchmark, forward count) | `077cd04ce6a9df6fafe5d41da6e6fabe25259c4e968b0d232777b317fddeb97c` | – |

**Not in any backup:** secrets. A scan for API keys, tokens, private keys and seed phrases over the work
tree and the full git history found none. There is no `.env` file.

## 3. GitHub authentication diagnosis

| Check | Result |
|---|---|
| Remote URL | `https://github.com/Bbbruces/Crypto-AI`, unchanged |
| Read (`git-upload-pack`) | HTTP 200. The repository was **empty**: `unborn HEAD → refs/heads/main`, no branches or commits |
| Write handshake (`git-receive-pack`, dry run) | **HTTP 200** (previously 403) |
| Real push 1 | `a559fda` → new branch; verified by a fresh clone (same commit, same tree `aed8c394…`, 65 commits) |
| Real push 2 | `a559fda..89285ce`; verified (§10) |
| Credential helper / git config | None stored; nothing was changed, deleted or printed |
| `gh` CLI | Its `GH_TOKEN` is invalid. That does not affect git, and `gh` is not needed |

## 4. Root cause of the earlier 403

- **Confirmed:** the 403 came from the write handshake (`git-receive-pack`) through the session's GitHub
  proxy, and that handshake now returns 200 with the same remote and the same git configuration.
- **Most likely cause:** missing or expired write authorization of the Claude GitHub connection, since
  restored (via claude.ai/connect-github or the GitHub App installation).
- **Not identifiable from inside the container:** which account action restored it. No log of the
  authorization change is visible here.
- **Also found:** at the time of the 403 the GitHub repository had **no commits at all**. The 65 local
  commits up to `a559fda` existed only in this container and in the earlier bundles. They are now on GitHub.

## 5. Amendment 2 summary

The full text is in `research_log/forward_protocol_ensemble_div10_amendment_2.md`. The v1 protocol,
Amendment 1, the v2 JSON and `forward_eval.py` are **unchanged**. The operative decision layer is the new
`crypto_ai/research/forward_eval_a2.py`, which imports the frozen Amendment-1 statistics.

| Requirement | Implementation |
|---|---|
| R1 | Interim z ≤ −2.326 is a reported **warning only**. The 25% hard stop (engine flag OR reconstruction) is the only binding harm stop. The Amendment-1 record is kept beside the operative one |
| R2 | Literal SHA-256 pins in `tests/test_forward_protocol_a2.py` (earlier artefacts, the pin file and the registry prefix); pin file `forward_amendment2/PINNED_SHA256.json` covering 27 artefacts; append-only registry line; pushed commit |
| R3 | Rule R: ACF(1) ≤ 0.30 → NW-auto z; > 0.30 → min(NW-auto, Andrews AR(1), weekly NW-auto); > 0.60 → not decidable. Applies at every formal look; boundaries unchanged |
| R4 | Operating characteristics labelled by source: historical synthetic (A1, unchanged), real-data bootstrap (A1 rules), expected under A2 (new). Nothing overwritten |
| R5 | Interim z-decisions need ≥ 15 trades and ≤ 5% missing bars; otherwise "continue (interim not informative)". The hard stop always applies |
| R6 | Final look not decidable → **INCONCLUSIVE**; no extension, re-test or reselection |
| R7 | Data freeze at look end + 7 days: interim 2027-06-06, look 1 2027-12-06, look 2 2028-12-05 (00:00 UTC). Hash-pinned manifest (`freeze_manifest`, `verify_freeze`); incomplete at the freeze → not decidable |
| R8 | Hard-stop semantics documented (4h closes, overshoot, permanent, OR trigger, a mismatch does not cancel); engine not modified |
| R9 | Disclosure: registration timing after the nominal START but before any candidate-feed bar; post-START perps data in `data_cache/velocity/*` was not used; the v1 power table is superseded |

## 6. Changed files

**Commit `89285ce`:** 40 files, +7,246 lines, 0 deletions.

| Type | Files |
|---|---|
| Modified | `research_log/experiments.jsonl` (+3 lines, append-only: v1, Amendment 1, Amendment 2) |
| Added: earlier protocol (byte-identical to the registered versions) | `forward_protocol_ensemble_div10.md/.json`, `…_amendment_1.md`, `…_v2.json`, `crypto_ai/research/forward_eval.py`, `tests/test_forward_protocol.py`, both audits, the final review, `research_log/forward_audit/` (9 files), `research_log/forward_review/` (12 files), `post_f1_strategy_roadmap.md` |
| Added: Amendment 2 | `…_amendment_2.md`, `…_v3.json`, `crypto_ai/research/forward_eval_a2.py`, `tests/test_forward_protocol_a2.py`, `research_log/forward_amendment2/` (validation script, results, log, `PINNED_SHA256.json`) |
| Deleted | none |

**This report's commit:** this report, `requirements-lock.txt` and `.gitattributes` (`* -text`).

**Not committed (local-only, gitignored):** `data_cache/`, `runs/`, `dashboard/`, `backup/` and the
bundles.

## 7. Test results

| Run | Result |
|---|---|
| Full suite, cloud working tree | **555 passed**, 0 failed (220 s) |
| `test_forward_protocol.py` (17) + `test_forward_protocol_a2.py` (23), fresh GitHub clone | **40 passed** |
| Full suite, fresh GitHub clone of `89285ce` **without `data_cache`** | **All 555 passed** (`pytest -x` exit 0). The tests do not need the local market-data cache |

The new tests cover:
- the hash pins and registry prefix;
- the candidate and benchmark, and unchanged boundaries;
- R1 warning-only, the hard stop being binding, R5 trade and missing-bar gates, futility;
- Rule R formulas, activation, minimum and out-of-range behaviour at both looks;
- the boundaries used in decisions, R6 inconclusive, hard-stop termination;
- the R7 freeze times, manifest rules and tamper detection;
- R8 semantics and the consistency mismatch;
- R4 labelling, R9 disclosure, and v3 JSON = code.

The existing suites cover extraction parity, trade counting, missing bars and the damage stop. All pass.

## 8. Statistical validation

Source: `research_log/forward_amendment2/a2_validation.py`, seed 20301130; `a2_validation_results.json`.

**Boundaries and correlation:**
- c₁ = 2.762638, c₂ = 1.823980, c₂ (look 1 not held) = 1.811911, total α = 0.035;
- identical to the registered v2 values;
- corr(Z₁, Z₂) = 0.703–0.710 (theory 0.707).

**Type-I error with Rule R** (40,000 AR(1) paths per cell; Wilson 95% CI):

| AR(1) | A1 | A2 | A2 95% CI |
|---|---|---|---|
| 0.0 | 0.0360 | 0.0360 | [0.0342, 0.0379] |
| 0.1 | 0.0372 | 0.0372 | [0.0354, 0.0391] |
| 0.3 | 0.0466 | 0.0433 | [0.0413, 0.0453] |
| 0.4 | 0.0502 | 0.0413 | [0.0394, 0.0433] |
| 0.5 | 0.0544 | 0.0423 | [0.0403, 0.0443] |
| 0.6 | 0.0660 | 0.0318 | [0.0301, 0.0335] |

- **The largest upper bound is 0.0453, below 0.05.** At AR 0.6, 43–45% of looks are not decidable,
  by design.
- **Production parity:** the module's `decide_look`, run per path on 3,600 paths, reproduces the
  independent vectorised decisions with **0 mismatches**.
- **Missing days** (implementation merge semantics, ≈ 5% of days): iid 0.0349, AR 0.3 0.0421 (upper bound
  0.0449).
- **Power cost of Rule R:** none at iid (SR 1: 0.346; SR 2: 0.842). Under dependence at SR 2: AR 0.3
  0.642 → 0.624, AR 0.4 0.579 → 0.531, AR 0.5 0.500 → 0.444.
- **Conditional power:** formula vs Monte Carlo agree to ≤ 0.0005.

**Real-data bootstrap** (development returns and fills resampled jointly; 20,000 paths; two H₀
constructions; hard stop on daily closes, so a lower bound):
- **Type-I error:** at most 0.0293 (upper bound 0.0317).
- **Under SR 1.0 with the A2 rules:**
  - interim not informative (< 15 trades) 16.5%;
  - harm warning 0.8–2.0%;
  - futility 13.4–14.3%;
  - success 23.0–23.2%, or 21.9–22.2% if futility is followed.
- **Under SR 2.0:** success 74.7–79.4%.
- **Finding:** a zero-edge strategy at this volatility reaches the 25% hard stop within two years on
  23–47% of paths. A hard stop is therefore not evidence of a negative edge. This is documented in R4.
- **Historical values** (Amendment-1 synthetic; review real-data bootstrap): kept and labelled
  (`forward_eval.SIM_DIAGNOSTICS`, `forward_eval_a2.OPERATING_CHARACTERISTICS`).

## 9. Candidate and benchmark integrity

| Check | Result |
|---|---|
| `verify_entry` | spec_unchanged and code_unchanged for both |
| Candidate hashes | code hash `c5aa5a7e…`, spec hash `8e02e51a…`; registered_at 2026-11-28 20:00 UTC |
| `forward/league.json` | md5 `0f7a0bf4…`, identical to HEAD; sha256 identical in the fresh GitHub clone |
| Protected paths | `git diff` is empty for `candidates/`, `forward/`, `crypto_ai/{core,strategies,agents,execution}`, `orchestrator.py`, `config.py`, `league.py` and `config/` |

## 10. Registry and commit

| Item | Value |
|---|---|
| Registry | `research_log/experiments.jsonl`, 104 lines, append-only |
| Pinned prefix | Lines 1–103, through the Amendment-1 line: sha256 `c06df186…a34ac`, pinned literally |
| New line | `forward-protocol-ensemble-div10-amendment-2-20261130` (recorded 2026-11-30T18:05:38Z, n_trials 0) |
| Pin file | `forward_amendment2/PINNED_SHA256.json`, sha256 `99c43fe65db4673fc3de6646848ee4115cb6e74c5d2acd42c6f0502d1c4ea216` (literal in the test and in the registry line) |
| Commit | `89285ce9fa345f5aeb98d6c9a06d02b75dfad1e5` on `claude/crypto-trading-ai-agents-gk3rel`; pushed |
| Remote check | `git ls-remote` shows the same hash |

**GitHub default branch.** Because the repository was empty, GitHub now uses this branch as its
default branch (`HEAD`). Nothing was committed to `main`, which does not exist on GitHub.

## 11. Forward observation count: **0**

- The candidate feed is `data_cache/binance/{spot,futures}/…/4h/*.zip`.
- Bars opening after START (2026-11-28 20:00 UTC): **0**. The newest bar opens 2026-11-28 20:00 UTC.
- No market data was fetched in this task.
- The forward test was not started.

## 12. Local migration (Windows PowerShell)

**Officially supported route: Teleport.** Source:
<https://code.claude.com/docs/en/claude-code-on-the-web>, section "Continue a cloud session in your terminal".

**Requirements:**
- run from a local clone of the same repository (not a fork);
- a clean git state;
- the session branch pushed (done);
- logged in to the **same claude.ai account** with a subscription login (`claude auth login`; an API key
  is not enough).

**What transfers:**
- the conversation, but compacted parts arrive only as the summary;
- the pushed branch.

**What does not transfer:** files outside git (`data_cache/`, `runs/`, `dashboard/`, `backup/`). The
documentation does **not** describe a cloud-to-local transfer *inside Claude Desktop*. On Windows, use the
Claude Code CLI in PowerShell; the Desktop app's Code tab can then open the same local folder.

### Step 1: install prerequisites (once)

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.13 -e
# Claude Code native installer (official):
irm https://claude.ai/install.ps1 | iex
# open a NEW PowerShell window, then:
git --version; python --version; claude --version
claude auth login            # same claude.ai account as the cloud session
```

### Step 2: clone and verify

```powershell
git config --global core.autocrlf false        # belt and braces; the repo's .gitattributes already forbids conversion
mkdir $HOME\code -Force; cd $HOME\code
git clone https://github.com/Bbbruces/Crypto-AI.git
cd Crypto-AI
git checkout claude/crypto-trading-ai-agents-gk3rel
git log -1 --oneline                         # expect the report commit on top of 89285ce
```

**Line endings matter.** The SHA-256 pins and the league's code and spec hashes (`verify_entry`) are
computed over LF files. Git for Windows converts to CRLF by default, which would make the frozen candidate
look "changed". The committed `.gitattributes` (`* -text`) forbids any conversion. The hash tests then
confirm a byte-exact checkout.

### Step 3: Python environment and tests

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-lock.txt
python -m pip install -e . --no-deps
python -m pytest -q tests/test_forward_protocol.py tests/test_forward_protocol_a2.py   # expect 40 passed
python -m pytest -q                                                                   # full suite
```

### Step 4: Teleport this conversation

The repository must be clean.

```powershell
claude --teleport session_01BAaJsuJjmLKpsanjJWaxh4
# or: claude --teleport     (interactive picker), or /teleport inside a running claude session
```

**Alternative if teleport is unavailable or fails:** `claude` in the clone, then tell it to read
`research_log/migration_and_amendment2_report.md`,
`research_log/forward_protocol_ensemble_div10_amendment_2.md` and
`research_log/post_f1_strategy_roadmap.md`. The full research history is in git and in
`research_log/experiments.jsonl`.

### Step 5: local-only data (optional, see §13)

Restore `data_cache/` and `runs/` from the archives once they reach the laptop:

```powershell
# verify first: Get-FileHash .\data_cache.tar.gz -Algorithm SHA256   (expect 2f61feb1…312c)
tar -xzf .\data_cache.tar.gz              # Windows 10/11 include tar; run inside the repo folder
tar -xzf .\local-ignored-state.tar.gz
```

### Step 6: confirm

Run the full test suite and `git status` (expect clean). Then tell the local session to re-check zero
forward observations:
- `data_cache/binance/spot/daily/klines/*/4h/` newest = `*-2026-11-28.zip`;
- last open 2026-11-28 20:00 UTC.

**Do not delete or close the cloud session.** It still holds the large archives (§13).

## 13. Remaining manual actions

1. **Run §12 on the laptop.** The migration counts as complete only after the local test run passes.
2. **Choose how to move the two large local-only archives:**
   - `data_cache.tar.gz`, 110 MB;
   - `local-ignored-state.tar.gz`, 41 MB.

   They could not go to Drive from this session (about 3.1 MB per call). Options:
   - (a) let me hand them to you through the Claude app's file download, if your client accepts files
     of that size;
   - (b) after teleporting, ask the local session to re-download the **historical, pre-START** Binance
     Vision files (public, checksummed; this needs your explicit approval, because re-fetching data is
     otherwise forbidden);
   - (c) do without them: the tests and the forward protocol do not need them; the forward evaluation
     fetches its own data at each freeze date.
3. **Optional:** revoke or ignore the invalid `GH_TOKEN` in the cloud environment settings. Git does not
   use it.
4. **Optional:** on GitHub, decide whether `claude/crypto-trading-ai-agents-gk3rel` should stay the
   default branch, or whether you want to create `main` from it. I have not done this.
5. **Before 2027-05-30:** nothing more is required by the protocol. The first evaluation is the interim at
   its data freeze, 2027-06-06.
