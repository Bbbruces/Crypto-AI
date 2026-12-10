# SM1 runbook

## Production: Linux VPS (chosen 10 Dec 2026)
Fresh Ubuntu 24.04 server (e.g. Hetzner CX33 / CPX22, >= 4 GB RAM, >= 80 GB disk, EU location). As root:

```bash
curl -fsSL https://raw.githubusercontent.com/Bbbruces/Crypto-AI/sm1/data-foundation/deploy/sm1_vps_setup.sh | bash
```
It installs Python, clones this branch, runs the SM1 tests, creates the database and starts two
systemd units: `sm1-collect` (always on, restarts on failure, stops cleanly on SIGINT) and
`sm1-quality.timer` (daily report 06:00 UTC). Re-run it to update the code. Logs:
`journalctl -u sm1-collect -f`.

# Windows (development / smoke tests)

All commands are read-only towards Hyperliquid (public info endpoints, no keys, no orders).

## One-time setup: separate worktree
The main clone may hold uncommitted work on another branch, so SM1 runs from its own worktree:

```powershell
cd C:\Users\bruce\Crypto-AI-verified
git fetch origin sm1/data-foundation
git worktree add ..\Crypto-AI-sm1 sm1/data-foundation
cd ..\Crypto-AI-sm1
python -m crypto_ai.smart_money init-db
```
The database lives in `data_cache\smart_money\sm1.sqlite` inside that worktree (gitignored).

## Collect
```powershell
python -m crypto_ai.smart_money collect            # runs until Ctrl+C; restart resumes
python -m crypto_ai.smart_money collect --once     # every due job once (for Task Scheduler)
```
The first run downloads the leaderboard (~40 MB), screens candidates and backfills fills in
slices between position polls; expect the first hours to be backfill-heavy (rate limit
1,200 weight/min, the client uses 900). Keep the PC awake: sleep creates gaps, which are
reported, never filled.

To stop a running `collect`, press **Ctrl+Break** in its console window (Ctrl+C is not always
delivered on Windows). State is saved; the next start resumes.

## Inspect
```powershell
python -m crypto_ai.smart_money quality            # Markdown + JSON report + acceptance checks
python -m crypto_ai.smart_money rebuild-events     # rebuild position_events, print digest
python -m crypto_ai.smart_money verify-archive     # re-hash every archived response
```
Reports go to `data_cache\smart_money\reports\`.

## SM1 is done when
`quality` shows every acceptance check as pass after 14+ consecutive days of collection
(see sm1_plan.md, section "Acceptance criteria").
