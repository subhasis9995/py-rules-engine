import asyncio
import logging
import json
from pathlib import Path

# Import core engine and storage components
from rules_engine import RulesEngine, StorageManager
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.config import settings as engine_settings

# Import NLQ components from the MCP layer
from rules_engine_mcp.nlq.generator import NLQRuleGenerator
from rules_engine_mcp.config import get_nlq_settings
from rules_engine_mcp.logging_utils import configure_logging, new_session

async def run_e2e_test():
    # 1. Setup Logging
    configure_logging(level="INFO")
    new_session()  # Initialize the session ID for this demo run
    logger = logging.getLogger("e2e_test")
    
    logger.info("Initializing PyRulesEngine E2E Real-time Test...")

    # 2. Initialize Storage and Engine
    rules_dir = Path("rules")
    rules_dir.mkdir(exist_ok=True)
    
    storage_manager = StorageManager()
    storage_manager.register_provider(FileStorageProvider(rules_dir))
    storage_manager.load()
    
    engine = RulesEngine(storage_manager=storage_manager)
    
    # 3. Setup NLQ Generator
    nlq_settings = get_nlq_settings()
    generator = NLQRuleGenerator.from_settings(nlq_settings, storage_manager)

    # --- SCENARIO 1: RETAIL DISCOUNT ---
    logger.info("-" * 60)
    logger.info("SCENARIO 1: Retail Discount Logic")
    logger.info("-" * 60)
    
    nlq_prompt_1 = (
        "Create a workflow named 'RetailDiscount' at version 1.0.0. "
        "Rule 1: If subtotal is greater than 1000 and user_type is 'VIP', "
        "then apply a 15% discount (Output: 0.15). "
        "Rule 2: If user_type is not 'VIP' but subtotal is greater than 2000, "
        "then apply a 10% discount (Output: 0.10). "
        "Otherwise, apply 0% discount."
    )
    
    logger.info(f"Generating rule from NLQ: \"{nlq_prompt_1}\"")
    
    try:
        # Generate the rule
        gen_result_1 = await generator.generate(nlq_prompt_1, workflow_name="RetailDiscount")
        logger.info(f"Successfully generated and saved workflow to: {gen_result_1.storage_path}")
        
        # Reload storage to pick up the new file
        await storage_manager.reload_async()
        
        # Test Cases for Scenario 1
        test_inputs_1 = [
            {"subtotal": 1200, "user_type": "VIP", "description": "VIP with large purchase"},
            {"subtotal": 2500, "user_type": "Regular", "description": "Regular with very large purchase"},
            {"subtotal": 500, "user_type": "VIP", "description": "VIP with small purchase"}
        ]
        
        # USE THE DYNAMIC NAME FROM GENERATION
        wf_name_1 = gen_result_1.workflow.workflow_name
        
        for case in test_inputs_1:
            desc = case.pop("description")
            # WRAP INPUTS IN 'input1' as expected by the LLM prompts
            wrapped_input = {"input1": case}
            logger.info(f"Running Test Case: {desc} (Inputs: {wrapped_input})")
            
            results = await engine.execute_all_rules_async(wf_name_1, named_inputs=wrapped_input)
            
            for res in results:
                if res.is_success:
                    logger.info(f"  MATCH: Rule '{res.rule_name}' passed!")
                    if res.action_result and res.action_result.output:
                        logger.info(f"  RESULT: {res.rule_name} -> Output: {res.action_result.output}")
                elif not res.was_skipped:
                    logger.info(f"  NO MATCH: Rule '{res.rule_name}' failed.")
                
                # Print child results if it's a complex rule
                if res.child_results:
                    for child in res.child_results:
                        if child.is_success:
                            logger.info(f"    - Child Match: '{child.rule_name}' -> {child.action_result.output if child.action_result else 'OK'}")

    except Exception as e:
        logger.error(f"Scenario 1 failed: {e}", exc_info=True)

    # --- SCENARIO 2: HEALTH TRIAGE ---
    logger.info("-" * 60)
    logger.info("SCENARIO 2: Health Triage Logic")
    logger.info("-" * 60)
    
    # We add a hint to use LambdaExpressions if the Switch logic is too complex for the LLM to auto-derive
    nlq_prompt_2 = (
        "Create a workflow 'HealthTriage' version '1.1.0'. "
        "Rule 1: If patient_temp > 39.5 and patient_age < 5, status is 'URGENT'. "
        "Rule 2: Else if patient_temp > 38.0 and has_cough is true, status is 'STABLE_MONITOR'. "
        "Rule 3: Else, status is 'ROUTINE'. "
        "Use simple LambdaExpressions for each rule."
    )
    
    logger.info(f"Generating rule from NLQ: \"{nlq_prompt_2}\"")
    
    try:
        # Generate the rule
        gen_result_2 = await generator.generate(nlq_prompt_2, workflow_name="HealthTriage")
        logger.info(f"Successfully generated and saved workflow to: {gen_result_2.storage_path}")
        
        # Reload storage
        await storage_manager.reload_async()
        
        wf_name_2 = gen_result_2.workflow.workflow_name
        
        # Test Cases for Scenario 2
        test_inputs_2 = [
            {"patient_temp": 40.1, "patient_age": 3, "has_cough": False, "desc": "High fever child"},
            {"patient_temp": 38.5, "patient_age": 30, "has_cough": True, "desc": "Moderate fever with cough"},
            {"patient_temp": 36.6, "patient_age": 25, "has_cough": False, "desc": "Healthy adult"}
        ]
        
        for case in test_inputs_2:
            desc = case.pop("desc")
            wrapped_input = {"input1": case}
            logger.info(f"Running Test Case: {desc} (Inputs: {wrapped_input})")
            
            results = await engine.execute_all_rules_async(wf_name_2, named_inputs=wrapped_input)
            
            for res in results:
                if res.is_success:
                    logger.info(f"  MATCH: Triage identified by '{res.rule_name}'")
                    if res.action_result and res.action_result.output:
                        logger.info(f"  OUTCOME: {res.action_result.output}")
                elif not res.was_skipped:
                    logger.info(f"  NO MATCH: Rule '{res.rule_name}' failed.")

                # Print child results
                if res.child_results:
                    for child in res.child_results:
                        if child.is_success:
                            logger.info(f"    - Child Match: '{child.rule_name}' -> {child.action_result.output if child.action_result else 'OK'}")

    except Exception as e:
        logger.error(f"Scenario 2 failed: {e}", exc_info=True)

    logger.info("-" * 60)
    logger.info("End-to-End Real-time Test Complete.")

if __name__ == "__main__":
    asyncio.run(run_e2e_test())
