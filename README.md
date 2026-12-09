# Xpotato Development Governance (XDG)

**Design draft and reference prototype.** A model-agnostic framework for
contract-first development, deterministic verification, context supply and
layer-aware recovery. Not a production authorization or release system.

Canonical definitions live in governance/framework.json. L0 is the governance
plane above five development layers L1-L5; L3 separates AI and machine execution.
The 14 principles and role assignments are independent of model brands.

## Quick start (Python 3.10+, standard library)

    python3 -m devgov validate
    python3 -m devgov context --path devgov/core.py
    python3 -m devgov record ADR-001
    python3 -m devgov impact CON-001
    python3 -m devgov route --detected L4 --signal lint_violation --attempts 0
    python3 -m devgov route --detected L4 --signal unknown --attempts 0
    python3 -m devgov plan --stage pr
    python3 -m unittest discover -s tests -v

Context packets contain active scoped records and dependencies, not full ADR
history. Budget is UTF-8 bytes, not tokens. Route output is a proposal, not
proof of cause or a permission grant. The caller must authenticate signals and
authorize actions. The plan command enumerates checks; it does not run them.
See docs/architecture.md, docs/verification.md and docs/roadmap.md.
