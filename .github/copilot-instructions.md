# SplitLab — instructions for GitHub Copilot

- Read the root AGENTS.md, README.md, and relevant documents in docs/ before working.
- Use only synthetic examples and fictional products. Never add secrets, credentials, real customer data, or financial application records.
- The Python Risk Engine is the sole authority for numeric limits and approval status. Never delegate these decisions to an LLM or duplicate the formula in the frontend.
- Do not change the risk formula without an explicit Product Owner decision and Risk & Data review.
- Keep tasks scoped to one specialist area; coordinate API contracts through GitHub Issues.
- Work on a task branch and open a Pull Request. Never push directly to main or merge your own PR.
- Add tests for changed behavior. Run ruff check src tests scripts and pytest before handoff.
- Report what was actually tested; do not claim that GigaChat, Telegram, Docker, or browser E2E was verified unless it was run.
- Use docs/TEAM_AGENT_PROTOCOL.md and docs/AGENT_HANDOFF_TEMPLATE.md for cross-role coordination.
