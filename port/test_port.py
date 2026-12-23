#!/usr/bin/env python3
"""Usage: python3 port/test_port.py"""
from port import port_text

for slug, want in {
    "claude-opus-5-5-xhigh-fast": "opus",
    "claude-opus-5-6-medium-fast": "opus",
    "claude-opus-6-high": "opus",
    "claude-fable-5-2-high": "fable",
    "gemini-4-neon-xhigh": "codex",
    "claude-<family>-<version>-<effort>": "claude-<family>-<version>-<effort>",
}.items():
    got = port_text(f"use `{slug}`.")
    assert got == f"use `{want}`.", f"{slug} became {got}"
print("ok")
