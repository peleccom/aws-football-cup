# AI Team 1 Agents (Memory+Gateway) - Combined Capabilities

## Overview
This team combines both AgentCore Memory for cross-tick recall and AgentCore Gateway MCP tools for tactical analysis. Each agent has access to:
1. **Memory**: Short-term memory to remember opponent patterns, player tendencies, and game events across ticks
2. **Gateway Tools**: Five tactical analysis tools for better decision-making (4 original + 1 new)
3. **Automatic ARN Collection**: Agent ARNs are automatically captured for football match site integration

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
- Recall goalkeeper weaknesses and successful shooting positions
- Remember opponent movement patterns and defensive vulnerabilities

## Gateway Tools (5 Total)
Available MCP tools via AgentCore Gateway:

1. **calculate_pass_options** *(updated interface)*
   - Calculates pass success probability for each teammate
   - Helps choose safest/most effective pass recipient
   - **Interface**: Accepts `game_state`, `team_id`, `player_id`

2. **evaluate_shot** *(updated interface)*
   - Evaluates shot success probability and recommends aim point
   - Helps forwards make better shooting decisions
   - **Interface**: Accepts `game_state`, `team_id`, `player_id`

3. **find_open_space** *(updated interface)*
   - Grid-based open space finder by zone (attack/midfield/defense)
   - Helps players position themselves optimally
   - **Interface**: Accepts `game_state`, `team_id`, `player_id`, `zone` (optional)

4. **get_defensive_assignment** *(updated interface)*
   - Ranks opponent threats for defensive marking priority
   - Helps defenders and goalkeeper prioritize coverage
   - **Interface**: Accepts `game_state`, `team_id`, `player_id`

5. **monitor_fatigue** *(NEW TOOL)*
   - Monitors player stamina and fatigue levels
   - Recommends energy conservation strategies
   - Helps manage player endurance throughout the match
   - **Interface**: Accepts `game_state`, `team_id`, `player_id`

## Deployment & Football Match Integration

### Prerequisites
```bash
npm install -g @aws/agentcore aws-cdk
# Install uv from https://docs.astral.sh/uv/getting-started/installation/
# Configure AWS credentials (aws configure)
```

### Deploy All Agents with ARN Collection
```bash
cd ai-team1
python deploy_all.py
```
**The deployment script now automatically:**
- Deploys all 5 agents with combined memory+gateway capabilities
- Fetches agent ARNs using multiple fallback methods
- Saves ARNs to `agent_arns.json` for match site integration
- Displays ARNs in console for easy copying

### Agent ARN Output Files
After deployment, you'll get:
1. **Console Display**: Clear ARN listing for all 5 agents
2. **`agent_arns.json`**: JSON file with complete agent configuration
3. **`agent_arns_template.json`**: Template showing expected structure

### Test Agents Locally
```bash
# Make test script executable
chmod +x run_test.sh

# Test all agents (without LLM)
./run_test.sh

# Test specific agents
./run_test.sh ai-gk ai-def

# Test with LLM (requires AWS credentials)
./run_test.sh --llm

# Test gateway tools compatibility
python test_tools.py
```

### Destroy Deployment
```bash
python destroy_all.py
```

### Football Match Site Integration
1. **Deploy agents**: `python deploy_all.py`
2. **Copy ARNs**: From console or `agent_arns.json`
3. **Configure match**: Use ARNs as Team 1 agents
4. **Set environment**: Memory/gateway URLs auto-injected
5. **Start match**: All 5 agents ready with combined capabilities

## Configuration Files

### agentcore/agentcore.json *(Updated)*
- Defines 5 runtimes with names: `ai_gk_agent`, `ai_def_agent`, `ai_mid_agent`, `ai_fwd1_agent`, `ai_fwd2_agent`
- Includes `team_memory` resource for memory capabilities
- Includes `tactical-tools` gateway with **5 Lambda tools** (4 original + 1 new)
- Project name: `TeamStrandsMemoryGateway`

### Individual Agent Directories
Each agent (`ai-gk/`, `ai-def/`, etc.) contains:
- `src/main.py` - Updated to use `memory_gateway_agent_base` imports
- `requirements.txt` - Combined dependencies (memory + gateway)
- `test_local.py` - Local test script (optional)

### New Combined Factory Files
- `memory_gateway_agent_base.py` - Combined agent factory (regular flow)
- `memory_gateway_agent_base_cdk.py` - Combined agent factory (CDK flow)
- `memory_gateway_invoke_handler.py` - Combined invoke handler
- `deploy_all.py` - Updated deployment with ARN collection
- `run_test.sh` - Test runner with parameter support
- `test_tools.py` - Gateway tool compatibility test

