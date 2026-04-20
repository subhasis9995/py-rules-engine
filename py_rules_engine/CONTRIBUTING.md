# Contributing to PyRulesEngine

Thank you for your interest in contributing! We welcome contributions from everyone.

## How to Contribute

### 1. Reporting Bugs
- Search existing issues before opening a new one.
- Use the [Bug Report Template](.github/ISSUE_TEMPLATE/bug_report.md).
- Provide a minimal reproducible example if possible.

### 2. Feature Requests
- Check if the feature is already planned.
- Use the [Feature Request Template](.github/ISSUE_TEMPLATE/feature_request.md).

### 3. Submitting Pull Requests
- Fork the repository.
- Create a new branch for your changes.
- Ensure your code follows the established style (run `make lint`).
- Ensure all tests pass (run `make test`).
- Update documentation if necessary.
- Submit a PR with a clear description of the change.

## Development Setup

We use `hatch` for environment management.

```bash
# Install dependencies
pip install -e ".[dev,mcp]"

# Run tests
pytest

# Format and Lint
ruff format .
ruff check .
```

---

## Coding Standards

- **Types**: All new code must be fully type-annotated.
- **Async**: Prefer `async`/`await` for any I/O or engine logic.
- **CEL**: Ensure all rule expressions are valid CEL syntax.
- **Security**: Never use `eval()` or `exec()`.

---

## License

By contributing, you agree that your contributions will be licensed under the project's [MIT License](LICENSE).
