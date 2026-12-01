---
name: review-pipeline
description: Run a whole project (a folder, a .zip or .plugin file, or a GitHub link) past several AI models at once (OpenAI's Codex, Google's Gemini and a separate Claude through their own command-line tools, plus any OpenBot agents the user has set up), merge their reports into one, propose what to fix, fix after a single approval, and send the fixes back to be verified. Use this whenever the user says "run the review pipeline", "full review", "send this to all the models", "multi-model review", "review this zip/plugin/repo", "structure review", "poka-yoke review", "security review with the models", "simulate users", or otherwise wants several models to review, test or verify a project at once. For a quick second opinion on the current change from one or two models, the second-opinion skill is lighter.
---

# Review pipeline

Reviewing a project with several AI models by hand means a lot of copying: zip the project, send it to each model, merge the reports, check them, fix, and carry the fixes back for checking. This pipeline removes the copying. What the user gets: bugs fixed, bloat reduced, a clean clear architecture, simulated users, and security. Their one job is a single approval per round of fixes.

The script is `scripts/review.py` in this skill's folder (the base directory Claude Code shows when this skill loads). Run it with `python3`. Below, `$S` means that script's full path and `$RUN` the run folder that intake prints.

## 1. Take in the project

```bash
python3 $S intake <folder | file.zip | file.plugin | GitHub link> --name <short-name>
```

It creates `~/ReviewRuns/<name>-<time>/` and a snapshot of the code for the reviewers. Secret-looking files (`.env`, keys, credential files) are held back by name; if intake lists any, tell the user in one line. Where fixes will land depends on the source:

- **Folder:** in the folder itself. If it's a git repository, create a branch named `review-<date>` before the first fix and say so.
- **.zip or .plugin:** in the extracted copy at `$RUN/source`; package it at the end.
- **GitHub link:** in the clone at `$RUN/source`, on a new branch. Push or open a pull request only if the user asks.

## 2. Choose lenses and reviewers

**Lenses** are the review prompts in `lenses/`. Each reviewer runs each lens separately, so every review stays focused:

| Lens | Use it |
|---|---|
| `bugs` | always |
| `structure` | always. A mistake-proofing review: which rules could become structure, so they can't be broken |
| `security` | when asked, or offer it when the project handles accounts, private data, keys, payments, or lets an AI model act |
| `simulation` | when asked, or offer it for anything people use directly; it walks five kinds of people through the core tasks |
| `verify` | rounds after fixes (step 7) |

**Reviewers:** `--reviewers auto` (the default) uses the user's OpenBot agents when they've set some up and OpenBot can reach them, and otherwise the direct tools (Codex, Gemini, a separate Claude). `all` uses both sets; names such as `"Grok Dev,codex"` pick exactly those. To see who's reachable now: `python3 $S reviewers`.

Write `--context` (one to three sentences: what the project is for and who uses it) from the README and the conversation, and `--scope` (what changed or what to focus on; leave it out to review everything). Reviewers see the files, not this conversation, so the context is all they know about intent.

## 3. Run the first round

```bash
python3 $S run $RUN --lenses bugs,structure --context "..." --scope "..."
```

Run it with Bash `run_in_background: true` and tell the user it's running and roughly how long: 2 to 15 minutes with the direct tools, up to 45 with OpenBot agents. Don't poll; you'll be notified. While it runs you can do other work, such as reading the project yourself, which makes the checking in step 4 faster.

When it finishes, it prints any review that didn't come back:

- **needs-person:** an OpenBot agent is waiting for the user in OpenBot. Tell them which agent; the printed command fetches its answer afterwards.
- **timed-out:** the agent is still working; the printed command fetches the answer later.
- **failed:** show the reason in one line. Missing one reviewer doesn't stop the round.

## 4. Merge and check (your work)

Read `$RUN/round-N/ALL-REPORTS.md`. Write `$RUN/round-N/MERGED.md`: the verdict first, in plain words, then for each problem who found it, where it is, what goes wrong, and the fix.

