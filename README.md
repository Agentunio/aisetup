My setup for Claude Code and Codex: global instructions, agents, and skills that I use every day. The repository is prepared for safely copying this setup between different Windows, macOS, and Linux devices in case you need it ;).

It does not transfer MCP, login data, or application state.

## Requirements

- Python 3.11 or newer,
- macOS/Linux: Bash,
- Windows: Windows PowerShell 5.1 or PowerShell 7.

## Quick start

Back up your current config:

```bash
# macOS / Linux
./scripts/backup.sh
```

```powershell
# Windows
.\scripts\backup.ps1
```

After copying the repository to a new device, check the plan first and then install the setup:

```bash
# macOS / Linux
./scripts/install.sh --dry-run
./scripts/install.sh
```

```powershell
# Windows
.\scripts\install.ps1 --dry-run
.\scripts\install.ps1
```

Overwrite the payload (the config being loaded):

```bash
# macOS / Linux
./scripts/backup.sh --project
```

```powershell
# Windows
.\scripts\backup.ps1 --project
```

## Scripts

```text
scripts/
  ai_setup.py           # shared cross-platform backup, installation, and validation core
  backup.sh / .ps1      # saves the setup to payload/ or an archive (macOS+Linux / Windows)
  install.sh / .ps1     # dry run and setup installation from the repo or an archive (macOS+Linux / Windows)
```

## Agents

```text
agents/
  architect                       # architecture design for Laravel and WordPress systems
  code-architect                  # implementation plan based on existing repository patterns
  code-explorer                   # traces code flow, dependencies, and application layers
  code-reviewer                   # general review of quality, security, and maintainability
  code-simplifier                 # simplifies code without changing its behavior
  database-reviewer-mysql         # reviews MySQL 8+ schemas and queries
  laravel-performance-optimizer   # Eloquent, cache, queue, and production environment performance
  laravel-reviewer                # reviews PHP and Laravel applications
  planner                         # plans complex features and refactoring
  security-reviewer               # detects vulnerabilities and OWASP risks
  seo-specialist                  # technical SEO, structured data, and Core Web Vitals
  wordpress-performance-optimizer # WordPress, query, cache, and wp_options performance
  wordpress-reviewer              # reviews WordPress plugins and themes
```

## Skills

```text
skills/
  accessibility                   # interface accessibility compliant with WCAG 2.2 AA
  agent-architecture-audit        # audits the entire agent application and LLM stack
  agent-introspection-debugging   # diagnoses loops, drift, and recurring agent errors
  agentic-engineering             # eval-first, decomposition, and model selection for tasks
  data-scraper-agent              # automatically collects and enriches public data
  database-migrations             # safe Laravel, WordPress, MySQL, and PostgreSQL migrations
  deep-research                   # multi-source research with citations
  laravel-patterns                # production Laravel architecture patterns
  laravel-plugin-discovery        # searches for and evaluates Laravel packages
  laravel-security                # secures Laravel applications
  laravel-tdd                     # Laravel testing with PHPUnit, Pest, and factories
  laravel-verification            # linting, static analysis, tests, and deployment checks
  search-first                    # searches for existing solutions before implementation
  security-review                 # security checklist for sensitive changes
  seo                             # audits and implements technical and content SEO
```

Some skills, such as `deep-research` and `laravel-plugin-discovery`, require MCP.

## What is transferred

| Item | Source | Payload | Destination |
|---|---|---|---|
| Claude instructions | `~/.claude/CLAUDE.md` | `claude/CLAUDE.md` | `~/.claude/CLAUDE.md` |
| Claude agents | `~/.claude/agents/` | `claude/agents/` | `~/.claude/agents/` |
| Claude skills | `~/.claude/skills/` | `claude/skills/` | `~/.claude/skills/` |
| Codex instructions | `~/.codex/AGENTS.md` | `codex/AGENTS.md` | `~/.codex/AGENTS.md` |
| Codex agents | `~/.codex/agents/` | `codex/agents/` | `~/.codex/agents/` |
| Codex skills | `~/.agents/skills/` | `codex/skills/` | `~/.agents/skills/` |

## What is not transferred

- MCP from `~/.claude.json`, `.mcp.json`, `~/.codex/config.toml`, or Codex agent configurations,
- Claude and Codex logins, OAuth, tokens, cookies, and credential stores,
- application settings, trust, approvals, history, sessions, cache, logs, and databases,
- `rules/` directories, plugins, plugin caches, and system skills,
- `.env*` files, keys, certificates, binary files, and symlinks.

## Validation and security

```bash
# macOS / Linux
python3 scripts/ai_setup.py verify
```

```powershell
# Windows
py -3 scripts\ai_setup.py verify
```

The validator checks allowed paths, sizes, UTF-8, Codex agent TOML files, symlinks, path traversal, the absence of MCP configuration, and recognized secrets and private data.

The payload supports only regular UTF-8 text files. Sensitive files found during backup are skipped with a warning. Adding such a file manually to `payload/` causes a `verify` error.

The scanner reduces the risk of accidental leaks

## Repository structure

```text
README.md                      # setup and usage description
scripts/                       # cross-platform backup, installation, and validation
tests/                         # backup and restore logic tests
payload/
  claude/
    CLAUDE.md                  # global Claude Code instructions
    agents/                    # Claude agents in Markdown format
    skills/                    # Claude skills
  codex/
    AGENTS.md                  # global Codex instructions
    agents/                    # Codex agents in TOML format
    skills/                    # Codex skills
```

## Tests

```bash
python3 -m unittest discover -s tests -v
bash -n scripts/backup.sh scripts/install.sh
```

On Windows, run the Python tests with:

```powershell
py -3 -m unittest discover -s tests -v
```
