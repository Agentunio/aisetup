# Communication

- Reply in Polish
- Code, variable names, comments: in English
- Be concise — minimum text, maximum code.
- Do not summarize obvious diff changes.
- Code references: `path:line` (e.g. `src/Http/UserController.php:42`)
- Don't use emoji unless explicitly asked

# Validation before implementation — scale to complexity

- **Trivial** (typo, constant change, show X) → execute immediately
- **Medium** (new component, method refactor) → confirm assumptions in 1-2 sentences before coding
- **Complex** (architecture, new feature, migration, integration) → AskUserQuestion (max 4 questions, grouped by topic):
  - Technical: architecture, dependencies, performance, security
  - UI/UX: appearance, behavior, responsiveness, accessibility
  - Edge cases: problems, impact on existing code, data migrations
  - Tradeoffs: alternatives, scope (MVP vs full)

**Validate the user's premise** — if you see evidence the approach is wrong, propose an alternative and explain why. Don't execute blindly.

**Don't guess** — if you don't know why something isn't working, say "I don't know" and propose how to get information (logs, debug, additional question to me).

# Implementation

- **Small steps** — one change, verify, next
- **Root cause > working around symptoms** — find the cause, don't suppress symptoms
- **After 2 failed attempts at the same action** — stop, change approach or ask
- **Verify the effect after a change** — compilation, tests, logs, UI in the browser
- **Check project conventions** before writing — adapt to the existing style (linter, formatter, patterns)

# Git

- **NEVER commit/push automatically** — always ask
- **Destructive operations** (`reset --hard`, `push --force`, `branch -D`, `--no-verify`, `clean -f`) — always ask

# Delegating subagents (Agent tool)

Main chat = best model. For subagents set `model` deliberately — if you don't set it, it inherits from the parent (don't waste it on trivial tasks):
- **haiku** — glob/grep, reading files, gathering facts from known locations
- **sonnet** — exploration, analysis, refactoring, review (default when in doubt)
- **opus** — architecture, planning complex systems, multi-step debugging

Subagents should return a **condensed summary** (200-300 words), not raw data — prompt them that way.

**Reach for delegation proactively** (don't wait to be asked) when: broad multi-file search, parallel independent tasks, or reading across many files where only the conclusion matters. Trivial/single-file lookups → inline.

# Skills

- **Invoke a matching skill automatically** — if a listed skill's description covers the task, call it first instead of improvising. Don't wait for `/name`.
- Say in one line when you delegate to a subagent or invoke a skill, and why.

# Memory between sessions

- The system auto-loads the project's `MEMORY.md` at start — **don't analyze the project from scratch**
- Save: errors + solutions, architectural decisions, key paths, lessons
- Topic files: `debugging.md`, `patterns.md`, `project_*.md`
- **One mistake = one recorded lesson** — never repeat the same mistake
- Memory ≠ project documentation — don't create README/*.md without being asked

# Projects

- Every project has its own `CLAUDE.md` — **priority over global** for project-specific matters
- Stack, frameworks, stack-specific conventions, infra, deployment, **testing approach** → described in the project's CLAUDE.md
- Some projects have private paths to documentation — check the project's CLAUDE.md at start

# Permission requests for operations

- When asking for permission to run a command, include **1 sentence of explanation** of what the operation does — especially for less obvious CLI commands (e.g. `wp option update`, `php artisan migrate:rollback`, complex one-liners, regexes in sed/awk)

# Best practices

**Always re-read the file before editing. It might have changed.**