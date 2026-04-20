import asyncio
import json
import logging
import os
import sys
import subprocess
from pathlib import Path
from typing import Any

from mcp.client.stdio import stdio_client, StdioServerParameters
from mcp.client.session import ClientSession
from dotenv import load_dotenv

# Load .env variables so they are passed to the server subprocess
load_dotenv()

# Configure logging to stderr
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s [%(levelname)s] %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger("mcp_protocol_test")

async def run_protocol_test():
    # 1. Configuration
    rules_dir = Path("rules").resolve()
    initial_files = set(rules_dir.glob("*"))
    
    logger.info("Initializing MCP Protocol E2E Test...")

    # 2. Server Parameters
    launcher_path = Path("scripts/launch_mcp.bat").resolve()
    
    # We will use a pipe for stderr to see what the server is doing
    server_params = StdioServerParameters(
        command=str(launcher_path),
        args=[],
        env=os.environ.copy()
    )

    try:
        # 3. Establish Connection
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                
                # --- INITIALIZE ---
                print("\n>>> [CLIENT] initialize")
                init_res = await session.initialize()
                print(f"<<< [SERVER] initialized")
                # print(json.dumps(init_res.model_dump(), indent=2))

                # --- 1. LIST TOOLS ---
                print("\n>>> [CLIENT] tools/list")
                tools_result = await session.list_tools()
                print(f"<<< [SERVER] tools/list (Received {len(tools_result.tools)} tools)")

                # --- 2. GENERATE RULE ---
                nlq_input = (
                    "Create a workflow 'ProtocolTestWorkflow' v1.2.3. "
                    "If input1.value > 100, result is 'HIGH'. Else result is 'LOW'."
                )
                print(f"\n>>> [CLIENT] tools/call: generate_rule_from_nlq")
                print(f"    Arguments: {json.dumps({'nlq': nlq_input, 'workflow_name': 'ProtocolTestWorkflow'})}")
                
                gen_response = await session.call_tool(
                    "generate_rule_from_nlq",
                    arguments={"nlq": nlq_input, "workflow_name": "ProtocolTestWorkflow"}
                )
                
                print(f"<<< [SERVER] Response:")
                for content in gen_response.content:
                    if hasattr(content, 'text'):
                        print(content.text)
                
                # --- 3. LIST WORKFLOWS ---
                print("\n>>> [CLIENT] tools/call: list_workflows")
                list_response = await session.call_tool("list_workflows")
                print(f"<<< [SERVER] Response:")
                for content in list_response.content:
                    print(content.text)

                # --- 4. EXECUTE WORKFLOW ---
                print("\n>>> [CLIENT] tools/call: execute_workflow")
                # FIX: use 'inputs' instead of 'named_inputs'
                exec_args = {
                    "workflow_name": "ProtocolTestWorkflow",
                    "inputs": {"input1": {"value": 150}}
                }
                print(f"    Arguments: {json.dumps(exec_args)}")
                
                exec_response = await session.call_tool(
                    "execute_workflow",
                    arguments=exec_args
                )
                
                print(f"<<< [SERVER] Response:")
                for content in exec_response.content:
                    print(content.text)

    except Exception as e:
        logger.error(f"Protocol test failed: {e}")
    finally:
        # 4. CLEANUP
        logger.info("-" * 60)
        logger.info("CLEANUP: Removing test-generated rules...")
        current_files = set(rules_dir.glob("*"))
        new_files = current_files - initial_files
        
        for file in new_files:
            try:
                if "ProtocolTestWorkflow" in file.name:
                    file.unlink()
                    logger.info(f" Deleted: {file.name}")
                else:
                    logger.warning(f" Identified new file but skipping deletion (name mismatch): {file.name}")
            except Exception as ex:
                logger.error(f" Failed to delete {file.name}: {ex}")
        
        logger.info("Cleanup Complete.")
        logger.info("MCP Protocol Test Finished.")

if __name__ == "__main__":
    asyncio.run(run_protocol_test())
