# speckit-blueprint design (0.7)

This document records how the extension works and why. It is for maintainers; the README is for users.
It is not installed into projects (`.extensionignore`).

## Principles

1. **Deterministic first.** Anything a script can decide (state, next step, paths, branches, readiness,
   gates, roles_needed, skill discovery) is decided by `blueprint.py`, never by the model reading prose. Commands tell the model
   what to run and how to act on its JSON.
2. **One model for one to many repositories.** A *hub* holds the planning: blueprints, specs, the
   constitution and the repository list. Code repositories stay ordinary repositories; nothing of the
   extension is installed in them. A single-repository project is a hub whose only repository is itself.
   A code repository on its own is one clone away from its hub, never a place to build from.
3. **Work is planned in exactly one hub.** An epic belongs to one blueprint of one hub.
4. **Guaranteed reasoning where it pays, the user's level everywhere else.**
5. **Local, private by default.** Coordination state lives in the hub's git directory and is never committed.
6. **English** in everything the extension writes (code, commands, generated files).
7. **Harness-agnostic.** Spec Kit conventions (feature folder = branch name, hooks, events), Claude Code and Antigravity hooks/skills (plus generic tool normalization, `AGENTS.md`, `rules_files`, dynamic `agents:` matrix), a versioned config schema and a `migrate` command.

## Concepts

| Term | Meaning |
|---|---|
| Hub | The repository where Spec Kit and this extension are installed. Owns blueprints and specs. |
| Repository | A code root listed under `repositories:`. Usually a sibling git repository; may be a folder of a monorepo or the hub itself (`path: .`). Tasks name it in brackets: `[evida-desk]`. |
| Blueprint | One product's blueprint (`blueprints:` for several). |
| Epic | `## Epic NN` of a blueprint, compiled into one feature folder in the hub. |
| Board | `<git-common-dir>/speckit-blueprint/board.json`: live sessions, active builders/reviewers, gate results. Shared across the hub, never committed (outside git: `.specify/blueprint-state/`). |

## Config, schema 2

`.specify/extensions/blueprint/blueprint-config.yml` (template: `config-template.yml`). Every key is
optional. Key settings in schema 2: `schema`, `repositories`, `branch_prefix`, `agents_md`, `rules_files`,
`agents` (dynamic per-role model/effort/models/skills matrix), `build` (`mode: segments` default, `max_parallel`,
`skills`), `effort`, `effort_model`, per-blueprint `sources` as repository names.

```yaml
schema: 2
repositories:
  evida-wiki: {path: ., branch_prefix: docs/}
  evida-desk: {path: ../evida-desk, gate: make check, base: feat/desk-release-1, branch_prefix: feat/}
  evida-id:   {path: ../evida-id, gate: make lint test, remote: git@github.com:org/evida-id.git}
branch_prefix: ""          # default for repositories that set none (else Spec Kit's git extension's)
agents_md: auto            # auto | true | false
rules_files: []            # optional extra host rules files (e.g. [GEMINI.md, .cursor/rules/blueprint.md])
effort: {discover: max, amend: max, review: max}
effort_model: inherit
build: {mode: segments, max_parallel: 3, skills: []}
```

A config without `schema` is read as schema 2 when it has nothing older; `blueprint.py migrate` upgrades
older projects (see Migration).

A repository's `remote` may be relative to the hub's own URL (`../evida-desk.git`), resolved the way git
resolves relative submodule URLs, so one shared config serves SSH and HTTPS clones. The `.local.yml` file
overrides `repositories:` setting by setting: `evida-id: {remote: …}` there keeps its path and gate.

## Blueprint conventions the scripts read

- `**Depends on** E00, E02` — epic IDs (`one:E18` for another blueprint's epic). Free text may follow;
  `—` means none. Readiness uses only the IDs: each comma- or semicolon-separated part that starts with
  one, and the epics joined to it, a range (`E00 to E17`, `E02–E07`) and `E20 and E21` (`&`, `/`, `+`).
- `**Repositories**` — a table, one row per repository the epic changes:

  ```
  | Repository | Order | Role | Base | Branch | Contracts |
  |---|---|---|---|---|---|
  | `evida-id` | 1 | Provides the session API | main | | provides API-21 |
  | `evida-desk` | 2 | Consumes it | feat/desk-release-1 | | consumes API-21 |
  ```

  `Branch` is optional: the default is the repository's `branch_prefix` plus the feature folder name.
  `Base` defaults to the repository's `base`. Compile writes spec.md "Target Repositories" (repository,
  role) and plan.md "Repositories" (order, base, branch, contracts) from it and records the parsed rows in
  `.blueprint.json`. In a hub with `repositories:`, every name must be listed there (compile and lint
  fail otherwise); an epic without the table uses the hub alone.
