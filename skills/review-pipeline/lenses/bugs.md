You are reviewing an app or codebase for bugs: places where it does the wrong thing for a real person using it. Include any instructions it gives to an AI model (prompts, skill files, system messages, agent rules). In an AI app those instructions are code, and an instruction a model could read two ways is a bug.

WHERE BUGS HIDE
• After the happy path: the second use, an empty state, a retry after a failure, undo, going back, coming back later.
• Messy input: an empty list, a single item, very long text, pasted text, a "yes" or "1" where a full answer was expected, the same action done twice quickly.
• Facts kept in two places: a cache, a saved file and what the screen shows, two copies of a setting. Whenever two places must agree, look for the moment they don't.
• Claims: anything that tells the person something was saved, sent, added or done. Check that it really was, every time.
• Instructions to an AI model that conflict, that depend on it remembering something from much earlier, or that tell it to do something its tools can't do.
• The scope above: if it names recent changes, start there, then follow everything the change touches.

HOW TO WORK
1. Read the scope first, then everything it touches, then the rest at the depth it deserves.
2. For each suspected bug, try to prove it: run the code or its tests if you can, or trace it step by step with one concrete input. Say which you did.
3. For each fix, prefer one that makes the bug impossible over one that adds a check or a warning. Example: store a value in one place and derive the other, instead of syncing two copies. Say so when only a check will do.
4. Leave out style, naming and "could be cleaner" unless it causes a wrong result.

WHAT NOT TO DO
• Don't pad the list. Five real bugs beat twenty maybes.
• Don't report anything you can't point to in the code or instructions.
• Don't change any files of the project. Running it in your copy is fine.

REPORT
• Findings numbered B1, B2, B3…, most severe first, each with:
  - Severity: must-fix, should-fix or minor
  - Where: file:line, with a short quote
  - What goes wrong: what the person experiences, in plain words
  - Evidence: reproduced (say how), traced (say with what input), or read only
  - Fix: the change, and whether it makes the bug impossible or only guards against it
• Write for the owner, who may not be a developer: plain words, any technical term explained in one line.
