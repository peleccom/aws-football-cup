# AI Team (Strands + Memory + Gateway) — Team1 Hybrid Agents

Five Strands agents (one per 5v5 position) that blend the balanced prompts,
AgentCore Memory (STM), and AgentCore Gateway tactical tools. The models learn from
previous ticks, then call MCP tools when they need deeper analysis.

## What's Different from the Balanced Team?

- **AgentCore Memory:** Each runtime is wired to `team_memory`, so the LLM can recall
  opponent tendencies, prior passes, and its own mistakes across ticks.
- **Gateway MCP tools:** Agents may call tactical Lambdas (pass calculator, shot
  evaluator, open-space finder, defensive assignments) whenever they decide tools add value.
- **Structured 4-layer prompts:** Each position follows the same skeleton —
  (1) identity ("Player N on HOME team"), (2) ordered decision priorities with a
  DEFAULT fallback, (3) phase playbook ("When OPPONENT has ball / WE have ball /
  ball loose"), (4) situational adjustments (WINNING/LOSING/stamina), and
  (5) hard NEVER constraints — layered on top of memory recall + tool usage
  guidance per position.
- **Stable tool use:** `team1_agent_base*.py` uses `tools=[mcp_client]`
  (ToolProvider mode) so Strands can actually execute tool calls. The
  `gateway_invoke_handler.py` auto-detects this mode and skips the outer
  `with mcp_client:` wrapper (which would cause "client session is currently
  running" errors). `BedrockModel` is pinned to `temperature=0, max_tokens=5000`
  (the proven gateway-team config from commit 3e73e22) — without it, Nova emits
  malformed ToolUse sequences and the runtime falls back to rule-based play.
  `MCPClient` is created with `continue_on_error=True` so a transient gateway
  outage degrades to zero tools instead of crashing the runtime.

Available MCP tools:
- `calculate_pass_options` — Pass success probability based on interception risk
- `find_open_space` — Grid-based open space finder by zone (attack/midfield/defense)
- `evaluate_shot` — Shot success probability with aim recommendation
- `get_defensive_assignment` — Opponent threat ranking for marking priority

Key details:
- `agentcore/agentcore.json` now declares both `team_memory` and the `tactical-tools`
  gateway, so one `agentcore deploy` provisions memory + tools + agents together.
- The CDK stack injects `MEMORY_TEAM_MEMORY_ID` and
  `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL` into every runtime.
- `team1_agent_base_cdk.py` (staged per agent) creates a Strands Agent with both
  the memory session manager and an MCP client. `gateway_invoke_handler.py` keeps
  the agent within a `with mcp_client:` block for tool access.

## Architecture

```
agents/
├── lib/                          # Shared library (unchanged)
└── ai-team-strands-team1/
    ├── ai-gk/                    # Goalkeeper  (player 0) — Nova Micro + Memory + Tools
    ├── ai-def/                   # Defender    (player 1) — Nova Lite  + Memory + Tools
    ├── ai-mid/                   # Midfielder  (player 2) — Nova Pro   + Memory + Tools
    ├── ai-fwd1/                  # Forward 1   (player 3) — Nova Micro + Memory + Tools
    ├── ai-fwd2/                  # Forward 2   (player 4) — Nova Lite  + Memory + Tools
    ├── agentcore/                # AgentCore project config (agents + memory + gateway)
    │   ├── agentcore.json        # Runtimes + team_memory + tactical-tools
    │   └── cdk/                  # CDK app used by `agentcore deploy`
    ├── team1_agent_base_cdk.py   # Hybrid memory+gateway agent factory (CDK flow)
    ├── gateway_invoke_handler.py # Invoke handler with MCP context (both flows)
    ├── gateway_tools/            # Lambda handlers for tactical tools
    ├── deploy_all.py             # Cross-platform deploy script
    ├── destroy_all.py            # Cross-platform teardown script
    └── README.md
```

## How Agents Use Memory + Tools

| Position | Memory Focus | Primary Tools |
|----------|--------------|----------------|
| GK  | Recall shooter tendencies, distribution mistakes | `get_defensive_assignment`, `calculate_pass_options` |
| DEF | Track which attackers beat them, preferred foot | `get_defensive_assignment`, `calculate_pass_options` |
| MID | Remember passing lanes that worked, press triggers | `calculate_pass_options`, `find_open_space`, `evaluate_shot` |
| FWD1 | Remember back-line gaps, prior shot outcomes | `evaluate_shot`, `calculate_pass_options`, `find_open_space` |
| FWD2 | Track combo runs with FWD1, defenders who bite | `evaluate_shot`, `calculate_pass_options`, `find_open_space` |

## Prerequisites

- Python 3.10+
- Node.js 20+ and npm
- AWS CLI configured with valid credentials
- AgentCore CLI and CDK: `npm install -g @aws/agentcore aws-cdk`
- [uv](https://docs.astral.sh/uv/getting-started/installation/) — used by the AgentCore CLI to package Python dependencies
- AWS account with Bedrock model access (Nova Micro, Lite, and/or Pro)
- Permissions for IAM, Lambda, CloudFormation, and Bedrock AgentCore
- CDK bootstrap (one-time per account/region): `cdk bootstrap aws://<account-id>/<region>`

Works on macOS, Linux, and Windows (PowerShell) — no WSL required.
No Python packages needed to deploy — `deploy_all.py` uses only the standard library.

## Deploy

Everything — the memory resource, the four Lambda tools, the MCP gateway, and all
five agents — is one CloudFormation deployment:

```bash
# macOS/Linux
AWS_DEFAULT_REGION=us-east-1 python deploy_all.py
```

```powershell
# Windows PowerShell
$env:AWS_DEFAULT_REGION = "us-east-1"
python deploy_all.py
```

The script checks prerequisites, writes the deploy target, bootstraps CDK if
needed, stages the shared `lib/`, `team1_agent_base_cdk.py`, and
`gateway_invoke_handler.py` into each agent directory, and runs
`agentcore deploy --yes`. That single deploy:

1. Creates or updates the `team_memory` resource and injects
   `MEMORY_TEAM_MEMORY_ID`.
2. Builds/deploys the Lambda tools under `gateway_tools/` and the `tactical-tools`
   gateway, injecting `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL`.
3. Packages and deploys all five agents.

## Local Test

```bash
python3 ai-gk/test_local.py
python3 ai-gk/test_local.py --llm  # needs AWS credentials + a deployed gateway
```

## Teardown

```bash
python destroy_all.py            # remove all 5 agents
python destroy_all.py ai-gk      # remove one agent
```

The memory resource and gateway stay in place; remove their entries from
`agentcore/agentcore.json` (or delete the CloudFormation stack) to tear them down.

## Legacy scripts

`deploy-all.sh` / `deploy-all-windows.ps1` (with `manage_gateway.py` and
`team1_agent_base.py`) remain for reference. They provision the gateway via
the legacy boto3 path and expect you to set `GATEWAY_URL` + `MEMORY_ID`
environment variables manually before running `agentcore deploy`. Prefer the
CDK-based `deploy_all.py` unless you explicitly need the legacy flow.
