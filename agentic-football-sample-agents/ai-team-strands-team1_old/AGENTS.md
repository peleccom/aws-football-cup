# Team1 Agent Notes

## Directory boundaries
- This team reuses the shared repo `lib/` at deploy time. Never edit the copied `ai-*/lib/` folders—modify `../../lib/` only when coordinating with every other team.
- Each position agent (`ai-gk`, `ai-def`, `ai-mid`, `ai-fwd1`, `ai-fwd2`) contains `src/main.py`, `pyproject.toml`, and `test_local.py`. Keep position-specific prompts within those files; fallbacks live in `lib/fallback.py`.
- `team1_agent_base.py` / `_cdk.py` provide the hybrid (memory + gateway) agent factory shared by all positions. Touch these only when you want to affect the whole team.

## Deployment flows
- **Preferred**: `AWS_DEFAULT_REGION=us-east-1 python deploy_all.py` from this directory. It copies `lib/`, stages `team1_agent_base_cdk.py`, injects env vars, and runs `agentcore deploy --yes`. Requires CLIs on PATH: `agentcore`, `aws`, `node`, `cdk`, `uv`.
- **Legacy scripts (`deploy-all.sh`, `deploy-all-windows.ps1`)**: Expect you to pre-create Lambda tools + gateway and set `GATEWAY_URL`/`MEMORY_ID`. Use only if the CDK flow isn’t allowed; after staging they call `agentcore deploy` per agent.
- `agentcore/agentcore.json` defines the five runtimes plus `team_memory` and `tactical-tools`. Update this file (and `agentcore/cdk/*`) whenever you add/remove agents or resources.

## Environment vars required at runtime
- CDK flow auto-injects `MEMORY_TEAM_MEMORY_ID` and `AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL`. If you run agents manually (legacy scripts or local invoke), export:
  - `MEMORY_ID=<team_memory_id>` (or `MEMORY_TEAM_MEMORY_ID`)
  - `GATEWAY_URL=<https endpoint>` and optional `GATEWAY_ACCESS_TOKEN`
- Missing memory env vars trigger `RuntimeError` from `_create_session_manager`; missing gateway URLs cause failure in `_create_gateway_transport`.

## Testing & validation
- Quick syntax check: `python3 -m compileall .`
- Position-level tests: `python3 ai-gk/test_local.py` (pass `--llm` only with AWS creds + deployed gateway/memory). Tests live under each `ai-*/test_local.py`.

## Generated / temporary files
- `_build/` and staged `lib/` or `team1_agent_base.py` copies are deployment artifacts—never commit them. `deploy_all.py` / `deploy-all.sh` clean these up; keep `.gitignore` entries in sync if you add new artifacts.
