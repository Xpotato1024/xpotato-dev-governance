# Contributing to XDG

[English](CONTRIBUTING.md) | [日本語](CONTRIBUTING.ja.md)

For suspected vulnerabilities, follow the [private reporting instructions](SECURITY.md).

Use an [issue](https://github.com/Xpotato1024/xpotato-dev-governance/issues)
to describe a reproducible bug, a missing capability, or a proposed improvement.
Include the expected behavior, observed behavior, relevant XDG version or commit,
and a minimal example. Remove credentials and private project data from reports.

## Set up and check a change

Read [AGENTS.md](AGENTS.md) and the applicable
[documentation](docs/README.md). XDG develops against its own governance registry.
Linux and Windows through WSL are the acceptance-verified environments. Developing
this repository requires [uv](https://docs.astral.sh/uv/getting-started/installation/),
Git, Node.js 24+ and npm. uv manages Python 3.12 and the development environment.

```sh
git clone https://github.com/Xpotato1024/xpotato-dev-governance.git
cd xpotato-dev-governance
uv sync --locked --extra dev --python 3.12
uv run --locked --extra dev xdg --root . validate
uv run --locked --extra dev xdg --root . context --path README.md
uv run --locked --extra dev xdg --root . plan --stage local
uv run --locked --extra dev xdg --root . verify --stage local
```

Use the file you intend to change in `context --path`. `uv sync` installs this
checkout in editable mode; `uv run` selects its environment without activation.
The committed `uv.lock` fixes development dependency versions. When changing
dependencies, update it with `uv lock` and review the lockfile with `pyproject.toml`.
The `dev` extra includes the packaging tools used by the installed-consumer check.
Before opening a pull request, run the declared PR plan and include the result
with the explanation of your change:

```sh
uv run --locked --extra dev xdg --root . verify --stage pr
```

The plan includes a separate installed Python consumer and a packed Node consumer.
The command writes receipts and logs under `.evidence/`. These are local
observations; independent review and authorization remain separate. Do not commit
private keys, provider credentials, host databases or execution artifacts.

## Keep changes reviewable

- Explain the problem, the intended behavior, and how the change was verified.
- Preserve the separation of implementation, policy and independent acceptance.
  A green test run or an agent's completion message is not release authorization.
- Keep contracts and generated artifacts consistent. Add a meaningful regression
  check for a demonstrated behavioral defect; prose-only edits do not need tests
  that merely repeat the new wording.
- Update English and Japanese document pairs together. Preserve command names,
  schema keys and record IDs; both languages describe the same implementation.
- Keep new work within the stated scope. Record required gaps rather than silently
  dropping them, and distinguish optional improvements from release requirements.

## Check the reader's experience

A documentation change needs a named reader and a concrete question or first task.
Start from the [first-use guide](docs/getting-started.md), with no development
conversation or separate application as assumed knowledge. Keep implementation
identifiers and migration history in the appropriate reference pages.

The acceptance plan checks links, language pairs, current diagrams and the shell
example extracted from the published guide. An independent reader also needs to
complete the guide and explain what check success does and does not authorize.
Record misunderstandings and the reviewed revision; a clean link report cannot
replace that review. CON-007 defines this acceptance boundary.

Only records marked `bootstrap: true` are copied by project initialization. Keep
project-specific decisions and grants unmarked or explicitly false; do not seed
another project with a developer's chosen models or repository paths.

## License and imported material

Contributions intentionally submitted for inclusion are covered by
[Apache License 2.0](LICENSE), subject to its contribution terms and any applicable
separate agreement. Retain attribution and license notices for imported material.

Imported code has a pinned [provenance record](packages/xdg-core/PROVENANCE.json),
[license](packages/xdg-core/licenses/hub/LICENSE) and
[notice](packages/xdg-core/licenses/hub/NOTICE). Record changes to imported files
and retain prominent modification notices. Do not replace the frozen source with
an automatic moving-branch synchronization.

The public GitHub repository and local distribution builds do not imply a PyPI or
npm release. The Node package's `private: true` prevents accidental npm publishing.
