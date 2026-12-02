// Plain-language versions of the errors jobs can end with. The original text stays available
// as "details" (it's what's useful for fixing things), but people see a sentence they can act on.
const RULES = [
  [/INJECT_EVENTS/i, "The game didn't accept taps for a moment (it had just started). Try again."],
  [/did not finish booting|didn't start.*emulator|emulator didn't start/i, "MuMu took too long to start. Try again, or start MuMu yourself first."],
  [/ADB failed|adb.*(not found|offline|unauthorized)|device .* not found/i, "Couldn't talk to the emulator. Is MuMu running?"],
  [/can't take screenshots|ScreencapFailed/i, "The emulator stopped responding (no screenshots). It was restarted or will be next time."],
  [/disconnected/i, "The emulator disconnected in the middle of the job."],
  [/game didn't open|StartUp failed/i, "Arknights didn't open. Check that the game is installed and logged in."],
  [/Another MAA run is already going/i, "Another MAA run was still going. Wait for it to finish, or stop it, then try again."],
  [/MAA exited with code/i, "MAA stopped with an error."],
  [/^Fight failed/i, "Couldn't farm that stage (not supported by MAA yet, or not unlocked)."],
  [/^Award failed/i, "Claiming the rewards failed."],
  [/^Mall failed/i, "The credit store step failed."],
  [/^Recruit failed/i, "Recruitment failed."],
  [/No module named|ModuleNotFoundError/i, "A part of the app is missing. Restart the app; it installs missing parts by itself."],
];

const TECHNICAL = /(Exception|Traceback|java\.|\bat [\w.$]+\(|Error:|errno|\{".*":)/;

/** { text, detail }: text = what to show; detail = the original, or "" if it's already plain. */
export function friendly(msg) {
  const m = String(msg || "").trim();
  if (!m) return { text: "", detail: "" };
  for (const [re, text] of RULES) if (re.test(m)) return { text, detail: m === text ? "" : m };
  if (m.length > 140 || TECHNICAL.test(m)) {
    const first = m.split(/(?<=[.!?])\s|\n/)[0].replace(/:$/, "");
    return { text: first.length <= 120 ? first : "Something went wrong.", detail: m };
  }
  return { text: m, detail: "" };
}
