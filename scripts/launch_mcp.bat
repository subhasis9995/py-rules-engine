@echo off
REM scripts/launch_mcp.bat
REM Launcher for the PyRulesEngine MCP Server

set SCRIPT_DIR=%~dp0
"%SCRIPT_DIR%..\.venv\Scripts\python.exe" -m rules_engine_mcp.server
