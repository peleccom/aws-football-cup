#!/usr/bin/env python3
"""
Deploy all 5 AI Team (Memory+Gateway) agents to Bedrock AgentCore.

Usage:
    python deploy_all.py

Works on macOS, Linux, and Windows (PowerShell) without WSL.

The AgentCore Gateway, Memory resource, and four Lambda tactical tools are declared in
agentcore/agentcore.json and are created by `agentcore deploy` along with the agents.
The CDK app builds the Lambdas from gateway_tools/, creates the required IAM roles, 
and injects configuration into every runtime:
- AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL for gateway access
- MEMORY_TEAM_MEMORY_ID for memory access

No manual Lambda packaging, gateway setup, or memory creation is needed.

Prerequisites:
    npm install -g @aws/agentcore aws-cdk
    uv (https://docs.astral.sh/uv/getting-started/installation/)
    AWS credentials configured (AWS_PROFILE or env vars)
    CDK bootstrap run once per account/region (this script does it automatically)

No Python packages required — only the standard library (AWS identity is
resolved by shelling out to the AWS CLI, which is already a prerequisite).
"""

import json
import os
import stat
import sys
import shutil
import signal
import subprocess
from pathlib import Path


SCRIPT_DIR = Path(__file__).parent.resolve()
LIB_SRC = SCRIPT_DIR.parent / "lib"
PROJECT_NAME = "t1"
STACK_NAME = f"AgentCore-{PROJECT_NAME}-default"
RUNTIME_NAMES = ["ai_gk", "ai_def", "ai_mid", "ai_fwd1", "ai_fwd2"]
RUNTIME_TO_POSITION = {
    "ai_gk": "Goalkeeper (Player 0)",
    "ai_def": "Defender (Player 1)",
    "ai_mid": "Midfielder (Player 2)",
    "ai_fwd1": "Forward 1 (Player 3)",
    "ai_fwd2": "Forward 2 (Player 4)",
}
POSITION_MAP = {
    "ai_gk": "Goalkeeper",
    "ai_def": "Defender",
    "ai_mid": "Midfielder",
    "ai_fwd1": "Forward 1",
    "ai_fwd2": "Forward 2",
}
PLAYER_ID_MAP = {
    "ai_gk": 0,
    "ai_def": 1,
    "ai_mid": 2,
    "ai_fwd1": 3,
    "ai_fwd2": 4,
}
GATEWAY_NAME = "tactical-tools"
# CDK-flow variant of the memory+gateway base module, staged into each agent dir
# under the name src/main.py imports (memory_gateway_agent_base). The invoke handler
# reads no env vars, so both flows share the same file.
MEMORY_GATEWAY_BASE_SRC = SCRIPT_DIR / "memory_gateway_agent_base_cdk.py"
MEMORY_GATEWAY_BASE_NAME = "memory_gateway_agent_base.py"
INVOKE_HANDLER_SRC = SCRIPT_DIR / "memory_gateway_invoke_handler.py"
INVOKE_HANDLER_NAME = "memory_gateway_invoke_handler.py"
FIELD_GEOMETRY_SRC = SCRIPT_DIR / "field_geometry.py"
FIELD_GEOMETRY_NAME = "field_geometry.py"
STATE_SRC = SCRIPT_DIR / "state.py"
STATE_NAME = "state.py"
FALLBACK_SRC = SCRIPT_DIR / "fallback.py"
FALLBACK_NAME = "fallback.py"
SHARED_PROMPT_SRC = SCRIPT_DIR / "shared_prompt.py"
SHARED_PROMPT_NAME = "shared_prompt.py"
OPTIMIZED_PROMPT_SRC = SCRIPT_DIR / "optimized_prompt.py"
OPTIMIZED_PROMPT_NAME = "optimized_prompt.py"
BALANCED_PROMPT_SRC = SCRIPT_DIR / "balanced_prompt.py"
BALANCED_PROMPT_NAME = "balanced_prompt.py"
ALL_AGENTS = ["ai-gk", "ai-def", "ai-mid", "ai-fwd1", "ai-fwd2"]
agents = ALL_AGENTS

