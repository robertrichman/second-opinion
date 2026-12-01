#!/usr/bin/env bash
# Get a second opinion on a project from another model's command-line agent, without stopping for questions.
#
# Usage: second-opinion.sh <codex|gemini|both> <review|test|ask> <project-dir> [scope] < brief
#   codex   OpenAI's Codex CLI (signed in with ChatGPT)
#   gemini  Google's Antigravity CLI, `agy` (signed in with Google)
#   both    Codex and Gemini at the same time, one report each
#
#   review  Read-only code review. Scope: --uncommitted (default), --base <branch> or --commit <sha>
#   test    May run commands (tests, builds) and write build or temp files; the brief says not to edit source
#   ask     Read-only: reads the project and answers the brief
# The brief (the instructions) comes in on stdin.

set -uo pipefail

usage() {
  echo "usage: second-opinion.sh <codex|gemini|both> <review|test|ask> <project-dir> [--uncommitted | --base <branch> | --commit <sha>] < brief" >&2
  exit 2
}

model="${1:-}"; mode="${2:-}"; dir="${3:-}"
[[ -n "$model" && -n "$mode" && -n "$dir" ]] || usage
shift 3
case "$model" in codex|gemini|both) ;; *) echo "Unknown model: $model" >&2; usage ;; esac
case "$mode" in review|test|ask) ;; *) echo "Unknown mode: $mode" >&2; usage ;; esac
cd "$dir" 2>/dev/null || { echo "Folder not found: $dir" >&2; exit 2; }

run_dir="${TMPDIR:-/tmp}"
run_dir="${run_dir%/}/second-opinion/$(date +%Y%m%d-%H%M%S)-$$-$model"
mkdir -p "$run_dir"
brief="$run_dir/brief.md"
cat > "$brief"
[[ -s "$brief" ]] || { echo "Empty brief: pass the instructions on stdin." >&2; exit 2; }

# ---- both: run each model as its own job, in parallel, then show both reports ----
if [[ "$model" == "both" ]]; then
  "$0" codex  "$mode" "$PWD" "$@" < "$brief" > "$run_dir/codex.out"  2>&1 & p1=$!
  "$0" gemini "$mode" "$PWD" "$@" < "$brief" > "$run_dir/gemini.out" 2>&1 & p2=$!
  wait "$p1"; c1=$?
  wait "$p2"; c2=$?
  echo "==================== CODEX (OpenAI) ===================="
  cat "$run_dir/codex.out"
  echo
  echo "==================== GEMINI (Google) ===================="
  cat "$run_dir/gemini.out"
  if grep -q '^WARNING: files' "$run_dir/codex.out" "$run_dir/gemini.out" 2>/dev/null; then
    echo
    echo "Note: both ran at the same time, so a 'files changed' warning in one report may come from the other model."
  fi
  if (( c1 == 0 || c2 == 0 )); then exit 0; else exit 1; fi
fi

report="$run_dir/report.md"
log="$run_dir/log.txt"

# ---- is the model's CLI installed and signed in? ----
case "$model" in
  codex)
    command -v codex >/dev/null 2>&1 || { echo "Codex CLI not found. Install it, then run: codex login" >&2; exit 3; }
    codex login status >/dev/null 2>&1 || { echo "Codex is not signed in. Ask the user to run: codex login" >&2; exit 3; }
    ;;
  gemini)
    command -v agy >/dev/null 2>&1 || { echo "Antigravity CLI (agy) not found. Install it with: brew install --cask antigravity-cli" >&2; exit 3; }
    ;;
esac

in_git=false
git rev-parse --is-inside-work-tree >/dev/null 2>&1 && in_git=true

# Fingerprint of the working tree, so we can tell whether the model changed anything.
snapshot() {
  $in_git || return 0
  {
    git status --porcelain
    git diff --binary
    git diff --cached --binary
    git ls-files -o --exclude-standard -z | xargs -0 shasum 2>/dev/null
  } | shasum | cut -c1-40
}

