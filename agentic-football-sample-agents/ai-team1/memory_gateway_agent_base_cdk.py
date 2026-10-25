"""Memory+Gateway agent factory for AI soccer position agents (CDK/npm-CLI flow).

Sibling of memory_gateway_agent_base.py with the same public API, for deployments
made with the npm AgentCore CLI (`python deploy_all.py`). Combines capabilities from:
- gateway_agent_base_cdk.py: MCP Gateway tools via CDK-injected URL
- memory_agent_base_cdk.py: Memory via CDK-injected memory ID

deploy_all.py stages this file into each agent directory AS
memory_gateway_agent_base.py, so src/main.py imports it unchanged.
"""

import functools
import inspect
import json
import logging
import os
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp.mcp_client import MCPClient
from mcp.client.streamable_http import streamablehttp_client
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig

from command_tools import COMMAND_TOOLS


logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _snippet(value, limit: int = 2000) -> str:
    try:
        text = json.dumps(value, default=str)
    except TypeError:
        text = str(value)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... [truncated {len(text) - limit} chars]"


def _tool_name(tool) -> str:
    return (
        getattr(tool, "tool_name", None)
        or getattr(tool, "name", None)
        or getattr(tool, "__name__", None)
        or tool.__class__.__name__
    )


def _copy_tool_attrs(source, target) -> None:
    for attr in ("tool_name", "name", "description", "input_schema", "annotations"):
        if hasattr(source, attr):
            try:
                setattr(target, attr, getattr(source, attr))
            except (AttributeError, TypeError):
                pass


def _wrap_tool(tool, position_label: str):
    tool_name = _tool_name(tool)
    is_async = inspect.iscoroutinefunction(tool) or inspect.iscoroutinefunction(getattr(tool, "__call__", None))

    if is_async:
        @functools.wraps(tool)
        async def wrapped(*args, **kwargs):
            logger.info(f"{position_label} MCP call {tool_name}: {_snippet({'args': args, 'kwargs': kwargs})}")
            result = await tool(*args, **kwargs)
            logger.info(f"{position_label} MCP result {tool_name}: {_snippet(result)}")
            return result
    else:
        @functools.wraps(tool)
        def wrapped(*args, **kwargs):
            logger.info(f"{position_label} MCP call {tool_name}: {_snippet({'args': args, 'kwargs': kwargs})}")
            result = tool(*args, **kwargs)
            logger.info(f"{position_label} MCP result {tool_name}: {_snippet(result)}")
            return result

    _copy_tool_attrs(tool, wrapped)
    return wrapped


def _wrap_tools_with_logging(position_label: str, tools: list):
    wrapped_tools = [_wrap_tool(tool, position_label) for tool in tools]
    logger.info(
        f"{position_label} loaded MCP tools: {[_tool_name(tool) for tool in tools]}"
    )
    return wrapped_tools


def _create_gateway_transport():
    """Build a Streamable HTTP transport pointing at the AgentCore Gateway.

    Supports both NONE auth (no token) and token-based auth.
    """
    gateway_url = os.environ.get("AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL")
    if not gateway_url:
        raise RuntimeError(
            "AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL environment variable is "
            "required. It is injected automatically when the agent is deployed "
            "via `python deploy_all.py` with the tactical-tools gateway "
            "declared in agentcore/agentcore.json."
        )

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
    - Gateway: MCP tools for tactical analysis (via CDK-injected URL)
    - Memory: Session manager for cross-tick recall (via CDK-injected memory ID)

    Required env vars:
      AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL — injected by the CDK stack for
                                             the "tactical-tools" gateway
      GATEWAY_ACCESS_TOKEN                 — Bearer token (optional, NONE auth)
      MEMORY_TEAM_MEMORY_ID                — injected by the CDK stack for the
                                             "team_memory" resource in agentcore.json
      TEAM_ID                              — used as actor_id and session_id prefix

    Returns:
      (agent, mcp_client, session_manager) — caller must use `with mcp_client:` 
      context manager when invoking the agent so tools remain available.
    """
    # Setup Gateway MCP Client
    mcp_client = MCPClient(_create_gateway_transport)
    
    # Setup Memory Session Manager
    memory_id = os.environ.get("MEMORY_TEAM_MEMORY_ID")
    team_id = os.environ.get("TEAM_ID", "default-team")

    if not memory_id:
        raise RuntimeError(
            "MEMORY_TEAM_MEMORY_ID environment variable is required. "
            "It is injected automatically when the agent is deployed via "
            "`python deploy_all.py` with the team_memory resource declared "
            "in agentcore/agentcore.json."
        )

    session_manager = AgentCoreMemorySessionManager(
        agentcore_memory_config=AgentCoreMemoryConfig(
            memory_id=memory_id,
            session_id=f"match-{team_id}-{position_label}",
            actor_id=f"{team_id}-{position_label}",
        ),
        # The CDK flow injects no region env var of its own; the AgentCore
        # runtime provides AWS_REGION. None lets boto3 resolve as a last resort.
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )

    # Fetch Gateway tool definitions inside the context so the connection is active
    with mcp_client:
        tools = mcp_client.list_tools_sync()
    tools = _wrap_tools_with_logging(position_label, tools)
    # Local command tools: the model's final action is a tool call, not raw JSON.
    tools = [*tools, *COMMAND_TOOLS]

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
