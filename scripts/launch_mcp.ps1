# scripts/launch_mcp.ps1
# Launcher for the PyRulesEngine MCP Server

$ErrorActionPreference = "Stop"

# Use the virtual environment's Python to run the server module
# We use -m rules_engine_mcp.server to ensure consistent discovery
& "$PSScriptRoot\..\.venv\Scripts\python.exe" -m rules_engine_mcp.server
