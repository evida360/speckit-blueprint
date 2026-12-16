#!/usr/bin/env python3
"""Bring the bundled skill in `skill/` up to date from an archive you name.

The repository stores no source location, so a sync is always explicit and reviewable:

    python3 tools/sync_skill.py --from <https://host/path/to/archive.tar.gz> [label]
    python3 tools/sync_skill.py --verify

`--from` downloads the archive, extracts the skill files (SKILL.md, LICENSE, references/, scripts/,
assets/) into `skill/`, and rewrites the manifest. Nothing is fetched automatically. Review the incoming
text before committing: the copy in this repository is adapted for a general, international audience,
and a sync may bring back wording that does not belong here.

`--verify` exits 1 when the files in `skill/` differ from the manifest, or an anchor this extension
relies on is missing.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import io
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "skill"
MANIFEST = ROOT / "skill" / "MANIFEST.json"
# The skill itself; the source's README, examples, CI and plugin metadata stay out.
INCLUDE = ("SKILL.md", "LICENSE", "references", "scripts", "assets")

# What this extension relies on in the bundled text, checked by tests/test_skill.py and printed after a sync.
# A missing anchor means an overlay file needs a look before release.
ANCHORS = {
    "SKILL.md": [
        "## Phase 0 — Intake",
        "## Phase 1 — Deep research and benchmarking",
        "## Phase 2 — Decision brief",
        "## Phase 3 — Write the blueprint",
        "## Phase 4 — Lint and deliver",
        "## Language convention",
        "## Guardrails that override everything else",
    ],
    "references/blueprint-template.md": [
        # Section numbers read by bootstrap and compile (config-template.yml, references/speckit-flow.md §6).
        "12.2 ", "12.10 ", "13.1 ", "13.2 ", "13.3 ", "13.4 ", "13.5 ", "13.6 ", "13.7 ", "13.9 ",
        "13.10 ", "14.2 ", "14.3 ", "14.4 ", "14.8 ",
    ],
    "scripts/lint_blueprint.py": [
        "class Findings",
        "    def warn(self, line: int | None, msg: str) -> None:",
        "def main(argv: list[str]) -> int:",
        "f_.warn(None, \"No appendix with 'Session Prompts'",
    ],
}


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "speckit-blueprint-sync"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def files_of(base: Path) -> dict[str, str]:
    out = {}
    for p in sorted(base.rglob("*")):
        if p.is_file() and p != MANIFEST and "__pycache__" not in p.parts:
            out[p.relative_to(base).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def missing_anchors(base: Path) -> list[str]:
    out = []
    for rel, anchors in ANCHORS.items():
        p = base / rel
        lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
        for a in anchors:
            if not any(l.strip().startswith(a.strip()) for l in lines):
                out.append(f"{rel}: {a.strip()}")
    return out


def verify() -> list[str]:
    want = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    have = files_of(DEST)
    problems = [f"changed: {k}" for k in want if k in have and have[k] != want[k]]
    problems += [f"missing: {k}" for k in want if k not in have]
    problems += [f"not in manifest: {k}" for k in have if k not in want]
    return problems


def sync(url: str, label: str | None = None) -> int:
    data = _get(url)
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            members = [m for m in tar.getmembers() if m.isfile() or m.isdir()]
            for m in members:
                if m.name.startswith("/") or ".." in Path(m.name).parts:
                    raise SystemExit(f"refusing unsafe path in archive: {m.name}")
            if hasattr(tarfile, "data_filter"):
                tar.extractall(tmp, members=members, filter="data")
            else:
                tar.extractall(tmp, members=members)
        roots = [p for p in Path(tmp).iterdir() if p.is_dir()]
        src = roots[0] if len(roots) == 1 else Path(tmp)
        if DEST.exists():
            shutil.rmtree(DEST)
        DEST.mkdir(parents=True)
        for name in INCLUDE:
            s = src / name
            if s.is_dir():
                shutil.copytree(s, DEST / name)
            elif s.is_file():
                shutil.copy2(s, DEST / name)
            else:
                print(f"note: the archive has no {name}")
    files = files_of(DEST)
    MANIFEST.write_text(json.dumps({
        "label": label,
        "synced": _dt.date.today().isoformat(),
        "include": list(INCLUDE),
        "files": files,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Synced {len(files)} files into skill/ ({label or 'unlabelled'}).")
    gone = missing_anchors(DEST)
    if gone:
        print("\nAnchors this extension relies on are gone; review the overlay before releasing:")
        for g in gone:
            print(f"  ✘ {g}")
    print(
        "\nNext: review skill/ for wording that does not fit a general, international audience; "
        "run python3 -m unittest discover -s tests -v; then update CHANGELOG."
    )
    return 1 if gone else 0


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv[:1] == ["--verify"]:
        problems = verify() + [f"anchor gone: {a}" for a in missing_anchors(DEST)]
        print("\n".join(problems) or "skill/ matches the manifest")
        return 1 if problems else 0
    if argv[:1] == ["--from"] and len(argv) >= 2:
        return sync(argv[1], argv[2] if len(argv) > 2 else None)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
