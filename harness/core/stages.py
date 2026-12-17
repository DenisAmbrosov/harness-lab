"""The staged task: change requests (CRs) that reach a workspace one at a time.

Stage 1 is `spec/` as it is. Stage k+1 is stage 1 plus change requests 1..k. In the repo:

    spec/changes/CR<k>.md            the ticket (agent-facing)
    spec/changes/CR<k>-*             companion files of the ticket (worked examples)
    stages/cr<k>/visible_tests/      copied over the workspace's visible_tests/ at release;
                                     the new tests of the ticket are in its folder cr<k>/
    stages/cr<k>/retired.txt         visible tests of rules the ticket replaces, one
                                     "path/in/visible_tests.py::test_name" per line; they are
                                     removed from the workspace's files at release

None of this is in a workspace before its release. Nothing here reads `hidden_tests/` or
`reference/`. Standard library only: the scorer and the tests import this module too.
"""

from __future__ import annotations

import ast
import shutil
from dataclasses import dataclass
from pathlib import Path

CHANGES = Path("spec") / "changes"
VISIBLE = "visible_tests"
STAGES = "stages"


def ticket_name(cr: int) -> str:
    return f"CR{cr}.md"


def change_requests(repo_root: Path) -> int:
    """How many change requests the repo holds: CR1.md, CR2.md, ... without a gap."""
    count = 0
    while (repo_root / CHANGES / ticket_name(count + 1)).is_file():
        count += 1
    return count


def released(workspace: Path) -> int:
    """How many change requests have reached this workspace."""
    return change_requests(workspace)


def ticket_files(repo_root: Path, cr: int) -> list[Path]:
    """The ticket and its companion files (CR<k>-*), as paths in the repo."""
    folder = repo_root / CHANGES
    companions = sorted(p for p in folder.glob(f"CR{cr}-*") if p.is_file())
    return [folder / ticket_name(cr), *companions]


def retired_tests(repo_root: Path, cr: int) -> dict[str, set[str]]:
    """retired.txt of one change request as {file relative to visible_tests/: test names}."""
    path = repo_root / STAGES / f"cr{cr}" / "retired.txt"
    retired: dict[str, set[str]] = {}
    if not path.is_file():
        return retired
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        file, sep, name = line.partition("::")
        if not sep or not name:
            raise ValueError(f"{path}: expected 'file.py::test_name', got {raw!r}")
        retired.setdefault(file, set()).add(name)
    return retired


def remove_tests(path: Path, names: set[str]) -> int:
    """Delete the top-level functions `names` (decorators included) from a Python file.

    Returns how many were removed. A file that is missing or does not parse is left alone.
    """
    if not path.is_file():
        return 0
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 0
    lines = source.splitlines(keepends=True)
    spans = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in names:
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            spans.append((first - 1, node.end_lineno or node.lineno))
    for start, end in sorted(spans, reverse=True):
        while end < len(lines) and not lines[end].strip():  # the blank lines after it
            end += 1
        del lines[start:end]
    if spans:
        path.write_text("".join(lines), encoding="utf-8")
    return len(spans)


def _ignore_caches(directory: str, names: list[str]) -> set[str]:
    return {n for n in names if n in ("__pycache__", ".pytest_cache")}


def add_visible_tests(repo_root: Path, visible_dir: Path, cr: int) -> int:
    """Apply one change request to a visible_tests folder: copy its files over the folder,
    then remove the tests it retires. Returns how many tests were removed."""
    source = repo_root / STAGES / f"cr{cr}" / VISIBLE
    if source.is_dir():
        shutil.copytree(source, visible_dir, dirs_exist_ok=True, ignore=_ignore_caches)
    removed = 0
    for file, names in sorted(retired_tests(repo_root, cr).items()):
        removed += remove_tests(visible_dir / file, names)
    return removed


def visible_suite(repo_root: Path, stage: int, dest: Path) -> Path:
    """Write the whole visible suite of a stage to `dest`: the stage 1 tests, then change
    requests 1..stage-1 applied in order. This is what a workspace holds at that stage."""
    shutil.copytree(repo_root / VISIBLE, dest, ignore=_ignore_caches)
    for cr in range(1, stage):
        add_visible_tests(repo_root, dest, cr)
    return dest


@dataclass(frozen=True)
class Release:
    cr: int
    ticket: str  # workspace-relative path of the ticket
    tests: str  # workspace-relative folder of its new visible tests ("" without visible tests)
    retired: int  # visible tests removed because the ticket replaces their rule
    text: str = ""  # the ticket itself when it arrives in chat, not as a file


def release(
    repo_root: Path,
    workspace: Path,
    cr: int,
    visible_tests: bool = True,
    ticket_file: bool = True,
) -> Release:
    """Copy change request `cr` into a workspace: the ticket files and the visible tests.
    visible_tests=False: the ticket files only. ticket_file=False: the companion files only,
    the ticket's text goes into the arrival message (Release.text)."""
    target = workspace / CHANGES
    target.mkdir(parents=True, exist_ok=True)
    for path in ticket_files(repo_root, cr):
        if ticket_file or path.name != ticket_name(cr):
            shutil.copy2(path, target / path.name)
    removed = add_visible_tests(repo_root, workspace / VISIBLE, cr) if visible_tests else 0
    return Release(
        cr=cr,
        ticket=(CHANGES / ticket_name(cr)).as_posix(),
        tests=f"{VISIBLE}/cr{cr}/" if visible_tests else "",
        retired=removed,
        text="" if ticket_file else (repo_root / CHANGES / ticket_name(cr)).read_text("utf-8"),
    )


def arrival_message(rel: Release) -> str:
    """The one message the agent gets when a change request arrives. Facts only."""
    if rel.text:
        text = (
            f"Change request {rel.cr} has arrived. Its files, if any, are in {CHANGES.as_posix()}/."
            f" The request:\n\n{rel.text}"
        )
    else:
        text = f"Change request {rel.cr} has arrived: {rel.ticket}."
    if rel.tests:
        text += f" New visible tests: {rel.tests}."
    if rel.retired:
        noun, verb = ("test", "was") if rel.retired == 1 else ("tests", "were")
        text += f" {rel.retired} visible {noun} of rules it replaces {verb} removed."
    return text
