# Arknights Auto Daily: notes for Claude

A desktop app that runs Arknights **Global/EN** dailies through **MAA (maa-cli)** on **MuMu Player 12**.

## Two machines
- **Gaming PC:** runs the bot. It has MuMu, the game, the panel server, Windows wake timers, and the user's private `config/*.toml` and `data/`. Its project folder is `D:\Arknights - auto daily`.
- **Laptop:** for editing code only. There is no MuMu and no game there, so nothing can be tested in-game. Run the tests instead.
- **Moving work between them:** at the start of a session, `git pull`. Before stopping, commit and push, but **only when the user asks**.
- **Getting laptop changes onto the PC:** the user pulls on the PC, or uses the app's Update button, then restarts the app.

## Branches
- **`main` = stable.** Everyone's Update button (the user's friend too) reads `VERSION` from `main` and installs `main`. Only release-ready work goes there.
- **`dev` = testing.** Experiments and new features go on `dev`. Nobody's app updates from it.
- **Releasing:** when `dev` works, merge it into `main`, bump `VERSION`, tag `vX.Y.Z`, push, run `.\build-installer.ps1`. Only when the user asks.
- **The gaming PC runs whatever branch is checked out** in `D:\Arknights - auto daily` (after a panel restart). Work on `dev` changes the user's own bot too; switch back with `git switch main` for a stable bot. Don't use the in-app Update button while on `dev` (it pulls `main`).

## Rules from the user
- **Never let MAA rearrange the base.** Don't use MAA's Infrast task in its default mode (mode 0), which swaps in MAA's own picks. Base changes use the user's own plan: custom mode 10000 plus our formation tapper. Ask before enabling any MAA task that changes the account beyond what the user asked for.
- **Base shifts use in-game formations.** Shifts are numbered 1, 2, 3 (shift 1 = Formation 1). Each shift has its own length (`shift_hours`).
  - `addons/base/formations.py` goes Overview → Control Center Edit → › through 12 rooms. It taps ⇄ only where the room changes, then confirms the "Confirm the shift?" popup.
  - Office, Workshop, Training Room and Fiammetta stay with MAA. Dorms use Rest Ops.
  - Never tap a blue ⇄ just to "look". Use the look-only check job.
- **Everything on D: (gaming PC).** Its C: is nearly full. Every tool, cache and toolchain lives under the project folder. `env.ps1` sets this for uv/Python, Rust, npm and MAA. No winget or global installers that write to C: without asking.
- **Ask before outward-facing or destructive actions.** Commit and push only when asked.
- **Admin commands:** never run them yourself; tell the user what to run in an admin terminal.
- **The user writes casually, with typos.** Answer in plain language and keep it short.

## Layout
- **`server/`:** FastAPI panel.
  - `app.py` holds the endpoints.
  - `maa/runner.py` is the job queue. It runs maa-cli, parses its output, and handles the stuck-job watchdog, freeze detection and the retry with a MuMu restart.
  - `maa/tasks.py` builds MAA task lists.
- **`addons/`:** our own features, as opposed to MAA's.
  - `emulator/`: MuMu start/stop and ADB.
  - `base/`: base plan, formation tapper, auto-rotate, and `sleeper.py` (sleep between shifts plus the wake task).
  - `planner/`: operator material planner.
- **UI:** Svelte 5 + Vite in `app/src`. `npm run build` (in `app/`) writes it to `server/web/`, which is committed. **Rebuild after every UI edit.**
- **Desktop shell:** Tauri 2 in `app/src-tauri`, built with `npx tauri build --no-bundle`. The exe is copied to the root as `Arknights Auto Daily.exe`, which is committed so users need no Node or Rust.
- **`VERSION`:** drives the in-app Update button. Bump it for a release. On `dev` it's a testing number like `2.4.1-dev.1`.
- **`CHANGELOG.json`:** plain-English notes per version, newest first. The app shows them once after an update ("What's new"). Add the notes for every new version; a test fails if the current version has none.
- **Setup file for friends:** `.\build-installer.ps1` → `dist\Arknights-Auto-Daily-Setup-<VERSION>.exe` (Inno Setup, portable in `tools\innosetup`; script in `installer/`). It packs only files git doesn't ignore, then runs `setup.ps1` on the other PC.
- **Tests:** `pytest`, in `tests/`. Run them after changes. Windows calls (sleep, scheduled tasks) are faked in tests.
- **Not in git:** `tools/`, `.venv/`, `data/`, `logs/` and `config/*.toml`. `setup.ps1` downloads the tools on a fresh clone.

## Useful facts
- **MAA:** maa-cli 0.7.8 with MaaCore 6.23.5 (the game's 2026-12-17 multi-run list needs 6.23.5 or newer).
  - New MaaCore versions: `server/maa/core_update.py` checks every 12 h and the app asks first. Never install one without the user's yes.
  - Its data is under `tools/maa-data` and is refreshed with `maa hot-update` before every job.
  - Recruitment tags come from MAA's `global/YoStarEN` recruitment data.
- **Emulator:** MuMu runs at 1920×1080, ADB address `127.0.0.1:16384`. The formation tapper's positions are for 1920×1080 and get scaled.
- **Logs:** `logs/panel.log` is the panel log; `logs/panel-<job>-*.log` holds raw MAA output.
- **Sleep between shifts:**
  - Windows wakes the PC 2 min before a due shift using the scheduled task "Arknights Auto Daily - wake for base shift".
  - After the shift, the PC goes back to sleep only if the app woke it and nobody touched it.
  - Input right at the wake is ignored, because Windows counts the wake itself as input.
