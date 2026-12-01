# Review pipeline: design notes

## Why
Reviewing a project with several AI models took a lot of copying, pasting and approving: zip it, send it to each reviewer agent in OpenBot, have the Chief of Staff agent merge the reports, bring the result into Claude, fix, and carry everything back for checking. The aim is to automate everything except the owner's decision on what to fix.

**Wanted outcomes:** bugs fixed, bloat reduced, a clean and clear architecture, simulated users, and security.

## Goals, non-goals, anti-goals
- **Goals:**
  - One command to take in a folder, a .zip or .plugin file, or a GitHub link.
  - Parallel reviews by several model families.
  - One merged report.
  - Claude's proposal of what to take or drop.
  - One approval, then fixes, then verification by the models that raised each problem.
- **Non-goals:**
  - A new app or dashboard.
  - Replacing OpenBot's agents.
  - Automatic merging or pushing.
- **Anti-goals (a failure even if it works):**
  - The pipeline asks for approval fix by fix.
  - Reviewers can change the real project.
  - Secrets leave the machine.
  - The pipeline adds rules where structure would do.

## Approaches considered
- **A. Direct command-line tools only:** Codex, Gemini, a separate Claude. Works today without OpenBot. No Grok without an API key.
- **B. T3 Code:** a window for watching agents. It doesn't merge or run a pipeline, so the copying would remain. Dropped.
- **C. OpenCode with OpenRouter:** reaches almost any model, paid per use, including models the owner's subscriptions already cover. Kept as a possible adapter for a model nothing else reaches.
- **D. Claude conducts, OpenBot runs the reviewers:** reuses the user's own tuned agents, including Grok and Cursor, through OpenBot's command-line tool.
- **Chosen: D, with A as the backup.** The script picks OpenBot when its agents are reachable and the direct tools otherwise.

## Structure over rules (the pipeline follows its own principle)
- **Reviewers only ever get a copy:** a snapshot zip, or an extracted copy per direct reviewer. They can't touch the real project, so they're also free to run code.
- **Secret-looking files are left out of every snapshot by name**, instead of asking reviewers not to read them.
- **Severity words are defined once**, in the shared frame, and every lens uses them.
- **The run folder records what happened** (`run.json`, one status per review, every brief sent). The current state can be read, not guessed.
- **Changes reach verifiers as a diff inside their snapshot** (`REVIEW-FIX.diff`), not as a description.
- **Agent names, time limits and folders live in `reviewers.json`**, not in the code.
- **One approval covers a whole round of fixes.**

## Calls made by the builder (Claude)
- Runs live in `~/ReviewRuns/`. Snapshots for OpenBot agents go to `~/OpenBot/Shared/review-runs/`.
- Each OpenBot agent takes its lenses one after another, starting a new chat for each, so earlier reviews don't color later ones. Agents run in parallel with each other.
- **Direct Codex and Gemini run in their own throwaway copies**, in Codex's workspace-write sandbox and agy's auto mode. That lets them reproduce bugs. The separate Claude can only read and search, because Claude Code has no built-in sandbox for commands.
- **Merging and checking are done by Claude**, not by a script, because deduplicating findings across models needs judgment.
- **The approval happens in chat.** A checklist page is a possible later step.

## Left for later
- Grok without OpenBot (an xAI or OpenRouter key through OpenCode).
- An approval page with checkboxes, for approving from the phone.
- Live user simulations in a browser for apps with a screen.
- Running security scanners (secret and dependency scanners) alongside the security lens.
