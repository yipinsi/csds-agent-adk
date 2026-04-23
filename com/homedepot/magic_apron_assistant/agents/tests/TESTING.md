# Testing Plan for Magic Apron Assistant Agents

This document outlines the testing strategy for the Google ADK-based agents found in `com/homedepot/magic_apron_assistant/agents/`.

## Architecture Overview

The agents are built using the Google Agent Development Kit (ADK).
- **Router Agent**: The entry point that delegates to other agents.
- **Product Agent (ADK)**: A sub-agent used as a tool by the Router Agent.
- **Paint Agent**: Another specialized sub-agent.

**Note:** There is a separate LangChain-based Product Agent in `com/homedepot/magic_apron_assistant/product_agent/` which is not covered by this plan.

## Testing Strategy

We will use `pytest` for running tests. The tests are located in `com/homedepot/magic_apron_assistant/agents/tests/`.

### 1. Unit Testing

Focus on testing individual components in isolation by mocking dependencies.

*   **Router Agent (`test_router_agent/`)**:
    *   Verify `create_router_agent` initializes with correct configuration and tools.
    *   Test `SharedSessionAgentTool` correctly reuses the parent session.
    *   Mock `SessionService` to verify state management.

*   **Product Agent (`test_product_agent/`)**:
    *   Verify `create_product_agent` initializes correctly.
    *   Test `product_agent_before_agent_callback`:
        *   Mock `CallbackContext`.
        *   Verify it handles "ISQ Deals" logic (skipping LLM).
        *   Verify it fetches product/store context and updates state.
    *   Test Tools (e.g., `get_return_refund_policy`).

### 2. Integration Testing (In-Memory)

Use `InMemorySessionService` to test the flow between agents without hitting external databases (BigTable).

*   Simulate a multi-turn conversation where Router delegates to Product or Paint agent.
*   Verify that the session state is correctly updated and shared.

## Code Quality & Standards

To ensure high code quality, the following tools and standards should be applied:

### Linting & Formatting
*   **Ruff**: Use `ruff check .` to enforce PEP 8 standards and catch common errors.
*   **Black**: Use `black .` for consistent code formatting.

### Type Checking
*   **MyPy**: Use `mypy .` to enforce static typing. All new code should be fully typed.

### Test Coverage
*   Aim for high test coverage (>80%) for new agent logic.
*   Use `pytest --cov=com/homedepot/magic_apron_assistant/agents` to measure coverage.

## Running Tests

To run the tests for the agents:

```bash
# Run all agent tests
pytest com/homedepot/magic_apron_assistant/agents/tests/

# Run specific agent tests
pytest com/homedepot/magic_apron_assistant/agents/tests/test_router_agent/
pytest com/homedepot/magic_apron_assistant/agents/tests/test_product_agent/
```