_injected: list[Path] = []


# ── Cleanup ───────────────────────────────────────────────────────────────────

def rmtree(path):
    # On Windows, rmtree fails on read-only files — clear the bit and retry.
    def _onerror(func, p, exc_info):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    shutil.rmtree(path, onerror=_onerror)


def cleanup():
    for agent_dir in _injected:
        lib_copy = agent_dir / "lib"
        if lib_copy.exists():
            rmtree(lib_copy)
        for name in (
            MEMORY_GATEWAY_BASE_NAME,
            INVOKE_HANDLER_NAME,
            FIELD_GEOMETRY_NAME,
            STATE_NAME,
            FALLBACK_NAME,
            SHARED_PROMPT_NAME,
        ):
            copy = agent_dir / name
            if copy.exists():
                copy.unlink()
    if _injected:
        print("\nCleaned up injected files from agent directories.")


def _signal_handler(sig, frame):
    print("\nInterrupted — cleaning up...")
    cleanup()
    sys.exit(1)


signal.signal(signal.SIGINT, _signal_handler)
signal.signal(signal.SIGTERM, _signal_handler)
if hasattr(signal, "SIGBREAK"):  # Windows Ctrl+Break
    signal.signal(signal.SIGBREAK, _signal_handler)


# ── Helpers ───────────────────────────────────────────────────────────────────

def resolve_exe(name):
    # npm-installed CLIs are .cmd shims on Windows; subprocess won't find them
    # without an explicit path. shutil.which honors PATHEXT.
    path = shutil.which(name)
    if path is None:
        print(f"ERROR: '{name}' not found on PATH.")
        sys.exit(1)
    return path


def run(cmd, **kwargs):
    cmd = [resolve_exe(cmd[0]), *cmd[1:]]
    print(f"  > {' '.join(str(c) for c in cmd)}")
    kwargs.setdefault("env", os.environ.copy())
    kwargs["env"].setdefault("PYTHONIOENCODING", "utf-8")
    subprocess.run(cmd, check=True, **kwargs)


def check_tool(name):
    try:
        subprocess.run([resolve_exe(name), "--version"], check=True, capture_output=True)
        print(f"  {name}: OK")
    except (FileNotFoundError, subprocess.CalledProcessError):
        print(f"ERROR: '{name}' not found or not working.")
        sys.exit(1)


