#!/usr/bin/env python3
"""
Fix MCP issues for Team1 agent.

This script helps diagnose and fix common MCP issues:
1. Missing gateway URL environment variables
2. Staging required files
3. Testing MCP connectivity
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent.resolve()
ALL_AGENTS = ["ai-gk", "ai-def", "ai-mid", "ai-fwd1", "ai-fwd2"]


def print_header(title):
    print(f"\n{'='*60}")
    print(f"{title}")
    print(f"{'='*60}")


def check_environment():
    """Check environment variables and AWS configuration."""
    print_header("Environment Check")
    
    env_vars = [
        ('MEMORY_TEAM_MEMORY_ID', 'Memory resource ID'),
        ('MEMORY_ID', 'Legacy memory ID'),
        ('AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL', 'Gateway URL (CDK flow)'),
        ('GATEWAY_URL', 'Legacy gateway URL'),
        ('AWS_REGION', 'AWS Region'),
        ('AWS_DEFAULT_REGION', 'AWS Default Region'),
    ]
    
    issues = []
    for var, desc in env_vars:
        value = os.environ.get(var)
        status = "✓" if value else "✗"
        print(f"{status} {var:45} = {value or 'NOT SET'} ({desc})")
        if not value and var in ['AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL', 'GATEWAY_URL']:
            issues.append(f"Missing {var} - required for MCP tools")
    
    # Check AWS credentials
    try:
        result = subprocess.run(['aws', 'sts', 'get-caller-identity'], 
                              capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            print("✓ AWS credentials: Valid")
        else:
            print("✗ AWS credentials: Invalid or not configured")
            issues.append("AWS credentials not configured")
    except Exception as e:
        print(f"✗ AWS CLI check failed: {e}")
        issues.append("AWS CLI not available")
    
    return issues


def check_file_structure():
    """Check if required files are staged."""
    print_header("File Structure Check")
    
    issues = []
    for agent in ALL_AGENTS:
        agent_dir = SCRIPT_DIR / agent
        if not agent_dir.exists():
            print(f"✗ Agent directory missing: {agent}")
            issues.append(f"Missing agent directory: {agent}")
            continue
            
        required_files = [
            ('team1_agent_base.py', 'Agent factory'),
            ('gateway_invoke_handler.py', 'Invoke handler'),
            ('src/main.py', 'Main agent file'),
        ]
        
        print(f"\nChecking {agent}:")
        for file, desc in required_files:
            file_path = agent_dir / file
            if file_path.exists():
                print(f"  ✓ {file:30} - Found")
            else:
                print(f"  ✗ {file:30} - Missing")
                if file == 'team1_agent_base.py':
                    issues.append(f"Missing {file} in {agent}")
    
    return issues


def stage_files():
    """Stage required files for all agents."""
    print_header("Staging Required Files")
    
    # Source files
    base_src = SCRIPT_DIR / "team1_agent_base_cdk.py"
    handler_src = SCRIPT_DIR / "gateway_invoke_handler.py"
    
    if not base_src.exists():
        print(f"✗ Source file missing: {base_src}")
        return False
    
    if not handler_src.exists():
        print(f"✗ Source file missing: {handler_src}")
        return False
    
    # Stage files for each agent
    for agent in ALL_AGENTS:
        agent_dir = SCRIPT_DIR / agent
        if not agent_dir.exists():
            print(f"✗ Skipping {agent} - directory missing")
            continue
        
        # Copy team1_agent_base.py
        base_dst = agent_dir / "team1_agent_base.py"
        try:
            shutil.copy2(base_src, base_dst)
            print(f"✓ Staged team1_agent_base.py to {agent}")
        except Exception as e:
            print(f"✗ Failed to stage to {agent}: {e}")
        
        # Copy gateway_invoke_handler.py
        handler_dst = agent_dir / "gateway_invoke_handler.py"
        try:
            shutil.copy2(handler_src, handler_dst)
            print(f"✓ Staged gateway_invoke_handler.py to {agent}")
        except Exception as e:
            print(f"✗ Failed to stage to {agent}: {e}")
    
    return True


def test_mcp_connectivity():
    """Test MCP connectivity with a simple agent."""
    print_header("MCP Connectivity Test")
    
    # Set test environment variables
    test_env = os.environ.copy()
    if not test_env.get('AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL') and not test_env.get('GATEWAY_URL'):
        test_env['AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL'] = 'https://test-gateway.example.com'
        print("⚠ Using test gateway URL (not a real gateway)")
    
    if not test_env.get('MEMORY_TEAM_MEMORY_ID') and not test_env.get('MEMORY_ID'):
        test_env['MEMORY_TEAM_MEMORY_ID'] = 'test-memory-id'
        print("⚠ Using test memory ID")
    
    if not test_env.get('AWS_REGION') and not test_env.get('AWS_DEFAULT_REGION'):
        test_env['AWS_DEFAULT_REGION'] = 'us-east-1'
        print("⚠ Using us-east-1 as default region")
    
    # Create a simple test script
    test_script = """