- Task lines keep their repository prefix (`- [ ] T004 [P] [US1] [evida-desk] DESK:E08-S01-T2 …`).
  `status` warns about prefixes that name no configured repository.
- The delivery plan (§16 of the template) records delivery order and sprint grouping; it never
  changes what an epic is built from. Besides the delivery order (see Lifecycle), the epic order table
  gives each epic its goal, size (`S`, `M`, `L`, `XL`; `Large` reads as `L`, anything else is no size) and
  reason (the `Why now…` column). The sprints table, `| Sprint | Epics | Milestone | Exit criteria |`,
  groups the epics into sprints. An epic two rows list (`E04 (design work starts)`, later `E04 approval`)
  belongs to the last one, where it is finished; the earlier row keeps its note. The first `Critical
  path:` line with arrows (`E00 → E02 → E04 approval → E05`) marks the critical path, up to the end of its
  sentence. Tables and lines inside the delivery plan section win over ones elsewhere.
- A retired epic: an amendment that removes an epic keeps its heading as a marker, so its ID is never
  reused (the template retires dropped IDs with a one-line note). Its title is the word `Retired`, alone
  or followed by a parenthesis, a colon or a dash: `## Epic 08 — Retired (amended A-01)`, the way a
  blueprint retires its other IDs (`### F-08 — Retired (amended A-01)`). A title that only starts with
  the word (`Retired accounts cleanup`) is an ordinary epic. The linter still asks for a story with an
  AC, so a marker story stays; its ACs count nowhere. See Lifecycle for what status does with it.

## Commands and hooks

Nine commands (skills):

| Command | Role |
|---|---|
| `speckit-blueprint-flow` | The only natural-language entry: new idea, continue, where are we, change requests. Routes by `status --json`. |
| `speckit-blueprint-discover` | Idea → blueprint. Thinks in subagents, talks in the main session. |
| `speckit-blueprint-amend` | Deliberate blueprint change. Same split. |
| `speckit-blueprint-compile` | One epic → feature folder (thin wrapper over the script). |
| `speckit-blueprint-context` | `before_implement` hook: facts from `blueprint.py context`, then the spec. |
| `speckit-blueprint-review` | `after_implement` hook: facts from `blueprint.py review-facts`, then the review loop (passes in a reusable reviewer subagent, fixes in the main session). |
| `speckit-blueprint-answers` | `before_specify`, `before_clarify`, `before_plan`, `before_tasks`, `before_analyze`, `before_checklist` hooks: facts from `blueprint.py answers`; proposed answers come from the blueprint. |
| `speckit-blueprint-graph` | `after_tasks` hook: validates the task dependency graph and prints the parallel segment stage plan. |
| `speckit-blueprint-hook` | Internal carrier for Claude Code & Antigravity lifecycle events; its script dispatches on `hook_event_name` / `hookEventName`. |

Removed as commands: `lint`, `bootstrap`, `status` (script subcommands, run by the commands above),
`guard` (merged into `hook`). The 0.4 `before_specify` prompt is gone: flow covers "build the next
epic". From 0.6 `before_specify` runs the answers command instead, which says nothing in a project
without a blueprint and, with one, only grounds the defaults of a description about its product.

Events: `session_start`, `pre_tool_use` (matcher `Edit|Write|MultiEdit|NotebookEdit|Bash|Skill` in Claude
Code; `run_command|edit_file|write_file|...` in Antigravity `.agents/hooks.json`) and `stop` all point at
`speckit.blueprint.hook`.

## Lifecycle and next step

Epic states: `not-compiled`, `compiled`, `stale`, `tasked`, `in-progress`, `implemented`, `done`,
`retired`, and two overlays: `blocked` (a dependency is not done in this checkout) and `started` (not
compiled in this checkout, but its hub branch exists, locally other than the branch this checkout is on, or
on a remote: in progress on that branch). `next` is the first epic in delivery order that is none of these
and is compiled in this checkout, so an epic in progress is finished before another starts; without one, the
first in delivery order that is none of these. When every remaining epic is blocked or started,
`next.command` is `wait` with the reason. Script steps appear as `next.command` `migrate` or `bootstrap` with the exact command in
`next.run`; they run before any epic. When the next epic changes repositories that are not on this
machine, `next` lists them (`missing_repositories`) with the command that clones them (`next.setup`).

