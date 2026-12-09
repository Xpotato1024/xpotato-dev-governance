# Xpotato Development Governance (XDG)

Design draft and reference prototype, not a finished framework. Four coequal
objectives: artifact quality, continuous development, governance, and delivery
velocity (including bounded incompleteness). Fourteen principles P01-P14;
L0 governance above five delivery layers L1-L5, with L3A AI and L3B machine
execution. The canonical definitions are in governance/framework.json.

## Bootstrap (Python 3.10+, standard library)

    python3 -m devgov validate
    python3 -m devgov context --path devgov/core.py
    python3 -m devgov record ADR-001
    python3 -m devgov impact CON-001
    python3 -m devgov route --detected L4 --signal lint_violation --attempts 0
    python3 -m devgov route --detected L4 --signal unknown --attempts 0
    python3 -m devgov plan --stage pr
    python3 -m unittest discover -s tests -v

The CLI demonstrates deterministic registry validation, effective context,
impact and recovery planning. Context resolves selected framework sections;
role and layer definitions can be retrieved separately by stable ID. Route output is a proposal, not proof of cause
or permission. The plan command does not execute checks. The context budget is
UTF-8 bytes, not tokens. Host rulesets and trusted independent CI are not yet
enforced. See docs/architecture.md, docs/verification.md, docs/velocity.md
and docs/roadmap.md. No license/publication decision has been made.

Model workload classes and candidate discovery:

    python3 -m devgov record POL-005
    python3 -m devgov record POL-006
    python3 -m devgov model-candidates --role worker --class T2

See docs/model-routing.md. Candidate discovery is not model qualification.

Target-level completion and continuity:

    python3 -m devgov reconcile --target product
    python3 -m devgov record POL-007

See docs/continuity.md and governance/continuity.json. Scheduled reconciliation
reports unresolved scope; it does not launch agents or grant completion.

## Independent Node reference package

    npm --prefix packages/xdg-core test
    cd packages/xdg-core && npm pack

The package imports pinned upstream Hub assessment code and its regression tests;
no Hub checkout or service is required. See [integration boundary](docs/integration-boundary.md)
and packages/xdg-core/PROVENANCE.json. No package has been published; no Hub
code has been replaced. Existing Python commands remain available.
