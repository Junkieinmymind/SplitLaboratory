from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / ".github" / "agents"
EXPECTED_PROFILES = {
    "backend-engineer.agent.md",
    "risk-data-analyst.agent.md",
    "ai-integration-engineer.agent.md",
    "frontend-telegram-ux.agent.md",
    "qa-devops-engineer.agent.md",
}


def test_all_five_team_agent_profiles_exist():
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
