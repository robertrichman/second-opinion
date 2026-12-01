# second-opinion

A model checking its own work tends to miss the same things twice. This Claude Code plugin hands your work to models from other companies, OpenAI's Codex and Google's Gemini, and then does the tedious part for you: Claude briefs them, runs them, checks every finding against the actual code, fixes what's real, and tells you in a few lines who found what.

It has two skills:

| Skill | For | What happens |
|---|---|---|
| **second-opinion** | A quick check of the change you're working on | Codex, Gemini or both review, test or answer a question about your project. Claude sorts their findings into real, not real and judgment calls, and fixes the small real ones. |
| **review-pipeline** | A full review of a whole project (a folder, a .zip, or a GitHub link) | Several reviewers run focused lenses in parallel (bugs, structure, security, simulated users). Claude merges and checks the reports, you approve the fixes once, Claude fixes, and the reviewers verify the fixes. |

You talk to Claude normally: "send this to Codex", "get a second opinion from both", "run the review pipeline on this repo", "security review with the models".

## Install

In Claude Code:

```
/plugin marketplace add robertrichman/second-opinion
/plugin install second-opinion@second-opinion
```

Then start a new session.

## What you need

- **macOS or Linux** with `python3`, `git` and `bash`.
- **Codex:** the [Codex CLI](https://github.com/openai/codex), signed in with `codex login`.
- **Gemini:** Google's Antigravity CLI (`brew install --cask antigravity-cli`), signed in once by running `agy`.
- You need at least one of the two. The review pipeline also uses a separate `claude` process as a third reviewer.

Every reviewer runs on **your own** plans (ChatGPT, Google, Claude), so a full review uses some of each. To bill the separate Claude reviewer to API credits instead of your subscription, set `REVIEW_ANTHROPIC_API_KEY` in your shell.

To see which reviewers your machine can reach:

```bash
python3 ~/.claude/plugins/cache/second-opinion/second-opinion/*/skills/review-pipeline/scripts/review.py reviewers
```

(or just ask Claude "which reviewers can you reach?").

## What the reviewers can and can't touch

- **Reviewers only ever get copies.** In the review pipeline, each reviewer works in a snapshot or a throwaway copy of your project, never the real folder. Codex and Gemini may run code inside their copy (Codex's sandbox, Gemini's auto mode); the separate Claude reviewer can only read.
- **second-opinion's review and ask modes are read-only.** Test mode lets the model run commands and write build or temporary files in your project, and the brief tells it not to edit source. The script warns if any project file changed during a run.
- **Secrets are held back by file name** (`.env`, keys, credential files) and never go into a snapshot. Keys pasted inside ordinary code files are not detected, so don't point it at a project with secrets in the code.
- **Nothing is pushed, published or sent anywhere** without you saying so. Your project still goes to OpenAI and Google, since that's how their models see it, under your accounts' terms.

## Optional: OpenBot agents as reviewers

If you use [OpenBot](https://openbot.run) and have reviewer agents there, the review pipeline can use them too (for example a Grok or Cursor agent). Turn on **Local scripts** in each agent's settings (Permissions), then name them in `~/.config/second-opinion/review-pipeline.json`:

```json
{
  "openbot": {
    "agents": ["Claude Dev", "Codex Dev", "Gemini Dev", "Grok Dev", "Cursor Dev"]
  }
}
```

That file holds your own settings and is never overwritten by updates. Anything in the plugin's `skills/review-pipeline/reviewers.json` can be overridden there (time limits, the runs folder, which direct reviewers to use).

### OpenBot on more than one Mac

OpenBot only lets scripts on the computer that runs an agent reach it. To keep one set of agents and use them from several Macs, keep the agents on one Mac (the host) and add it to your settings file on every Mac:

```json
{
  "openbot": {
    "agents": ["..."],
    "host": {
      "ssh": "you@Host-Mac.local",
      "computer": "Host-Mac",
      "path": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
    }
  }
}
```

`computer` is the host's `scutil --get LocalHostName`. The host needs Remote Login on (System Settings → General → Sharing). On each other Mac, run `skills/review-pipeline/scripts/connect-to-host.sh` from the plugin once; it sets up an SSH key and asks for the host's password once. Reviews from the other Macs then send the OpenBot part to the host. The host has to be awake and on the same network; otherwise the pipeline uses the direct tools.

## Where things are saved

Review runs go to `~/ReviewRuns/<project>-<time>/`: every brief sent, every report, the merged report, your decisions, and a final summary. second-opinion's runs go to your temp folder.

## License

MIT
