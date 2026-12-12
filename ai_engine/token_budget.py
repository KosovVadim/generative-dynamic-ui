"""Token estimation, reservation, and hard budget enforcement."""

from __future__ import annotations

from shared.generation_limits import INPUT_TOKENS, OUTPUT_TOKENS
from ai_engine.schemas import TokenUsage
from rag.chunker import count_tokens


class BudgetExceededError(RuntimeError):
    """Raised when LLM call count or token budget would be exceeded."""


class TokenBudgetManager:
    """Tracks and enforces LLM call and token limits per generation trace."""

    def __init__(
        self,
        max_calls: int = 3,
        max_input_tokens: int = INPUT_TOKENS,
        max_output_tokens: int = OUTPUT_TOKENS,
    ) -> None:
        self.max_calls = max_calls
        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        self.usage = TokenUsage()

    @staticmethod
    def estimate_text_tokens(text: str) -> int:
        return count_tokens(text)

    def remaining_input_tokens(self) -> int:
        return max(0, self.max_input_tokens - self.usage.input_tokens)

    def remaining_output_tokens(self) -> int:
        return max(0, self.max_output_tokens - self.usage.output_tokens)

    def remaining_calls(self) -> int:
        return max(0, self.max_calls - self.usage.calls_count)

    def reserve_call(self, estimated_input: int, min_output_reserve: int = 200) -> int:
        """Verify call & token headroom and return max_tokens allowed for this call."""
        if self.usage.calls_count >= self.max_calls:
            raise BudgetExceededError(
                f"LLM call limit reached ({self.usage.calls_count}/{self.max_calls})."
            )
        if self.usage.input_tokens + estimated_input > self.max_input_tokens:
            raise BudgetExceededError(
                f"Input token budget exceeded: {self.usage.input_tokens} + {estimated_input} > {self.max_input_tokens}."
            )
        remaining_out = self.remaining_output_tokens()
        if remaining_out < min_output_reserve:
            raise BudgetExceededError(
                f"Output token budget exhausted ({remaining_out} < {min_output_reserve})."
            )
        return remaining_out

    def record_call(
        self,
        input_tokens: int,
        output_tokens: int,
        reasoning_tokens: int = 0,
    ) -> TokenUsage:
        """Record actual usage from provider (or mock) after an LLM call."""
        self.usage.calls_count += 1
        self.usage.input_tokens += max(0, input_tokens)
        self.usage.output_tokens += max(0, output_tokens)
        self.usage.reasoning_tokens += max(0, reasoning_tokens)
        return self.usage
