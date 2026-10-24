# AI Team 1 Agents (Memory+Gateway)

## Overview
This team combines both AgentCore Memory for cross-tick recall and AgentCore Gateway MCP tools for tactical analysis. Each agent has access to:
1. **Memory**: Short-term memory to remember opponent patterns, player tendencies, and game events
2. **Gateway Tools**: Four tactical analysis tools for better decision-making

## Agent Structure

### Player Positions
1. **Goalkeeper (GK)** - Player 0
   - Controls ONLY player 0
   - Uses memory to remember opponent shooting patterns
   - Uses gateway tools for defensive assignments and distribution decisions

2. **Defender (DEF)** - Player 1
   - Controls ONLY player 1
   - Uses memory to track opponent forward movements
   - Uses gateway tools for defensive assignments and pass options

3. **Midfielder (MID)** - Player 2
   - Controls ONLY player 2
   - Uses memory to remember opponent midfield patterns
   - Uses gateway tools for open space finding and pass options

4. **Forward 1 (FWD1)** - Player 3
   - Controls ONLY player 3
   - Uses memory to remember opponent defensive weaknesses
   - Uses gateway tools for shot evaluation and open space finding

5. **Forward 2 (FWD2)** - Player 4
   - Controls ONLY player 4
   - Uses memory to remember opponent defensive weaknesses
   - Uses gateway tools for shot evaluation and open space finding

## Memory Capabilities
Each agent maintains memory across game ticks to:
- Remember which opponents are most dangerous
- Track repeated patterns in opponent behavior
- Learn from previous successes and failures
- Adjust strategies based on historical match data

## Gateway Tools
Available MCP tools via AgentCore Gateway:

1. **calculate_pass_options**
   - Calculates pass success probability for each teammate
   - Helps choose safest/most effective pass recipient

2. **evaluate_shot**
   - Evaluates shot success probability and recommends aim point
   - Helps forwards make better shooting decisions

3. **find_open_space**
   - Grid-based open space finder by zone (attack/midfield/defense)
   - Helps players position themselves optimally

4. **get_defensive_assignment**
   - Ranks opponent threats for defensive marking priority
   - Helps defenders and goalkeeper prioritize coverage

## Deployment

### Prerequisites
```bash
npm install -g @aws/agentcore aws-cdk
# Install uv from https://docs.astral.sh/uv/getting-started/installation/
# Configure AWS credentials
```

### Deploy All Agents
```bash
cd ai-team1
python deploy_all.py
```

### Test Agents Locally
```bash
# Test all agents (without LLM)
./run_test.sh

# Test specific agents
./run_test.sh ai-gk ai-def

# Test with LLM (requires AWS credentials)
./run_test.sh --llm
```

### Destroy Deployment
```bash
python destroy_all.py
```

## Configuration Files

### agentcore/agentcore.json
- Defines 5 runtimes (agents) with names: `ai_gk_agent`, `ai_def_agent`, etc.
- Includes `team_memory` resource for memory capabilities
- Includes `tactical-tools` gateway with 4 Lambda tools

### Individual Agent Directories
Each agent (`ai-gk/`, `ai-def/`, etc.) contains:
- `src/main.py` - Main agent implementation
- `requirements.txt` - Python dependencies
- `test_local.py` - Local test script

## Development Workflow

1. **Make changes** to agent logic in individual agent directories
2. **Test locally** using `./run_test.sh`
3. **Deploy** with `python deploy_all.py`
4. **Verify** deployment in AWS Console

## Notes
- Agent names follow the pattern `ai_<position>_agent` (no gateway/memory postfix)
- Memory and gateway configurations are injected automatically by CDK
- All agents share the same `lib/` directory for common functionality
- Test files are copied from the balanced team template

## Troubleshooting

### Common Issues
1. **Deployment fails**: Check AWS credentials and region
2. **Tests fail**: Ensure Python dependencies are installed
3. **Memory not working**: Verify MEMORY_TEAM_MEMORY_ID environment variable
4. **Gateway tools not available**: Verify AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL environment variable

### Quick Syntax Check
```bash
python3 -m compileall ai-team1/
```