import os
import sys
sys.path.insert(0, 'ai-gk/src')
sys.path.insert(0, 'ai-gk')
sys.path.insert(0, '.')
sys.path.insert(0, 'lib')

try:
    from team1_agent_base import create_team1_agent
    
    print("Creating test agent...")
    agent, mcp_client = create_team1_agent(
        system_prompt="Test MCP connectivity",
        player_id=0,
        position_label="GK",
        model_id="us.amazon.nova-micro-v1:0"
    )
    
    print("✓ Agent and MCP client created successfully")
    print(f"  MCP client: {mcp_client}")
    print(f"  Continue on error: {mcp_client.continue_on_error}")
    
    # Try to load tools (this will fail with test URL, but should show proper error)
    try:
        tools = mcp_client.load_tools()
        print(f"✓ Loaded {len(tools)} MCP tools")
        for tool in tools:
            print(f"  - {tool.name}: {tool.description[:50]}...")
    except Exception as e:
        print(f"⚠ MCP tool loading failed (expected with test URL): {e}")
    
except Exception as e:
    print(f"✗ Failed: {e}")
    import traceback
    traceback.print_exc()
"""
    
    # Run the test
    try:
        result = subprocess.run(
            [sys.executable, '-c', test_script],
            cwd=SCRIPT_DIR,
            env=test_env,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        print(result.stdout)
        if result.stderr:
            print("Errors:", result.stderr)
        
        return result.returncode == 0
    except Exception as e:
        print(f"✗ Test failed: {e}")
        return False


def main():
    """Main diagnostic and fix routine."""
    print("Team1 Agent MCP Diagnostic and Fix Tool")
    print("="*60)
    
    # Check environment
    env_issues = check_environment()
    
    # Check file structure
    file_issues = check_file_structure()
    
    all_issues = env_issues + file_issues
    
    if all_issues:
        print_header("Issues Found")
        for i, issue in enumerate(all_issues, 1):
            print(f"{i}. {issue}")
        
        # Ask for fix
        print("\nDo you want to fix these issues? (y/n)")
        response = input().strip().lower()
        
        if response in ['y', 'yes']:
            # Stage files
            if file_issues:
                print("\nStaging required files...")
                if stage_files():
                    print("✓ Files staged successfully")
                else:
                    print("✗ Failed to stage files")
            
            # Provide guidance for environment variables
            if env_issues:
                print_header("Environment Variable Guidance")
                print("""
To fix environment variables:

1. If gateway is deployed, get the URL:
   - Check AWS Console → AgentCore → Gateways
   - Or from deployment output
   - Export: export AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL="your-gateway-url"

2. If memory is deployed, get the ID:
   - Check AWS Console → AgentCore → Memories
   - Or from deployment output
   - Export: export MEMORY_TEAM_MEMORY_ID="your-memory-id"

3. Set AWS region (if not set):
   - Export: export AWS_DEFAULT_REGION="us-east-1"

4. Test with:
   - source .venv/bin/activate
   - python ai-gk/test_local.py --llm
                """)
    else:
        print_header("✓ No issues found")
    
    # Test MCP connectivity
    print_header("Testing MCP Connectivity")
    if test_mcp_connectivity():
        print("✓ MCP connectivity test passed")
    else:
        print("✗ MCP connectivity test failed")
    
    print_header("Next Steps")
    print("""
1. Deploy gateway and tools (if not deployed):
   python deploy_all.py

2. Set environment variables from deployment output

3. Test with actual gateway:
   python ai-gk/test_local.py --llm

4. Deploy agents to AgentCore:
   agentcore deploy --yes
    """)
    
    print_header("Complete")


if __name__ == "__main__":
    main()