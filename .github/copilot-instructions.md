# SplitLab — instructions for GitHub Copilot

- Use docs/TEAM_ROLES.md and docs/TEAM_START.md for ownership and review. Use frontend.agent.md for the web and telegram-ux.agent.md for the bot. Use feature/personal-clock for #38–#40. Branch from main and target main for other tasks.
- Read the root AGENTS.md first. Then read docs/agent-context/README.md, CURRENT_STATE.md, DECISIONS.md, the plan for the assigned Issue, and the Issue itself.
- Treat repository memory as shared project context, not as a substitute for checking current code, Issues, PRs, and CI.
- Use only synthetic examples and fictional products. Never add secrets, credentials, real customer data, or financial application records.
- The Python Risk Engine is the sole authority for numeric limits and approval status. Never delegate these decisions to an LLM or duplicate the formula in the frontend.
- Do not change the risk formula without an explicit Product Owner decision and Risk & Data review.
- Keep tasks scoped to one specialist area; coordinate API contracts through GitHub Issues.
- Update your issue-specific plan and handoff. Change CURRENT_STATE.md or DECISIONS.md only through a PR; DECISIONS.md contains only decisions approved by the Product Owner.
- Work on a task branch and open a Pull Request. Never push directly to main or merge your own PR.
- Add tests for changed behavior. Run `uv lock --check`, `uv run --locked --extra dev ruff check src tests scripts`, and `uv run --locked --extra dev pytest` before handoff.
- Report what was actually tested; do not claim that GigaChat, Telegram, Docker, or browser E2E was verified unless it was run.
- Use docs/TEAM_AGENT_PROTOCOL.md, docs/agent-context/KICKOFF.md, and docs/AGENT_HANDOFF_TEMPLATE.md for cross-role coordination.
