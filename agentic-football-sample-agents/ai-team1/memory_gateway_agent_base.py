"""Memory+Gateway agent factory for AI soccer position agents.

Creates a Strands Agent that:
1. Connects to an AgentCore Gateway via MCP for tactical analysis tools
2. Uses AgentCore Memory (STM) for cross-tick recall and learning

Combines capabilities from both gateway_agent_base.py and memory_agent_base.py.
"""

import os
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp.mcp_client import MCPClient
from mcp.client.streamable_http import streamablehttp_client
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig


def _create_gateway_transport():
    """Build a Streamable HTTP transport pointing at the AgentCore Gateway.

    Supports both NONE auth (no token) and token-based auth.
    """
    gateway_url = os.environ.get("GATEWAY_URL")
    if not gateway_url:
        raise RuntimeError("GATEWAY_URL environment variable is required")

    headers = {}
    access_token = os.environ.get("GATEWAY_ACCESS_TOKEN")
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    return streamablehttp_client(gateway_url, headers=headers)


def create_memory_gateway_agent(
    system_prompt: str,
    player_id: int,
    position_label: str,
    model_id: str = "us.amazon.nova-micro-v1:0",
) -> tuple[Agent, MCPClient, AgentCoreMemorySessionManager]:
    """Create a Strands Agent with both MCP Gateway tools and AgentCore Memory.

    Combines capabilities from:
    - Gateway: MCP tools for tactical analysis
    - Memory: Session manager for cross-tick recall

    Required env vars:
      GATEWAY_URL          — AgentCore Gateway MCP endpoint
      GATEWAY_ACCESS_TOKEN — Bearer token for Gateway auth (optional, NONE auth)
      MEMORY_ID            — AgentCore Memory resource ID
      TEAM_ID              — used as actor_id and session_id prefix

    Returns:
      (agent, mcp_client, session_manager) — caller must use `with mcp_client:` 
      context manager when invoking the agent so tools remain available.
    """
    # Setup Gateway MCP Client
    mcp_client = MCPClient(_create_gateway_transport)
    
    # Setup Memory Session Manager
    memory_id = os.environ.get("MEMORY_ID")
    team_id = os.environ.get("TEAM_ID", "default-team")

    if not memory_id:
        raise RuntimeError("MEMORY_ID environment variable is required")

    session_manager = AgentCoreMemorySessionManager(
        agentcore_memory_config=AgentCoreMemoryConfig(
            memory_id=memory_id,
            session_id=f"match-{team_id}-{position_label}",
            actor_id=f"{team_id}-{position_label}",
        ),
        region_name=os.environ.get("AWS_DEFAULT_REGION"),
    )

    # Fetch Gateway tool definitions inside the context so the connection is active
    with mcp_client:
        tools = mcp_client.list_tools_sync()

    model = BedrockModel(model_id=model_id)
    
    # Create agent with both tools and session manager
    agent = Agent(
        model=model,
        system_prompt=system_prompt,
        tools=tools,
        session_manager=session_manager,
    )

    return agent, mcp_client, session_manager


def create_memory_gateway_agent_simple(
    system_prompt: str,
    player_id: int,
    position_label: str,
    model_id: str = "us.amazon.nova-micro-v1:0",
) -> tuple[Agent, MCPClient]:
    """Simplified version that returns only agent and mcp_client.
    
    Useful for existing code that expects the gateway_agent_base.py signature.
    """
    agent, mcp_client, _ = create_memory_gateway_agent(
        system_prompt, player_id, position_label, model_id
    )
    return agent, mcp_client