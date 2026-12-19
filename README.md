# Arknights Auto Daily

Does your Arknights (Global/EN) dailies on a PC emulator: farming, Annihilation, recruitment, base shifts, rewards and an operator planner.
Set a time and it runs by itself every day. It can even wake the PC for it and put it back to sleep afterwards.
It's a **desktop app** for Windows, and the same panel also works from your phone's browser.
The game automation is [MAA (MaaAssistantArknights)](https://github.com/MaaAssistantArknights/MaaAssistantArknights);
this project adds the app, emulator auto-start, a planner, a base rotation tool and more. Everything runs on your PC.

**[Download the latest version](https://github.com/Yuuminator/Arknights-auto/releases/latest)** · [How to install](#quick-start)

![Home: today's progress, farming, daily auto-farm and recent jobs](docs/screenshots/home.webp)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/base.webp" alt="Base rotation grid with the 'What will happen' list"><br><sub><b>Base</b>: shift grid, in-game formations, drones, auto-rotate, sleep between shifts</sub></td>
    <td width="50%"><img src="docs/screenshots/picker.webp" alt="Operator picker with room, effect, rarity and class filters"><br><sub><b>Operator picker</b>: best for the room first, filters, drag & drop in the grid</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/recruitment.webp" alt="Recruitment with tag results"><br><sub><b>Recruitment</b>: 5★ tags when possible, Top Operator left for you</sub></td>
    <td><img src="docs/screenshots/planner.webp" alt="Operator planner with stages and materials"><br><sub><b>Planner</b>: materials, best stages, farm until done</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/screenshots/home-light.webp" alt="Light mode"><br><sub><b>Light mode</b>, and a random wallpaper every time you open the app</sub></td>
  </tr>
</table>

> **Ban risk:** Yostar's Terms of Service forbid third-party automation, so no tool can promise you won't be banned.
> The app only reads the emulator screen and taps through ADB. It doesn't modify the game, its memory, or its network traffic.
> This project never spends Originite Prime, and only uses Sanity Potions if you turn that on. Use at your own risk.

## Quick start

**You need:**
- Windows 10 or 11 (64-bit) and about 2 GB of free space
- An emulator: **MuMu Player 12**, **LDPlayer 9** or **BlueStacks 5**. MuMu is the one that's been tested the most.
- **Arknights (Global/EN)** installed in the emulator and logged in once
- The emulator's resolution set to **1920×1080** (MAA needs that on Global)

**Install (setup file, easiest):**
1. Open the [latest release](https://github.com/Yuuminator/Arknights-auto/releases/latest) and download `Arknights-Auto-Daily-Setup-<version>.exe`.
2. Double-click it. If Windows SmartScreen says it "protected your PC", click **More info → Run anyway**.
3. Pick a folder on a drive with about 2 GB free. A window then shows MAA, Python and game data downloading (5-15 minutes).
4. The app opens. Its **Setup check** shows a green tick for each thing that's ready, and how to fix anything that isn't.

It adds a Start menu shortcut (and a Desktop one if you tick it), and an uninstaller in *Windows Settings → Apps*.

**Install (ZIP):**
1. On GitHub, click **Code → Download ZIP**.
2. Unzip it somewhere with space, for example `D:\Arknights Auto Daily`.
3. Double-click **`Install.bat`**.
   - It downloads MAA, a private copy of Python and the data it needs, all into that folder.
   - It asks one question: add a Desktop shortcut?
   - If Windows asks to install the *Microsoft Visual C++ runtime*, click **Yes**. MAA needs it.
   - If Windows SmartScreen says it "protected your PC", click **More info → Run anyway**.
4. The app opens with the same **Setup check**.
5. To get updates, put `Yuuminator/Arknights-auto` in *Settings → Updates* (the setup file does this for you).

**First things to set up:**
1. **Auto-farm** (Home): pick a stage and a time, then turn it on. See [Auto-farm](#auto-farm-every-day-by-itself).
2. **Base** (optional): fill in your shifts, then turn on auto-rotate. See [Base rotation](#base-rotation-base-page).
3. **Scan** (Planner): MAA reads your depot and operators, so the planner and the operator picker know what you own.

**Every day after that:** open **Arknights Auto Daily** (the Desktop shortcut, or `Arknights Auto Daily.exe` in the folder).
- **Background server:** the app starts a small local server in the background.
- **Minimizing** hides the window in the tray (next to the clock). Click the icon to bring it back.
- **Closing the window:** the server keeps running, so auto-farm, base shifts and phone access keep working.
- **Stopping it:** use *Settings → Stop server*.
- **Browser instead:** `Start.bat` opens the same panel in your browser.

**Updating:** *Settings → Updates → Update*. The app then shows what's new.
- **Kept:** your settings, plans, scans and logs.
- **MAA itself:** every 12 hours the app looks for a new stable MAA version. If there is one, it asks *Update MAA* or *Not now*. It never installs one without asking. Game updates sometimes need a newer MAA.
- **Channel:** *Stable* is for everyone. *Testing* gets new features first and may have bugs.
- **Without the button:** download the newest setup file or ZIP and install it over the old folder.

**Other emulators:** if yours isn't auto-detected, open `config\emulator.toml`, set `type = "manual"` and the emulator's ADB `address`,
and start the emulator yourself before using the app.

## The app

The left sidebar has five pages; on a phone it's a bottom bar. Light and dark mode are in the sidebar and in Settings.
Each time you open the app, one of the wallpapers in `app/public/wallpapers/` is picked at random. Settings can turn it off, dim it, or skip to the next one.

| Page | What it does |
|---|---|
| **Home** | **Today** bar (dailies, sanity, Annihilation this week, base shift), **Farm** (stage, presets, this week's event stages, runs, Sanity Potions, and *Also do*: Annihilation, credit store, rewards), **Auto-farm**, current job + Stop, Quick actions, Recent jobs, Command box, live log. |
| **Recruitment** | Recruit N times, optionally with **Expedited Plans** (on by default). Shows the tags of every slot and what was picked. |
| **Base** | Shift grid, in-game formations, drones, Rest Ops, Fiammetta, auto-rotate, sleep between shifts, and a "What will happen" list for the picked shift. |
| **Planner** | Pick an operator and a goal, get the materials, best stages and sanity, then farm it. |
| **Settings** | Theme, wallpapers (built-in, or official ones from the Arknights fan kit), updates, phone PIN, sleep after a wake-up, background server, the MAA / ADD-ON feature list. |

### Auto-farm (every day, by itself)
Pick a stage and a time on the **Auto-farm** card and turn it on. Each day it then does this, in order:
1. **Recruitment**, 3 by default (what the daily mission wants). Expedited Plans are optional.
2. **Annihilation**, if ticked: only the runs still missing this week. It uses the game's auto-deploy, so clear the current map with 400 kills yourself once.
3. **Your stage**, until sanity runs out. If *Use Sanity Potions* is ticked, it then uses exactly that many.
4. **Credit store**, then **daily & weekly rewards** and mail.

- **If the PC was off** at that time, it runs when the app starts later that day.
- **Close MuMu afterwards** closes the emulator when an automatic run is done. It never does that after jobs you start yourself.
- **Sleep until then** wakes the PC for the run. See [Sleep and wake-up](#sleep-and-wake-up).

### Annihilation
The Today bar counts the Annihilation runs done through this app this week (5 full clears = 1800 Orundum). **Do all** runs the ones that are left, at 25 sanity each.

### Sanity
- **Where the number comes from:** MAA reads your real sanity every time it farms, and the app reads it from the main menu when other jobs open the game. In between it adds 1 every 6 minutes (the game's regen rate).
- **Warnings:** if the stage and the ticked extras need more than you have, the Farm card says by how much. It also offers a one-click *Use up to N potions*.

### Recruitment rules (MAA's Recruit task)
- **5★:** if a tag combination guarantees a 5★, it's picked. Otherwise the best combination is picked. The timer is set to 9:00.
- **Top Operator (6★):** MAA **leaves that slot alone**, so you can pick it yourself. The log and the Recruitment page show a warning, also when auto-farm did the recruiting.
- **Robot:** the slot is left alone too.
- **Finished recruits:** they're collected first.
- **With Expedited Plans:** once every slot is busy, it finishes one instantly and starts the next, until it has done the number you set.

## What's MAA and what's ours

| Feature | Source |
|---|---|
| Open the game, farm stages, Annihilation, credit store, friend visits, mission rewards, recruitment, close the game | **MAA** |
| Base: Fiammetta swap, drones on a chosen factory/trading post, Originium Shard restock, placing operators in rooms without formations | **MAA** (Infrast task, custom plan) |
| Depot and operator scan | **MAA** (Depot and OperBox tasks) |
| List of open event stages | **MAA** (activity feed) |
| Start the emulator itself (MuMu 12, LDPlayer 9, BlueStacks 5); MAA can't do this | **ADD-ON**, `addons/emulator/` |
| Desktop app, panel for PC and phone, job queue, live log, PIN login, command box, update button | **ADD-ON**, `app/`, `server/` |
| Daily auto-farm schedule, Today bar, reading sanity from the main menu | **ADD-ON**, `server/` |
| Base rotation grid, in-game formation tapper, Rest Ops button, auto-rotate | **ADD-ON**, `addons/base/` |
| Waking the PC and putting it back to sleep | **ADD-ON**, `addons/base/` |
| Stopping MuMu's ads over the game | **ADD-ON**, `addons/emulator/` |
| Recruitment report and Top Operator warning, sanity estimate | **ADD-ON**, `server/` |
| Operator planner | **ADD-ON**, `addons/planner/` |
| One-click installer, Setup check, daily scheduler | **ADD-ON**, `Install.bat`, `setup.ps1`, `run-daily.ps1` |

In the app, every card has a blue **MAA** or orange **ADD-ON** badge; *Settings* lists them all.

## Phone access

<img src="docs/screenshots/phone.webp" alt="The Home page on a phone" width="240" align="right">

- **On the PC:** set a PIN in *Settings → Phone access*. It's stored only as a hash in `config/server.toml`.
- **On the phone:** connect to the same Wi-Fi and open the address shown there, for example `http://192.168.x.x:8000`.
- **Firewall:** the first time the server starts, Windows Firewall asks whether to allow Python. Allow it on **Private** networks.
- **Tip:** "Add to Home Screen" on the phone makes it open like an app.

<br clear="right">

## Base rotation (Base page)

A shift grid like the community rotation sheets: rooms as columns, shifts as rows.
- **Fill it in:** click a slot and pick an operator. The picker has search, room-skill and effect filters, and shows base skills on hover.
  - **⧉** copies the row (or one room) from the shift above.
  - **FIAMMETTA** sets her morale-swap target for each shift.
  - **Edit rooms** sets your rooms, slots, products, number of shifts and how long each one lasts.
- **In-game formations (recommended):** save each shift as Formation 1/2/3 in the game (Overview → Edit), then turn this on.
  - **Switching:** for each room, the app taps that shift's formation, which is much faster than placing operators one by one.
  - **Already right:** a room that's already on the right formation is left alone. One that drifted gets fixed.
  - **Confirm popup:** it answers "Confirm the shift?" when an operator is moved from another room.
  - **Look first:** *Check (look only)* shows what it would tap.
- **Drones:** pick the factory or trading post they go to. Factories making **Originium Shards** are restocked to max first, then the drones are used.
- **Rest Ops:** after the shift, it taps the game's Rest Ops button to fill the dorms.
- **Auto-rotate:** the next shift runs when the current one's time is up. Windows is kept awake while it's on, unless *Sleep between shifts* is on too.
- **If a shift fails** (for example because the emulator froze), the app restarts the emulator and tries again, then after 15 min, 30 min and every hour.
- **Mark as done:** use it if you changed shifts in the game yourself.
- **Empty rooms:** a room left empty in a shift is skipped, so MAA never rearranges it with its own picks.

## Sleep and wake-up

Auto-farm (*Sleep until then*) and base shifts (*Sleep between shifts*) can let the PC sleep in between.
- **Waking up:** Windows wakes the PC about 2 minutes before the run. It works from **sleep**, not when the PC is shut down.
- **Going back to sleep:** only if the app woke the PC and nobody has used it since. A 60-second countdown with a Cancel button comes first.
  To sleep even if someone touched the mouse, turn on *Settings → Always go back to sleep*.
- **Windows setting it needs:** Control Panel → Power Options → Change plan settings → Advanced → Sleep → **Allow wake timers: Enable**
  (not "Important only"). The app warns you if it's off.

## Operator planner (Planner page)

1. **Scan with MAA:** MAA opens your Depot and Operator screens and reads them (read only).
2. **Pick an operator** and set *Now* and *Goal*: elite, level, skill level, masteries and modules.
3. **Plan** shows the sanity total, stages to farm with estimated runs, what to craft, items that can't be farmed, and the full material list.
4. **Farm** (one stage) or **Farm all of it**:
   - **Re-check first:** MAA scans your depot again and the app re-plans.
   - **Then farm:** only what's **still missing**. Press it again each day.

Materials use your depot first. Crafting is used when it's cheaper in sanity than farming. Stages come from Penguin Statistics (Global).

## Sanity Potions and Originite Prime

- **Sanity Potions:** off by default. One shared setting (Farm card, Planner) sets how many a job you start yourself may use.
  Auto-farm has its own box and ignores the shared one: if it isn't ticked, auto-farm uses none.
  The scheduled daily routine (`config/maa/tasks/daily.toml`) keeps `medicine = 0`.
- **Originite Prime is never used.** It isn't a setting: every farm job is built with `stone = 0`, and a test checks that.

## If something goes wrong

- **The emulator isn't found or MAA can't connect:** look at the **Setup check** (*Settings → Show setup check*). The resolution must be 1920×1080.
- **MuMu freezes or doesn't start:** the app closes it and starts it again by itself, up to 3 times.
- **MuMu shows ads over the game:** at the start of each job, the app turns off "Display over other apps" for MuMu's store inside the emulator, which is what draws them. If an ad still shows up, it taps the ✕.
- **The PC didn't wake up:** check *Allow wake timers* (see [Sleep and wake-up](#sleep-and-wake-up)). The live log says when the next wake-up is set and whether Windows missed one.
- **A job failed:** *Recent* on Home says why in plain words, with the technical text under "details". The full log is `logs\panel.log`.

## Without the app

Run the daily routine once, or every day at 10:00 (with a random 0–30 minute delay):
```powershell
.\run-daily.ps1
```
```powershell
.\register-tasks.ps1 -Time 10:00
```
`.\register-tasks.ps1 -Remove` removes the schedule. Logs are in `logs\`; `logs\panel.log` has the app's own messages.

## Updates (for whoever publishes this repo)

- **The version** is the `VERSION` file in the root.
- **Publishing:** to release an update, raise `VERSION` (e.g. `2.4.0` → `2.4.1`), add its notes to `CHANGELOG.json` (the app's *What's new*) and push to the `main` branch.
- **Channels:** *Stable* reads the `main` branch, *Testing* reads `dev`. Testing versions look like `2.4.1-dev.20`.
- **Release page:** build the setup file (see below) and attach it to a GitHub release, for people installing for the first time.
- **On each PC:** the app compares its `VERSION` with GitHub's.
  - **Update:** downloads the repo (or `git pull` in a git clone) and replaces the code.
  - **Kept:** `config/*.toml`, `data/`, `logs/`, `tools/` and `.venv/`.
  - **Restart:** the server restarts itself.
- **The repository:** the setup file and a git clone already know it. After a ZIP install, set it once in *Settings → Updates* (`owner/name`).

## Building the app (developers)

The interface is **Svelte 5 + Vite** in `app/`, built into `server/web/`, which the Python server serves to the desktop window, browsers and phones.
The desktop window is **Tauri 2** (`app/src-tauri/`, Rust). It starts the server if needed and shows the panel.
Both build results are committed (`server/web/`, `Arknights Auto Daily.exe`), so users never need Node or Rust.

Toolchains live inside the folder too (`tools\rust`, `tools\npm-cache`; see `env.ps1`). You also need Node.js and the
Visual Studio C++ Build Tools. Then, in PowerShell:
```powershell
. .\env.ps1; cd app; npm install
```
```powershell
npm run build
```
```powershell
npx tauri build --no-bundle; Copy-Item src-tauri\target\release\arknights-auto-daily.exe "..\Arknights Auto Daily.exe"
```
`npm run dev` serves the interface with hot reload at <http://localhost:5173>, using the running panel's API.

Tests: `.venv\Scripts\python.exe -m pytest`.

**Setup file for other PCs:** `.\build-installer.ps1` builds `dist\Arknights-Auto-Daily-Setup-<VERSION>.exe` (~16 MB) with
Inno Setup (portable copy in `tools\innosetup`). It packs the app's files as they are in the folder, minus anything git ignores,
so your settings, PIN, plans and logs are never in it. The setup runs `setup.ps1` to download the rest on the other PC.

## Folder layout

```
Arknights Auto Daily.exe   the desktop app (built from app/src-tauri)
Install.bat  Start.bat     installer / browser version
build-installer.ps1  installer/   builds the setup file for other PCs (Inno Setup)
setup.ps1  env.ps1  start-server.ps1  run-daily.ps1  register-tasks.ps1  VERSION
app/                 [ADD-ON] the interface (Svelte) + desktop shell (Tauri)
server/              [ADD-ON] local server (FastAPI): API, job queue, updater; web/ = built interface
server/maa/          wrappers that build and run MAA tasks
addons/emulator/     [ADD-ON] emulator launcher, ad blocking
addons/base/         [ADD-ON] base rotation, in-game formations, auto-rotate, sleep and wake-up
addons/planner/      [ADD-ON] operator planner
config/maa/          [MAA] task files, profile template, Rest Ops pipeline
docs/screenshots/    the pictures in this README
CHANGELOG.json       release notes, shown in the app as "What's new"
tests/               python -m pytest
tools/ .venv/ data/ logs/   downloaded or generated, not committed
```
