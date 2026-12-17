"""The Dec 6 evening probes: change requests in chat, continuing an earlier run, the reviewer."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness.core import stages
from harness.core.config import TaskConfig, load_config
from harness.core.workspace import continue_workspace, create_workspace, git
from harness.steps import review

REPO = Path(__file__).parents[1]
CONFIGS = REPO / "harness" / "configs" / "probes"


def test_a_ticket_in_chat_stays_out_of_the_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    create_workspace(REPO, ws, visible_tests=False)
    rel = stages.release(REPO, ws, 1, visible_tests=False, ticket_file=False)
    assert not (ws / "spec" / "changes" / "CR1.md").exists()
    assert (ws / "spec" / "changes" / "CR1-expected.json").is_file()
    message = stages.arrival_message(rel)
    assert (REPO / "spec" / "changes" / "CR1.md").read_text("utf-8") in message


def test_a_ticket_as_a_file_is_unchanged(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    create_workspace(REPO, ws, visible_tests=False)
    rel = stages.release(REPO, ws, 1, visible_tests=False)
    assert (ws / "spec" / "changes" / "CR1.md").is_file()
    assert stages.arrival_message(rel) == "Change request 1 has arrived: spec/changes/CR1.md."


def test_continue_workspace_carries_code_and_seed_but_not_git(tmp_path: Path) -> None:
    old = tmp_path / "old"
    create_workspace(REPO, old, mode="vague")
    (old / "city").mkdir()
    (old / "city" / "__init__.py").write_text("X = 1\n")
    (old / ".verify").mkdir()
    (old / ".verify" / "scratch.py").write_text("")
    seed = tmp_path / "seed"
    seed.mkdir()
    (seed / "PROGRESS.md").write_text("all done\n")
    new = tmp_path / "new"
    create_workspace(REPO, new, mode="vague")
    continue_workspace(new, old, seed)
    assert (new / "city" / "__init__.py").read_text() == "X = 1\n"
    assert (new / "PROGRESS.md").read_text() == "all done\n"
    assert not (new / ".verify").exists()
    assert "continued from" in git(new, "log", "-1", "--format=%s")


def test_task_options_are_checked() -> None:
    with pytest.raises(ValueError):
        TaskConfig(tickets_in="email")
    with pytest.raises(ValueError):
        TaskConfig(start_from="/x")  # spec mode
    TaskConfig(mode="vague", visible_tests=False, start_from="/x", review_first=True)


def test_findings_text_lists_every_finding() -> None:
    text = review.findings_text(False, ["tax collected in 6 of 52 weeks", "bank 2 never lends"])
    assert text.startswith(review.FINDINGS_INTRO)
    assert "- tax collected in 6 of 52 weeks" in text and "- bank 2 never lends" in text


@pytest.mark.parametrize(
    "name",
    [
        "step1-chattickets-haiku-5.5.yaml",
        "step1-continue-haiku-5.5.yaml",
        "step1-continue-review-haiku-5.5.yaml",
        "review-run34-haiku-5.5.yaml",
    ],
)
def test_probe_configs_load_with_a_smoke_twin_where_built(name: str) -> None:
    config = load_config(CONFIGS / name)
    assert config.model.id == "anthropic/claude-haiku-5.5"
    if name.startswith("step1"):
        smoke = load_config(CONFIGS / "smoke" / f"smoke-{name}")
        assert smoke.caps.max_turns == 30 and smoke.caps.max_spend_usd <= 0.15
