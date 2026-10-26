---
name: aws-team-log-review
description: Use when the user asks to check AWS logs, CloudWatch logs, Bedrock AgentCore runtime logs, football team logs, Match results, or provides AWS console log links for a match. Pull the relevant log streams with AWS CLI, inspect agent decisions and latency, and summarize actionable findings.
---

# AWS Team Log Review

Use this skill when reviewing football-agent match behavior from AWS CloudWatch or Bedrock AgentCore runtime logs. Use the lestst logs, logs should be in one time range. Uslly match is taking 2 minutes

## Goal

Turn one or more AWS console log links, runtime names, or team/match identifiers into:

- the actual CloudWatch log events
- a concise diagnosis of agent behavior
- concrete code-change recommendations

## Preconditions

- AWS CLI must be installed
- local AWS credentials must be available
- default region is usually `us-east-1` unless the user says otherwise

First verify access:

```bash
aws sts get-caller-identity --region us-east-1
```

If that fails, stop and tell the user AWS credentials are not available in the current environment.

## Inputs You Can Work From

- full CloudWatch console URLs
- log group names and log stream names
- runtime names like `t1_ai_fwd2-...-DEFAULT`
- team ids / position ids from match output
- a request like "check ai-team1 logs"

## Console URL Decoding

CloudWatch console links often contain encoded log-group and log-stream names.

Typical patterns:

- `$252F` means `/`
- `$255B` means `[` and `$255D` means `]`

From a URL like:

```text
...#logsV2:log-groups/log-group/$252Faws$252Fbedrock-agentcore$252Fruntimes$252Ft1_ai_fwd2-XYZ/log-events/2026$252F10$252F25$252F$255Bruntime-logs-...$255Dabc
```

extract:

- log group: `/aws/bedrock-agentcore/runtimes/t1_ai_fwd2-XYZ`
- log stream: `2026/10/25/[runtime-logs-...]abc`

## Primary Commands

Fetch one stream:

```bash
aws logs get-log-events --region us-east-1 --log-group-name "/aws/bedrock-agentcore/runtimes/NAME" --log-stream-name "2026/10/25/[runtime-logs-...]..."
```

If you only know the group and need streams:

```bash
aws logs describe-log-streams --region us-east-1 --log-group-name "/aws/bedrock-agentcore/runtimes/NAME" --order-by LastEventTime --descending
```

If you need to discover candidate runtime groups:

```bash
aws logs describe-log-groups --region us-east-1 --log-group-name-prefix "/aws/bedrock-agentcore/runtimes/"
```

## What To Look For

### Behavior

- repeated `RESET`
- repeated `MOVE_TO` to static or extreme coordinates
- too much `PRESS_BALL`
- very passive outputs from `GK` or `DEF`
- invalid parameter shapes like `target_player` vs `target_player_id`
- Error logs
- obvious mismatch between prompt intent and actual command output

### Latency / Architecture

- repeated MCP handshake logs each tick
- repeated memory event creation each tick
- tool call logs versus no tool call logs
- evidence that latency is coming from runtime overhead rather than tactical tools themselves

### Failure Signals

- parse fallback usage
- runtime exceptions
- tool errors / 4xx / 5xx responses
- malformed JSON recovery
- missing player/team resolution in tool outputs

## Review Method

1. Verify AWS access.
2. Pull the exact streams the user provided.
3. Identify the position and team from the stream names.
4. Compare raw LLM outputs with the match symptoms.
5. Separate:
   - confirmed issues from logs
   - likely issues from code review
   - speculative improvements
6. Recommend only the smallest changes justified by the evidence.

## Match-Specific Heuristics For This Repo

This repo's football agents often show issues in these buckets:

- prompts that over-encourage `RESET`, `MOVE_TO`, or `PRESS_BALL`
- parser/schema mismatches in returned command parameters
- gateway tools expecting legacy payload fields while the match runtime sends newer ones
- memory+gateway overhead dominating per-tick latency

When reviewing logs, cross-check against:

- `agentic-football-sample-agents/lib/parsing.py`
- `agentic-football-sample-agents/lib/state.py`
- `agentic-football-sample-agents/lib/fallback.py`
- `agentic-football-sample-agents/ai-team1/ai-*/src/main.py`
- `agentic-football-sample-agents/ai-team1/gateway_tools/*.py`

## Match Report Caveats

Users often paste the web match report (score, "AI overview", "Coach's corner", awards, stats, "How agents played" command breakdown, "Agent performance" latency table) alongside or instead of logs.

- Known issue: in the report, command data is switched between the two teams in the AI overview. The AI overview / coach's corner text may describe one team's command mix (e.g. `PRESS_BALL` count, `RESET` count, `SHOOT` count, latency) as if it belonged to the other team.
- Never attribute command counts, latency, or awards to a team based on the AI overview alone.
- Before diagnosing, decide which side is ours by matching the report against things we know about our team:
  - the command types our prompts encourage or forbid (e.g. heavy `RESET` usage from older ai-team1 prompts)
  - expected latency for our model/architecture (memory + gateway + Haiku is typically ~1-1.5s per tick)
  - CloudWatch logs: the actual `commandType` values and timings our runtimes emitted
- If the report and the logs disagree, trust the logs and say explicitly that the report attribution looks swapped.
- If no logs are available, state the assumed team mapping and the evidence for it, and flag that conclusions flip if the attribution is swapped.

## Response Format

Prefer this structure:

### Findings

- list the confirmed issues first
- include file references when code is implicated
- state clearly whether the logs reflect currently deployed code or older behavior

### Needed Now

- changes that should be deployed immediately

### Not Proven Yet

- ideas that are plausible but not confirmed by the logs

## Important Cautions

- Do not claim a latency fix unless the logs show the changed path is actually responsible.
- Do not assume the currently deployed runtime matches the local uncommitted code.
- If the logs show only MCP context setup but no tool invocation, do not blame the tool logic for that latency.
- If the user asks for a review, focus on findings first, not a broad summary.