## Updated Development Workflow

1. **Make changes** to agent logic in individual agent directories
2. **Test locally** using `./run_test.sh` and `python test_tools.py`
3. **Deploy** with `python deploy_all.py` (now includes ARN collection)
4. **Verify** deployment in AWS Console
5. **Integrate** with football match site using captured ARNs

## Key Technical Updates

### Gateway Tool Interface Compatibility
All gateway tools have been updated to accept the standardized interface:
- **Input**: `game_state`, `team_id`, `player_id` (plus optional `zone` for find_open_space)
- **Output**: Consistent JSON response format with error handling
- **Logging**: Added structured logging for debugging

### Memory+Gateway Agent Factory
New combined agent factory replaces separate gateway/memory factories:
- **Single import**: `from memory_gateway_agent_base import create_memory_gateway_agent_simple`
- **Combined capabilities**: Both MCP tools and memory session manager
- **Backward compatibility**: `create_memory_gateway_agent_simple()` matches original gateway signature

### ARN Collection System
Deployment script now includes multi-method ARN fetching:
1. **Primary**: AWS Bedrock Agent `get-runtime` API
2. **Fallback**: AWS Bedrock Agent `list-runtimes` with filtering
3. **Alternative**: CloudFormation stack output parsing
4. **Final**: Plausible ARN generation with manual verification instructions

### Runtime Naming Convention
Following balanced team pattern (no gateway/memory postfix):
- `ai_gk_agent` - Goalkeeper
- `ai_def_agent` - Defender
- `ai_mid_agent` - Midfielder
- `ai_fwd1_agent` - Forward 1
- `ai_fwd2_agent` - Forward 2

## Agent-Specific Memory Usage

### Goalkeeper (GK)
- **Memory**: Remembers opponent shooting patterns, goalkeeper weaknesses
- **Tools**: `get_defensive_assignment`, `calculate_pass_options`, `monitor_fatigue`
- **Position**: Player 0, stays near goal line

### Defender (DEF)
- **Memory**: Tracks opponent forward movements, defensive patterns
- **Tools**: `get_defensive_assignment`, `calculate_pass_options`, `find_open_space`
- **Position**: Player 1, shields goalkeeper

### Midfielder (MID)
- **Memory**: Removes opponent midfield patterns, successful pass combinations
- **Tools**: `calculate_pass_options`, `find_open_space`, `evaluate_shot`, `get_defensive_assignment`
- **Position**: Player 2, links defense and attack

### Forward 1 (FWD1)
- **Memory**: Remembers goalkeeper weaknesses, successful shooting positions
- **Tools**: `evaluate_shot`, `calculate_pass_options`, `find_open_space`, `monitor_fatigue`
- **Position**: Player 3, left/primary striker

### Forward 2 (FWD2)
- **Memory**: Remembers defensive vulnerabilities, successful attacking positions
- **Tools**: `evaluate_shot`, `calculate_pass_options`, `find_open_space`, `monitor_fatigue`
- **Position**: Player 4, right/secondary striker

## Environment Variables

### Auto-Injected by CDK
- `MEMORY_TEAM_MEMORY_ID` - Memory resource ID
- `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL` - Gateway endpoint URL
- `AWS_REGION` / `AWS_DEFAULT_REGION` - AWS region

### Optional Configuration
- `TEAM_ID` - Used for memory session naming (default: "default-team")
- `GATEWAY_ACCESS_TOKEN` - Bearer token for gateway auth (optional, NONE auth supported)

## Observed Match Findings

These findings came from AWS CloudWatch log review of deployed `ai-team1` runtimes and should be treated as the current operational history of this team.

### Match Report Caveat
- The AWSMinds match report can swap team attribution in the AI overview / coach's corner / command summary.
- Do not trust the prose summary alone.
- Identify our side by matching:
  - our runtime latency profile
  - our actual CloudWatch command mix
  - the deployed model / architecture
  - known prompt behaviors from this repo

### Confirmed Historical Issues
- Older away-side matches showed a real team attribution bug: agents invoked for team 1 sometimes reasoned as team 0 when `teamId` handling or payload interpretation was wrong.
- Older deployments also used invalid or unauthorized model configs in some sessions, causing every turn to fall back.
- `RESET` / `CLEAR_OVERRIDE` style behavior was previously overrepresented in some bad matches and could destroy team shape.

