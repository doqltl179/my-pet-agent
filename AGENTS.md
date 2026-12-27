<!-- agentkit:generated from .ai/kit/core/START.md, .ai/project/profile.toml. Do not edit: change the source, then run `python .ai/kit/tools/agentkit.py sync`. Paths are relative to the project root. -->

# Agent Start

This project uses agentkit: a shared wiki of rules, agent roles, skills, and stack packs. Read this once per session, classify the task, open only the smallest route below, and stop at the first page that owns your question. Do not read the whole wiki.

## Path Conventions

- Kit: read-only rules, roles, skills, and stack packs. Its root is shown in «This Project» (`.ai/kit/` in installed projects).
- Overlay `.ai/project/`: project-owned facts. `profile.toml` (parameters, commands, active roles, bindings), `agents/`, `skills/`, `wiki/`, `lessons.md`.
- Generated, never edit: `AGENTS.md`, `CLAUDE.md`, `.ai/generated/`, and the tool folders. Change the source, then run `agentkit.py sync`.
- Working records, not committed: `.ai/tasks/`.
- Paths in rendered agent files are relative to the project root.

## Where To Go

| You are about to… | Open |
|---|---|
| Work on one unit dispatched to you as a rendered agent | «Role Protocol» in [delegation.md](.ai/kit/core/wiki/operating-model/delegation.md), unless your card already holds it; instead of the request lifecycle and routing rows |
| Handle any request from start to report | [request-lifecycle.md](.ai/kit/core/wiki/operating-model/request-lifecycle.md) |
| Choose who does the work | [routing.md](.ai/kit/core/wiki/operating-model/routing.md), then `.ai/generated/catalog.md` |
| Act as an owner, delegate, or hand off | [delegation.md](.ai/kit/core/wiki/operating-model/delegation.md), [handoff-contract.md](.ai/kit/core/wiki/operating-model/handoff-contract.md) |
| Plan non-trivial work | [planning.md](.ai/kit/core/wiki/workflows/planning.md) |
| Decide how much a change may touch | [change-scope.md](.ai/kit/core/wiki/workflows/change-scope.md) |
| Run several units or agents at the same time, or one step that may not fit in memory | [concurrency.md](.ai/kit/core/wiki/operating-model/concurrency.md) |
| Add a dependency, change a public interface, or migrate data | [code-changes.md](.ai/kit/core/wiki/workflows/code-changes.md) |
| Start a unit (worktree, task branch) or commit | [git-workflow.md](.ai/kit/core/wiki/workflows/git-workflow.md) |
| Open or handle an issue or pull request | [issues-and-prs.md](.ai/kit/core/wiki/workflows/issues-and-prs.md) |
| Verify a change | [verification.md](.ai/kit/core/wiki/workflows/verification.md) |
| Review a change | [review.md](.ai/kit/core/wiki/workflows/review.md) |
| Change human-facing docs | [documentation.md](.ai/kit/core/wiki/workflows/documentation.md) |
| Translate text into another language | [translation.md](.ai/kit/core/wiki/workflows/translation.md) |
| Release, promote the integration branch to the release branch, or urgently fix a released version | [release.md](.ai/kit/core/wiki/workflows/release.md) |
| Edit agent docs (kit or overlay) | [authoring/README.md](.ai/kit/core/wiki/authoring/README.md) |
| Store a fact, lesson, or decision | [memory-policy.md](.ai/kit/core/wiki/operating-model/memory-policy.md) |
| Keep the kit current, or adopt outside guidance | [evolution/README.md](.ai/kit/core/wiki/evolution/README.md) |
| Install, update, or configure the kit | [integration/README.md](.ai/kit/core/wiki/integration/README.md) |
| Anything else | [wiki/README.md](.ai/kit/core/wiki/README.md) |

Skills and their triggers are listed in `.ai/generated/catalog.md`; run one when its trigger matches instead of improvising the procedure. When your tool's skill list leaves out some or all descriptions, match the task against the triggers under «Skills» there before you start.

## Stop First

Each line's full rule lives on the linked page.

- Never fake success; never claim a check you did not run — [integrity.md](.ai/kit/core/wiki/principles/integrity.md)
- Stop when the request is impossible; pause for scope expansion or a decision the user owns — [integrity.md](.ai/kit/core/wiki/principles/integrity.md)
- Change only what the request needs, and remove what your change left unused — [change-scope.md](.ai/kit/core/wiki/workflows/change-scope.md)
- Confirm before destructive, irreversible, or outward-facing actions — [integrity.md](.ai/kit/core/wiki/principles/integrity.md)
- Each unit: issue first, its own task branch (in its own worktree when units run at the same time) from the integration branch, pull request back into it; an urgent fix uses the release branch instead, and a stacked unit starts from the branch it builds on — [request-lifecycle.md](.ai/kit/core/wiki/operating-model/request-lifecycle.md)
- Never commit directly to a protected branch — [git-workflow.md](.ai/kit/core/wiki/workflows/git-workflow.md)
- One fact, one owner: link instead of copying; never edit generated or kit files — [ssot.md](.ai/kit/core/wiki/principles/ssot.md)
- Read narrowly, do not reread what you already have unless it changed, and answer with the smallest complete result — [context-budget.md](.ai/kit/core/wiki/operating-model/context-budget.md)
- Report to the user in the language set by `project.language` — [handoff-contract.md](.ai/kit/core/wiki/operating-model/handoff-contract.md)

## This Project

- Project: **my-pet-agent** — Always-on Windows desktop pet that watches the user's own PC activity, keeps it on the PC, and speaks up first with suggestions, overuse reminders, and small talk; for the author and anyone who installs it.
- Kit: version 2.0.0, `.ai/kit/` (read-only here). CLI: `python .ai/kit/tools/agentkit.py <sync|check|capacity|freshness|excerpt|stamp|new|update>`
- Overlay: `.ai/project/` · Owners and skills: `.ai/generated/catalog.md` · Project wiki: `.ai/project/wiki/README.md` · Lessons: `.ai/project/lessons.md`
- Human-facing language: `ko`

### Commands

| Key | Command |
|---|---|
| `commands.install` | `uv sync` |
| `commands.test` | `uv run pytest` |
| `commands.lint` | `uv run ruff check` |
| `commands.format` | `uv run ruff format` |
| `commands.run` | `uv run my-pet-agent` |

Not available (report the gap, do not guess): `build`, `typecheck`, `e2e`, `worktree_setup`, `worktree_teardown`

### Parameters

| Key | Value |
|---|---|
| `policy.integration_branch` | develop |
| `policy.release_branch` | main |
| `policy.protected_branches` | develop, main |
| `policy.issue_first` | true |
| `policy.worktrees` | false |
| `policy.worktree_root` | .worktrees |
| `policy.work_root` | env:MU3_WORK_ROOT |
| `policy.max_parallel_units` | 0 |
| `policy.branch_pattern` | <type>/<scope>-<summary> |
| `policy.commit_convention` | conventional |
| `policy.commit_language` | — |
| `policy.review_gate` | non-trivial |
| `hosting.platform` | github |
| `hosting.ci` | false |
| `hosting.area_labels` | — |
| `docs.readme` | README.md |
| `docs.changelog` | src/my_pet_agent/CHANGELOG.md |
| `docs.source_locale` | ko |
| `docs.specs_dir` | — |
| `docs.adr_dir` | — |
| `docs.glossary` | — |
| `release.tag_pattern` | v{version} |
| `evolution.upstream` | https://github.com/doqltl179/ai-agents |
| `evolution.propose_upstream` | false |