Delivery order is the blueprint's epic order table (§16.1 of the template: the first table with an
`Order` and an `Epic` column), by the Order number; rows without a number go last and rows with the same
number keep their places. An Epic cell names the epic it starts with (`E20 Workspace branches`, `**E20**`,
`Epic 20 — …`) and any joined to it (`E05, E06 …`). The epics the table leaves out follow it, in blueprint
order. Without such a table, delivery order is blueprint order. Either way an epic's dependencies in the
same blueprint that are not done move right before it: an epic an amendment appended, which an earlier
epic now depends on, is built before that one rather than after every epic that happens to be free.
Status reports the order as `epic_order` (`source`: `table` or `blueprint`), and a `next` that compiles
an epic names the epics waiting for it. The table decides because it is where the blueprint states the
order and the reasons; the epics' places in the file only record when each was written.

A `retired` epic (see the conventions above) is never built: it is not in the delivery order, so it is
never `next`, and it carries no overlay. A dependency on it counts as met,
since it will never be done and the epic waiting for it would otherwise wait forever; status names it in
`depends_on_retired`, because the amendment that retired the epic
should have taken it out of that **Depends on**. Compile refuses a retired epic and `stale` leaves it out,
so an amendment never recompiles it. One compiled before it was retired keeps its `feature_directory`
and task counts in status: what was built for it is the user's to decide.

A started epic is skipped, not continued, because status cannot tell a teammate's branch from your own
from another machine; the brief says how to continue it (by checking out its branch),
and the flow asks. Without this overlay a checkout on the base branch would offer to compile the epic
again, which matters most in the plainest setup: one repository, a branch per feature (Spec Kit's git
extension), and a review pending on the epic's branch while the next epic starts from main. When the base
branch, local or remote, already has the epic's folder (`started.merged_into`), the brief asks for a pull
or merge instead. `workspace setup` fetches with `--prune`, so branches deleted after their merge stop
showing.

A dependency is done when its feature folder in *this* checkout says `Status: DONE` (a valid review, see
below). Since a branch only builds on what is merged into it, this is the right test for one repository;
for several, the hub branch of an epic is merged last, after every repository branch, so a DONE visible
in the hub implies the code is merged everywhere.

The constitution has a sixth state, `outdated`: the content hash of the configured sections and the fixed
principles differs from the one recorded in the managed block. `next` is then bootstrap, before anything else.

