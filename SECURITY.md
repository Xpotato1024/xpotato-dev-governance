# Report a security issue in XDG

[English](SECURITY.md) | [日本語](SECURITY.ja.md)

If you suspect a vulnerability, keep the details out of public issues, pull
requests and comments. Examples include a check running without permission
or a host accepting evidence for the wrong source.

1. Sign in to GitHub and open [XDG Security](https://github.com/Xpotato1024/xpotato-dev-governance/security).
   If **Report a vulnerability** is available, use the private form.
2. If the form is unavailable, use [Issues](https://github.com/Xpotato1024/xpotato-dev-governance/issues)
   only to ask “How can I contact the maintainer privately?” Wait for the
   maintainer to confirm a private channel before sending any details.

## What to send privately

Include the XDG version (`xdg --version`) or commit, operating system, relevant
command or tool, permissions, expected and observed behavior, and impact.
Use a minimal example with synthetic data. Leave out tokens, signing keys,
private code and personal data. Commands and logs can contain secrets.
Do not attach raw logs, the `.evidence/` directory or host databases.

## Where commands run

- [`xdg verify`](docs/verification.md) runs project checks with the caller's
  OS permissions and inherits environment variables. Review the plan and
  the code it runs. Isolate untrusted code from credentials and sensitive files.
- [`xdg-mcp`](docs/mcp.md) exposes `xdg_verify` only with `--allow-execution`.
  Those checks run with the server account's permissions.
- Keep the [local host's](docs/local-host.md) database, trusted policy and
  signing keys outside the checkout and beyond worker control. XDG provides
  no OS sandbox. A passing local check alone grants no merge or release rights.