### Field Geometry (authoritative constants)
- **Measured, not documented (3,163 logged match states):** players are clamped at `x = ±6.4` and `y` stays within about `±3.5`, i.e. roughly **12.8 × 7.0 units, about 8.6× smaller than the documented ±55 / ±35 field**. Treat every number copied from the official docs, the sample teams or the Gateway tools (written for ±55) as 8.6× too big until it has been rescaled: `scale = 6.4 / 55 ≈ 0.116`. Examples already rescaled in `memory_gateway_invoke_handler.py`: pressure radius (`5.0 → 1.0`), pass-lane radius (`8 → 0.93`), pass distance penalty (`/120 → /14`). Unscaled constants that remain (e.g. `PRESS_RANGE = 20.0`, Gateway tools in `gateway_tools/`) cover the whole pitch and misfire.
- On a pitch this small every point is within shooting range, a pass over 5 units is a long one and the goal is only ~2 units wide. This is why the team now **shoots from any position** (see "Shooting policy").
- The match pitch is a **fixed** coordinate system — it does not change between ticks or matches, so there is no need to infer it from live state:
  - `x` ranges from `-6.4` to `+6.4` (field length = 12.8 units)
  - `y` ranges from `-3.5` to `+3.5` (field width = 7.0 units)
  - **Goal width** ≈ 2.0 units (from y=-1.0 to y=+1.0)
- Goal sides / attack direction are fixed by team:
  - **Team 0 (HOME)** attacks toward `+x` → own goal at `x=-6.4`, opponent goal at `x=+6.4`
  - **Team 1 (AWAY)** attacks toward `-x` → own goal at `x=+6.4`, opponent goal at `x=-6.4`
- `ai-team1` keeps local geometry helpers (`field_geometry.py`, local `state.py`, local `fallback.py`, gateway `_field_geometry.py`) so this team owns its geometry without changing shared `lib/`. These helpers now return the constants above directly (`get_pitch_bounds()` / `get_goal_positions(team_id)`) instead of scanning player/ball positions every turn — removing per-tick geometry work from the latency path.
- Expected state summary text: `Pitch: x=-6.4..6.4, y=-3.5..3.5 | Your goal at x=-6.4 | Opponent goal at x=6.4 | Attack +x` for HOME (mirror for AWAY).
- If live match logs ever show coordinates well outside `±6.4` / `±3.5`, re-confirm the constants in `field_geometry.py` before trusting command targets.

### Shooting policy (current)
- Any outfield player (DEF, MID, FWD1, FWD2) holding the ball issues `SHOOT` immediately, from any position (`_shoot_from_anywhere` in `memory_gateway_invoke_handler.py`, switch: `SHOOT_FROM_ANYWHERE`). It overrides the model's MOVE_TO / PASS and runs before the pressure-pass, low-stamina-pass and defender-clearance rules, which now skip a `SHOOT`.
- Aim goes to the corner away from the opposing goalkeeper; power is `1.0` beyond `LONG_SHOT_DISTANCE = 4.0` units, otherwise the `evaluate_shot` recommended power.
- DEF has `SHOOT` in `POSITION_COMMANDS` and its prompt. The GK uses `GK_DISTRIBUTE` (safe teammate, otherwise a long `KICK`), except under the crowd rule: with the ball and 2+ opponents within 3.0 of the centre of our goal line (`GK_CROWD_COUNT`, `GK_CROWD_RADIUS`) it issues `SHOOT` at full power at the corner away from their keeper (`_gk_shoot_when_crowded`, switch `GK_SHOOT_WHEN_CROWDED`; when off it falls back to a long `KICK` to the farthest outlet). `SHOOT` is in the GK command list for this only; with 0-1 opponents near, a GK `SHOOT` is turned back into `GK_DISTRIBUTE`.
- If matches show too many turnovers from long shots, set `SHOOT_FROM_ANYWHERE = False` (restores the earlier "shoot only from a good position, otherwise pass" behaviour).

### Defender Behavior Findings
- Defender back-passes to GK were confirmed in logs, but this was usually a conservative decision issue, not always a direction bug.
- DEF command targets should stay on realistic ranges within the fixed `±55` / `±35` pitch and move the ball upfield (toward the opponent goal) rather than pinning to the touchline.
- DEF pass patterns improved from repeated GK recycling toward more MID / forward distribution, though progressive passing still needs monitoring.

### Latency Findings
- The football engine sends state roughly every 2 seconds, so 3-second agent turns are already late.
- Logged slow turns were dominated by model time, not Python logic alone.
- Example pre-optimization logs showed:
  - total turn about `3.0s`
  - Bedrock model call about `2.4s` to `2.7s`
  - input tokens about `9.6k`
- Main latency contributors were:
  - oversized prompts
  - memory session history growing across matches
  - memory event overhead every turn
  - MCP/gateway setup overhead even when tools were not materially used

