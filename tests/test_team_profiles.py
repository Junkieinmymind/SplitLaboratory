"""Keep the issue form and the team guide in sync with Copilot profiles."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_team_profile_links_and_issue_options():
    guide = (ROOT / "docs/TEAM_ROLES.md").read_text(encoding="utf-8")
    form = (ROOT / ".github/ISSUE_TEMPLATE/ai-agent-task.yml").read_text(encoding="utf-8")
    options = form.split("id: agent_profile", 1)[1].split("validations:", 1)[0]
    names = re.findall(r"^\s*- (.+)$", options, re.MULTILINE)
    links = re.findall(r"\[([^\]]+)\]\(\.\./(\.github/agents/[^)]+\.agent\.md)\)", guide)
    assert links and sorted(names) == sorted(name for name, _ in links)
    assert len({path for _, path in links}) == len(links)
    for _, path in links:
        assert (ROOT / path).is_file(), path
