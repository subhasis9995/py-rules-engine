# Security Policy

## Supported Versions

The following versions of PyRulesEngine are currently being supported with security updates.

| Version | Supported          |
| ------- | ------------------ |
| v1.x    | :white_check_mark: |

## Reporting a Vulnerability

We take the security of PyRulesEngine seriously. If you believe you have found a security vulnerability, please do NOT report it publicly via a GitHub issue.

Please report vulnerabilities by emailing **[INSERT CONTACT EMAIL]**.

We will acknowledge your report within 48 hours and provide a timeline for a fix and public disclosure.

---

## Security Philosophy

PyRulesEngine is designed to be "Secure by Construction":
1. **CEL Sandbox**: We use Google's Common Expression Language (CEL) which is explicitly designed to be non-Turing complete and safe to evaluate.
2. **No `eval()`**: We strictly forbid the use of Python's native `eval()` or `exec()` for rule evaluation.
3. **Strict Validation**: All rules undergo schema and syntax validation before being executed.
