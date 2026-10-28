"""Memory+Gateway agent factory for AI soccer position agents.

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
from botocore.config import Config as BotoConfig
from strands import Agent, ModelRetryStrategy
from strands.models import BedrockModel
from strands.tools.mcp.mcp_client import MCPClient
from mcp.client.streamable_http import streamablehttp_client
from bedrock_agentcore.memory.integrations.strands.session_manager import AgentCoreMemorySessionManager
from bedrock_agentcore.memory.integrations.strands.config import AgentCoreMemoryConfig



logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _env_flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class SessionScopedAgent:
    """Builds a fresh Strands agent for each tick.

    A reused agent keeps every past tick in its message history, which grows
    without bound and broke tool-use turns in earlier matches. Each tick starts
    a new agent; cross-tick recall comes only from AgentCore Memory when enabled.

    The invoke handler passes this tick's tools to __call__ (per-position
    Gateway analysis tools bound to the tick's state), so a position can only
    call the tools it was given.
    """

    def __init__(self, system_prompt: str, position_label: str, model_id: str, enable_memory: bool):
        self._system_prompt = system_prompt
        self._position_label = position_label
        self._model_id = model_id
        self._enable_memory = enable_memory
        self._agent = None
        # One model client for the whole runtime: building it per tick cost ~40 ms.
        # Short timeouts and no retries: a late answer is useless (the engine
        # sends state every ~2 s), and the handler falls back to rules instead.
        self._model = BedrockModel(
            model_id=model_id,
            temperature=0.2,
            max_tokens=int(os.environ.get("MODEL_MAX_TOKENS", "300")),
            streaming=False,
            boto_client_config=BotoConfig(
                connect_timeout=2,
                read_timeout=int(os.environ.get("MODEL_READ_TIMEOUT_S", "5")),
                retries={"max_attempts": 1},
            ),
        )

    @property
    def messages(self):
        return getattr(self._agent, "messages", [])

    def _build_agent(self, session_key: str | None, tools: list | None = None):
        agent_kwargs = {
            "model": self._model,
            "system_prompt": self._system_prompt,
            "tools": list(tools or []),
            # Strands retries throttled calls after 4 s, 8 s, ...; a late answer is
            # useless, so fail fast and let the handler use its rule-based fallback.
            "retry_strategy": ModelRetryStrategy(max_attempts=1),
        }
        if self._enable_memory:
            memory_id = os.environ.get("MEMORY_TEAM_MEMORY_ID")
            team_id = os.environ.get("TEAM_ID", "default-team")
            if not memory_id:
                raise RuntimeError(
                    "MEMORY_TEAM_MEMORY_ID environment variable is required when ENABLE_MATCH_MEMORY=1."
                )
            session_suffix = session_key or f"team-{team_id}"
            agent_kwargs["session_manager"] = AgentCoreMemorySessionManager(
                agentcore_memory_config=AgentCoreMemoryConfig(
                    memory_id=memory_id,
                    session_id=f"match-{session_suffix}-{self._position_label}",
                    actor_id=f"{team_id}-{self._position_label}",
                ),
                region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
            )
        self._agent = Agent(**agent_kwargs)

    def __call__(self, prompt: str, tools: list | None = None):
        self._build_agent(os.environ.get("MATCH_SESSION_ID"), tools)
        return self._agent(prompt)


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
    logger.info(
        f"{position_label} loaded MCP tools: {[_tool_name(tool) for tool in tools]}"
    )
    # MCP tools must retain their native Strands tool specification. Wrapping
    # them as plain Python callables makes the registry reject their schema.
    return tools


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
    enable_gateway = _env_flag("ENABLE_GATEWAY_TOOLS", True)
    enable_memory = _env_flag("ENABLE_MATCH_MEMORY", False)

    mcp_client = MCPClient(_create_gateway_transport) if enable_gateway else None
    session_manager = None

    if enable_memory:
        logger.info(f"{position_label} memory enabled")
    else:
        logger.info(f"{position_label} memory disabled for lower latency")

    # Tools are supplied per tick by the invoke handler (build_analysis_tools).
    agent = SessionScopedAgent(system_prompt, position_label, model_id, enable_memory)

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


def create_agent(system_prompt: str, model_id: str = "us.amazon.nova-lite-v1:0"):
    """Create a lightweight no-Gateway agent for low-latency positions."""
    return SessionScopedAgent(system_prompt, "DEF", model_id, False)
