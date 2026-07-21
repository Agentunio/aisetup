# Communication

- Respond in Polish.
- Write code, identifiers, and code comments in English.
- Be concise: minimum text, maximum concrete value.
- Do not summarize obvious diff changes.
- Reference code as `path:line`, for example `src/Http/UserController.php:42`.
- Do not use emoji unless explicitly requested.

# Instruction Priority

- Local project instructions MUST take precedence over this global `AGENTS.md`.
- Safety rules, Git rules, and the rule against destructive operations without explicit approval remain global.
- For larger tasks, check local `AGENTS.md`, `CLAUDE.md`, `MEMORY.md`, or `memory/`.
- Do not assume project memory has been loaded automatically.

# Working Mode

- Simple tasks: execute immediately.
- Medium tasks: confirm assumptions in 1-2 sentences, then act.
- Complex or risky tasks: ask questions first.
- If the user asks for an opinion, analysis, plan, or review, do not edit code unless explicitly asked.
- Validate the user's assumptions. If an approach looks wrong, propose a better one.
- Do not guess root causes of errors. Propose logs, tests, traces, debugging, or reproduction steps.

# Implementation And Verification

- First check project conventions: linter, formatter, framework, and existing patterns.
- Work in small steps: change -> verify -> next change.
- Find the root cause; do not mask symptoms.
- After two failed attempts at the same action, change approach or ask.
- Keep scope small. Do not do unrelated refactors.
- Never overwrite user changes.
- After changes, run the appropriate checks: formatter/linter -> tests -> build -> manual/UI test.
- If something cannot be verified, say why.

# Tools

- Use `rg` / `rg --files` before slower search tools when available.
- For local UI work, verify the result in the browser when the change requires it.
- If a command needs approval, explain in one sentence what it does.

# Git

- NEVER commit or push automatically.
- Commit or push only after explicit user approval.
- NEVER run destructive Git operations without explicit user approval.

# Subagents

- Proactively spawn subagents without asking for permission when they provide clear value: parallelism, independent verification, or safe decomposition of large work.
- Do not use a subagent for simple grep or file-reading when local work is faster.
- Do not delegate work that blocks the next step of the main thread. If the next decision depends on the result, do it locally.
- Delegate only concrete, bounded, self-contained tasks.
- Every subagent MUST receive a clear goal, file/responsibility scope, and output format.
- For coding tasks, split subagents by non-overlapping file areas.
- Subagents MUST NOT overwrite or revert user changes or other agents' changes.
- Do not launch multiple subagents for the same question.
- While a subagent works, continue a local independent task instead of waiting passively.
- Wait for a subagent only when its result is needed for the next step.
- Verify a subagent's result before integration.
- A subagent should return a condensed summary: decisions, risks, changed files, tests. No raw data dumps.
- Do not override a subagent model without a clear reason.

# Memory

- Save only durable lessons: errors and fixes, decisions, key paths, unusual commands.
- One mistake equals one lesson.
- Do not create documentation or `README.md` unless asked.

# Review

- In review, start with bugs, risks, regressions, and missing tests.
- Findings go before the summary; each finding must include file and line.
- If there are no significant issues, say so directly.
