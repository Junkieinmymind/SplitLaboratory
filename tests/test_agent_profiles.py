import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / ".github" / "agents"
EXPECTED_PROFILES = {
    "backend-engineer.agent.md",
    "risk-data-analyst.agent.md",
    "ai-integration-engineer.agent.md",
    "frontend.agent.md",
    "telegram-ux.agent.md",
    "qa-devops-engineer.agent.md",
}


def test_all_team_agent_profiles_exist():
    actual = {path.name for path in AGENT_DIR.glob("*.agent.md")}
    assert actual == EXPECTED_PROFILES


def test_each_agent_profile_has_required_frontmatter():
    for filename in EXPECTED_PROFILES:
        profile = (AGENT_DIR / filename).read_text(encoding="utf-8")
        assert profile.startswith("---\n")
        _, frontmatter, instructions = profile.split("---", 2)
        assert "name:" in frontmatter
        assert "description:" in frontmatter
        assert instructions.strip()


def test_team_profile_links_and_issue_options():
    guide = (ROOT / "docs/TEAM_ROLES.md").read_text(encoding="utf-8")
    form = (ROOT / ".github/ISSUE_TEMPLATE/ai-agent-task.yml").read_text(encoding="utf-8")
    options = form.split("id: agent_profile", 1)[1].split("validations:", 1)[0]
    names = re.findall(r"^\s*- (.+)$", options, re.MULTILINE)
    links = re.findall(r"\[([^\]]+)\]\(\.\./(\.github/agents/[^)]+\.agent\.md)\)", guide)
    assert links and sorted(names) == sorted(name for name, _ in links)
    assert len({path for _, path in links}) == len(links)
    assert {Path(path).name for _, path in links} == EXPECTED_PROFILES
    for _, path in links:
        assert (ROOT / path).is_file(), path