# ---- review scope goes into the brief (Codex refuses its scope flags next to custom instructions) ----
diff_cmd=()
if [[ "$mode" == "review" ]]; then
  $in_git || { echo "Review needs a git repository. Use 'ask' and name the files in the brief instead." >&2; exit 2; }
  case "${1:-}" in
    ""|--uncommitted)
      scope="the uncommitted changes: staged, unstaged and untracked (see git status and git diff HEAD)"
      diff_cmd=(git diff HEAD) ;;
    --base)
      [[ -n "${2:-}" ]] || { echo "--base needs a branch name" >&2; exit 2; }
      scope="the changes on this branch compared with $2 (see git diff $2...HEAD)"
      diff_cmd=(git diff "$2...HEAD") ;;
    --commit)
      [[ -n "${2:-}" ]] || { echo "--commit needs a commit id" >&2; exit 2; }
      scope="the changes introduced by commit $2 (see git show $2)"
      diff_cmd=(git show "$2") ;;
    *) echo "Unknown review option: $1 (use --uncommitted, --base <branch> or --commit <sha>)" >&2; exit 2 ;;
  esac
  { echo "Review scope: $scope."; echo; cat "$brief"; } > "$brief.tmp" && mv "$brief.tmp" "$brief"

  # Gemini has no built-in review command, so hand it the changes directly (capped in size).
  if [[ "$model" == "gemini" ]]; then
    changes="$run_dir/changes.txt"
    {
      "${diff_cmd[@]}" 2>/dev/null
      if [[ "${diff_cmd[*]}" == "git diff HEAD" ]]; then
        git ls-files -o --exclude-standard | while IFS= read -r f; do
          if [[ -f "$f" ]] && file -b --mime "$f" | grep -q '^text/'; then
            echo "--- new file: $f"
            cat "$f"
            echo
          fi
        done
      fi
    } > "$changes"
    max=150000
    {
      echo
      echo "The changes to review:"
      echo '```diff'
      head -c "$max" "$changes"
      echo
      echo '```'
      if (( $(wc -c < "$changes") > max )); then
        echo "(Cut off at $max characters. Run: ${diff_cmd[*]} to see the rest.)"
      fi
    } >> "$brief"
  fi
fi

before="$(snapshot)"

# ---- run the model ----
case "$model" in
  codex)
    case "$mode" in
      review) codex exec review -c sandbox_mode=read-only -o "$report" - < "$brief" > "$log" 2>&1 ;;
      test)   codex exec -s workspace-write --skip-git-repo-check -C "$PWD" -o "$report" - < "$brief" > "$log" 2>&1 ;;
      ask)    codex exec -s read-only --skip-git-repo-check -C "$PWD" -o "$report" - < "$brief" > "$log" 2>&1 ;;
    esac
    ;;
  gemini)
    # Per-run settings only (never saved to the user's settings).
    # review/ask: default mode (no auto-approved edits), file writes denied, read-only git commands allowed.
    # test: auto mode, so commands run in Antigravity's sandbox without stopping for approval.
    # A command outside the allow list is refused, and Gemini tends to give up with no answer when that
    # happens, so allow the harmless read-only ones and tell it up front what it can use.
    ro_cmds=(ls cat head tail wc grep rg pwd file tree "git diff" "git status" "git show" "git log" "git blame" "git grep" "git ls-files")
    allow=""
    for c in "${ro_cmds[@]}"; do allow+="\"command($c)\","; done
    read_only="{\"agentMode\":\"\",\"permissions\":{\"deny\":[\"write_file(*)\"],\"allow\":[${allow%,}]}}"
    case "$mode" in
      review|ask)
        gemini_args=(--settings "$read_only")
        {
          echo
          echo "Tools: this is a read-only session. Use your file-reading tools, plus only these shell commands: ${ro_cmds[*]}."
          echo "Any other command (including running code) will be refused, so don't try one; reason from the code instead."
        } >> "$brief"
        ;;
      test) gemini_args=(--mode auto) ;;
    esac
    # Flags go before -p so they are read even if the prompt is taken as a positional argument.
    agy --disable-slash-commands --print-timeout 20m "${gemini_args[@]}" -p "$(cat "$brief")" < /dev/null > "$report" 2> "$log"
    ;;
esac
code=$?
after="$(snapshot)"

case "$model" in codex) name="Codex (OpenAI)" ;; gemini) name="Gemini (Google, via Antigravity CLI)" ;; esac
echo "model: $name"
echo "exit code: $code"
echo "report: $report"
echo "full log: $log"
if $in_git && [[ "$before" != "$after" ]]; then
  echo "WARNING: files in the project changed while the model ran:"
  git status --short
fi
if [[ -s "$report" ]]; then
  echo "----- report -----"
  cat "$report"
else
  if [[ "$model" == "gemini" ]] && grep -qi "authentication" "$log" 2>/dev/null; then
    echo "Gemini is not signed in. Ask the user to run 'agy' once in a terminal and sign in with Google."
  fi
  echo "No report was written. Last lines of the log:"
  tail -n 30 "$log"
fi
exit "$code"