`Status: DONE` counts only when review.md has an `AC evidence` entry for every `AC-n` of every story of
the epic; otherwise status reports the epic `implemented` with the missing ACs. The one exception is a
review written before 0.5, when any DONE counted: `migrate` records it (`review_before_0_5` in the trace,
with review.md's hash), and it counts while review.md is unchanged. Status marks such an epic
`review_before_0_5`; an edited review, or one finished after the migration, needs the evidence.

One entry may name several ACs of its story: a range (`AC-1 to AC-5`, `AC-1 to 5`, `AC-1 through AC-5`,
`AC-1–AC-4`, `AC-1–4`, `AC-1…3`, `AC-1...3`) counts for every AC in it, a pair (`AC-5/6`) for both. A
number ends where its digits do: `AC-12` never counts for `AC-1`, nor `AC-1` for `AC-12`.

## Answers from the blueprint

Spec Kit's commands propose answers "based on best practices". In a blueprint feature the blueprint
already decided them with evidence, so a model's guess there is a silent deviation. Four layers:

- **Rules every session and subagent loads:** constitution principle VI, the `CLAUDE.md` block, the
  session-start brief and conventions §8. Defaults carry a tag in the bundled skill's evidence style:
  `[BLUEPRINT — §12.4 ENT-Order]`, or `[NOT IN BLUEPRINT — searched: …]` with the suggestion marked as the
  model's own. An accepted answer becomes an amendment (product) or a decision record (technical).
- **Hooks at each questioning step:** `before_specify/clarify/plan/tasks/analyze/checklist` run
  `speckit.blueprint.answers` (`optional: false`). Its facts (`blueprint.py answers --step S`): for the
  active compiled feature, where to look (feature folder, decisions log, `search`/`find`/`section`), the
  epic's open questions with their defaults, and where answers are recorded; before specify or plan
  elsewhere in a project with a blueprint, the products and their epics. Otherwise `applies: false`.
- **Script support:** `blueprint.py search <words>` returns blueprint lines with the section and the ID
  (definition, story, `AC-n`) to cite, so a citation does not mean reading the blueprint.
- **A Stop check:** in a blueprint feature, a reply whose `**Recommended:**`, `**Suggested:**` or
  `**Suggested Answers**` carries neither tag is sent back once (`stop_hook_active` stops a loop).
  Translated markers pass (fail open). Tied to `guard`.

Rejected: Spec Kit presets that rewrite the core commands (they would fork the core text), a PreToolUse
check on AskUserQuestion (it cannot tell a product question from "commit now?"), and SubagentStart
context (Spec Kit has no such event).

## Review loop

A reviewer that fixes as it goes stops looking while it fixes, and judges its own fixes. So review and
fix are split:

- **Pass:** a dedicated `review` subagent at `effort.review` (default max, reused across passes in the
  bounded pool) runs `require-effort review --pass N`, goes through every story, AC, checklist item
  (`CL-n`, file order) and Definition of Done line (`DoD-n`, the trace's `dod`) to the end, and writes
  `### Pass N` under `## Review passes` in review.md: coverage lines, then `Findings: n|none` and a table
  of `RVN-k` rows. It fixes nothing; the bundled skill's "stop at the first unanswered item and fix it" is for an
  author's self-review.
- **Fix:** the session that ran the review fixes every finding at its own level (the user's choice, not
  a guaranteed step), marks each row `fixed: …`, and starts the next pass. Only the user accepts a finding.
- **Stop:** a complete pass with no finding (it writes `Status: DONE` and the handoff), `review_passes`
  passes in one run (default 5), no progress, or only findings the user must decide.
- **Enforcement:** the hook registers the subagent (`agent_id`) as pass N on the board (updating the same
  entry when reused across passes); it then refuses it any write but its feature's review.md (even in code
  repositories outside the hub) and commands that change the work (`git add/commit/checkout/…`, `sed -i`). Status counts
  `Status: DONE` for a folder whose trace has `review_loop` only when the last pass names every AC and
  checklist item of every story and every DoD line, and has no open or fixed finding. A findings table
  is never AC evidence. Folders compiled before 0.6 keep the 0.5 rule.

## Building an epic in segments

- **Graph.** tasks.md keeps Spec Kit's format; dependencies use the tasks template's suffix
  `(depends on T012, T013)`, earlier tasks only. Defaults reproduce today's order: a task depends on the
  one before it, a `[P]` task on the task before its group, the task after a group on the whole group, a
  `[P]` group never spans phases. Barriers: Setup and Foundational before every story and Polish task,
  every story before Polish. Two unordered tasks naming the same file (`(repository, path)`, a folder
  covers what is under it) are ordered by ID. Spec Kit and `TASK_LINE_RE` keep parsing the lines cleanly.
- **Plan** (`tasks_graph.py`, pure): Kahn's order over the open tasks (ticked ones are satisfied), the
  transitive closure as bitsets, and series cuts: a cut after position i is valid iff every task before
  it is an ancestor of every task after it (true in every linear extension, so one order finds all).
  Each block between cuts splits into components of the comparability graph plus shared files; one
  component, or a task with no file, keeps it serial. Chains under `min_chain_tasks` join the smallest
  other chain; more than `max_parallel` are packed largest-first. Neighbouring serial blocks merge, so
  serial work is one segment.
- **Bounded reusable builder pool.** The trunk and each join are segments like the chains, never the
  orchestrator's work. Instead of cold-starting a brand-new subagent for every stage, `segments next`
  assigns up to `max_parallel` reusable builder slots: idle warm builders from completed stages receive
  `action: resume` + `reuse_agent` and keep their loaded skills (`pool_skills`), avoiding repeated
  context-copy overhead while still refusing concurrent segments in the same builder. `--retry` retires a
  dead builder (`retired_agents`) so it is never reused and cannot write or reclaim a segment. Knowledge
  also passes through `segment done` notes, which every later brief prints.
- **Effort.** The PreToolUse hook writes the session's `effort.level` (and session, transcript,
  permission mode) to the board's `build_pending` when the session runs `segments start|next`; those
  commands print it as each Agent call's `effort`, which survives resumes. A subagent's `segment start`
  is refused below the run's level (environment variable, cap or model named as the cause). Without
  effort in the hook input nothing is blocked. This is not an `effort:` step: implement stays at the
  session's level, which is what the segments get.
