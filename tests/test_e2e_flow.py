"""End-to-end lifecycle test covering the full discovery -> Spec Kit -> parallel segments -> review flow."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from test_blueprint import DONE_REVIEW, FIXTURE, ProjectTest, clean_pass  # noqa: E402
from test_segments import SCRIPT_CMD, TASKS  # noqa: E402


class FullLifecycleE2ETest(ProjectTest):
    def agy_hook(self, payload: dict):
        res = self.run_cli("hook", stdin=json.dumps(payload), check=False)
        self.assertEqual(res.returncode, 0, f"hook must exit 0: stdout={res.stdout!r} stderr={res.stderr!r}")
        return json.loads(res.stdout)

    def test_full_end_to_end_lifecycle_discovery_to_done(self):
        # ------------------------------------------------------------------
        # 1. Discovery phase: strict post-brief Time budget & Max parallel guard
        # ------------------------------------------------------------------
        bp_path = self.tmp / "docs" / "BLUEPRINT.md"
        bp_path.unlink()  # start from scratch (no blueprint yet)
        (self.tmp / ".agents").mkdir(exist_ok=True)
        disc_dir = self.tmp / "docs" / "discovery"
        disc_dir.mkdir(parents=True, exist_ok=True)
        brief_path = disc_dir / "brief.md"

        # Writing discovery/brief.md first is allowed so the user sees the Decision Brief
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "d1", "name": "write_file", "args": {"Path": str(brief_path), "Content": "# Decision Brief\n"}},
        })
        self.assertEqual(out, {})
        brief_path.write_text("# Decision Brief\n\n## Recommended Skills per Role\n- design: frontend-design\n")

        # Writing a new BLUEPRINT.md BEFORE user answers Time budget & Max parallel is BLOCKED
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "d2", "name": "write_file", "args": {"Path": str(bp_path), "Content": "# Blueprint"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("Time budget", out.get("reason", ""))
        self.assertIn("Max parallel", out.get("reason", ""))

        # User answers both strict questions in the main session (orchestrator)
        brief_path.write_text(
            "# Decision Brief\n\n"
            "- **Time budget**: 2 weeks [STATED]\n"
            "- **Max parallel**: 2 [STATED]\n"
        )
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "disc-sub-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "d3", "name": "write_file", "args": {"Path": str(bp_path), "Content": "# Blueprint"}},
        })
        self.assertEqual(out, {})
        bp_path.write_text(FIXTURE.read_text())

        # ------------------------------------------------------------------
        # 2. Bootstrap, dynamic role matrix, additive skills, & hooks install
        # ------------------------------------------------------------------
        (self.tmp / ".agents" / "skills" / "clean-code").mkdir(parents=True)
        (self.tmp / ".agents" / "skills" / "clean-code" / "SKILL.md").write_text("# Clean Code\n")
        (self.tmp / ".codex" / "skills" / "frontend-design").mkdir(parents=True)
        (self.tmp / ".codex" / "skills" / "frontend-design" / "SKILL.md").write_text("# Frontend Design\n")
        (self.tmp / ".agents" / "skills" / "speckit-tasks").mkdir(parents=True)
        (self.tmp / ".agents" / "skills" / "speckit-tasks" / "SKILL.md").write_text("# Internal SpecKit\n")

        self.configure(
            "agents:\n"
            "  discover:   {model: gemini-4-neon, effort: max, tier: heavy, skills: []}\n"
            "  builder:    {model: gemini-4-carbon, effort: medium, tier: fast, skills: [clean-code]}\n"
            "  review:     {model: gemini-4-neon, effort: max, tier: heavy, skills: []}\n"
            "  design:     {model: gemini-4-neon, effort: high, tier: high, skills: [frontend-design]}\n"
            "  specialist: {model: gemini-4-neon, effort: high, tier: high, skills: [security-audit]}\n"
            "build:\n"
            "  mode: segments\n"
            "  max_parallel: 2\n"
            "  skills: [clean-code]\n"
        )
        local_cfg = self.tmp / ".specify" / "extensions" / "blueprint" / "blueprint-config.local.yml"
        local_cfg.write_text("agents:\n  builder: {skills: [api-testing]}\n")

        boot = self.json_cli("bootstrap")
        self.assertIn("AGENTS.md managed block updated", boot["agents_md"])
        self.assertTrue((self.tmp / ".agents" / "hooks.json").is_file())

        # ------------------------------------------------------------------
        # 3. Compile epic + Spec Kit blueprint-default answers & Stop hook
        # ------------------------------------------------------------------
        self.json_cli("compile", "E01")
        feat = self.feature("E01")
        self.assertTrue((feat / "spec.md").is_file())
        self.assertTrue((feat / "plan.md").is_file())

        # Compiled spec.md is guarded from direct edits
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "g1", "name": "edit_file", "args": {"Path": str(feat / "spec.md"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        # Blueprint search & Spec Kit answers command find citations; Stop hook enforces them
        hits = self.json_cli("search", "sale")
        self.assertTrue(len(hits["hits"]) > 0)
        ans_step = self.json_cli("answers", "--step", "clarify")
        self.assertTrue(ans_step["applies"])
        self.assertEqual(ans_step["step"], "clarify")
        self.assertEqual(ans_step["tags"]["grounded"], "[BLUEPRINT —")

        tr = self.tmp / "e2e_transcript.jsonl"
        tr.write_text(json.dumps({"role": "assistant", "content": "**Recommended:** Use SQLite without WAL."}) + "\n")
        out = self.agy_hook({
            "hookEventName": "Stop",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "transcriptPath": str(tr),
            "continuationActive": False,
        })
        self.assertEqual(out.get("decision"), "continue")
        self.assertIn("names no source", out.get("reason", ""))

        tr.write_text(json.dumps({"role": "assistant", "content": "**Recommended:** Use SQLite [BLUEPRINT — §12.2]."}) + "\n")
        out = self.agy_hook({
            "hookEventName": "Stop",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "transcriptPath": str(tr),
            "continuationActive": False,
        })
        self.assertEqual(out, {})

        # ------------------------------------------------------------------
        # 4. Tasks with dependencies -> tasks-graph + roles_needed + additive skills
        # ------------------------------------------------------------------
        (feat / "tasks.md").write_text(TASKS)
        ctx = self.json_cli("context")
        self.assertEqual(ctx["build"]["mode"], "segments")
        self.assertEqual(ctx["roles_needed"]["builder"]["pool_max"], 2)
        self.assertEqual(ctx["roles_needed"]["builder"]["skills"], ["clean-code", "api-testing"])
        self.assertEqual(ctx["roles_needed"]["design"]["skills"], ["frontend-design"])
        self.assertEqual(ctx["available_skills"], ["clean-code", "frontend-design"])  # speckit-* excluded

        graph = self.json_cli("tasks-graph", "--json")
        self.assertTrue(graph["ok"])
        self.assertEqual(graph["plan"], "S1(4) → S2a(3) ∥ S2b(2) → S3(1)")

        # ------------------------------------------------------------------
        # 5. Parallel segments + bounded reusable pool + HITL relay in main session
        # ------------------------------------------------------------------
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "o1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segments start"}},
        })
        self.assertEqual(out, {})
        self.json_cli("segments", "start")

        # Stage 1 (serial trunk S1): spawn builder b-1
        nxt1 = self.json_cli("segments", "next")
        self.assertEqual(nxt1["start"][0]["segment"], "S1")
        self.assertEqual(nxt1["start"][0]["action"], "spawn")
        self.assertEqual(nxt1["start"][0]["model"], "gemini-4-carbon")
        self.assertIn("references/roles/builder.md", nxt1["start"][0]["prompt"])

        # Orchestrator cannot claim S1 itself
        out = self.agy_hook({
            "hookEventName": "PreToolUse",
            "conversationId": "orch-1",
            "cwd": str(self.tmp),
            "toolCall": {"id": "o2", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        # Builder b-1 claims S1, must load required skills before first edit
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S1"}},
        }), {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-2", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("clean-code", out.get("reason", ""))

        # Load clean-code SKILL.md -> still blocked until additive .local.yml skill (api-testing) is also loaded!
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-3", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "clean-code" / "SKILL.md")}},
        }), {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-3b", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        })
        self.assertEqual(out.get("decision"), "deny")
        self.assertIn("api-testing", out.get("reason", ""))

        # Load api-testing SKILL.md -> now allowed to edit owned file
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-3c", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "api-testing" / "SKILL.md")}},
        }), {})
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-4", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "db" / "schema.ts"), "Target": "a", "Replacement": "b"}},
        }), {})

        self.json_cli("tick", "T002", "T003", "T004", "T005")
        self.run_cli("segment", "done", "S1", stdin="S1 complete")
        self.json_cli("segments", "join")

        # Stage 2 (parallel S2a || S2b): S2a REUSES warm b-1, S2b spawns b-2
        nxt2 = self.json_cli("segments", "next")
        by_seg = {x["segment"]: x for x in nxt2["start"]}
        self.assertEqual(by_seg["S2a"]["action"], "resume")
        self.assertEqual(by_seg["S2a"]["reuse_agent"], "b-1")
        self.assertEqual(by_seg["S2b"]["action"], "spawn")

        # b-1 resumes S2a with skills preserved (edits immediately without re-reading SKILL.md)
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-5", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2a"}},
        }), {})
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-6", "name": "edit_file", "args": {"Path": str(self.tmp / "src" / "sale" / "model.ts"), "Target": "a", "Replacement": "b"}},
        }), {})

        # b-2 claims S2b, loads both required skills, then hits a Human-in-the-Loop question via segment ask
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-2", "cwd": str(self.tmp),
            "toolCall": {"id": "b2-1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S2b"}},
        }), {})
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-2", "cwd": str(self.tmp),
            "toolCall": {"id": "b2-2", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "clean-code" / "SKILL.md")}},
        }), {})
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-2", "cwd": str(self.tmp),
            "toolCall": {"id": "b2-2b", "name": "read_file", "args": {"Path": str(self.tmp / ".agents" / "skills" / "api-testing" / "SKILL.md")}},
        }), {})

        # b-2 asks a question -> main session sees it in segments status -> relays answer back to b-2
        ask_out = self.run_cli(
            "segment", "ask", "S2b",
            stdin="Q1 | T009 | closed | Undo window? | A 5 min · B 1 h | A [BLUEPRINT — E01-S02 AC-1]\nDone: none · Next: T009\n",
        ).stdout
        self.assertIn("CHECKPOINT S2b: Q-S2b-1", ask_out)
        st_seg = self.json_cli("segments", "status")
        waiting = [s for s in st_seg["segments"] if s["status"] == "waiting"]
        self.assertEqual(len(waiting), 1)
        self.assertEqual(waiting[0]["questions"][0]["default"], "A [BLUEPRINT — E01-S02 AC-1]")
        self.assertIn("Ask the user every question", st_seg["next"])

        ans_res = self.json_cli("segments", "answer", "S2b", stdin="Q-S2b-1: A, five minutes")
        self.assertEqual(ans_res["agent"], "b-2")
        self.assertIn("Continue from T009", ans_res["send"])

        # Complete S2a and S2b (while sibling S2b runs, b-1 cannot git commit)
        self.json_cli("tick", "T006", "T007", "T008")
        self.run_cli("segment", "done", "S2a", stdin="S2a complete")
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "b-1", "cwd": str(self.tmp),
            "toolCall": {"id": "b1-7", "name": "run_command", "args": {"CommandLine": "git commit -am premature"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        self.json_cli("tick", "T009", "T010")
        self.run_cli("segment", "done", "S2b", stdin="S2b complete")
        self.json_cli("segments", "join")

        # Stage 3 (join S3): reuses warm builder, finishes final task
        nxt3 = self.json_cli("segments", "next")
        self.assertEqual(nxt3["start"][0]["segment"], "S3")
        self.assertEqual(nxt3["start"][0]["action"], "resume")
        reused = nxt3["start"][0]["reuse_agent"]
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": reused, "cwd": str(self.tmp),
            "toolCall": {"id": "s3-1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} segment start S3"}},
        }), {})
        self.json_cli("tick", "T011")
        self.run_cli("segment", "done", "S3", stdin="S3 complete")
        join3 = self.json_cli("segments", "join")
        self.assertTrue(join3["ok"])
        self.assertTrue(self.json_cli("segments", "next")["done"])

        # ------------------------------------------------------------------
        # 6. Review loop until clean (Pass 1 finding -> Fix -> Pass 2 DONE)
        # ------------------------------------------------------------------
        # Pass 1: dedicated reviewer rev-1 cannot edit code, writes CHANGES REQUESTED
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-1", "cwd": str(self.tmp),
            "toolCall": {"id": "r1", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} require-effort review --pass 1"}},
        }), {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-1", "cwd": str(self.tmp),
            "toolCall": {"id": "r2", "name": "write_file", "args": {"Path": str(self.tmp / "src" / "sale" / "model.ts"), "Content": "hack"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        review_md = feat / "review.md"
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-1", "cwd": str(self.tmp),
            "toolCall": {"id": "r3", "name": "write_file", "args": {"Path": str(review_md), "Content": "Status: CHANGES REQUESTED\n"}},
        }), {})
        review_md.write_text(
            "Status: IN PROGRESS\n\n## Review passes\n\n"
            "### Pass 1 — 2026-11-24 — effort max\n"
            "Coverage:\nE01-S01 AC-1 to AC-2 ✔ · CL-1 to CL-40 ✔\nE01-S02 AC-1 ✔ · CL-1 to CL-40 ✔\nDoD-1 to DoD-9 ✔\n"
            "Findings: 1\n\n"
            "| ID | Check | What | Where | Status |\n"
            "|---|---|---|---|---|\n"
            "| RV1-1 | E01-S01 AC-2 | Missing test for AC-2 | src/sale/model.ts | open |\n"
        )
        rf1 = self.json_cli("review-facts")
        self.assertEqual(rf1["review_loop"]["next"], "fix")
        e01_mid = next(e for e in self.state()["epics"] if e["epic"] == "E01")
        self.assertEqual(e01_mid["state"], "implemented")

        # Main session fixes RV1-1 and marks it fixed -> review-facts now asks for Pass 2
        review_md.write_text(review_md.read_text().replace("| open |", "| fixed: added test |"))
        rf2 = self.json_cli("review-facts")
        self.assertEqual(rf2["review_loop"]["next"], "review")
        self.assertEqual(rf2["review_loop"]["next_pass"], 2)

        # Pass 2: same reusable rev-1 runs pass 2, stays blocked from source edits, writes clean DONE
        self.assertEqual(self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-1", "cwd": str(self.tmp),
            "toolCall": {"id": "r4", "name": "run_command", "args": {"CommandLine": f"{SCRIPT_CMD} require-effort review --pass 2"}},
        }), {})
        out = self.agy_hook({
            "hookEventName": "PreToolUse", "conversationId": "rev-1", "cwd": str(self.tmp),
            "toolCall": {"id": "r5", "name": "write_file", "args": {"Path": str(self.tmp / "src" / "sale" / "model.ts"), "Content": "hack2"}},
        })
        self.assertEqual(out.get("decision"), "deny")

        review_md.write_text(DONE_REVIEW["E01"].replace("Pass 1", "Pass 2"))
        e01_final = next(e for e in self.state()["epics"] if e["epic"] == "E01")
        self.assertEqual(e01_final["state"], "done")


if __name__ == "__main__":
    unittest.main()
