"""Team1 hybrid (memory + gateway) agent factory for CDK/npm-CLI deployments.

deploy_all.py stages this file into each agent directory as
team1_agent_base.py, so src/main.py imports it unchanged. The legacy
deploy-all.sh path stages the sibling team1_agent_base.py file.
"""

import os
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp.mcp_client import MCPClient
from mcp.client.streamable_http import streamablehttp_client
from bedrock_agentcore.memory.integrations.strands.session_manager import (
    AgentCoreMemorySessionManager,
)
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig


def _create_gateway_transport():
    """Build a Streamable HTTP transport pointing at the AgentCore Gateway."""
    gateway_url = (
        os.environ.get("AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL")
        or os.environ.get("GATEWAY_URL")
    )
    if not gateway_url:
        raise RuntimeError(
            "AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL (or GATEWAY_URL) environment "
            "variable is required. It is injected automatically when the agent "
            "is deployed via `python deploy_all.py` with the tactical-tools "
            "gateway declared in agentcore/agentcore.json."
        )

    headers = {}
    access_token = os.environ.get("GATEWAY_ACCESS_TOKEN")
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"

    return streamablehttp_client(gateway_url, headers=headers)


def _create_session_manager(position_label: str) -> AgentCoreMemorySessionManager:
    memory_id = os.environ.get("MEMORY_TEAM_MEMORY_ID") or os.environ.get("MEMORY_ID")
    if not memory_id:
        raise RuntimeError(
            "MEMORY_TEAM_MEMORY_ID (or MEMORY_ID) environment variable is "
            "required. It is injected automatically when the team_memory "
            "resource in agentcore/agentcore.json is deployed."
        )

    team_id = os.environ.get("TEAM_ID", "default-team")
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")

    return AgentCoreMemorySessionManager(
        agentcore_memory_config=AgentCoreMemoryConfig(
            memory_id=memory_id,
            session_id=f"match-{team_id}-{position_label}",
            actor_id=f"{team_id}-{position_label}",
        ),
        region_name=region,
    )


def create_team1_agent(
    system_prompt: str,
    player_id: int,
    position_label: str,
    model_id: str = "us.amazon.nova-micro-v1:0",
) -> tuple[Agent, MCPClient]:
    """Create a Strands Agent with memory + MCP tools for Team1.

    The MCPClient is passed to the Agent as a ToolProvider (rather than
    eagerly listing raw MCP tool definitions). Strands then calls
    MCPClient.load_tools() lazily, which returns properly-wrapped AgentTool
    objects the model can actually invoke. Passing raw list_tools_sync()
    output makes Bedrock emit tool calls that Strands cannot execute, so the
    raw tool-call JSON leaks into the final text response and the command
    parser falls back to rule-based play.
    """

    session_manager = _create_session_manager(position_label)
    mcp_client = MCPClient(_create_gateway_transport, continue_on_error=True)
    # temperature=0 + max_tokens=5000: Nova tool-use stability, matching the
    # proven gateway-team config (commit 3e73e22). Without it, Bedrock emits
    # malformed ToolUse sequences and falls back to rule-based play.
    model = BedrockModel(
        model_id=model_id,
        temperature=0,
        max_tokens=5000,
    )

    # Fetch tool definitions inside the context so the connection is active.
    # Passing the client itself as a ToolProvider causes "client session is
    # currently running" errors when the invoke handler also wraps the call
    # in `with mcp_client:` — so we eagerly load the raw schemas here instead.
    with mcp_client:
        tools = mcp_client.list_tools_sync()

    agent = Agent(
        model=model,
        system_prompt=system_prompt,
        tools=tools,
        session_manager=session_manager,
    )

    return agent, mcp_client


def create_gateway_agent(*args, **kwargs):  # Backwards compatibility
    return create_team1_agent(*args, **kwargs)