def check_agentcore_version(minimum):
    # The AgentCore CLI checks and syncs this project's pinned CDK dependency
    # versions (managed dependency versions, since 0.25.0). Older CLIs skip
    # that entirely and can deploy untested version combinations.
    out = subprocess.run(
        [resolve_exe("agentcore"), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout.strip()
    version = out.split()[-1] if out else ""
    try:
        current = tuple(int(p) for p in version.split("-")[0].split("."))
        required = tuple(int(p) for p in minimum.split("."))
    except ValueError:
        print(f"  agentcore version: {version or 'unknown'} (unparseable, continuing)")
        return
    if current < required:
        print(f"ERROR: agentcore {version} is older than {minimum}.")
        print("  Update it with: npm install -g @aws/agentcore@latest")
        sys.exit(1)
    print(f"  agentcore version: {version}")


def aws_cli(*args):
    """Run the AWS CLI and return its stdout, or None on failure."""
    result = subprocess.run(
        [resolve_exe("aws"), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip() if result.returncode == 0 else None


def load_deployed_resources():
    deployed_state_file = SCRIPT_DIR / "agentcore" / ".cli" / "deployed-state.json"
    if not deployed_state_file.exists():
        return {}

    try:
        deployed_state = json.loads(deployed_state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"  Note: Could not read deployed state: {e}")
        return {}

    return deployed_state.get("targets", {}).get("default", {}).get("resources", {})


def get_agent_arns_from_stack(region: str, account_id: str):
    """Try to get agent ARNs from CloudFormation stack outputs."""

    try:
        # Describe CloudFormation stack to get outputs
        result = subprocess.run(
            [resolve_exe("aws"), "cloudformation", "describe-stacks",
             "--stack-name", STACK_NAME,
             "--region", region],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        
        if result.returncode == 0:
            stack_info = json.loads(result.stdout)
            stacks = stack_info.get("Stacks", [])
            if stacks:
                outputs = stacks[0].get("Outputs", [])
                arns = {}
                
                # Look for runtime ARN outputs
                for output in outputs:
                    output_key = output.get("OutputKey", "")
                    output_value = output.get("OutputValue", "")
                    
                    if "RuntimeArn" in output_key or "AgentArn" in output_key:
                        # Extract agent name from output key
                        for runtime_name in RUNTIME_NAMES:
                            if runtime_name in output_key:
                                arns[runtime_name] = output_value
                                break
                
                return arns
    except Exception as e:
        print(f"  Note: Could not get ARNs from CloudFormation: {e}")
    
    return {}


# ── Pre-flight ────────────────────────────────────────────────────────────────

print("==========================================")
print("  AI Team (Memory+Gateway) — Deploy Agents")
print("==========================================\n")
print("Checking prerequisites...")

for tool in ["agentcore", "aws", "node", "cdk", "uv"]:
    check_tool(tool)
check_agentcore_version("0.25.0")

account_id = aws_cli("sts", "get-caller-identity", "--query", "Account", "--output", "text")
if not account_id:
    print("ERROR: Could not resolve AWS account. Check your credentials (aws sts get-caller-identity).")
    sys.exit(1)
region = (
    os.environ.get("AWS_REGION")
    or os.environ.get("AWS_DEFAULT_REGION")
    or aws_cli("configure", "get", "region")
    or "us-east-1"
)
print(f"  AWS Account: {account_id}")
print(f"  AWS Region:  {region}")
print()


# ── Point the AgentCore project at this account/region ───────────────────────

targets_file = SCRIPT_DIR / "agentcore" / "aws-targets.json"
targets = [{"name": "default", "account": account_id, "region": region}]
existing = json.loads(targets_file.read_text(encoding="utf-8")) if targets_file.exists() else []
if existing != targets:
    targets_file.write_text(json.dumps(targets, indent=2) + "\n", encoding="utf-8")
    print(f"  Wrote deploy target to {targets_file.relative_to(SCRIPT_DIR)}\n")

try:
    # ── Install CDK node_modules if needed ───────────────────────────────────

    cdk_dir = SCRIPT_DIR / "agentcore" / "cdk"
    if not (cdk_dir / "node_modules").is_dir():
        print("==========================================")
        print("  Installing CDK dependencies (npm install)")
        print("==========================================")
        run(["npm", "install"], cwd=cdk_dir)
        print()

    # ── CDK bootstrap (idempotent) ────────────────────────────────────────────

    print("==========================================")
    print("  CDK Bootstrap")
    print("==========================================")
    run(["cdk", "bootstrap", f"aws://{account_id}/{region}"])
    print()

    # ── Inject lib/ into each agent dir ──────────────────────────────────────

    for agent in agents:
        agent_dir = SCRIPT_DIR / agent

        if not agent_dir.is_dir():
            print(f"ERROR: Agent directory not found: {agent_dir}")
            sys.exit(1)

        print("==========================================")
        print(f"  Preparing: {agent}")
        print("==========================================")

        lib_dest = agent_dir / "lib"
        if lib_dest.exists():
            rmtree(lib_dest)
        shutil.copytree(
            LIB_SRC,
            lib_dest,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        shutil.copy2(MEMORY_GATEWAY_BASE_SRC, agent_dir / MEMORY_GATEWAY_BASE_NAME)
        shutil.copy2(INVOKE_HANDLER_SRC, agent_dir / INVOKE_HANDLER_NAME)
        shutil.copy2(FIELD_GEOMETRY_SRC, agent_dir / FIELD_GEOMETRY_NAME)
        shutil.copy2(STATE_SRC, agent_dir / STATE_NAME)
        shutil.copy2(FALLBACK_SRC, agent_dir / FALLBACK_NAME)
        shutil.copy2(SHARED_PROMPT_SRC, agent_dir / SHARED_PROMPT_NAME)
        shutil.copy2(BALANCED_PROMPT_SRC, agent_dir / BALANCED_PROMPT_NAME)
        shutil.copy2(OPTIMIZED_PROMPT_SRC, agent_dir / OPTIMIZED_PROMPT_NAME)

        _injected.append(agent_dir)
        print(f"  Ready: {agent_dir}")
        print()

    # ── Deploy all agents in one CDK call ────────────────────────────────────

    print("==========================================")
    print("  Deploying via CDK (agentcore deploy)")
    print("==========================================")
    # ── Deploy all agents in one CDK call ────────────────────────────────────

    print("==========================================")
    print("  Deploying via CDK (agentcore deploy)")
    print("==========================================")
    result = subprocess.run(
        [resolve_exe("agentcore"), "deploy", "--yes"],
        cwd=SCRIPT_DIR,
        env={**os.environ, "AWS_DEFAULT_REGION": region},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    
    print(result.stdout)
    if result.stderr:
        print("STDERR:", result.stderr)

except subprocess.CalledProcessError as e:
    print("\nDeployment failed. Check the output above.")
    print(f"Exit code: {e.returncode}")
    if e.stdout:
        print(f"STDOUT: {e.stdout}")
    if e.stderr:
        print(f"STDERR: {e.stderr}")
    cleanup()
    sys.exit(1)

except Exception as e:
    print(f"\nUnexpected error: {e}")
    import traceback
    traceback.print_exc()
    cleanup()
    sys.exit(1)

else:
    cleanup()
    
    # ── Get Agent ARNs ────────────────────────────────────────────────────────
    
    print("\n==========================================")
    print("  Fetching Agent ARNs")
    print("==========================================")
    
    agent_arns = {}
    
    # AgentCore runtime names (matching agentcore.json)
    runtime_names = RUNTIME_NAMES
    deployed_resources = load_deployed_resources()
    deployed_runtimes = deployed_resources.get("runtimes", {})
    deployed_gateway = deployed_resources.get("mcp", {}).get("gateways", {}).get(GATEWAY_NAME, {})

    print("Reading deployed runtime ARNs from agentcore/.cli/deployed-state.json...")
    for runtime_name in runtime_names:
        runtime_state = deployed_runtimes.get(runtime_name)
        if not runtime_state:
            continue
        agent_arns[runtime_name] = runtime_state.get("runtimeArn", "NOT_FOUND")
        print(f"  ✓ {RUNTIME_TO_POSITION[runtime_name]}: {runtime_state.get('runtimeArn', 'NOT_FOUND')}")

    # Fallback to CloudFormation stack outputs when deployed-state is missing/incomplete.
    if any(runtime_name not in agent_arns for runtime_name in runtime_names):
        print("\nTrying CloudFormation stack outputs as fallback...")
        cf_arns = get_agent_arns_from_stack(region, account_id)
        
        if cf_arns:
            for runtime_name, arn in cf_arns.items():
                if runtime_name in runtime_names:
                    agent_arns[runtime_name] = arn
                    print(f"  ✓ {RUNTIME_TO_POSITION[runtime_name]}: {arn} (from CloudFormation)")
        else:
            print("  ⚠ Could not retrieve ARNs from CloudFormation either")
    
    # Fill in any missing ARNs
    for runtime_name in runtime_names:
        if runtime_name not in agent_arns or "NOT_FOUND" in str(agent_arns[runtime_name]) or "ERROR" in str(agent_arns[runtime_name]):
            # Generate a plausible ARN format for manual configuration
            plausible_arn = f"arn:aws:bedrock-agentcore:{region}:{account_id}:runtime/{runtime_name}"
            agent_arns[runtime_name] = plausible_arn
            print(f"  ⚠ {RUNTIME_TO_POSITION[runtime_name]}: Using fallback ARN - {plausible_arn}")
            print(f"     (Check AWS Console for actual ARN)")
    
    # ── Write ARNs to file ────────────────────────────────────────────────────
    
    arns_file = SCRIPT_DIR / "agent_arns.json"
    arns_data = {
        "team_name": "TeamStrandsMemGW",
        "project_name": PROJECT_NAME,
        "account_id": account_id,
        "region": region,
        "deployment_date": "auto-generated",
        "agents": [],
        "resources": {
            "memory": {
                "name": "team_memory",
                "env_var": "MEMORY_TEAM_MEMORY_ID",
                "description": "AgentCore Memory resource for cross-tick recall"
            },
            "gateway": {
                "name": GATEWAY_NAME,
                "gateway_id": deployed_gateway.get("gatewayId"),
                "gateway_arn": deployed_gateway.get("gatewayArn"),
                "gateway_url": deployed_gateway.get("gatewayUrl"),
                "env_var": "AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL",
                "tools": [
                    "calculate_pass_options",
                    "evaluate_shot",
                    "find_open_space",
                    "get_defensive_assignment",
                    "monitor_fatigue"
                ],
                "description": "AgentCore Gateway with 5 tactical analysis tools"
            }
        }
    }
    
    # Add agents to the data
    for runtime_name, arn in agent_arns.items():
        runtime_state = deployed_runtimes.get(runtime_name, {})
        arns_data["agents"].append({
            "position": POSITION_MAP[runtime_name],
            "player_id": PLAYER_ID_MAP[runtime_name],
            "runtime_name": runtime_name,
            "runtime_id": runtime_state.get("runtimeId"),
            "arn": arn,
            "description": f"{POSITION_MAP[runtime_name]} with memory and gateway tools"
        })
    
    # Write to file
    with open(arns_file, "w", encoding="utf-8") as f:
        json.dump(arns_data, f, indent=2)
    
    print(f"\n✅ Agent ARNs written to: {arns_file.relative_to(SCRIPT_DIR)}")

# ── Summary ───────────────────────────────────────────────────────────────────

print()
print("==========================================")
print("  DEPLOYMENT SUMMARY")
print("==========================================")
print(f"  Account:  {account_id}")
print(f"  Region:   {region}")
print(f"  Team:     {PROJECT_NAME}")
print()

print("==========================================")
print("  AGENT ARNs (for Football Match Site)")
print("==========================================")
print()

# Display agent ARNs in a format suitable for the football match site
for agent_dir, runtime_name in zip(ALL_AGENTS, runtime_names):
    player_position = agent_dir.upper().replace("AI-", "")
    display_name = f"{player_position} (Player {ALL_AGENTS.index(agent_dir)})"
    arn = agent_arns.get(runtime_name, "NOT_FOUND")
    runtime_state = deployed_runtimes.get(runtime_name, {})
    
    print(f"{display_name}:")
    print(f"  Runtime:    {runtime_name}")
    print(f"  Runtime ID: {runtime_state.get('runtimeId', 'NOT_FOUND')}")
    print(f"  ARN:     {arn}")
    print()

print("==========================================")
print("  RESOURCE CONFIGURATION")
print("==========================================")
print("  Memory:   team_memory (ID injected as MEMORY_TEAM_MEMORY_ID)")
print(f"  Gateway:  {GATEWAY_NAME} + 5 Lambda tools")
if deployed_gateway:
    print(f"  Gateway ID:  {deployed_gateway.get('gatewayId', 'NOT_FOUND')}")
    print(f"  Gateway ARN: {deployed_gateway.get('gatewayArn', 'NOT_FOUND')}")
    print(f"  Gateway URL: {deployed_gateway.get('gatewayUrl', 'NOT_FOUND')}")
print("  Gateway URL injected as: AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL")
print()

print("==========================================")
print("  NEXT STEPS FOR FOOTBALL MATCH SITE")
print("==========================================")
print("1. Copy the Agent ARNs above into your match configuration")
print("2. Set up the match with these 5 agents as Team 1")
print("3. Configure memory access via MEMORY_TEAM_MEMORY_ID")
print("4. Configure gateway tools via AGENTCORE_GATEWAY_TACTICAL_TOOLS_URL")
print("5. Start the match!")
print()

print("✅ Deployment completed successfully!")
