#!/usr/bin/env bash
# Runs once when the codespace is created.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

# The base image's Yarn apt source has an expired signing key, which makes apt-get update fail. Nothing here uses Yarn.
sudo rm -f /etc/apt/sources.list.d/yarn.list
sudo apt-get update -qq
sudo --preserve-env=DEBIAN_FRONTEND apt-get install -y -qq postgresql-common redis-server >/dev/null
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y >/dev/null
sudo --preserve-env=DEBIAN_FRONTEND apt-get install -y -qq postgresql-16 >/dev/null
# The game-day stack runs its own Postgres and Redis (course/gameday/state/), so the system ones stay off.
sudo service postgresql stop >/dev/null 2>&1 || true
sudo service redis-server stop >/dev/null 2>&1 || true

# Git refuses a repository owned by another user, which a mounted folder can be. This one is yours.
git config --global --add safe.directory "$PWD"

curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
# Node's types, so the editor understands node:net, node:fs and the rest (package.json at the top).
npm install --no-audit --no-fund --silent || true
python run.py setup
python run.py doctor || true
