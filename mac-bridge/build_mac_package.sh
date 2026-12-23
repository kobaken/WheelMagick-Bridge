#!/bin/zsh
# WheelMagick Mac Bridge 配布用パッケージ（.app + ガイド + アンインストーラ入り ZIP）を生成するスクリプト
#
# 使い方:
#   ./build_mac_package.sh              # 標準モード（ローカル完結・外部通信なし）
#   ./build_mac_package.sh --standalone # PyInstaller 単体バイナリ同梱モード（ユーザー側 Python 不要・残存ファイルゼロ）
#   SIGN_IDENTITY="Developer ID Application: ..." NOTARY_PROFILE="notary" ./build_mac_package.sh --standalone
set -euo pipefail

MODE="script"
if [ "${1:-}" = "--standalone" ]; then
  MODE="standalone"
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="$REPO_ROOT/store-assets/mac-bridge-dist"
STAGE_DIR="$DIST_DIR/WheelMagick-Mac-Bridge"
APP_DIR="$STAGE_DIR/WheelMagick Bridge.app"
ZIP_PATH="$DIST_DIR/WheelMagick-Mac-Bridge.zip"

rm -rf "$STAGE_DIR" "$ZIP_PATH"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

# Info.plist 生成（常駐エージェント/ログイン項目なし・任意起動専用）
cat > "$APP_DIR/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleExecutable</key>
    <string>WheelMagickBridgeLauncher</string>
    <key>CFBundleIdentifier</key>
    <string>koara.marblemagick.WheelMagickBridge</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>WheelMagick Bridge</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0.0</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
</dict>
</plist>
PLIST

if [ "$MODE" = "standalone" ]; then
  PY_BIN="$SCRIPT_DIR/.venv/bin/python3"
  if ! "$PY_BIN" -m PyInstaller --version >/dev/null 2>&1; then
    echo "ERROR: PyInstaller is not installed in mac-bridge/.venv."
    echo "       Run: mac-bridge/.venv/bin/pip install pyinstaller"
    exit 1
  fi

  echo "[1/2] Building standalone macOS binary with PyInstaller..."
  WORK_DIR="/tmp/WheelMagickPyInstallerBuild"
  rm -rf "$WORK_DIR"
  (
    cd "$SCRIPT_DIR"
    "$PY_BIN" -m PyInstaller \
      --onefile \
      --noconfirm \
      --clean \
      --distpath "$APP_DIR/Contents/Resources/bin" \
      --workpath "$WORK_DIR/work" \
      --specpath "$WORK_DIR/spec" \
      --name "WheelMagickBridgeBin" \
      resolve_bridge.py
  )
  rm -rf "$WORK_DIR"

  # スタンドアロン版ランチャー（~/Library に一切ファイルを作らず、閉じれば完全停止）
  cat > "$APP_DIR/Contents/MacOS/WheelMagickBridgeLauncher" <<'LAUNCHER'
#!/bin/zsh
set -euo pipefail
APP_CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
BIN_PATH="$APP_CONTENTS/Resources/bin/WheelMagickBridgeBin"
TMP_CMD="$(mktemp /tmp/wheelmagick_bridge_XXXXXX.command)"
cat > "$TMP_CMD" <<EOF
#!/bin/zsh
trap 'rm -f "$TMP_CMD"' EXIT
echo "=================================================="
echo "  WheelMagick Bridge (Standalone / No Background)"
echo "  Close this window or press Ctrl+C to stop."
echo "  終了するにはウィンドウを閉じるか Ctrl+C を押してください。"
echo "=================================================="
exec "$BIN_PATH"
EOF
chmod +x "$TMP_CMD"
open -a Terminal "$TMP_CMD"
LAUNCHER

else
  mkdir -p "$APP_DIR/Contents/Resources/bridge"
  cp "$SCRIPT_DIR/resolve_bridge.py" "$APP_DIR/Contents/Resources/bridge/"
  cp "$SCRIPT_DIR/resolve_adapter.py" "$APP_DIR/Contents/Resources/bridge/"
  cp "$SCRIPT_DIR/cdl_formatter.py" "$APP_DIR/Contents/Resources/bridge/"
  cp "$SCRIPT_DIR/i18n.py" "$APP_DIR/Contents/Resources/bridge/"
  cp "$SCRIPT_DIR/requirements.txt" "$APP_DIR/Contents/Resources/bridge/"

  cat > "$APP_DIR/Contents/MacOS/WheelMagickBridgeLauncher" <<'LAUNCHER'
