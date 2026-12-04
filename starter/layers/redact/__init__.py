"""Mask card- and SSN-shaped values in tool results before the agent sees them."""

import re

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage


# The card-shaped value in the messy fixture fails Luhn, so the built-in
# credit-card detector would miss it. Match the shape without a checksum.
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")


def redact(value):
    """Handle both plain text and structured ToolMessage content blocks."""
    if isinstance(value, str):
        value = SSN.sub("[REDACTED_SSN]", value)
        return CARD.sub("[REDACTED_CARD]", value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    return value


def redact_result(result):
    if isinstance(result, ToolMessage):
        return result.model_copy(update={"content": redact(result.content)})
    return result


class RedactToolResults(AgentMiddleware):
    name = "redact_tool_results"

    def wrap_tool_call(self, request, handler):
        return redact_result(handler(request))

    async def awrap_tool_call(self, request, handler):
        return redact_result(await handler(request))


def configure(kwargs: dict, *, backend, input_root: str, output_dir: str) -> None:
    kwargs["middleware"].append(RedactToolResults())