- **One entry per distinct problem.** Merge duplicates across reviewers and lenses, and keep every reviewer's severity rating.
- **Weigh agreement by independence.** Two models from different companies finding the same problem on their own is strong evidence. A separate Claude reviewer is the same family as you. An agent that fell back to another company's model isn't independent of that model: read each report's MODEL line.
- **Check every finding yourself** against the code before proposing it: read the lines, and run it when that's cheap. Mark each one *real* (say how you confirmed it), *not real* (say why), or *judgment call*.
- **Propose one of three:** *Take* for real must-fix and should-fix problems within what the user wants. *Drop* for false alarms, pure taste, and anything already handled. *Your call* for changes in behaviour, removed features, and design tradeoffs. The structure lens's "remove the capability" move often lands here.
- **Rank structure findings** by how many rules they retire for how little cost.

## 5. Get one approval

Show the user a short numbered list in chat, not the whole merged report:

```
Take (I'll fix these):
1. <problem in a few words> (found by Codex, Gemini)
...
Drop:
6. <problem>: <why, one line>
Your call:
8. <problem>: <the options, and which you'd pick>
```

Ask once whether to go ahead. Their reply ("go", "go, but skip 2", "8: yes") approves every fix in the list. Save their reply word for word, with the final list, in `$RUN/round-N/DECISIONS.md`. Don't ask again fix by fix.

## 6. Fix

Make the approved fixes in the source. Prefer the structural fix (remove the capability, keep one source for each fact, make the state carry the truth) over adding a check or another instruction, because the aim is fewer rules, not more. Run the project's tests if it has any. Keep one line per fix: the ID, and what changed.

## 7. Verify

Write `$RUN/round-N/VERIFY-FINDINGS.md`: each fixed finding with its ID, title, where it was, what went wrong, and one line on what you changed. Then:

```bash
python3 $S run $RUN --lenses verify --findings $RUN/round-N/VERIFY-FINDINGS.md --reviewers "<the reviewers who raised them>"
```

The script snapshots the fixed code and adds `REVIEW-FIX.diff` (every change since round 1), so reviewers check the real changes. Then:

- **Not fixed or partly fixed:** fix it again. It's the same approved item, so no new approval is needed.
- **Regressions:** if one is small and plainly caused by your fix, fix it. Otherwise bring it to the user.

Stop after two verify rounds and report what's still open.

## 8. Report back

Write `$RUN/FINAL.md`: the verdict, what was fixed and who verified it, what was dropped and why, the user's decisions, what's still open, and for the structure lens roughly how many rules were retired. For a .zip or .plugin source, run `python3 $S package $RUN` and give the path. In chat, keep it to a few lines and the paths.

## Keep in mind

- **Reviewers only ever get copies.** Never point a reviewer at the live source folder. That separation is why the direct reviewers can run code safely.
- **Secrets stay home.** If you notice keys or passwords inside ordinary code files, tell the user before the first round, since the script only catches them by file name.
- **Ask for permission for outside actions.** Pushing, opening pull requests, publishing packages and sending reports anywhere need the user's word.
- **If OpenBot isn't set up or reachable,** say so in one line and carry on with the direct tools.

## Setup facts

- **Direct reviewers:** Codex needs the Codex CLI and `codex login`. Gemini needs Google's Antigravity CLI (`agy`, `brew install --cask antigravity-cli`) and a one-time sign-in by running `agy`. The separate Claude uses the `claude` CLI. Each runs on the user's own plan.
- The separate Claude reviewer uses the user's Claude subscription, unless the environment variable `REVIEW_ANTHROPIC_API_KEY` is set; then it runs on API credits. The user sets that themselves; never ask for or handle the key.
- **Settings:** defaults are in `reviewers.json` in this skill's folder. The user's own settings (OpenBot agent names, a reviewer host, time limits) go in `~/.config/second-opinion/review-pipeline.json`, which overrides the defaults and survives updates. Change settings there, not in the script.
- **OpenBot (optional):** agents are reachable only with **Local scripts** switched on (each agent's settings → Permissions) and OpenBot open, and only from the computer that runs them. If the settings name a `host`, every other Mac runs OpenBot's tool on the host over SSH and copies each snapshot there; that needs a one-time `scripts/connect-to-host.sh` on each other Mac, the host awake, and both on the same network. If SSH fails, the pipeline says so and uses the direct tools.
