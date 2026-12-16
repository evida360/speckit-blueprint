"""Tests for Antigravity (AGY) compatibility and dashboard/metrics removal."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from test_blueprint import ProjectTest  # noqa: E402
from test_segments import SCRIPT_CMD, TASKS  # noqa: E402


class AntigravityHooksAndBootstrapTest(ProjectTest):
    def agy_hook(self, payload: dict, explicit: str | None = None):
        args = ["hook", explicit] if explicit else ["hook"]
        res = self.run_cli(*args, stdin=json.dumps(payload), check=False)
        self.assertEqual(res.returncode, 0, f"Antigravity hooks must exit 0 (stdout={res.stdout!r}, stderr={res.stderr!r})")
        return json.loads(res.stdout)

    def test_hooks_install_and_bootstrap_with_agents_dir(self):
        (self.tmp / ".agents").mkdir()
        (self.tmp / ".agents" / "hooks.json").write_text(json.dumps({"other-plugin": {"Stop": []}}))

        rep = self.json_cli("bootstrap")
        self.assertIn("AGENTS.md managed block updated", rep["agents_md"])
        self.assertTrue((self.tmp / "AGENTS.md").is_file())
        self.assertIn("speckit-blueprint:start", (self.tmp / "AGENTS.md").read_text())

        hooks_file = self.tmp / ".agents" / "hooks.json"
        self.assertTrue(hooks_file.is_file())
        data = json.loads(hooks_file.read_text())
        self.assertIn("other-plugin", data)  # preserved
        entry = data["speckit-blueprint"]
        self.assertIn("SessionStart", entry)
        self.assertIn("PreToolUse", entry)
        self.assertIn("Stop", entry)
        self.assertIn("run_command", entry["PreToolUse"][0]["matcher"])
        self.assertIn("edit_file", entry["PreToolUse"][0]["matcher"])

        # Idempotent standalone install
        res = self.json_cli("hooks", "install", "--target", "agy")
        self.assertEqual(res["agy"]["status"], "unchanged")

    def test_bootstrap_skips_agents_md_when_no_agents_dir(self):
        rep = self.json_cli("bootstrap")
        self.assertNotIn("agents_md", rep)
        self.assertFalse((self.tmp / "AGENTS.md").exists())
        self.assertFalse((self.tmp / ".agents" / "hooks.json").exists())

    def test_session_start_and_guard_protojson(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")

        # SessionStart returns injectSteps systemMessage
        out = self.agy_hook({
            "hookEventName": "SessionStart",
            "conversationId": "agy-conv-1",
            "cwd": str(self.tmp),
            "workspacePaths": [str(self.tmp)],
        })
        self.assertIn("injectSteps", out)
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("E01", msg)

        # PreToolUse blocks edit_file on compiled spec.md with decision: deny + exit 0
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "agy-conv-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "t1", "name": "edit_file", "args": {"Path": str(feat / "spec.md"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("compiled from the blueprint", out.get("reason", ""))

        # PreToolUse allows edit_file on tasks.md with {}
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "agy-conv-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "t2", "name": "edit_file", "args": {"Path": str(feat / "tasks.md"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out, {})

    def test_stop_reads_transcript_and_respects_continuation_active(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        tr = self.tmp / "transcript.jsonl"
        tr.write_text(json.dumps({
            "role": "assistant",
            "content": "**Recommended:** Option A — use floats for money.",
        }) + "\n")

        out = self.agy_hook({
            "hookEventName": "Stop",
            "conversationId": "agy-conv-2",
            "cwd": str(self.tmp),
            "transcriptPath": str(tr),
            "continuationActive": False,
        })
        self.assertEqual(out.get("decision"), "continue")
        self.assertIn("names no source", out.get("reason", ""))

        # Once continuationActive is True, allow stop
        out2 = self.agy_hook({
            "hookEventName": "Stop",
            "conversationId": "agy-conv-2",
            "cwd": str(self.tmp),
            "transcriptPath": str(tr),
            "continuationActive": True,
        })
        self.assertEqual(out2, {})

    def test_review_pass_isolation_in_antigravity(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")

        # Pass 1 registers rev-1
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "rev-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "c1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} require-effort review --pass 1"}},
        })
        self.assertEqual(out, {})

        # Reviewer cannot edit source code
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "rev-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "c2", "name": "write_file", "args": {"Path": str(self.tmp / "src" / "app.py"), "Content": "x"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        # Reviewer can write review.md
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "rev-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "c3", "name": "write_file", "args": {"Path": str(feat / "review.md"), "Content": "Status: IN PROGRESS\n"}},
        })
        self.assertEqual(out, {})

        # Same reviewer can be reused for pass 2 (bounded pool) and stays blocked from writing source code
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "rev-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "c4", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} require-effort review --pass 2"}},
        })
        self.assertEqual(out, {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "rev-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "c5", "name": "write_file", "args": {"Path": str(self.tmp / "src" / "app.py"), "Content": "y"}},
        })
        self.assertEqual(out.get("decision"), "deny")

    def test_segments_and_skill_gate_in_antigravity(self):
        self.configure("build:\n  mode: segments\n  skills: [frontend-design]\n")
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        (feat / "tasks.md").write_text(TASKS)

        # Orchestrator records its session on segments start
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "o1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segments start"}},
        })
        self.assertEqual(out, {})
        self.json_cli("segments", "start")

        # Orchestrator itself cannot claim S1
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "o2", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("invoke_subagent", out.get("reason", ""))

        # Subagent claims S1
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "s1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.assertEqual(out, {})

        # Subagent edit is blocked before reading SKILL.md
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "s2", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("frontend-design", out.get("reason", ""))

        # Reading SKILL.md satisfies the skill gate
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "s3", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "frontend-design" / "SKILL.md")}},
        })
        self.assertEqual(out, {})

        # Now subagent edit is allowed
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "s4", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out, {})

        # Orchestrator still cannot write while segment runs
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "o3", "name": "write_file", "args": {"Path": str(self.tmp / "src" / "other.ts"), "Content": "x"}},
        })
        self.assertEqual(out.get("decision"), "deny")

    def test_dashboard_metrics_estimate_statusline_removed(self):
        for cmd in ("dashboard", "statusline", "metrics", "estimate"):
            res = self.run_cli(cmd, check=False)
            self.assertNotEqual(res.returncode, 0, f"{cmd} should be removed")
            self.assertIn("unknown command", res.stderr)

    def test_strict_discovery_time_budget_guard(self):
        # Remove existing blueprint to simulate new-product discovery
        (self.tmp / "docs" / "BLUEPRINT.md").unlink()
        disc = self.tmp / "docs" / "discovery"
        disc.mkdir(parents=True, exist_ok=True)
        brief_p = disc / "brief.md"

        # Writing brief.md IS allowed first so the user sees the Decision Brief before giving numbers
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "b1", "name": "write_file", "args": {"Path": str(brief_p), "Content": "# Decision Brief"}},
        })
        self.assertEqual(out, {})

        # Writing a new BLUEPRINT.md without Time budget + Max parallel is blocked
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "b2", "name": "write_file", "args": {"Path": str(self.tmp / "docs" / "BLUEPRINT.md"), "Content": "# BP"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("Time budget", out.get("reason", ""))
        self.assertIn("Max parallel", out.get("reason", ""))

        # Having only Time budget (missing Max parallel) or out-of-range Max parallel (9) is still blocked
        brief_p.write_text("- **Time budget**: 2 weeks [STATED]\n- **Max parallel**: 9 [STATED]\n")
        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(self.tmp / "docs" / "BLUEPRINT.md"), "content": "# BP"},
            "effort": {"level": "max"},
        }), check=False)
        self.assertEqual(res.returncode, 2)
        self.assertIn("Max parallel", res.stderr)

        # Once BOTH are explicitly stated, writing BLUEPRINT.md is allowed
        brief_p.write_text("- **Time budget**: 2 weeks [STATED]\n- **Max parallel**: 3 [STATED]\n")
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "b4", "name": "write_file", "args": {"Path": str(self.tmp / "docs" / "BLUEPRINT.md"), "Content": "# BP"}},
        })
        self.assertEqual(out, {})

    def test_default_hybrid_agents_and_segments_and_removed_worktrees(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        (feat / "tasks.md").write_text(TASKS)

        # Out-of-the-box defaults: build.mode == segments + dynamic host-agnostic agents matrix
        st = self.json_cli("status")
        self.assertEqual(st["agents"]["discover"], {"model": "inherit", "effort": "max", "tier": "heavy", "skills": []})
        self.assertEqual(st["agents"]["builder"], {"model": "inherit", "effort": "medium", "tier": "fast", "skills": []})
        self.assertEqual(st["agents"]["review"], {"model": "inherit", "effort": "max", "tier": "heavy", "skills": []})
        self.assertEqual(st["agents"]["design"], {"model": "inherit", "effort": "high", "tier": "high", "skills": []})
        self.assertEqual(st["agents"]["specialist"], {"model": "inherit", "effort": "high", "tier": "high", "skills": []})

        # Dynamic model names, per-role skills, and cross-harness project domain skill discovery
        (self.tmp / ".agents" / "skills" / "frontend-design").mkdir(parents=True, exist_ok=True)
        (self.tmp / ".agents" / "skills" / "frontend-design" / "SKILL.md").write_text("# Frontend Design\n")
        (self.tmp / ".codex" / "skills" / "go-clean").mkdir(parents=True, exist_ok=True)
        (self.tmp / ".codex" / "skills" / "go-clean" / "SKILL.md").write_text("# Go Clean\n")
        (self.tmp / ".gemini" / "skills" / "prompt-evals").mkdir(parents=True, exist_ok=True)
        (self.tmp / ".gemini" / "skills" / "prompt-evals" / "SKILL.md").write_text("# Prompt Evals\n")
        (self.tmp / ".agents" / "skills" / "speckit-tasks").mkdir(parents=True, exist_ok=True)
        (self.tmp / ".agents" / "skills" / "speckit-tasks" / "SKILL.md").write_text("# SpecKit internal\n")
        self.configure(
            "agents:\n"
            "  discover: {model: gemini-4-neon, effort: max, models: {claude: opus, agy: gemini-4-neon}}\n"
            "  builder: {model: gemini-4-carbon, effort: medium, models: {claude: sonnet, agy: gemini-4-carbon}, skills: [go-clean]}\n"
            "  design: {model: gemini-4-neon, effort: high, skills: [frontend-design]}\n"
            "  ai_engineer: {model: gpt-5.4, effort: high, skills: [prompt-evals]}\n"
        )
        ctx = self.json_cli("context")
        self.assertEqual(ctx["build"]["mode"], "segments")
        self.assertEqual(ctx["build"]["agent"]["model"], "gemini-4-carbon")
        self.assertEqual(ctx["agents"]["discover"]["models"], {"claude": "opus", "agy": "gemini-4-neon"})
        self.assertEqual(ctx["agents"]["design"]["skills"], ["frontend-design"])
        self.assertEqual(ctx["agents"]["ai_engineer"], {"model": "gpt-5.4", "effort": "high", "skills": ["prompt-evals"]})
        self.assertEqual(ctx["available_skills"], ["frontend-design", "go-clean", "prompt-evals"])  # speckit-* excluded

        # segments start + next works without configuring build.mode, and emits dynamic model/models/effort
        self.json_cli("segments", "start")
        nxt = self.json_cli("segments", "next")
        self.assertEqual(nxt["start"][0]["model"], "gemini-4-carbon")
        self.assertEqual(nxt["start"][0]["models"], {"claude": "sonnet", "agy": "gemini-4-carbon"})
        self.assertEqual(nxt["start"][0]["effort"], "medium")

        # worktree parallel-epics and claims commands are removed
        self.assertNotEqual(self.run_cli("claims", check=False).returncode, 0)
        self.assertNotEqual(self.run_cli("workspace", "E01", "--create", check=False).returncode, 0)

    def test_harness_agnostic_rules_files_and_generic_tools(self):
        self.configure("rules_files: [GEMINI.md]\n")
        rep = self.json_cli("bootstrap")
        self.assertIn("GEMINI.md managed block updated", rep["rules_files"])
        self.assertTrue((self.tmp / "GEMINI.md").is_file())
        self.assertIn("speckit-blueprint:start", (self.tmp / "GEMINI.md").read_text())

        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        # Generic harness tool name (`str_replace_editor`) is also guarded on compiled files
        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "str_replace_editor",
            "tool_input": {"path": str(feat / "spec.md"), "old_str": "a", "new_str": "b"},
        }), check=False)
        self.assertEqual(res.returncode, 2)
        self.assertIn("compiled from the blueprint", res.stderr)

    def test_reusable_builder_pool_and_roles_needed(self):
        self.configure("build:\n  mode: segments\n  skills: [frontend-design]\n")
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        (feat / "tasks.md").write_text(TASKS + "\n- [ ] T012 [US2] Add Dockerfile and LLM prompt eval in `Dockerfile`\n")

        # roles_needed deterministically activates design (SCR-01) and specialist (ai + devops) with pool_max: 1 and role guides
        ctx = self.json_cli("context")
        roles = ctx["roles_needed"]
        self.assertEqual(roles["builder"]["pool_max"], 3)
        self.assertTrue(roles["builder"]["reusable"])
        self.assertEqual(roles["design"]["pool_max"], 1)
        self.assertEqual(roles["specialist"]["pool_max"], 1)
        self.assertEqual(sorted(roles["specialist"]["domains"]), ["ai", "devops"])
        repo_root = TESTS_DIR.parent
        for rname in ("builder", "review", "design", "specialist"):
            rel = roles[rname]["guide"].replace(".specify/extensions/blueprint/", "")
            self.assertTrue((repo_root / rel).is_file(), f"missing guide for {rname}: {rel}")

        # Stage 1: sub-1 spawns, loads skill, finishes S1
        (feat / "tasks.md").write_text(TASKS)
        self.json_cli("segments", "start")
        nxt1 = self.json_cli("segments", "next")
        self.assertEqual(nxt1["start"][0]["action"], "spawn")
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-1", "cwd": str(self.tmp),
            "toolCall": {"id": "p1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-1", "cwd": str(self.tmp),
            "toolCall": {"id": "p2", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "frontend-design" / "SKILL.md")}},
        })
        self.json_cli("tick", "T002", "T003", "T004", "T005")
        self.run_cli("segment", "done", "S1", stdin="done S1")
        self.json_cli("segments", "join")

        # Stage 2 (S2a || S2b): S2a REUSES warm sub-1 (no context copy!), S2b spawns sub-2
        nxt2 = self.json_cli("segments", "next")
        by_seg = {x["segment"]: x for x in nxt2["start"]}
        self.assertEqual(by_seg["S2a"]["action"], "resume")
        self.assertEqual(by_seg["S2a"]["reuse_agent"], "sub-1")
        self.assertEqual(by_seg["S2b"]["action"], "spawn")

        # sub-1 claims S2a AND keeps its loaded skills without re-reading SKILL.md
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-1", "cwd": str(self.tmp),
            "toolCall": {"id": "p3", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2a"}},
        })
        self.assertEqual(out, {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-1", "cwd": str(self.tmp),
            "toolCall": {"id": "p4", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "sale" / "model.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out, {})

        # sub-1 STILL cannot claim concurrent S2b while S2a is running
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-1", "cwd": str(self.tmp),
            "toolCall": {"id": "p5", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2b"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("this subagent builds S2a", out.get("reason", ""))

        # Retrying S2a retires sub-1 so it is NOT reused in idle_pool and cannot write
        nxt_retry = self.json_cli("segments", "next", "--retry", "S2a")
        self.assertEqual(nxt_retry["start"][0]["action"], "spawn")
        self.assertNotIn("reuse_agent", nxt_retry["start"][0])

    def test_review_findings_regressions(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")

        # 1. apply_patch guard catches compiled spec.md
        patch = f"*** Begin Patch\n*** Update File: {feat / 'spec.md'}\n@@\n-a\n+b\n*** End Patch\n"
        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"patch": patch},
        }), check=False)
        self.assertEqual(res.returncode, 2)
        self.assertIn("compiled from the blueprint", res.stderr)

        # 2. Existing BLUEPRINT.md with old discovery/brief.md on disk is NOT blocked during amend
        disc = self.tmp / "docs" / "discovery"
        disc.mkdir(parents=True, exist_ok=True)
        (disc / "brief.md").write_text("# Old brief without Time budget\n")
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "amend-1", "cwd": str(self.tmp),
            "toolCall": {"id": "a1", "name": "edit_file", "args": {"Path": str(self.tmp / "docs" / "BLUEPRINT.md"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out, {})

        # 3. ConfigError in Antigravity hook returns valid protojson + exit 0
        self.configure("build:\n  mode: bogus\n")
        out = self.agy_hook({
            "hookEventName": "SessionStart", "conversationId": "bad-cfg", "cwd": str(self.tmp),
        })
        self.assertIn("injectSteps", out)
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "bad-cfg", "cwd": str(self.tmp),
            "toolCall": {"id": "x1", "name": "edit_file", "args": {"Path": str(feat / "tasks.md"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out, {})

        # 4. .local.yml deep-merges agents (even when models/skills absent in base) & respects precedence of effort vs agents
        self.configure("agents:\n  builder: {model: sonnet}\n  design: {model: opus, skills: [ui]}\n  review: {model: inherit, effort: max}\n")
        local_cfg = self.tmp / ".specify" / "extensions" / "blueprint" / "blueprint-config.local.yml"
        local_cfg.write_text("agents:\n  builder: {model: gemini-4-carbon, models: {agy: gemini-4-carbon}, skills: [go-clean]}\neffort:\n  review: session\n")
        st = self.json_cli("status")
        self.assertEqual(st["agents"]["builder"]["model"], "gemini-4-carbon")
        self.assertEqual(st["agents"]["builder"]["models"], {"agy": "gemini-4-carbon"})
        self.assertEqual(st["agents"]["builder"]["skills"], ["go-clean"])
        self.assertEqual(st["agents"]["design"]["skills"], ["ui"])
        self.assertNotIn("review", st["effort"])  # .local.yml effort: session wins over base agents.review.effort: max
        self.assertEqual(st["agents"]["review"]["effort"], "session")
        local_cfg.unlink()

        # 5. rules_files rejects path traversal and creates nested parent dirs
        self.configure("rules_files: [../outside.md]\n")
        self.assertNotEqual(self.run_cli("status", check=False).returncode, 0)
        self.configure("rules_files: [.gemini/GEMINI.md]\n")
        self.json_cli("bootstrap")
        self.assertTrue((self.tmp / ".gemini" / "GEMINI.md").is_file())

        # 6. git -C ../repo commit is caught for reviewer & apply_patch Move to: is guarded
        self.configure("")
        move_patch = f"*** Begin Patch\n*** Update File: src/a.txt\n*** Move to: {feat / 'spec.md'}\n@@\n-a\n+b\n*** End Patch\n"
        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": "apply_patch", "tool_input": {"patch": move_patch},
        }), check=False)
        self.assertEqual(res.returncode, 2)
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-git", "cwd": str(self.tmp),
            "toolCall": {"id": "r1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} require-effort review --pass 1"}},
        })
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-git", "cwd": str(self.tmp),
            "toolCall": {"id": "r2", "name": "run_command", "args": {"CommandLine": "git -C ../other commit -am x"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        # 7. Chained `segment start S1 && git commit` is caught by build_bash
        (feat / "tasks.md").write_text(TASKS)
        self.json_cli("segments", "start")
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "sub-chain", "cwd": str(self.tmp),
            "toolCall": {"id": "ch1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1 && git commit -am x"}},
        })
        self.assertEqual(out.get("decision"), "deny")

    def test_additive_skills_never_wiped_and_global_skill_discovery(self):
        self.configure(
            "agents:\n"
            "  builder: {model: inherit, effort: medium, skills: [clean-code]}\n"
            "  design: {model: inherit, effort: high, skills: [frontend-design]}\n"
            "  specialist: {model: inherit, effort: high, skills: [security-audit]}\n"
        )
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        (feat / "tasks.md").write_text(TASKS + "\n- [ ] T012 [US2] Add Dockerfile and LLM prompt eval in `Dockerfile`\n")

        # 1. With ZERO discovered project skills, default per-role skills are preserved (never wiped to [])
        ctx = self.json_cli("context")
        self.assertEqual(ctx["available_skills"], [])
        self.assertEqual(ctx["agents"]["builder"]["skills"], ["clean-code"])
        self.assertEqual(ctx["agents"]["design"]["skills"], ["frontend-design"])
        self.assertEqual(ctx["roles_needed"]["builder"]["skills"], ["clean-code"])
        self.assertEqual(ctx["roles_needed"]["design"]["skills"], ["frontend-design"])
        self.assertEqual(ctx["roles_needed"]["specialist"]["skills"], ["security-audit"])

        # 2. .local.yml skills append additively to base role skills (deduplicated, preserving order)
        local_cfg = self.tmp / ".specify" / "extensions" / "blueprint" / "blueprint-config.local.yml"
        local_cfg.write_text("agents:\n  design: {skills: [accessibility, frontend-design]}\n")
        ctx2 = self.json_cli("context")
        self.assertEqual(ctx2["agents"]["design"]["skills"], ["frontend-design", "accessibility"])
        self.assertEqual(ctx2["roles_needed"]["design"]["skills"], ["frontend-design", "accessibility"])
        local_cfg.unlink()

        # 3. discover_global_skills finds user-level skills across harness dirs and excludes speckit-*
        from unittest import mock
        from speckit_blueprint.facts import discover_global_skills

        fake_home = self.tmp / "fake_home"
        (fake_home / ".agents" / "skills" / "global-ui").mkdir(parents=True)
        (fake_home / ".agents" / "skills" / "global-ui" / "SKILL.md").write_text("# Global UI\n")
        (fake_home / ".gemini" / "config" / "plugins" / "design-tools" / "skills" / "design-use").mkdir(parents=True)
        (fake_home / ".gemini" / "config" / "plugins" / "design-tools" / "skills" / "design-use" / "SKILL.md").write_text("# Design tools\n")
        (fake_home / ".gemini" / "config" / "skills" / "speckit-plan").mkdir(parents=True)
        (fake_home / ".gemini" / "config" / "skills" / "speckit-plan" / "SKILL.md").write_text("# SpecKit\n")
        with mock.patch.object(Path, "home", return_value=fake_home):
            found = discover_global_skills()
        self.assertEqual(sorted(x["name"] for x in found), ["design-use", "global-ui"])

    def test_post_done_sibling_guard_str_replace_file_text_and_builder_prompt(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        (feat / "tasks.md").write_text(TASKS)

        # 1. str_replace_editor with file_text targeting compiled spec.md is blocked
        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "str_replace_editor",
            "tool_input": {"path": str(feat / "spec.md"), "file_text": "overwritten"},
        }), check=False)
        self.assertEqual(res.returncode, 2)
        self.assertIn("compiled from the blueprint", res.stderr)

        # 2. segments next prompt references references/roles/builder.md
        self.json_cli("segments", "start")
        nxt1 = self.json_cli("segments", "next")
        self.assertIn("references/roles/builder.md", nxt1["start"][0]["prompt"])

        # Complete Stage 1 (S1)
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "m1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.json_cli("tick", "T002", "T003", "T004", "T005")
        self.run_cli("segment", "done", "S1", stdin="done S1")
        self.json_cli("segments", "join")

        # Stage 2: b-1 resumes S2a, b-2 spawns S2b
        self.json_cli("segments", "next")
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "m2", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2a"}},
        })
        self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-2", "cwd": str(self.tmp),
            "toolCall": {"id": "m3", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2b"}},
        })

        # b-1 finishes S2a while sibling S2b is STILL running
        self.json_cli("tick", "T006", "T007", "T008")
        self.run_cli("segment", "done", "S2a", stdin="done S2a")

        # b-1 must STILL be blocked from running git commit while sibling S2b is active
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "m4", "name": "run_command", "args": {"CommandLine": "git commit -am sneaky"}},
        })
        self.assertEqual(out.get("decision"), "deny")

    def test_workspace_link_updates_claude_md_and_agents_md(self):
        sibling = self.tmp.parent / f"{self.tmp.name}-svc"
        sibling.mkdir(parents=True, exist_ok=True)
        (sibling / ".agents").mkdir(exist_ok=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(sibling, ignore_errors=True))
        self.configure(
            "repositories:\n"
            "  hub: {path: .}\n"
            f"  svc: {{path: ../{sibling.name}}}\n"
        )
        res = self.json_cli("workspace", "link")
        self.assertTrue((sibling / "CLAUDE.md").is_file())
        self.assertTrue((sibling / "AGENTS.md").is_file())
        self.assertIn("speckit-blueprint:hub:start", (sibling / "AGENTS.md").read_text())
        self.assertTrue(any(r.get("repository") == "svc" for r in res["repositories"]))

    def test_pro_review_regression_fixes(self):
        self.json_cli("bootstrap")
        self.json_cli("compile", "E01")
        feat = self.feature("E01")

        # 1. effort: {amend: session} allows amending an existing BLUEPRINT.md at medium effort (no fallback to discover: max)
        self.configure("effort:\n  discover: max\n  amend: session\n  review: session\neffort_model: opus\n")
        st = self.json_cli("status")
        # Without an explicit `agents:` block, effort: {review: session} syncs into agents.review.effort
        self.assertEqual(st["agents"]["review"]["effort"], "session")
        # Legacy effort_model syncs into agents.{discover,amend,review}.model
        self.assertEqual(st["agents"]["discover"]["model"], "opus")
        self.assertEqual(st["agents"]["review"]["model"], "opus")

        res = self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(self.tmp / "docs" / "BLUEPRINT.md"), "old_string": "a", "new_string": "b"},
            "effort": {"level": "medium"},
        }), check=False)
        self.assertEqual(res.returncode, 0, f"amend: session should allow medium effort: {res.stderr}")

        # 2. build.skills in .local.yml merges additively with base build.skills
        self.configure("build:\n  mode: segments\n  skills: [base-skill]\n")
        local_cfg = self.tmp / ".specify" / "extensions" / "blueprint" / "blueprint-config.local.yml"
        local_cfg.write_text("build:\n  skills: [local-skill, base-skill]\n")
        st2 = self.json_cli("status")
        self.assertEqual(st2["agents"]["builder"]["skills"], ["base-skill", "local-skill"])
        local_cfg.unlink()

        # 3. Explicit agents.builder.effort overrides Claude Code session effort in segments
        self.configure("agents:\n  builder: {model: inherit, effort: medium}\nbuild:\n  mode: segments\n")
        (feat / "tasks.md").write_text(TASKS)
        self.run_cli("hook", stdin=json.dumps({
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": f"{SCRIPT_CMD} segments start"},
            "effort": {"level": "high"}, "session_id": "s-high",
        }))
        started = self.json_cli("segments", "start")
        self.assertEqual(started["effort"], "medium")
        nxt = self.json_cli("segments", "next")
        self.assertEqual(nxt["start"][0]["effort"], "medium")

        # 4. Retired builder from --retry is blocked from reclaiming a segment AND blocked from writing immediately
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "dead-b", "cwd": str(self.tmp),
            "toolCall": {"id": "d1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        }), {})
        self.json_cli("segments", "next", "--retry", "S1")
        out_claim = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "dead-b", "cwd": str(self.tmp),
            "toolCall": {"id": "d2", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.assertEqual(out_claim.get("decision"), "deny")
        self.assertIn("retired", out_claim.get("reason", ""))
        out_write = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "dead-b", "cwd": str(self.tmp),
            "toolCall": {"id": "d3", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out_write.get("decision"), "deny")
        self.assertIn("retired", out_write.get("reason", ""))

    def test_runtime_asset_interaction_and_interactive_qa_guardrails(self):
        repo_root = TESTS_DIR.parent
        design_guide = (repo_root / "references" / "roles" / "design.md").read_text()
        review_cmd = (repo_root / "commands" / "review.md").read_text()
        conventions = (repo_root / "references" / "conventions.md").read_text()

        # UI Design QA & Review enforce zero 404 local assets and real interactive control checks
        self.assertIn("404", design_guide)
        self.assertIn("CORS", design_guide)
        self.assertIn("zero 404 local", review_cmd)
        self.assertIn("console/CORS", review_cmd)

        # Conventions mandate interactive Q&A tool (ask_question) when host provides one
        self.assertIn("ask_question", conventions)
        self.assertIn("Interactive Q&A UI", conventions)


if __name__ == "__main__":
    unittest.main()
