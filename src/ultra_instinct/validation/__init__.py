"""The rules that accept or reject model output (ADR-002).

Part of the security boundary: a change here waits for the owner (ADR-006). Rules only.
The code that calls a rule, and decides what to do when one rejects, lives elsewhere.
"""