- **Board.** `builds[<worktree>::<feature>]`: the run (plan, stages, current stage, segments with tasks,
  files, absolute paths, leases, status, agent, questions, answers, notes, joins, effort, skills);
  `builders[agent_id]`: run, segment, skills loaded (from PreToolUse on `Skill`). A builder may write a
  path not declared by another segment of the current stage that is not done (it is leased to it), but
  never tasks.md (`tick`), build.md, review.md, compiled files, the decisions log (`decision add`) or a
  blueprint; no git command that changes the index, branch or history; no package install in a parallel
  stage. While a stage has a running segment, the session and unregistered subagents cannot write inside
  the run's roots. Bash cannot be confined further (generators, scripts): the brief says so, the join's
  gate and the review catch the rest.
- **Shared tree.** v1 builds every segment in the epic's working tree: file-disjoint chains, leases and
  scoped checks; the full gate runs at the join, a red join adds a fix segment.
- **Relay.** `segment ask` stores questions (`Q-<S>-n`, task, closed/open, options, default with its tag)
  and sets the segment `waiting`; `segments status` lists every waiting question so the session asks
  them all at once; `segments answer` records them and prints the text and agent to SendMessage.
- **Bounded reusable pool.** `segments next` tracks idle warm builders from completed stages and returns
  `action: resume` + `reuse_agent` instead of spawning cold subagents, preserving loaded skills via
  `pool_skills` while still refusing concurrent segments in the same builder. `--retry` retires dead
  agents so they are replaced cleanly.

## Epic-scoped IDs

- Decisions taken while building are epic-scoped: `DR-E08-1` (`DESK:DR-E08-1` in shared files), so
  branches never collide. Amendments made on an epic branch are `A-E08-1`; blueprint-wide `A-nn` and
  `DR-nn` are for the integration branch. Logs are append-only tables; a merge conflict there is resolved
  by keeping both rows.

  This relaxes the earlier proposal (blueprint edits only on the integration branch): in practice
  amendments are found mid-epic (evida desk: A-30 to A-42 during E06–E08), and scoped IDs remove the
  collision without stopping the epic.

## A machine, or one repository on its own

Someone with only a code repository (a new machine, a new teammate, a cloud session that clones one
repository) cannot build a feature from it: the spec, tasks, constitution and board are in the
hub. That is deliberate. The hub is the workspace's manifest repository, the pattern multi-repository
projects use (Android's `repo`, Zephyr's `west`): it lists every repository and rebuilds the workspace
with one command.

- **Getting there is one clone.** Clone the hub next to the repository; paths default to `../<name>`, so
  the hub finds it. `blueprint.py workspace setup [epic]` clones the missing repositories from their
  `remote` and fetches the others (`GIT_TERMINAL_PROMPT=0`: a missing credential fails instead of
  hanging). Then check out the epic's branch to continue pushed work.
- **Finding the hub.** `blueprint.py workspace link` writes a managed block
  (`<!-- speckit-blueprint:hub:start id=<hub> -->`) into each code repository's `CLAUDE.md` (and `AGENTS.md`
  when `.agents/` exists): which hub specifies its features, the clone command, and that features are built
  from there. The command never commits; the block is the only thing the extension writes into a code
  repository, and only when asked.
- **Not supported:** building without access to the hub (give read access: the hub holds documents; a
  repository whose people must not see the hub is not part of the workspace), and a repository leaving
  the workspace (it becomes a hub of its own; copy the spec folders it needs by hand).

Rejected: keeping the compiled specs in the code repositories (with the blueprints in the hub), a hybrid
where single-repository epics keep their specs in their repository, git submodules of the hub, and
read-only copies of the spec in each repository. On the first real project (51 epics), 32 change one
code repository, 15 change two or three and 4 only the hub. Specs in the repositories would serve the
first group and split or copy the second; every repository would need Spec Kit, the extension and a
constitution copy; status, the board and the decisions log would be scattered across
repositories; and the hub would still be needed to compile, amend or record a decision. All of that to
save one clone.

## Guaranteed effort

- `effort:` lists only the steps that must run at a set level (default discover, amend, review: max).
  Every other step runs at the session's level with no stop and no hint.
