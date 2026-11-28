#!/bin/bash
# SPlayer Touch Bar 一键安装
set -e

APP="${1:-/Applications/Splayer.app}"
ASAR="$APP/Contents/Resources/app.asar"
WORK="$(mktemp -d)"
DIR="$(cd "$(dirname "$0")" && pwd)"

echo "▸ SPlayer: $APP"
[ -f "$ASAR" ] || { echo "✗ 找不到 app.asar"; exit 1; }

echo "▸ 备份原始 asar"
cp "$ASAR" "$WORK/app.asar.orig"

echo "▸ 解出主进程代码"
cd "$WORK"
npx --yes asar extract-file "$ASAR" out/main/index.js 2>/dev/null
[ -f index.js ] || { echo "✗ 解包失败"; exit 1; }

echo "▸ 注入 TouchBar"
set +e
python3 "$DIR/patch/inject.py" index.js index.patched.js
RC=$?
set -e
if [ "$RC" = "2" ]; then
  echo "  已经是打过补丁的版本，无需重复安装"
  exit 0
elif [ "$RC" != "0" ]; then
  exit 1
fi

echo "▸ 重建 asar"
python3 "$DIR/patch/rebuild_asar.py" app.asar.orig index.patched.js app.asar.new || exit 1

echo "▸ 安装"
cp app.asar.new "$ASAR"

echo "▸ 重启 SPlayer"
pkill -f "SPlayer.app/Contents/MacOS/SPlayer" 2>/dev/null || true
sleep 1
env -u ELECTRON_RUN_AS_NODE open -a "$APP"

echo
echo "✓ 完成。备份在 $WORK/app.asar.orig"
echo "  还原: cp '$WORK/app.asar.orig' '$ASAR'"
