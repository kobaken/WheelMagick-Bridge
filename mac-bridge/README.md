# WheelMagick Mac Bridge（DaVinci Resolve ブリッジサーバー）

iPhone / iPad アプリ（WheelMagick）から WebSocket 経由で送信される CDL パラメータ（`slope` / `offset` / `power` / `saturation`）を受信し、Mac 上で動作する **DaVinci Resolve** の現在クリップへリアルタイムに反映する軽量ブリッジサーバーです。

---

## 1. 事前準備（DaVinci Resolve 側設定）

1. DaVinci Resolve を起動します。
2. メニューから **DaVinci Resolve > 環境設定（Preferences）> システム > 一般（General）** を開きます。
3. **外部スクリプトの使用（External scripting using）** を **ローカル（Local）** に設定し、保存して DaVinci Resolve を再起動します。
   > ※ 無償版 DaVinci Resolve でもローカルの外部スクリプトは動作しますが、環境によっては制限がある場合があります（DaVinci Resolve Studio 推奨）。

---

## 2. 環境変数（`RESOLVE_SCRIPT_API`）の設定

macOS で外部 Python プロセスから `DaVinciResolveScript` モジュールを読み込むため、`~/.zshrc` に以下を追加してください。

```zsh
export RESOLVE_SCRIPT_API="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
export RESOLVE_SCRIPT_LIB="/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
export PYTHONPATH="$PYTHONPATH:$RESOLVE_SCRIPT_API/Modules/"
```

設定を反映します：

```zsh
source ~/.zshrc
```

> ※ `resolve_adapter.py` は `RESOLVE_SCRIPT_API` 未設定時でも上記の macOS 標準パスを自動で探索します。

### DaVinci Resolve のメニューから起動したい場合（任意）

Resolve 内の **ワークスペース > スクリプト** メニューに配置する場合は、以下のディレクトリに配置またはシンボリックリンクを作成します。

- ユーザー単位：`~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/`
- 全ユーザー共通：`/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/`

---

## 3. Python 仮想環境のセットアップ

```zsh
cd mac-bridge
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 4. 起動方法

### ワンクリック起動（推奨）
`mac-bridge/Start_WheelMagick_Bridge.command` をダブルクリックすると、初回のみ自動で Python 仮想環境を構築し、そのままブリッジサーバーを起動します。

### ドライランモード（DaVinci Resolve 未起動時の通信テスト）

```zsh
python3 resolve_bridge.py --dry-run
```

iOS アプリから接続してホイールを操作すると、指を離した確定（`commit`）時に受信した CDL 値がターミナルに出力されます。ドラッグ中の全フレームログを確認したい場合は `--verbose`（または `--log-level debug`）を付けて起動してください。

### ライブモード（DaVinci Resolve と連携）

DaVinci Resolve でプロジェクトとタイムラインを開き、カラーページのクリップ上に再生ヘッドを置いた状態で起動します：

```zsh
python3 resolve_bridge.py
```

Resolve が見つからない場合は自動的にドライランモードへフォールバックします。

### 主な起動オプション

| オプション | デフォルト | 説明 |
|---|---|---|
| `--host` | `0.0.0.0` | 待ち受けホスト |
| `--port` | `8765` | 待ち受けポート |
| `--dry-run` | 無効 | DaVinci Resolve に接続せずログ出力のみで動作 |
| `--no-bonjour` | 無効 | Bonjour (`_wheelmagick._tcp.local.`) 広告を無効化 |
| `--lang` | `en` | 表示言語 (`en` / `ja` / `auto`。既定は英語。環境変数 `WHEELMAGICK_LANG` でも指定可) |
| `--log-level` | `info` | ログレベル (`debug` / `info` / `warning` / `error`)。環境変数 `WHEELMAGICK_LOG_LEVEL` でも指定可 |
| `-q`, `--quiet` | 無効 | 警告とエラーのみ表示（`--log-level warning` 相当） |
| `-v`, `--verbose` | 無効 | デバッグログを有効化（`--log-level debug` 相当） |

環境変数での指定例（`.command` ランチャー使用時など）：

```zsh
WHEELMAGICK_LANG=ja WHEELMAGICK_LOG_LEVEL=warning ./Start_WheelMagick_Bridge.command
```

---

## 5. WebSocket プロトコル仕様

### クライアント → サーバー

- **CDL 更新（60fps ストリーミング / 指離し最終値確定 `commit: true`）**
```json
{
  "type": "cdl_update",
  "nodeIndex": 1,
  "slope": [1.05, 1.0, 0.95],
  "offset": [0.02, 0.0, -0.02],
  "power": [0.98, 1.0, 1.02],
  "saturation": 1.15,
  "commit": true
}
```

- **タイムライン前後クリップ移動**
```json
{
  "type": "clip_nav",
  "direction": "next"
}
```

- **Before / After バイパス切替**
```json
{
  "type": "bypass",
  "nodeIndex": 1,
  "enabled": true
}
```

- **ノードのリセット**
```json
{
  "type": "reset",
  "nodeIndex": 1
}
```

- **疎通確認**
```json
{
  "type": "ping"
}
```

---

## 6. 単体テスト実行

```zsh
python3 -m unittest discover -s tests -v
```
