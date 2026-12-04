"""Mask card- and SSN-shaped values in tool results before the agent sees them."""

import re
from dataclasses import replace

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage


# Match contiguous 13-19 digit numbers and 16 digits in consistent 4-digit
# groups. An unrestricted pattern over separators also eats pairs of dates.
CARD = re.compile(r"(?<!\d)(?:\d{13,19}|\d{4}(?P<sep>[ -])\d{4}(?P=sep)\d{4}(?P=sep)\d{4})(?!\d)")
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


def protect_backend(backend):
    """Mask sandbox reads before the filesystem tools create traced results.

    A tool-call middleware runs after the inner tool span has recorded its
    output. Redacting only its ToolMessage therefore protects the model but
    leaves the original in LangSmith. The backend is shared by the built-in
    read_file, execute and grep tools, including their async variants.
    """
    if getattr(backend, "_redact_backend_protected", False):
        return

    original_read = backend.read
    original_execute = backend.execute
    original_aexecute = backend.aexecute

    def safe_read(*args, **kwargs):
        result = original_read(*args, **kwargs)
        data = result.file_data
        if data and data.get("encoding") == "utf-8":
            return replace(result, file_data={**data, "content": redact(data["content"])})
        return result

    def safe_execute(*args, **kwargs):
        result = original_execute(*args, **kwargs)
        return replace(result, output=redact(result.output))

    async def safe_aexecute(*args, **kwargs):
        result = await original_aexecute(*args, **kwargs)
        return replace(result, output=redact(result.output))

    backend.read = safe_read
    backend.execute = safe_execute
    backend.aexecute = safe_aexecute
    backend._redact_backend_protected = True


class RedactToolResults(AgentMiddleware):
    name = "redact_tool_results"

    def wrap_tool_call(self, request, handler):
        return redact_result(handler(request))

    async def awrap_tool_call(self, request, handler):
        return redact_result(await handler(request))


def configure(kwargs: dict, *, backend, input_root: str, output_dir: str) -> None:
    protect_backend(backend)
    kwargs["middleware"].append(RedactToolResults())
