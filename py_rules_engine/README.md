<p align="center">
  <h1 align="center">PyRulesEngine</h1>
</p>

<p align="center">
  <strong>A cloud-agnostic, extremely secure, and high-performance Python Rules Engine. </strong>
</p>

<p align="center">
  <img alt="Python Version" src="https://img.shields.io/badge/python-3.13%2B-blue">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Production_Ready-009688">
  <img alt="Security" src="https://img.shields.io/badge/OWASP-Hardened-green">
  <img alt="Coverage" src="https://img.shields.io/badge/Coverage-Excellent-brightgreen">
  <img alt="FastMCP" src="https://img.shields.io/badge/FastMCP-Agentic_AI-purple">
  <a href="https://github.com/PyRulesEngine/py-rules-engine/actions/workflows/ci.yml">
    <img alt="CI Status" src="https://github.com/PyRulesEngine/py-rules-engine/actions/workflows/ci.yml/badge.svg">
  </a>
</p>

A production-grade rule execution engine that is natively compatible with the **Microsoft RulesEngine JSON Decision Model (JDM) schema**. Built for futuristic agentic AI deployments natively exposing its architecture as a Model Context Protocol (MCP) server for Claude Desktop, Gemini, Cursor, and enterprise LLM orchestrators. Designed for maximum speed utilizing asynchronous execution mechanisms, Google's Common Expression Language (CEL), pluggable storage layers, and deep-validation Natural Language to JDM conversion schemas.

## Why PyRulesEngine?
Traditional Python logic engines suffer heavily from severe Remote Code Execution (RCE) flaws by relying on the native `eval()` loop or insecure AST evaluation. PyRulesEngine completely bypasses these risks by using Google's Common Expression Language (CEL) combined with strict syntactic validation and architectural recursion limiters. This ensures your rules evaluate in a secure, sandboxed environment that is mathematically guaranteed to be non-Turing complete.

## Features
- **Agentic AI Native (MCP Support)**: Built-in Microsoft Model Context Protocol (MCP) server with an autonomous self-healing loop. Instantly generate, validate, and execute complex logic strictly from natural language! 
- **YAML & JSON JDM Support**: Industry-standard formats for rule definition. YAML is preferred for its readability and native support for multi-line expressions.
- **Google CEL Evaluator**: High-performance evaluation with support for advanced macros (`.exists()`, `.all()`, `.filter()`) and sandboxed execution.
- **Enterprise Math Extensions**: Built-in support for `abs()`, `min()`, `max()`, and `round()` functions within CEL expressions.
- **Production Hardening**: Mandatory syntax validation gate for all LLM-generated rules, plus protection against stack exhaustion and circular chains.
- **Action Triggers & Chaining**: Recursively chain workflows or trigger side-effects using `OnSuccess` or `OnFailure` actions.

## Quickstart

### 1. Define a Rule
Save your rule configuration in a YAML file. Note the use of CEL-native lowercase `true`.

```yaml
# rules/DiscountConfig.yaml
- WorkflowName: ApplyDiscount
  Version: "1.0.0"
  Rules:
    - RuleName: HighValueCheck
      RuleExpressionType: LambdaExpression
      Expression: customer.is_vip == true && invoice.total > 500.0
      SuccessEvent: 50_PERCENT_DISCOUNT
```

### 2. Run It
Evaluate the rule dynamically from Python asynchronously.

```python
import asyncio
from rules_engine.core.engine import RulesEngine
from rules_engine.storage.manager import StorageManager
from rules_engine.storage.file_system import FileStorageProvider

async def main():
    manager = StorageManager()
    manager.register_provider(FileStorageProvider("./rules"))
    engine = RulesEngine(manager)
    
    inputs = {
        "customer": {"is_vip": True},
        "invoice": {"total": 850}
    }
    
    results = await engine.execute_all_rules_async("ApplyDiscount", inputs, version="latest")
    print(f"Passed: {results[0].is_success} | Value: {results[0].success_event}")

asyncio.run(main())
```

## Documentation

Master PyRulesEngine using our extensive documentation resource guides:
- 📖 [Tutorial & Guides](./docs/TUTORIAL.md) - Learn to build complex configurations step-by-step.
- 🏗️ [Architecture Deep-Dive](./docs/ARCHITECTURE.md) - Explore the components, caching layers, and OWASP security mechanisms governing the execution nodes. 
- 📜 [JDM Schema Format Guide](./docs/JDM_SCHEMA.md) - Learn to structure specific hierarchical models effectively.
- 🤖 [LLM Prompting & Schema Generation](./docs/LLM_PROMPT_GUIDE.md) - Proper guidance for using LLMs to convert Natural Language queries into valid schemas.
- 💼 [Production-Grade Use Cases](./docs/Use-Case.md) - In-depth business domain examples including Financial Fraud, Healthcare, Cybersecurity, and E-commerce.

## Deployment

PyRulesEngine relies on container-native configurations or standalone script hooks to dynamically integrate into Model Context Protocol platforms and Agentic architectures. 

**Using Docker (Agentic API over SSE):**
Start your MCP rules engine asynchronously locally bounded to your agents. This creates an MCP SSE transport server on port `8000`.
```bash
docker-compose up --build
```
Ensure you provide your environment variables like `RULES_ENGINE__LLM_BACKEND` (openai, anthropic, or gemini) and `OPENAI_API_KEY`!

**Using Claude Desktop or Local `mcp`:**
You can deploy directly into a local MCP environment to test tool integration dynamically!
```bash
mcp run rules_engine_mcp/server.py
```

## Community & Governance

We welcome contributions and foster an inclusive environment.
- 🤝 **[Contributing](./CONTRIBUTING.md)**: Learn how to set up development and submit changes.
- 🛡️ **[Code of Conduct](./CODE_OF_CONDUCT.md)**: Our community standards and expectations.
- 🔒 **[Security Policy](./SECURITY.md)**: How to report vulnerabilities safely.
- 📜 **[Changelog](./CHANGELOG.md)**: Track history of changes and releases.

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for more details.
