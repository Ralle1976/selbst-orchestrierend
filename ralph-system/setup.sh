#!/bin/bash

# Ralph Project Setup Script - Global Version
set -e

PROJECT_NAME=${1:-"my-project"}
RALPH_HOME="${RALPH_HOME:-$HOME/.ralph}"

# The project name becomes a directory name: keep it conservative.
if [[ ! "$PROJECT_NAME" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
    echo "ERROR: Invalid project name (allowed: letters, digits, . _ -, max 64): $PROJECT_NAME" >&2
    exit 1
fi

if [[ -e "$PROJECT_NAME" ]]; then
    echo "ERROR: Target directory already exists: $PROJECT_NAME" >&2
    exit 1
fi

echo "🚀 Setting up Ralph project: $PROJECT_NAME"

# Create project directory in current location
mkdir -p "$PROJECT_NAME"
cd "$PROJECT_NAME"

# Create structure
mkdir -p specs/stdlib src examples logs docs/generated

# Copy templates from Ralph home
if [[ ! -f "$RALPH_HOME/templates/PROMPT.md" ]]; then
    echo "ERROR: Ralph templates not found in $RALPH_HOME/templates" >&2
    echo "Run ./install.sh from the ralph-system directory first." >&2
    exit 1
fi
cp "$RALPH_HOME/templates/PROMPT.md" .
cp "$RALPH_HOME/templates/fix_plan.md" @fix_plan.md
cp "$RALPH_HOME/templates/AGENT.md" @AGENT.md
if compgen -G "$RALPH_HOME/templates/specs/*" > /dev/null; then
    cp -r "$RALPH_HOME/templates/specs/." specs/
fi

# Initialize git (optional - a missing git must not abort the setup)
if command -v git > /dev/null 2>&1; then
    git init -q
    echo "# $PROJECT_NAME" > README.md
    git add .
    git commit -q -m "Initial Ralph project setup" || echo "WARN: initial commit skipped (git identity not configured?)"
else
    echo "# $PROJECT_NAME" > README.md
    echo "WARN: git not installed - skipping repository initialization"
fi

echo "✅ Project $PROJECT_NAME created!"
echo "Next steps:"
echo "  1. Edit PROMPT.md with your project requirements"
echo "  2. Update specs/ with your project specifications"
echo "  3. Run: ralph --monitor"
echo "  4. Monitor: ralph-monitor (if running manually)"