- Those steps run their reasoning in a subagent started with the Agent tool's `effort` (and `model`, from
  `effort_model`) parameters, which apply to the whole subagent run and survive a resume. Subagents cannot
  ask the user anything, so discover and amend split into rounds: the subagent works up to a checkpoint
  and returns; the main session asks; the answer goes back to the same subagent (resume) or, after a lost
  session, to a new one that reads the checkpoint files (`<blueprint folder>/discovery/`).
- Verification (deterministic): the subagent's first command is `blueprint.py require-effort <step>`. The
  PreToolUse hook reads the real level from its input (`effort.level`) and blocks the command when it is
  lower, naming the cause (`CLAUDE_CODE_EFFORT_LEVEL`, an organization cap, the model). The guard also
  refuses an Edit/Write of a blueprint file, or of `Status: DONE` into review.md, below the configured
  level. When the hook input carries no effort (older Claude Code), nothing is blocked.
- The fixes between review passes are deliberately not a guaranteed step: they follow a decided list,
  so they run at whatever level the user chose for the session.

## Antigravity compatibility

`speckit-blueprint` supports both Claude Code and Antigravity (`specify init --integration agy`):

- **Skills & Spec Kit hooks:** `specify` installs the extension's commands into `.agents/skills/speckit-<name>/SKILL.md`
  and wires all Spec Kit lifecycle hooks (`before_*`, `after_tasks`, `before_implement`, `after_implement`).
- **Lifecycle hooks (`.agents/hooks.json`):** `blueprint.py hooks install --target agy` (and `bootstrap` when
  `.agents/` exists) registers `SessionStart`, `PreToolUse` and `Stop` under the `"speckit-blueprint"` key
  without disturbing other hooks. `blueprint.py hook` auto-detects Antigravity's camelCase protojson payloads,
  normalizes Antigravity tools (`run_command`, `edit_file`, `write_file`, `read_file`, etc.), tracks subagents
  by `conversationId` for review-pass and segment isolation, reads the last assistant message from
  `transcriptPath` on `Stop`, and responds with strict protojson on stdout and exit `0`.
- **Rules (`AGENTS.md`):** with `agents_md: auto` (default), `bootstrap` and `workspace link` maintain the
  managed blueprint/hub block in `AGENTS.md` whenever `.agents/` or `AGENTS.md` exists (alongside `CLAUDE.md`).

## Migration and versioning

- Semver; this release is 0.7.0 (0.5.0 was breaking). 1.0.0 after the first stable external release.
- `blueprint.py migrate [--apply]` (dry run by default) upgrades a project to schema 2: adds `schema: 2`;
  turns `sources` paths into `repositories:` entries; converts `**Target repositories**` +
  prose `**Repositories**` into the table (keeping explicit branch names in the Branch column); adds
  `blueprint_id` to traces that lack it; adds ids to unmarked managed blocks. It prints what it could not
  convert. The runtime no longer guesses for legacy layouts; status reports `migration_needed`.
- The conversion is not a change to what a compiled epic was built from. When a trace's `epic_sha`
  matches the epic's text before the conversion, migrate moves it to the converted text and adds an
  `accepted` entry, as `blueprint.py accept` would; a trace that already differed keeps its hash, so the
  earlier change stays reported.
- A folder compiled before 0.5 is one whose trace has no `acs` (compile writes it since 0.5). Migrate
  records its review then (`review_before_0_5`: the status, the hash of a DONE review, the date), for
  every such folder, so a review finished after the migration is told apart and held to the evidence
  rule. Status reports folders without the record as `migration_needed`, which brings a project
  migrated with 0.5.0 back to migrate.

## Later

- **Spec Kit passes skill frontmatter through.** Spec Kit rebuilds an extension command's SKILL.md
  frontmatter (name, description, compatibility, metadata) and sets `user-invocable: true` and
  `disable-model-invocation: false` itself, so an extension cannot set `effort`, `model` or hide its
  internal `hook` command. A small core change would let `review` carry `effort: max` directly and
  keep `hook` out of the `/` menu and the model's skill list.
- **Headless runs.** Spec Kit 1.3.3 workflows take a per-step `reasoning_effort` (Claude: `--effort`). A
  workflow per epic (compile as a shell step, then tasks, analyze, implement, review, a human gate) would
  give unattended runs the same guarantees without subagents.
