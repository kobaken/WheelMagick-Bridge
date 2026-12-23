"""WheelMagick Mac Bridge の日英バイリンガルメッセージ管理（システムロケール自動判定＋--lang 上書き）。"""

import locale
import os
from typing import Dict, Optional

_CURRENT_LANG = "en"


def detect_default_lang() -> str:
    """システムロケールから自動判定する（auto モード用）。"""
    env_lang = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    if env_lang.lower().startswith("ja"):
        return "ja"
    try:
        sys_locale = locale.getlocale()[0] or ""
        if sys_locale.lower().startswith("ja"):
            return "ja"
    except ValueError:
        pass
    return "en"


def resolve_default_lang() -> str:
    """環境変数 WHEELMAGICK_LANG を優先し、未設定時は既定の 'en' を返す。"""
    env_lang = os.environ.get("WHEELMAGICK_LANG", "").strip().lower()
    if not env_lang:
        return "en"
    if env_lang == "auto":
        return detect_default_lang()
    if env_lang.startswith("ja"):
        return "ja"
    return "en"


def set_lang(lang: Optional[str]) -> str:
    global _CURRENT_LANG
    if lang is None or not lang.strip():
        _CURRENT_LANG = resolve_default_lang()
        return _CURRENT_LANG
    normalized = lang.strip().lower()
    if normalized == "auto":
        _CURRENT_LANG = detect_default_lang()
    elif normalized.startswith("ja"):
        _CURRENT_LANG = "ja"
    else:
        _CURRENT_LANG = "en"
    return _CURRENT_LANG


def get_lang() -> str:
    return _CURRENT_LANG


