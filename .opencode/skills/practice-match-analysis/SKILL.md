---
name: practice-match-analysis
description: Use when asked to run a football practice match, start a match in the Player Portal, inspect the live result, or analyze a completed practice match for ai-team1.
---

# Practice Match Analysis

Run one controlled practice match through the football web portal, collect the
result and live evidence, then diagnose ai-team1 behavior and propose concrete
code fixes.

## Preconditions

- Chrome DevTools MCP is available as `chrome-devtools`.
- The user is already authenticated in the Chrome profile, or can complete
  authentication when the portal requests it.
- The user provides the portal URL if it is not already open in Chrome.
- ai-team1 is deployed and its current agent ARNs are configured in the portal.

Do not guess credentials, agent ARNs, team identity, or a portal URL.

## Workflow

1. Inspect the current Chrome tabs and identify the football Player Portal.
2. If no portal tab is open, ask the user for the URL before navigating.
3. Inspect the page and locate the practice-match controls. Do not start a
   match until the selected teams and agent assignments are visible.
4. Confirm which side is ai-team1. Record the team name, team id, opponent,
   agent names/ARNs if shown, and the match configuration.
5. Start exactly one practice match unless the user asks for more. Record the
   start time, match id, and any visible configuration before clicking Start.
   - Portal flow: on the team dashboard click `Practice`, wait for
     `All agents ready`, select an opponent, then click `START MATCH`.
     Selecting an opponent alone does not start the match.
   - Opponent default: if the user does not specify one, use opponent 1,
     `The Benchmark FC`, without asking. Options are 1 `The Benchmark FC`,
     2 `Total Attack United`, 3 `Fort Knox Athletic`.
   - After clicking `START MATCH`, the page shows `PREPARING MATCH...`, then
     `LIVE`, then the final score. Wait for `View Report` before reading results.
   - Long waits can time out in the MCP tool. Re-check with a snapshot and
     `list_pages` rather than repeating the start action.
6. Observe the match periodically. Capture score changes, goals, own goals,
   possession, command breakdown, latency, errors, and any coach/report
   summaries. Do not interfere with the match after starting it.
7. Wait until the final result is available. If the portal has a match-detail
   or report view, open it and capture the complete report rather than only
   the headline score.
8. If AWS logs are accessible, use the `aws-team-log-review` skill to inspect
   the matching AgentCore runtime streams for the same time range. Prefer raw
   CloudWatch command logs over portal prose when attribution differs.
9. Compare observed commands against the deployed ai-team1 source, especially:
   - `command_tools.py` position-specific tool lists
   - `fallback.py` fallback decisions
   - `state.py` team/goal/possession interpretation
   - `memory_gateway_invoke_handler.py` parsing and one-command enforcement
   - prompt priorities in each `ai-*/src/main.py`
10. Report findings ordered by severity. Separate confirmed evidence from
    hypotheses and identify whether the report describes ai-team1 or its
    opponent.

## Proven Operational Findings

These findings were confirmed in practice match
`a722b790-50f1-4bc4-b656-ccae1fd3c0ff` on 2026-10-27 and should be checked in
future matches:

- The Player Portal can swap the two teams' command breakdowns and coach
  recommendations. In that match, the portal credited No Context FC with
  pressing and marking, but CloudWatch `team0` logs showed the actual No
  Context mix was approximately 80% `MOVE_TO`, with no `MARK` or `PRESS_BALL`.
- Verify attribution by matching the portal match id to the runtime stream
  suffix, for example `runtime-logs-<match-id>-team0-posN`, then count the raw
  `Tool #N: cmd_*` events for all five positions.
- The deployed ai-team1 runtime logs showed repeated `unrecognized tool
  specification` warnings when native Gateway MCP tools were wrapped as plain
  Python callables. Gateway tools must retain their native Strands tool
  objects and schemas. Treat this warning as a deployment defect, not a
  harmless startup message.
- Command tools can work while Gateway tools fail registration. Confirm both
  the `loaded command tools` line and the absence of tool-registry warnings.
- Match sessions should contain the match id and position, such as
  `match-<match-id>-team0-pos1-DEF`; this confirms memory is scoped per match.
- A successful portal connectivity check and `100%` report success rate do not
  prove tactical correctness. Inspect raw command types and parameters.
- The deployed team uses fixed geometry: `x=-55..55`, `y=-35..35`; team 0
  attacks toward `+x`, and team 1 attacks toward `-x`.
- Match `e13052e1` (2–1 loss, shot hit the bar at the end): `evaluate_shot`
  was never invoked (zero Gateway tool lines, zero `t1-evaluate-shot` streams).
  The model wrote "I will use the `evaluate_shot` tool" and then called
  `cmd_shoot` directly. A stated tool intention with no tool call is a skipped tool.
- Match `73c4ee60` (0–2 loss): the portal again swapped the command columns
  (its "The Benchmark FC" column matched our logs). Our team had 0
  `press_ball`, 0 `mark` from DEF, 0 `gk_distribute` from GK, and 13 shots
  all at `TR` after the aim rule. The failure was passive defence, not the
  shooting angle.
- No `press_ball` appeared in either match. Repeated `MOVE_TO` during a
  lost-ball phase was the dominant failure mode. The invoke handler now turns
  the second consecutive `MOVE_TO` near a loose or opponent-held ball into
  `PRESS_BALL` (`memory_gateway_invoke_handler.py`, `adjust_commands`).