#!/bin/zsh
set -euo pipefail

APP_CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
BRIDGE_SRC="$APP_CONTENTS/Resources/bridge"
RUN_DIR="$HOME/Library/Application Support/WheelMagickBridge"
mkdir -p "$RUN_DIR"

cp "$BRIDGE_SRC/resolve_bridge.py" "$RUN_DIR/"
cp "$BRIDGE_SRC/resolve_adapter.py" "$RUN_DIR/"
cp "$BRIDGE_SRC/cdl_formatter.py" "$RUN_DIR/"
cp "$BRIDGE_SRC/i18n.py" "$RUN_DIR/"
cp "$BRIDGE_SRC/requirements.txt" "$RUN_DIR/"

cat > "$RUN_DIR/run.command" <<'RUNSCRIPT'
#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"
echo "=================================================="
echo "  WheelMagick Bridge for DaVinci Resolve (EN / JA)"
echo "  Close this window or press Ctrl+C to stop."
echo "  終了するにはウィンドウを閉じるか Ctrl+C を押してください。"
echo "=================================================="
if [ ! -d ".venv" ]; then
  echo "[1/2] Setting up local Python virtualenv... / 初回セットアップ中..."
  python3 -m venv .venv
  .venv/bin/python3 -m pip install --upgrade pip >/dev/null
  .venv/bin/python3 -m pip install -r requirements.txt
fi
echo "[2/2] Starting bridge server... / ブリッジを起動します..."
exec .venv/bin/python3 resolve_bridge.py
RUNSCRIPT

chmod +x "$RUN_DIR/run.command"
open -a Terminal "$RUN_DIR/run.command"
LAUNCHER

  # スクリプト版向けクリーンアンインストーラを同梱
  cat > "$STAGE_DIR/Uninstall_WheelMagick_Bridge.command" <<'UNINSTALL'
#!/bin/zsh
set -euo pipefail
echo "=================================================="
echo "  WheelMagick Bridge Uninstaller (EN / JA)"
echo "=================================================="
pkill -f "WheelMagickBridge" 2>/dev/null || true
pkill -f "resolve_bridge.py" 2>/dev/null || true

DATA_DIR="$HOME/Library/Application Support/WheelMagickBridge"
if [ -d "$DATA_DIR" ]; then
  rm -rf "$DATA_DIR"
  echo "Removed support files: $DATA_DIR"
  echo "サポートデータを削除しました: $DATA_DIR"
else
  echo "No support files found. / 残存データはありませんでした。"
fi

echo ""
echo "Done! You can now move 'WheelMagick Bridge.app' to the Trash."
echo "完了しました。あとは 'WheelMagick Bridge.app' をゴミ箱へ入れてください。"
echo "（自動起動項目やバックグラウンド常駐は登録されていません）"
UNINSTALL
  chmod +x "$STAGE_DIR/Uninstall_WheelMagick_Bridge.command"
fi

chmod +x "$APP_DIR/Contents/MacOS/WheelMagickBridgeLauncher"

# ユーザー向け導入・終了・アンインストールガイド（日英）
if [ "$MODE" = "standalone" ]; then
  UNINSTALL_JA="・「WheelMagick Bridge.app」をゴミ箱に入れるだけで完了です。"
  UNINSTALL_EN="- Simply drag \"WheelMagick Bridge.app\" to the Trash."
else
  UNINSTALL_JA="・同梱の「Uninstall_WheelMagick_Bridge.command」を実行して仮想環境データを削除したあと、「WheelMagick Bridge.app」をゴミ箱に入れてください。"
  UNINSTALL_EN="- Run \"Uninstall_WheelMagick_Bridge.command\" to remove local support files, then drag \"WheelMagick Bridge.app\" to the Trash."
fi

cat > "$STAGE_DIR/SETUP_GUIDE.txt" <<GUIDE
====================================================================
  WheelMagick Bridge for DaVinci Resolve — Setup & Uninstall Guide
