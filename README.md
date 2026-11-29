# SplitLab — BNPL Learning Ecosystem

Educational hackathon prototype for a Buy Now, Pay Later (BNPL) flow. The project demonstrates a mock marketplace, deterministic affordability/risk calculation, clear AI-assisted explanations, and payment schedule simulation.

## Project goals
- Demonstrate a mock marketplace and BNPL application flow.
- Calculate a purchase limit using transparent, deterministic rules (not an LLM).
- Explain decisions in plain language with an AI assistant.
- Simulate four weekly payments and late-payment scenarios.
- Use synthetic demo data only; no real lending, payments, or sensitive financial data.

## Demo risk model (prototype policy, not an official lender policy)
Let monthly income be `I`, monthly expenses `E`, and existing obligations `O`.

- Disposable income: `D = max(I - E - O, 0)`
- Baseline limit: `L0 = min(0.30 * D, 30000)`
- History multiplier: `k = 1.00` for on-time history, `0.75` for no history, `0.40` for late history
- Final limit: round `L0 * k` down to the nearest 100
- Approval: requested amount must not exceed the limit and the limit must be at least 1,000

## Planned stack
Python, LangGraph, GigaChat API, SQLite, aiogram, and a pure-Python payment simulator.

## Safety and scope
This is a student educational demo. Calculations are deterministic and auditable; the LLM is used for explanations and dialogue, not to invent financial decisions. All examples should use synthetic data.

## Status
Repository foundation. Features and implementation details will be added iteratively.