- The goalkeeper stayed at `x=-55` for the whole match, so the depth clamp
  never fired. It is not a cause of the concessions.
- `agentId` can repeat across teams (`agentId_0` is each side's goalkeeper).
  Ball-holder logic must not attribute possession from `agentId` alone when
  the id exists on both sides. The current code returns `unknown` and fires no rule.

## Evidence To Capture

- Match id, start/end time, team names, and team assignment.
- Final score and goal times.
- Possession and command counts by command type.
- Own goals, failed actions, invalid commands, and fallback usage.
- Per-agent latency, timeout, and error counts.
- Pitch coordinates and attack direction in state summaries.
- Memory session id and whether it is scoped to this match.
- Raw CloudWatch lines supporting each important finding.

## Analysis Rules

- Never infer that the winning side is ai-team1 from the report alone.
- Match portal summaries may swap team attribution. Reconcile team identity
  using runtime names, command mix, model, latency, and CloudWatch logs.
- Treat the command breakdown as untrusted until it agrees with raw CloudWatch
  `Tool #N: cmd_*` events. If it differs, explicitly report the portal section
  as swapped and use CloudWatch for tactical conclusions.
- A high `MOVE_TO` count is not automatically a bug; check whether the agent
  had possession, whether the move was defensive, and whether `PASS` or
  `SHOOT` opportunities existed.
- Treat undocumented commands, invalid parameters, out-of-bounds coordinates,
  repeated `RESET`/`CLEAR_OVERRIDE`, and missing defensive actions as concrete
  findings only when supported by raw commands or a reliable report.
- Check the fixed field geometry: `x=-55..55`, `y=-35..35`; HOME attacks
  toward `+x`, AWAY attacks toward `-x`.
- Do not change prompts or command policies solely from one ambiguous report.
  State the evidence and recommend a minimal experiment when causality is
  uncertain.
- If DEF or MID has a high `MOVE_TO` share and zero `MARK`/`INTERCEPT`, check
  the loaded tool list first, then strengthen defensive prompt rules before
  changing the fallback algorithm.
- If GK distributes to a forward under pressure, inspect and constrain the
  `cmd_gk_distribute` target policy to DEF/MID before tuning prompts.

## Tool-Call Verification

Gateway (MCP) tools are not wrapped in the deployed agents, so their use is
logged only through the per-turn line:

```
<POS> tools used this turn: ['cmd_move_to', 'evaluate-shot___evaluate_shot', ...]
```

Check for each runtime stream of the match:

1. Count `tools used this turn` entries that include `evaluate-shot___*`,
   `get-defensive-assignment___*`, `find-open-space___*`, or
   `calculate-pass-options___*`.
2. If the count is zero, check `/aws/lambda/t1-evaluate-shot` (and the other
   `t1-*` Lambdas) for log streams in the match time range. No streams means
   the Lambda was never invoked.
3. Search raw text for `evaluate_shot` in `<thinking>` blocks. A model stating
   it will use a tool and then calling `cmd_shoot` directly means the tool was
   skipped, not that it ran.
4. Confirm `SHOOT aim … -> …`, `GK MOVE_TO x … clamped`,
   `… holds ball, … -> GK_DISTRIBUTE`, and `MOVE_TO x2 … -> PRESS_BALL` lines
   for invoke-handler rules. Their absence where the situation occurred is a
   deployment-lag or rule-gating signal.
5. Count `press_ball` per runtime. Zero across a whole match with the ball
   lost repeatedly means the press rule did not fire or was not deployed.

Known limitation: `aim_location` mapping for open goals (`TL/TR/BL/BR`)
follows `gateway_tools/evaluate_shot.py`. The meaning of `T`/`B` against the
game's goal coordinates is not documented in the spec, so verify with a
practice shot before relying on it.

## Memory Sequence Check (`invalid sequence as part of ToolUse`)

Log line: `modelStreamErrorException ... Model produced invalid sequence as part of
ToolUse`. Cause found in match `d2055458`: the command tool used
`agent.cancel(message=<command JSON>)`, which stored an extra assistant text
message next to the real toolUse. Memory then held consecutive assistant turns
(78 pairs in one forward's session) and Bedrock rejected the next call. Fixed
by removing the cancel from `command_tools.py`. Verify with:

```bash
aws bedrock-agentcore list-events --memory-id <id> --actor-id default-team-<POS> \
  --session-id match-<match-id>-team0-pos<N>-<POS> --include-payloads
```

Then count adjacent same-role messages in the conversational payloads. After
the fix the count should be 0, and errors in CloudWatch should stop.

## Output Format

Return:

1. Match identity and whether ai-team1 was verified.
2. Final result and key statistics.
3. Findings ordered by severity, with evidence.
4. Recommended code or prompt changes, naming exact files/functions.
5. Testing or redeployment steps needed before the next practice match.

## Deployment Verification

After a code fix, use the repository's authoritative deployment flow:

```bash
cd agentic-football-sample-agents/ai-team1
python3 deploy_all.py
agentcore status
```

Confirm all five runtimes, the memory resource, the tactical-tools gateway, and
all five gateway targets report `deployed`. Confirm staged helper files are
removed from the agent directories after deployment. The deployment flow also
writes the current ARNs to `agent_arns.json`.

If the match cannot be started because the portal is unavailable, authentication
is missing, or agent assignments are unclear, stop and ask only for the missing
information.
