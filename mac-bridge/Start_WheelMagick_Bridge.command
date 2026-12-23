#!/bin/zsh
# WheelMagick Mac Bridge ワンクリック起動ランチャー（EN / JA バイリンガル対応）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=================================================="
echo "  WheelMagick Mac Bridge for DaVinci Resolve"
echo "=================================================="

if [ ! -d ".venv" ]; then
  echo "[1/2] Setting up Python virtualenv... / Python 仮想環境を作成しています..."
  python3 -m venv .venv
  .venv/bin/python3 -m pip install --upgrade pip >/dev/null
  .venv/bin/python3 -m pip install -r requirements.txt
fi

echo "[2/2] Starting bridge server (Ctrl+C to stop) / ブリッジ起動中（停止: Ctrl+C）..."
exec .venv/bin/python3 resolve_bridge.py "$@"
