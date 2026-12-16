"""The workspace on a machine: cloning/fetching code repositories and linking them back to the hub.

`blueprint.py workspace setup` clones the repositories missing on this machine from their `remote` and
fetches the others. `blueprint.py workspace link` writes a block into each code repository's CLAUDE.md
(and AGENTS.md when present) that points to the hub: a session opened in a repository cloned on its own
then knows where its specs are.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .blocks import managed_blocks, marker
from .repos import git, git_network, hub_entry, hub_url, is_inside, main_root, registry, resolve_remote

SCRIPT = "python3 .specify/extensions/blueprint/scripts/blueprint.py"


def last_line(text: str) -> str:
    lines = [ln for ln in (text or "").strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def setup(root: Path, cfg: dict, names: list[str] | None = None, fetch: bool = True, dry_run: bool = False) -> dict:
    """Make the workspace whole on this machine: clone each repository that is missing from its `remote` (one
    written relative to the hub's own URL resolves against it) and fetch the hub and the repositories that are
    here, so branches pushed from another machine can be continued. `names` limits it to those repositories."""
    reg = registry(cfg, root)
    hub_main = main_root(root)
    base_url = hub_url(cfg, root)
    entries = list(reg.values())
    if not any(e["hub"] for e in entries):
        entries.insert(0, {"name": hub_main.name, "main_path": str(hub_main), "remote": "", "hub": True})
    rows = []
    for e in entries:
        if names is not None and not e["hub"] and e["name"] not in names:
            continue
        main = Path(e["main_path"])
        row = {"repository": e["name"], "path": str(main), "hub": e["hub"]}
        if not e["hub"] and is_inside(main, hub_main):
            rows.append({**row, "result": "part of the hub", "ok": True})
            continue
        if main.is_dir() and any(main.iterdir()):
            rc, top = git(main, "rev-parse", "--show-toplevel")
            if rc != 0 or Path(top).resolve() != main.resolve():
                rows.append({**row, "result": "not a git repository; left as it is", "ok": False})
            elif not fetch:
                rows.append({**row, "result": "present", "ok": True})
            elif dry_run:
                rows.append({**row, "result": "would fetch", "ok": True})
            else:
                rc, out = git_network(["-C", str(main), "fetch", "--all", "--prune", "--quiet"])
                rows.append({**row, "result": "fetched" if rc == 0 else f"fetch failed: {last_line(out)}", "ok": rc == 0})
            continue
        url = resolve_remote(e.get("remote") or "", base_url)
        if not url:
            why = ("its `remote` is relative and the hub has no `origin` to resolve it against" if e.get("remote")
                   else "the config gives it no `remote`")
            rows.append({**row, "result": f"missing: {why}", "ok": False})
            continue
        if dry_run:
            rows.append({**row, "remote": url, "result": "would clone", "ok": True})
            continue
        main.parent.mkdir(parents=True, exist_ok=True)
        rc, out = git_network(["clone", "--quiet", url, str(main)], timeout=1800)
        rows.append({**row, "remote": url, "result": "cloned" if rc == 0 else f"clone failed: {last_line(out)}", "ok": rc == 0})
    out: dict = {"repositories": rows}
    if any(r["result"].startswith("missing") for r in rows):
        out["how_to_fix"] = ("Give each missing repository a `remote` under `repositories:` in the config (a URL, or one "
                             "relative to the hub's own, such as `../<name>.git`), or clone it to its path yourself.")
    if all(r["ok"] for r in rows) and not dry_run:
        out["next"] = f"Repositories are ready; run `{SCRIPT} status --brief` and continue in the hub."
    return out


def block_id(name: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "hub"


def hub_block(hub_name: str, url: str, rel_hub: str, specs_dir: str) -> str:
    """The CLAUDE.md block of a code repository: where its features are specified and how to get there."""
    bid = block_id(hub_name)
    clone = (f"clone it there: `git clone {url} {rel_hub}`" if url else
             f"clone the `{hub_name}` repository to `{rel_hub}` (ask your team for its URL)")
    return "\n".join([
        marker("hub:", "start", bid),
        f"## Features of this repository are specified in `{hub_name}` (speckit-blueprint)",
        "",
        f"This repository is one of the repositories of the `{hub_name}` workspace. The features that change it are",
        f"planned, specified and tracked in `{hub_name}`: its blueprint, `{specs_dir}/<feature>/` (spec, plan, tasks,",
        "review) and its decisions log. This repository holds their code.",
        "",
        f"- Build or continue such a feature from a session opened in `{hub_name}`, not here. If it is not at",
        f"  `{rel_hub}`, {clone}. Then, in it, `{SCRIPT} workspace setup` brings the other repositories.",
        f"- A feature's branch here is named after its folder in `{hub_name}/{specs_dir}/` (with a branch prefix, if",
        "  the project uses one).",
        "- Do not write specs, plans or tasks for those features in this repository.",
        marker("hub:", "end", bid),
    ])


def link(root: Path, cfg: dict, dry_run: bool = False) -> dict:
    """Write or refresh the hub block in the CLAUDE.md of every code repository on this machine. It never
    commits: each repository's owner commits the file."""
    reg = registry(cfg, root)
    hub_main = main_root(root)
    hub = hub_entry(reg)
    hub_name = hub["name"] if hub else hub_main.name
    url = hub_url(cfg, root)
    specs_dir = str(cfg.get("specs_dir") or "specs")
    bid = block_id(hub_name)
    rows = []
    for e in reg.values():
        if e["hub"]:
            continue
        main = Path(e["main_path"])
        row = {"repository": e["name"], "path": str(main)}
        if is_inside(main, hub_main):
            rows.append({**row, "result": "part of the hub"})
            continue
        if not main.is_dir():
            rows.append({**row, "result": f"missing: run `{SCRIPT} workspace setup` first"})
            continue
        block = hub_block(hub_name, url, Path(os.path.relpath(hub_main, main)).as_posix(), specs_dir)
        targets = [main / "CLAUDE.md"]
        agents_opt = cfg.get("agents_md", "auto")
        if (agents_opt is True or str(agents_opt).lower() == "true"
                or (str(agents_opt).lower() == "auto"
                    and ((root / ".agents").is_dir() or (main / ".agents").is_dir() or (main / "AGENTS.md").is_file()))):
            targets.append(main / "AGENTS.md")
        results = []
        for path in targets:
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            span = next(((s, end) for i, s, end in managed_blocks(text, "hub:") if i == bid), None)
            if span:
                new, res = text[:span[0]] + block + text[span[1]:], "updated"
            elif text:
                new, res = text.rstrip("\n") + "\n\n" + block + "\n", "added"
            else:
                new, res = block + "\n", "created"
            if new == text:
                res = "unchanged"
            elif dry_run:
                res = f"would be {res}"
            else:
                path.write_text(new, encoding="utf-8")
            results.append((str(path), res))
        rc, cur = git(main, "branch", "--show-current")
        entry = {**row, "file": results[0][0], "branch": cur if rc == 0 and cur else None, "result": results[0][1]}
        if len(results) > 1:
            entry["files"] = [{"file": f, "result": r} for f, r in results]
            if entry["result"] == "unchanged" and results[1][1] != "unchanged":
                entry["result"] = results[1][1]
        rows.append(entry)
    out: dict = {"hub": hub_name, "hub_url": url or None, "repositories": rows}
    if not url:
        out["note"] = "The hub has no `origin`: the block cannot say where to clone it from."
    if any(r["result"] in ("created", "added", "updated") for r in rows):
        out["next"] = "Commit CLAUDE.md (and AGENTS.md, if updated) in each changed repository, on the branch shown."
    return out
