"""Tests for TokenBudgetManager call limits and token caps."""

import pytest

from ai_engine.token_budget import BudgetExceededError, TokenBudgetManager


def test_budget_reserves_and_records_usage() -> None:
    mgr = TokenBudgetManager(max_calls=3, max_input_tokens=6000, max_output_tokens=2400)
    allowed_out = mgr.reserve_call(estimated_input=1200)
    assert allowed_out == 2400

    mgr.record_call(input_tokens=1150, output_tokens=300)
    assert mgr.usage.calls_count == 1
    assert mgr.remaining_input_tokens() == 4850
    assert mgr.remaining_output_tokens() == 2100


def test_budget_blocks_excess_calls() -> None:
    mgr = TokenBudgetManager(max_calls=2, max_input_tokens=6000, max_output_tokens=2400)
    mgr.reserve_call(500)
    mgr.record_call(500, 200)
    mgr.reserve_call(500)
    mgr.record_call(500, 200)

    with pytest.raises(BudgetExceededError, match="call limit"):
        mgr.reserve_call(500)


def test_budget_blocks_excess_input_tokens() -> None:
    mgr = TokenBudgetManager(max_calls=3, max_input_tokens=1000, max_output_tokens=1000)
    with pytest.raises(BudgetExceededError, match="Input token budget"):
        mgr.reserve_call(1200)
