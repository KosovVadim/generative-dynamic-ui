"""Hard ceilings per user turn, shared by the orchestrator and server."""

INPUT_TOKENS = 20_000
# Analyst (600) plus a complete UI and one equally large repair.
UI_RESPONSE_TOKENS = 6_144
OUTPUT_TOKENS = 600 + 2 * UI_RESPONSE_TOKENS
