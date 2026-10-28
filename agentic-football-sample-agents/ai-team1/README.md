# AI Team 1 - Memory+Gateway Combined Agents

This team combines both AgentCore Memory for cross-tick recall and AgentCore Gateway MCP tools for tactical analysis.

## Features

### Combined Capabilities
- **Memory**: Short-term memory for remembering opponent patterns, player tendencies, and game events
- **Gateway Tools**: Tactical analysis tools for better decision-making
- **New Tool**: Fatigue monitor for stamina management

### Agent Names
Following the balanced team pattern without gateway/memory postfix:
- `ai_gk_agent`
- `ai_def_agent`
- `ai_mid_agent`
- `ai_fwd1_agent`
- `ai_fwd2_agent`

## Field Coordinate System

The pitch is a **fixed** coordinate system (constant across ticks and matches), so
agents use hardcoded geometry rather than inferring it from live state each turn:

- `x` ranges from `-6.4` to `+6.4` (field length = 12.8 units)
- `y` ranges from `-3.5` to `+3.5` (field width = 7.0 units)
- **Goal width** = approximately 2.0 units (from y=-1.0 to y=+1.0)

Goal sides / attack direction are fixed by team:

| Team | Attacks toward | Own goal | Opponent goal |
|------|----------------|----------|---------------|
| Team 0 (HOME) | `+x` | `x = -6.4` | `x = +6.4` |
| Team 1 (AWAY) | `-x` | `x = +6.4` | `x = -6.4` |

These constants live in `field_geometry.py` (`get_pitch_bounds()` /
`get_goal_positions(team_id)`) and the gateway `gateway_tools/_field_geometry.py`.
A correct state summary reads:
`Pitch: x=-6.4..6.4, y=-3.5..3.5 | Your goal at x=-6.4 | Opponent goal at x=6.4 | Attack +x` (HOME; mirror for AWAY).

## Tools Available

### Existing Tools
1. `calculate_pass_options` - Pass success probability calculator
2. `evaluate_shot` - Shot success probability evaluator
3. `find_open_space` - Open space finder by zone
4. `get_defensive_assignment` - Opponent threat ranking

### New Tool Added
5. `monitor_fatigue` - Player stamina and fatigue monitor
   - Analyzes player stamina levels
   - Recommends energy conservation strategies
   - Helps manage player endurance throughout the match

## Quick Start

### Prerequisites
```bash
npm install -g @aws/agentcore aws-cdk
# Install uv from https://docs.astral.sh/uv/getting-started/installation/
# Configure AWS credentials
```

### Verify Setup
```bash
# Check syntax
python3 -m compileall .

# Test gateway tools
python3 test_tools.py

# Make test script executable
chmod +x run_test.sh
```

### Deploy
```bash
python deploy_all.py
```

### Test
```bash
# Test all agents (without LLM)
./run_test.sh

# Test specific agents
./run_test.sh ai-gk ai-def

# Test with LLM (requires AWS credentials)
./run_test.sh --llm
```

### Destroy
```bash
python destroy_all.py
```

### Verify Deployment
After deployment, check:
1. Agents are running in AWS Bedrock AgentCore console
2. Memory resource `team_memory` is created
3. Gateway `tactical-tools` with 5 Lambda functions is active
4. Each agent can access both memory and gateway tools
5. Agent ARNs are saved to `agent_arns.json` for football match site integration

### Agent ARNs for Football Match Site
The deployment script automatically:
1. Fetches ARNs for all 5 agents
2. Displays them in a clear format
3. Saves them to `agent_arns.json`
4. Provides template file `agent_arns_template.json`

Use the ARNs to configure the agents in your football match site.

## Project Structure

```
ai-team1/
├── AGENTS.md                 # Detailed agent documentation
├── README.md                 # This file
├── requirements.txt          # Combined Python dependencies
├── run_test.sh              # Test runner script
├── deploy_all.py            # Deployment script (updated for memory+gateway)
├── destroy_all.py           # Cleanup script
├── memory_gateway_agent_base.py      # Combined agent factory
├── memory_gateway_agent_base_cdk.py  # CDK variant
├── memory_gateway_invoke_handler.py  # Combined invoke handler
├── agentcore/
│   └── agentcore.json       # Updated config with memory + gateway + new tool
├── gateway_tools/
│   └── fatigue_monitor.py   # New fatigue monitoring tool
└── ai-gk/, ai-def/, etc./   # Individual agent directories
```

## Development

### Adding New Tools
1. Create tool in `gateway_tools/` directory
2. Add tool definition to `agentcore/agentcore.json`
3. Update agent system prompts to mention new tool
4. Test with `./run_test.sh`
5. Deploy with `python deploy_all.py`

### Modifying Agents
1. Edit individual agent files in `ai-*/src/main.py`
2. Update system prompts to better utilize memory and tools
3. Test changes locally
4. Redeploy

## Notes
- Memory configuration is injected as `MEMORY_TEAM_MEMORY_ID`
- Gateway configuration is injected as `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL`
- All agents use the combined `memory_gateway_agent_base` factory
- Test files should be added to each agent directory for proper testing