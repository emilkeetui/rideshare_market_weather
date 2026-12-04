# Session: 2026-12-03 — Claude token-usage reduction

## Objective
Cut Claude Code token usage, following Spotify's "Portal cut my Claude Code token usage by
90%" post and the `spotify/portal-ai-plugins` shunt plugin. User approved items 1–3:
path-scoped rules, slimmer CLAUDE.md, and a large-read-blocking hook.

## Changes Made
- `CLAUDE.md`: 27.7 KB → 10.5 KB. Glossary, HVFHV field table, price_resid detail, and
  cleaning filters moved to `.claude/rules/data-and-variables.md`; source URLs, weather
  table, and Chicago Design 3 spec moved to `docs/data_sources.md`; beamer table rules
  moved to `r-code-conventions.md`; skills table and quality-gate table removed
  (duplicated elsewhere); stale "not yet a git repo" removed.
- `.claude/rules/`: `quality-gates.md`, `verification-protocol.md`,
  `orchestrator-research.md` merged into `verification-and-quality.md` (git rm'd).
  `paths:` frontmatter added to python/r conventions, data-and-variables (code/**), and
  post-flight-verification (lit/, main.tex, docs/proposal/, *.bib).
- References updated: regression-table skill, both reviewer agents, plan-first-workflow.
- `.claude/hooks/read-guard.py` + `settings.json` PreToolUse entry (Read|Bash|PowerShell):
  blocks whole-file reads > 400 lines (READ_GUARD_MIN_LINES); offset/limit, head/tail,
  -TotalCount, and piped commands pass.

## Design Decisions
| Decision | Rationale |
|----------|-----------|
| Post-flight rule path-scoped, not moved into lit-review skill | Keeps it auto-loading for any citation-bearing prose, not only /lit-review |
| data-safeguards.md left always-loaded and untouched | Safety-critical; also had uncommitted disaster-catalog edits |
| Design 3 marked deprioritized in CLAUDE.md | Memory: user does not want out-of-city designs (2026-10-09) |
| No commit; stayed on `disaster-catalog` | Uncommitted disaster-catalog work present; user to commit separately |

## Verification Results
- [x] read-guard hook: 14/14 block/pass test cases correct
- [x] settings.json valid JSON
- [x] No dangling references to the removed rule files
- Always-loaded instructions: 58.6 KB → 24.9 KB (~15k → ~6k tokens)

## Next Steps
- Restart Claude Code; confirm with `/memory` and `/context`.
- Not done (items 4–6): haiku bulk-reader agent, compact script output, non-blocking log-reminder.