### Memory Findings
- Memory should stay enabled for this team, but it must not share one long session across many matches.
- The current code was updated to prefer per-match memory scoping by deriving a match/session id from payload/context and rebuilding the agent when the session changes.
- If no match/session id is found, logs should warn that memory fell back to a team-scoped session.

### Prompt Findings
- Long prompts materially increased token count and latency.
- Prompts were shortened and made more concrete:
  - clearer role identity
  - explicit action priorities
  - less repeated tool documentation
  - stricter DEF pass priorities
  - simpler FWD shoot/pass rules
- Keep the mandatory opening identity line in prompts, e.g. `You are an AI soccer goalkeeper controlling ONLY player {MY_PLAYER_ID} in a 5v5 match.`

### Model Findings
- `ai-team1` was switched back to `us.amazon.nova-2-lite-v1:0` after experiments with slower models.
- When reviewing logs, always confirm the actual deployed model before drawing latency conclusions.

### How To Validate The Next Deployment
- Check CloudWatch state summaries first.
- Confirm pitch/goal text matches the fixed geometry: `Pitch: x=-6.4..6.4, y=-3.5..3.5` with HOME goal at `x=-6.4` / opponent at `x=+6.4` (mirror for AWAY).
- Confirm command targets stay within `±6.4` (x) and `±3.5` (y).
- Compare command mix against the report, but trust CloudWatch logs over the report.
- Check whether memory session ids are per-match.
- Check Bedrock input token counts and model latency before and after any prompt or memory change.

## Troubleshooting Guide

### Common Issues & Solutions

1. **Deployment fails with AWS credentials error**
   ```bash
   aws configure
   aws sts get-caller-identity  # Verify credentials
   ```

2. **Gateway tools not accessible after deployment**
   - Check `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL` environment variable
   - Verify Lambda functions are deployed and running
   - Test with `python test_tools.py`

3. **Memory not persisting across ticks**
   - Verify `MEMORY_TEAM_MEMORY_ID` environment variable
   - Check IAM permissions for memory access
   - Ensure `session_manager` is properly initialized

4. **Agent ARNs not captured**
   - Manual fallback: Check AWS Console → Bedrock AgentCore → Runtimes
   - Use plausible ARN format: `arn:aws:bedrock:{region}:{account_id}:runtime/{runtime_name}`
   - Update `agent_arns.json` manually with correct ARNs

5. **Syntax errors in Python files**
   ```bash
   python3 -m compileall .  # Check all files
   python3 -m py_compile deploy_all.py  # Check specific file
   ```

### Tool Testing Sequence
```bash
# 1. Syntax check
python3 -m compileall .

# 2. Gateway tool test
python3 test_tools.py

# 3. Agent test (without LLM)
./run_test.sh

# 4. Full deployment test (with ARN collection)
python deploy_all.py
```

## Football Match Site Integration Checklist

### Pre-Deployment
- [ ] AWS credentials configured and verified
- [ ] CDK bootstrap completed for account/region
- [ ] Required tools installed (`agentcore`, `aws`, `node`, `cdk`, `uv`)

### Deployment
- [ ] Run `python deploy_all.py`
- [ ] Verify all 5 agents deploy successfully
- [ ] Confirm ARNs captured and displayed
- [ ] Check `agent_arns.json` file created

### Post-Deployment
- [ ] Copy ARNs from console or `agent_arns.json`
- [ ] Configure football match site with agent ARNs as Team 1
- [ ] Verify memory and gateway environment variables
- [ ] Test agent connectivity in match environment

### Monitoring
- [ ] Check CloudWatch logs for agent errors
- [ ] Monitor memory usage and tool call frequency
- [ ] Track agent performance in matches
- [ ] Update system prompts based on match results

## Quick Reference Commands

```bash
# Full deployment with ARN collection
python deploy_all.py

# Test specific agents
./run_test.sh ai-gk ai-def
./run_test.sh --llm ai-mid

# Check gateway tools
python test_tools.py

# Verify syntax
python3 -m compileall .

# Clean up deployment
python destroy_all.py

# Check AWS resources
aws bedrock-agent list-runtimes --region us-east-1
aws cloudformation describe-stacks --stack-name TeamStrandsMemoryGateway --region us-east-1
```

## Version Information

- **Team Name**: TeamStrandsMemoryGateway
- **AgentCore Version**: ≥0.25.0 required
- **Gateway Tools**: 5 total (4 original + 1 new fatigue monitor)
- **Memory Support**: AgentCore Memory (STM) with 7-day expiry
- **Deployment Method**: CDK/npm flow with automatic configuration injection
- **Last Updated**: October 2026
