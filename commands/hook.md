---
description: "Internal: speckit-blueprint's handler for Claude Code and Antigravity events (session start, tool use, stop). Not meant to be run by hand."
scripts:
  py: scripts/blueprint.py hook
---

# Blueprint event handler (internal)

This command exists so Spec Kit (Claude Code `.claude/settings.json`) and Antigravity (`.agents/hooks.json`,
installed by `blueprint.py hooks install` or `blueprint.py bootstrap`) can run `blueprint.py hook` on
`SessionStart`, `PreToolUse` and `Stop`. The script detects the host's JSON format automatically and:

- at session start, registers the session and prints (or injects, in Antigravity) a short status block;
- before a tool runs, blocks hand edits of compiled files and managed blocks, writes of a new blueprint
  without `Time budget` and `Max parallel`, writes of a blueprint or a DONE review below the guaranteed
  effort, and a `require-effort` command below it;
- before a tool runs in a review pass's subagent, refuses any write but the feature's review.md and
  commands that change the work;
- before a tool runs in a build in segments, records the session's effort on `segments start|next`,
  registers a subagent's `segment start <S>` as that segment's one builder (refused below the session's
  effort or when another subagent holds it), and keeps each builder to its own files, out of git, out
  of the bookkeeping and compiled files, and (in a parallel stage) away from package installs; while a
  stage runs, nobody else writes in the project;
- when a turn stops, registers the session and, in a blueprint feature, sends back once a Spec Kit
  recommendation that names no source.

If you were invoked directly: explain this and stop. The guard can be switched off with `guard: false`
in `.specify/extensions/blueprint/blueprint-config.yml`.
