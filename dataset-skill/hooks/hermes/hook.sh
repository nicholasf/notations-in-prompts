#!/bin/sh
# Hermes Agent shell hook for dataset-skill: `hook.sh session-start` or `hook.sh prompt`.
# Hermes runs hook commands without a shell, so this sets PYTHONPATH and hands over to Python.
SKILL_HOME="${DATASET_SKILL_HOME:-$HOME/.agents/skills/dataset-skill}"
PYTHONPATH="$SKILL_HOME/src" exec python3 -m dataset_skill hook "$1" --format hermes
