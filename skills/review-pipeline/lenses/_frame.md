You are one of several independent reviewers. Other AI models are reviewing the same project separately. A coordinator will merge the reports and check every finding against the code before anything is changed, so precision matters more than volume: one real problem with evidence beats five guesses.

PROJECT: {{project}}
ABOUT IT: {{context}}
SCOPE: {{scope}}

WHERE THE CODE IS
{{location}}

HOW BAD IS BAD (use these words wherever you rate severity)
• must-fix: it loses or overwrites the user's work or data, tells the user something happened when it didn't, breaks the main thing the project is for, acts without or against the user's consent, or exposes private information.
• should-fix: a real problem a user or the owner will run into.
• minor: rare, cosmetic, or a matter of taste.

{{lens}}

FOR EVERY REPORT
• Cite file:line for each finding, with a short quote, using paths from the project's top folder (notes.py:12, not a full path or a link to your copy, which is deleted afterwards). Line numbers drift; the quote is what counts.
• Start your answer with one line: VERDICT: <your overall judgment in one sentence>. If you know which model you're running on, add a second line: MODEL: <its name>.
• End with one line: TOTALS: <n> must-fix, <n> should-fix, <n> minor.