====================================================================

■ 設計ポリシー（安心・シンプル運用）
・自動起動（ログイン項目）やバックグラウンド常駐デーモンは一切登録しません。
・使いたいときだけ「WheelMagick Bridge.app」を起動し、使い終わったら
  ターミナルウィンドウを閉じる（または Ctrl+C）だけで完全に停止します。

■ 3ステップで連携開始（日本語）
1. DaVinci Resolve Studio を起動し、以下を設定して再起動します：
   [DaVinci Resolve > 環境設定 > システム > 一般]
   「外部スクリプトの使用」を「ローカル」に設定して保存。
   ※ 無償版 DaVinci Resolve は Resolve 側の仕様により外部スクリプトが制限される場合があります。

2. 「WheelMagick Bridge.app」をダブルクリック（または右クリック >「開く」）で起動します。
   ※ macOS 15 以降で「検証できませんでした」と出た場合は、「完了」を押したあと
      [システム設定 > プライバシーとセキュリティ] 下部の「このまま開く」をクリックしてください。

3. 同一 Wi-Fi 上の iPhone / iPad で WheelMagick アプリを開き、
   右上の「CONNECT」から Mac をタップして接続します。

■ 停止方法
・開いているターミナルウィンドウを閉じるか、Ctrl+C を押すと即座に完全停止します。

■ アンインストール方法
${UNINSTALL_JA}

--------------------------------------------------------------------
■ Design Policy (No Background Daemons)
- WheelMagick Bridge NEVER installs login items or background daemons.
- Launch "WheelMagick Bridge.app" only when needed. Close the Terminal
  window (or press Ctrl+C) to stop everything immediately.

■ Quick Start (English)
1. In DaVinci Resolve Studio, open Preferences > System > General,
   set "External scripting using" to "Local", save, and restart Resolve.
   (Note: The free edition of Resolve restricts external scripting.)
2. Double-click "WheelMagick Bridge.app" (or right-click > "Open").
   * On macOS 15+, if a security warning appears, click "Done", then open
     System Settings > Privacy & Security and click "Open Anyway".
3. On your iPhone / iPad (same Wi-Fi), open WheelMagick > CONNECT
   and select your Mac via Bonjour (or enter the displayed LAN IP:8765).

■ Uninstall
${UNINSTALL_EN}

■ Support / サポート
https://kobaken.github.io/WheelMagick-Bridge/
====================================================================
GUIDE

# オプション: Developer ID 署名（SIGN_IDENTITY 指定時）
if [ -n "${SIGN_IDENTITY:-}" ]; then
  echo "[Sign] Signing app bundle with: $SIGN_IDENTITY"
  if [ -f "$APP_DIR/Contents/Resources/bin/WheelMagickBridgeBin" ]; then
    codesign --force --options runtime --timestamp --sign "$SIGN_IDENTITY" \
      "$APP_DIR/Contents/Resources/bin/WheelMagickBridgeBin"
  fi
  codesign --force --options runtime --timestamp --sign "$SIGN_IDENTITY" \
    "$APP_DIR/Contents/MacOS/WheelMagickBridgeLauncher"
  codesign --force --deep --options runtime --timestamp --sign "$SIGN_IDENTITY" \
    "$APP_DIR"
  codesign --verify --deep --strict --verbose=2 "$APP_DIR"
fi

(cd "$DIST_DIR" && zip -qry "$(basename "$ZIP_PATH")" "$(basename "$STAGE_DIR")")

# オプション: Apple 公証 & ステープル（NOTARY_PROFILE 指定時）
if [ -n "${NOTARY_PROFILE:-}" ]; then
  echo "[Notarize] Submitting ZIP to Apple notary service (profile: $NOTARY_PROFILE)..."
  xcrun notarytool submit "$ZIP_PATH" --keychain-profile "$NOTARY_PROFILE" --wait
  xcrun stapler staple "$APP_DIR"
  rm -f "$ZIP_PATH"
  (cd "$DIST_DIR" && zip -qry "$(basename "$ZIP_PATH")" "$(basename "$STAGE_DIR")")
fi

echo "Generated ($MODE mode): $ZIP_PATH"
ls -lh "$ZIP_PATH"
