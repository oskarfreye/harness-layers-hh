"""Switchable harness layers: one folder per layer, one owner per folder (see AGENTS.md).

HARNESS (shell or starter/.env) is a comma list of layer names. Empty means the unchanged starter,
which is the baseline every layer is measured against:

    HARNESS=            baseline
    HARNESS=gate        one layer
    HARNESS=redact,gate several

The contract: each layer is a package in this folder with one function,

    def configure(kwargs: dict, *, backend, input_root: str, output_dir: str) -> None

`kwargs` are the arguments for `create_deep_agent`. A layer changes them in place: append to
kwargs["middleware"], kwargs["tools"] or kwargs["subagents"], or add to kwargs["system_prompt"].
A layer's prompt text goes through kwargs["system_prompt"], never into prompts/system.md.
"""
from __future__ import annotations

import importlib
import os

# Also the order layers are applied in: the first one's middleware sits outermost.
LAYERS = ("broken", "redact", "cheap", "gate")
_LISTS = ("middleware", "tools", "subagents")


def enabled() -> list[str]:
    asked = [name.strip() for name in os.environ.get("HARNESS", "").split(",") if name.strip()]
    unknown = [name for name in asked if name not in LAYERS]
    if unknown:
        raise ValueError(f"HARNESS names unknown layer(s) {unknown}; have {list(LAYERS)}")
    return [name for name in LAYERS if name in asked]


def apply(kwargs: dict, *, backend, input_root: str, output_dir: str) -> dict:
    """Let every enabled layer change the `create_deep_agent` arguments. No layers: no change."""
    for key in _LISTS:
        kwargs[key] = list(kwargs.get(key) or [])
    for name in enabled():
        importlib.import_module(f"layers.{name}").configure(
            kwargs, backend=backend, input_root=input_root, output_dir=output_dir)
    for key in _LISTS:
        if not kwargs[key]:
            del kwargs[key]
    return kwargs