_MESSAGES: Dict[str, Dict[str, str]] = {
    "dry_run_default": {
        "en": "Running in test mode (--dry-run)",
        "ja": "テストモード（--dry-run）で動作中",
    },
    "dry_run_flag_start": {
        "en": "Starting in dry-run mode because --dry-run was specified.",
        "ja": "--dry-run が指定されたためドライランモードで起動します。",
    },
    "dry_run_flag_reason": {
        "en": "Running in test mode because --dry-run was specified",
        "ja": "--dry-run オプション指定のためテストモードで動作中",
    },
    "resolve_connected": {
        "en": "Live connected to DaVinci Resolve",
        "ja": "DaVinci Resolve にライブ接続済み",
    },
    "resolve_connected_live": {
        "en": "Connected to DaVinci Resolve (live mode).",
        "ja": "DaVinci Resolve に接続しました（ライブモード）。",
    },
    "resolve_reconnected_live": {
        "en": "Reconnected to DaVinci Resolve (live mode).",
        "ja": "DaVinci Resolve への再接続に成功しました（ライブモード）。",
    },
    "resolve_fallback_dry_run": {
        "en": "Could not connect to DaVinci Resolve; falling back to dry-run mode: {reason}",
        "ja": "DaVinci Resolve に接続できなかったため、ドライランモードへフォールバックします: {reason}",
    },
    "resolve_api_missing": {
        "en": "DaVinci Resolve Scripting API not found. Please verify DaVinci Resolve is installed.",
        "ja": "DaVinci Resolve Scripting API が見つかりません。DaVinci Resolve がインストールされているか確認してください。",
    },
    "resolve_not_running": {
        "en": "Cannot connect to DaVinci Resolve. Launch Resolve and enable Preferences > System > General > External scripting using: Local.",
        "ja": "DaVinci Resolve に接続できません。Resolve を起動し、環境設定 > システム > 一般 > 外部スクリプトの使用 を「ローカル」にしてください。",
    },
    "bridge_started": {
        "en": "WheelMagick Bridge started [mode={mode}] ws://{host}:{port} (LAN: ws://{lan_ip}:{port})",
        "ja": "WheelMagick Bridge 起動 [mode={mode}] ws://{host}:{port} (LAN: ws://{lan_ip}:{port})",
    },
    "bridge_stopped": {
        "en": "WheelMagick Bridge stopped.",
        "ja": "WheelMagick Bridge を停止しました。",
    },
    "port_in_use": {
        "en": "Port {port} is already in use ({error}). WheelMagick Bridge may already be running.",
        "ja": "ポート {port} は既に使用中です（{error}）。WheelMagick Bridge が既に起動していないか確認してください。",
    },
    "bonjour_registered_mdns": {
        "en": "Registered Bonjour service (macOS mDNSResponder): {name} ({ip}:{port})",
        "ja": "Bonjour サービスを登録しました (macOS mDNSResponder): {name} ({ip}:{port})",
    },
    "bonjour_zeroconf_missing": {
        "en": "zeroconf package is not installed; skipping Bonjour auto-discovery. Manual IP connection remains available.",
        "ja": "zeroconf パッケージが未インストールのため Bonjour 自動検出をスキップします。手動 IP 接続は引き続き利用可能です。",
    },
    "bonjour_registered_zeroconf": {
        "en": "Registered Bonjour service (zeroconf): {name} ({ip}:{port})",
        "ja": "Bonjour サービスを登録しました (zeroconf): {name} ({ip}:{port})",
    },
    "bonjour_unregistered_mdns": {
        "en": "Unregistered Bonjour service (macOS mDNSResponder).",
        "ja": "Bonjour サービスを解除しました (macOS mDNSResponder)。",
    },
    "bonjour_unregistered_zeroconf": {
        "en": "Unregistered Bonjour service (zeroconf).",
        "ja": "Bonjour サービスを解除しました (zeroconf)。",
    },
    "websockets_missing": {
        "en": "The websockets package is not installed. Run `pip install -r requirements.txt`.",
        "ja": "websockets パッケージがインストールされていません。`pip install -r requirements.txt` を実行してください。",
    },
    "client_connected": {
        "en": "Client connected: {remote} (clients={count})",
        "ja": "クライアント接続: {remote} (接続台数={count})",
    },
    "client_disconnected": {
        "en": "Client disconnected: {remote} (clients={count})",
        "ja": "クライアント切断: {remote} (接続台数={count})",
    },
    "message_error_log": {
        "en": "Message handling error: {message} (raw={raw})",
        "ja": "メッセージ処理エラー: {message} (raw={raw})",
    },
    "non_text_frame": {
        "en": "Received non-text WebSocket frame: {frame_type}",
        "ja": "テキスト以外のフレームを受信しました: {frame_type}",
    },
    "err_invalid_json": {
        "en": "Invalid JSON: {error}",
        "ja": "不正な JSON です: {error}",
    },
    "err_json_object_required": {
        "en": "Payload must be a JSON object.",
        "ja": "JSON オブジェクトを送信してください。",
    },
    "err_node_index_int": {
        "en": "'nodeIndex' must be an integer.",
        "ja": "'nodeIndex' は整数である必要があります。",
    },
    "err_node_index_min": {
        "en": "'nodeIndex' must be an integer >= 1.",
        "ja": "'nodeIndex' は 1 以上の整数である必要があります。",
    },
    "err_direction_invalid": {
        "en": "'direction' must be 'prev' or 'next'.",
        "ja": "'direction' は 'prev' または 'next' である必要があります。",
    },
    "err_enabled_bool": {
        "en": "'enabled' must be a boolean.",
        "ja": "'enabled' は真偽値である必要があります。",
    },
    "err_max_dimension_int": {
        "en": "'maxDimension' must be an integer.",
        "ja": "'maxDimension' は整数である必要があります。",
    },
    "err_unsupported_type": {
        "en": "Unsupported message type: {msg_type}",
        "ja": "未対応のメッセージタイプです: {msg_type}",
    },
    "err_rgb_length": {
        "en": "'{field}' must be a 3-element numeric array [R, G, B].",
        "ja": "'{field}' は3要素の数値配列 [R, G, B] である必要があります。",
    },
    "err_rgb_numeric": {
        "en": "Elements of '{field}' must be numeric.",
        "ja": "'{field}' の要素は数値である必要があります。",
    },
    "err_saturation_numeric": {
        "en": "'saturation' must be numeric.",
        "ja": "'saturation' は数値である必要があります。",
    },
    "err_unsupported_direction": {
        "en": "Unsupported navigation direction: {direction}",
        "ja": "未対応の移動方向です: {direction}",
    },
    "err_frame_dry_run": {
        "en": "Cannot capture frame because DaVinci Resolve is not live-connected (test mode).",
        "ja": "DaVinci Resolve にライブ接続されていないためフレームを取得できません（テストモード）。",
    },
    "err_no_project_manager": {
        "en": "Failed to get ProjectManager from DaVinci Resolve.",
        "ja": "ProjectManager を取得できませんでした。",
    },
    "err_no_current_project": {
        "en": "No project is currently open in DaVinci Resolve.",
        "ja": "現在開いているプロジェクトがありません。",
    },
    "err_no_active_timeline": {
        "en": "No active timeline is currently selected.",
        "ja": "現在アクティブなタイムラインがありません。",
    },
    "err_no_video_item": {
        "en": "No video clip is under the current playhead.",
        "ja": "現在の再生ヘッド位置にビデオクリップがありません。",
    },
    "err_set_cdl_failed": {
        "en": "SetCDL failed (NodeIndex={node_index}).",
        "ja": "SetCDL に失敗しました (NodeIndex={node_index})。",
    },
    "err_no_clips_in_track": {
        "en": "No clips found on video track 1.",
        "ja": "ビデオトラック 1 にクリップがありません。",
    },
    "err_timecode_move_failed": {
        "en": "Failed to move playhead to timecode ({tc}).",
        "ja": "タイムコード移動に失敗しました ({tc})。",
    },
    "err_bypass_failed": {
        "en": "Failed to toggle node bypass.",
        "ja": "バイパス切替に失敗しました。",
    },
    "err_export_frame_unsupported": {
        "en": "This DaVinci Resolve version does not support ExportCurrentFrameAsStill.",
        "ja": "この DaVinci Resolve バージョンは ExportCurrentFrameAsStill に対応していません。",
    },
    "err_export_frame_exception": {
        "en": "Error while exporting current frame: {error}",
        "ja": "フレーム書き出し中にエラーが発生しました: {error}",
    },
    "err_export_frame_failed": {
        "en": "Failed to export current frame. Check that the playhead is over a clip on the Color or Edit page.",
        "ja": "現在フレームの書き出しに失敗しました。Color/Edit ページでクリップ上に再生ヘッドがあるか確認してください。",
    },
    "err_export_frame_empty": {
        "en": "Exported frame image was empty.",
        "ja": "書き出されたフレーム画像が空でした。",
    },
}


def tr(key: str, **kwargs: object) -> str:
    entry = _MESSAGES.get(key)
    if not entry:
        return key
    template = entry.get(_CURRENT_LANG, entry["en"])
    return template.format(**kwargs) if kwargs else template


# 起動時は環境変数（未設定なら英語）を反映
set_lang(None)
