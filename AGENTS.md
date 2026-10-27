# AGENTS

This repository was copied from official guide of agentic football,
This is sample of agents
ai-team-strands-balanced, ai-team-strands-extremely-defensive, ai-team-strands-memory, ai-team-strands-extremely-aggressive, ai-team-strands-gateway

We are working ONLY with one agent `agentic-football-sample-agents/ai-team1`. Our goal is win the competion

## Repo layout & site docs
- This repo is a GitHub Pages site (see `Gemfile`) plus a grab-bag of samples under directories like `demos/`, `experiments/`, and `snippets/`. Each sample has its own README; never guess setup steps without checking the sample’s directory first.
- The docs site is standard Jekyll-on-GitHub-Pages. Use Bundler even locally: `bundle install` once, then `bundle exec jekyll serve --livereload` from repo root. Gemfile pins `github-pages` so avoid `jekyll serve` without Bundler.
- `_config.yml` controls the published site. The site pulls Markdown pages (`index.md`, `demos.html`, etc.). Keep front-matter consistent; GitHub Pages will fail CI for unrecognized keys.

## Agentic football sample (`agentic-football-sample-agents/`)
- This is the largest codebase in the repo. It contains a shared `lib/` plus multiple team directories (`ai-team-strands-...`). Every team expects the shared library to stay untouched; per-team changes belong in the team folder you are modifying.
- Deploy scripts copy `lib/`, base factories, and invoke handlers into each agent directory at deploy time and then delete them. NEVER commit copied `lib/` folders or `_build/` artifacts—`deploy_all.py`/`deploy-all.sh`/`deploy-all-windows.ps1` already clean them up and `.gitignore` assumes they stay untracked.
- Teams are five Strands agents (`ai-gk`, `ai-def`, `ai-mid`, `ai-fwd1`, `ai-fwd2`). Each agent lives under `ai-*/` with `src/main.py`, `pyproject.toml`, and `test_local.py`. Shared logic (prompts, fallback, parsing) is in `lib/`.
- There are multiple deployment flows:
  - **CDK/npm flow (`deploy_all.py`)**: injects `team1_agent_base_cdk.py`, copies `lib/`, and runs `agentcore deploy --yes`. Requires `agentcore`, `aws`, `node`, `cdk`, and `uv` on PATH and AWS credentials. This is the authoritative deploy path for Team1 and other modern teams.
  - **Legacy shell/PowerShell (`deploy-all.sh`, `deploy-all-windows.ps1`)**: still available for reference; they expect you to set `GATEWAY_URL` / `MEMORY_ID` manually and manage IAM roles yourself. Use these only if explicitly asked.
- Testing without AWS: run each agent’s local test, e.g. `python3 ai-team1/ai-gk/test_local.py`. Add `--llm` only when AWS creds and a deployed gateway/memory are available.
- Quick static sanity check for large edits: `python3 -m compileall agentic-football-sample-agents/ai-team1` (or a specific team directory). This catches syntax issues without talking to AWS.
- When adding a new team, copy an existing team directory, rename it, and update `agentcore/agentcore.json`, deploy scripts, and README in that team folder. Keep shared `lib/` synchronized with the other teams—if you must change it, confirm every team still deploys.

## Style & workflow gotchas
- GitHub Pages + Python/AWS projects coexist. Ruby/Bundler, Node/npm, and Python tooling can all modify lockfiles; only touch the lockfile for the stack you are actually changing.
- Many scripts shell out to `agentcore`/`aws`/`cdk`. They assume those CLIs exist; document any extra prerequisites you add so future agents don’t break deployments.
- `main` is the default branch and mirrors GitHub. Keep new binaries or large artifacts out of the repo; `.gitignore` already covers `_build/`, `.bedrock_agentcore/`, and virtual envs—extend it if you add new generated paths.
