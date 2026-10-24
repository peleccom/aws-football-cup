#!/bin/bash

# Run tests for all AI player agents in the team
# Usage: ./run_test.sh [--llm] [agent1 agent2 ...]
#   --llm: Include LLM tests (requires AWS credentials)
#   agent1 agent2 ...: Specific agents to test (default: all)

set -e  # Exit on error

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ALL_AGENTS=("ai-gk" "ai-def" "ai-mid" "ai-fwd1" "ai-fwd2")
AGENTS=()
LLM_FLAG=""

# Parse arguments
for arg in "$@"; do
    if [[ "$arg" == "--llm" ]]; then
        LLM_FLAG="--llm"
    elif [[ "$arg" == "--help" ]] || [[ "$arg" == "-h" ]]; then
        echo "Usage: $0 [--llm] [agent1 agent2 ...]"
        echo "  --llm: Include LLM tests (requires AWS credentials)"
        echo "  agent1 agent2 ...: Specific agents to test (default: all)"
        echo ""
        echo "Available agents: ${ALL_AGENTS[*]}"
        exit 0
    else
        # Check if argument is a valid agent name
        if [[ " ${ALL_AGENTS[*]} " =~ " ${arg} " ]]; then
            AGENTS+=("$arg")
        else
            echo "Error: Unknown agent '$arg'"
            echo "Available agents: ${ALL_AGENTS[*]}"
            exit 1
        fi
    fi
done

# If no specific agents provided, test all
if [ ${#AGENTS[@]} -eq 0 ]; then
    AGENTS=("${ALL_AGENTS[@]}")
fi

echo "========================================"
echo "  Running tests for AI Team (Memory+Gateway)"
echo "========================================"
echo "Agents to test: ${AGENTS[*]}"
if [ -n "$LLM_FLAG" ]; then
    echo "LLM tests: ENABLED (requires AWS credentials)"
else
    echo "LLM tests: DISABLED (use --llm to enable)"
fi
echo "========================================"
echo ""

TOTAL_PASS=0
TOTAL_FAIL=0

for agent in "${AGENTS[@]}"; do
    echo "=== Testing $agent ==="
    
    AGENT_DIR="$SCRIPT_DIR/$agent"
    TEST_FILE="$AGENT_DIR/test_local.py"
    
    if [ ! -f "$TEST_FILE" ]; then
        echo "  ❌ Test file not found: $TEST_FILE"
        echo "  Skipping $agent"
        echo ""
        continue
    fi
    
    # Change to agent directory and run test
    pushd "$AGENT_DIR" > /dev/null
    
    if python3 test_local.py $LLM_FLAG; then
        echo "  ✅ $agent tests PASSED"
        ((TOTAL_PASS++))
    else
        echo "  ❌ $agent tests FAILED"
        ((TOTAL_FAIL++))
    fi
    
    popd > /dev/null
    echo ""
done

echo "========================================"
echo "  TEST SUMMARY"
echo "========================================"
echo "Total agents tested: ${#AGENTS[@]}"
echo "Passed: $TOTAL_PASS"
echo "Failed: $TOTAL_FAIL"

if [ $TOTAL_FAIL -eq 0 ]; then
    echo "✅ All tests passed!"
    exit 0
else
    echo "❌ Some tests failed"
    exit 1
fi