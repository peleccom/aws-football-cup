#!/usr/bin/env python3
"""
Test MCP connectivity for Team1 agent.
"""

import os
import sys

# Add paths
sys.path.insert(0, 'ai-gk/src')
sys.path.insert(0, 'ai-gk')
sys.path.insert(0, '.')
sys.path.insert(0, 'lib')

# Test environment
print("=== MCP Connectivity Test ===")
print(f"Current directory: {os.getcwd()}")
print(f"Python path: {sys.executable}")

# Check environment variables
env_vars = [
    'MEMORY_TEAM_MEMORY_ID',
    'MEMORY_ID',
    'AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL',
    'GATEWAY_URL',
    'AWS_REGION',
    'AWS_DEFAULT_REGION'
]

print("\n=== Environment Variables ===")
for var in env_vars:
    value = os.environ.get(var, 'NOT SET')
    print(f"{var}: {value}")

# Try to import and create agent
print("\n=== Testing Agent Creation ===")
try:
    # Set test environment variables if not set
    if not os.environ.get('MEMORY_TEAM_MEMORY_ID') and not os.environ.get('MEMORY_ID'):
        os.environ['MEMORY_TEAM_MEMORY_ID'] = 'test-memory-id'
        print("Set test MEMORY_TEAM_MEMORY_ID")
    
    if not os.environ.get('AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL') and not os.environ.get('GATEWAY_URL'):
        os.environ['AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL'] = 'https://test-gateway.example.com'
        print("Set test AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL")
    
    if not os.environ.get('AWS_REGION') and not os.environ.get('AWS_DEFAULT_REGION'):
        os.environ['AWS_REGION'] = 'us-east-1'
        print("Set test AWS_REGION")
    
    # Import
    from team1_agent_base import create_team1_agent
    
    print("✓ Successfully imported create_team1_agent")
    
    # Try to create agent
    try:
        agent, mcp_client = create_team1_agent(
            system_prompt="Test prompt",
            player_id=0,
            position_label="GK",
            model_id="us.amazon.nova-micro-v1:0"
        )
        print("✓ Successfully created agent and MCP client")
        
        # Check if MCP client is properly configured
        print(f"MCP client created: {mcp_client}")
        print(f"MCP client continue_on_error: {mcp_client.continue_on_error}")
        
    except Exception as e:
        print(f"✗ Failed to create agent: {e}")
        import traceback
        traceback.print_exc()
        
except Exception as e:
    print(f"✗ Failed to import: {e}")
    import traceback
    traceback.print_exc()

print("\n=== Next Steps ===")
print("1. Check if gateway is deployed:")
print("   - Run: python deploy_all.py (if gateway not deployed)")
print("   - Or check AWS Console for AgentCore Gateway")
print("2. Set gateway URL:")
print("   - Export AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL from deployment output")
print("3. Test with deployed gateway:")
print("   - Run: python ai-gk/test_local.py --llm")
