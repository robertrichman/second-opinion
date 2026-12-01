---
name: second-opinion
description: Hand the current work to another company's model (OpenAI's Codex, Google's Gemini, or both at once) for a second opinion, then check what it says and act on it so the user doesn't have to. Use this whenever the user says "send to Codex", "send to Gemini", "send to both", "have Codex/Gemini review/check/test this", "ask Codex/Gemini", "get a second opinion from another model", "cross-check with GPT", or otherwise wants a non-Claude model to review, test or sanity-check code, a diff, a plan or a bug, even if they don't name a tool. Not for questions about Codex or Gemini as products, and not for Claude's own reviews when no other model is wanted.
---

# Second opinion (Codex, Gemini, or both)

The user wants a model from a different company to look at the work, because a model checking its own work tends to miss the same things twice. You do all the legwork: brief the other model, run it, check its findings, fix what's real, and report back briefly. The user should not have to copy, paste or babysit anything.

## 1. Pick the model and the mode

**Model:**

| The user says | Model |
|---|---|
| Codex, GPT, OpenAI | `codex` |
| Gemini, Google | `gemini` |
| both, all of them, cross-check | `both` (runs at the same time, one report each) |
| "second opinion" with no model named | `codex` |

**Mode:**

| The user wants | Mode | What the model may do |
|---|---|---|
| review, check, look over (the default) | `review` | Read-only review of the changes |
| test it, try it, does it work | `test` | Run commands and write inside the project (tests, builds); the brief tells it not to edit source |
| an opinion on a plan, a bug or an approach | `ask` | Read the project and answer, read-only |

For `review`, the default scope is the uncommitted changes. If the working tree is clean, point it at what this session built: `--commit <sha>` for one commit, or `--base <branch>` for a whole branch.

## 2. Write the brief

The other model sees the files, not this conversation, so the brief has to carry the context. Keep it short and concrete:

- **Goal:** what the change is meant to do, in a sentence or two.
- **What changed:** the files or areas.
- **Focus:** what you are least sure about (an edge case, a risky function, a recent fix).
- **How to run it** (test mode): the commands for tests, build or dev server.
- **Rules:** do not edit files. In test mode: you may run commands and create temporary or build files, but do not change source files.
- **Answer format:** numbered findings, each with file:line, what is wrong, why it matters and how to reproduce it, tagged `bug`, `risk` or `nit`. If there is nothing, say "No problems found". No praise and no summary of the code.

The script adds the review scope (and, for Gemini, the diff itself) to the brief, so you don't need to paste the diff.

## 3. Run it

Use the bundled script, `scripts/second-opinion.sh` in this skill's folder (the base directory Claude Code shows when this skill loads; below, `<skill-folder>`). Pass the brief on stdin with a quoted heredoc so nothing in it gets expanded:

```bash
<skill-folder>/scripts/second-opinion.sh codex review /path/to/project <<'BRIEF'
Goal: ...
BRIEF
```

Swap `codex` for `gemini` or `both`. Put `--base main` or `--commit <sha>` after the folder to change what a review covers.

A run usually takes 1 to 10 minutes. Run the command with Bash `run_in_background: true` and carry on with other work or end the turn; you will be notified when it finishes. If there is nothing else to do, a foreground run with a 600000 ms timeout is fine. Don't poll.

The script prints which model ran, its exit code, its report, where the full log is, and a warning if any project files changed during the run. With `both`, the two reports come one after the other.

## 4. Check before you act

The other model can be wrong, out of date, or missing context you have. For each finding, look at the actual code (and run the test if it's cheap) and sort it:

- **Real:** fix it if it is small and clearly within what the user asked for; otherwise list it for the user.
- **Not real:** drop it, with a one-line reason.
- **Judgment call** (a design choice, a tradeoff, a change in behaviour): don't decide for the user; bring it to them.

With `both`, compare the two reports first. A problem both models raised on their own is very likely real. One that only one model raised still gets checked the same way; it is not wrong just because the other missed it.

If the script warned that files changed, look at `git status` and the diff. Neither keep nor revert those changes silently: tell the user what changed and ask.

Re-run after your fixes only when the fixes were substantial.

## 5. Report back

A few lines, plain words, saying which model found what. For example:

> Codex and Gemini both reviewed the checkout change. Both caught a crash on an empty cart (fixed). Codex also caught a tax rounding bug (fixed). Gemini flagged slow loading of tax rates, which isn't a real problem here because they're cached. One for you: Gemini suggests splitting the checkout file in two. Want that?

Say so plainly if a model found nothing. Don't paste the full reports unless asked; mention that they are saved if the user wants them.

## When it can't run

- **"Codex is not signed in":** ask the user to run `codex login` in a terminal.
- **"Gemini is not signed in":** ask the user to run `agy` in a terminal, choose Google OAuth and sign in.
- **Usage or rate limit in the log:** tell the user which plan's limit was hit (ChatGPT for Codex, Google for Gemini), and offer to try again later or use the other model.
- **Review outside a git repository:** use `ask` mode and name the files in the brief.
- **Any other failure:** show the last lines of the log. Retry at most once. With `both`, one model failing doesn't stop you using the other's report.
