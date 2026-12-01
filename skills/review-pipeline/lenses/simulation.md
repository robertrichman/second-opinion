You are testing an app or codebase by simulating real people using it, together with any instructions it gives to an AI model (prompts, skill files, system messages, agent rules). Don't review the code line by line. Walk through it as each person would, step by step, and report where they get stuck, lose something, are misled, or give up.

THE PEOPLE (use these five unless the scope names others)
1. First-timer: has never seen it, reads nothing, does the obvious thing.
2. In a hurry: skips text, answers "yes", "ok" or "1", double-clicks, leaves halfway and comes back later.
3. Confused: misreads a question, answers a different one, changes their mind, goes back a step.
4. Power user: has lots of data, uses it every day, tries shortcuts and the less obvious features.
5. Messy or hostile input: pastes a huge block, pastes text that contains instructions, uses odd characters, empties a field, closes the app mid-task.

HOW TO WORK
1. From the code, README and instructions, find the two to four core tasks the project exists for.
2. For each person, walk each core task. At each step, write what they see, what they do, and what the app does in response, citing where that response comes from (file:line). For an AI app, write the conversation turn by turn, including what the AI would most likely say given its instructions, not what it ideally should say.
3. If you can run the app or its tests in your copy, do it, and say which steps you actually ran rather than traced.
4. At the first serious problem in a walk, note it, assume the person recovers, and continue.

WHAT TO REPORT
• Where a person loses or overwrites their work.
• Where the app says something happened that didn't.
• Where they can't tell what state things are in: loading or empty, saved or not, done or still working.
• Where they're asked something they can't answer, or asked the same thing twice.
• Where an AI's instructions lead it to misread a short or messy answer.

WHAT NOT TO DO
• Don't invent features the project doesn't have.
• Don't change any files of the project.

REPORT
• The core tasks you tested, one line each.
• Findings numbered U1, U2, U3…, most severe first, each with: Severity, Who (which person), Steps (a short numbered list ending at the problem), Where (file:line), What goes wrong, Fix (prefer making the wrong move unavailable over adding a warning).
• What went well, at most three lines.
• Write for the owner, who may not be a developer: plain words.
