#!/usr/bin/env python3
"""WheelMagick Mac側 DaVinci Resolve ブリッジサーバー。

iOS/iPadOS クライアントから WebSocket 経由で受信した CDL パラメータを
DaVinci Resolve の現在クリップへリアルタイムに反映する。
"""

import argparse
import asyncio
import json
import logging
import os
import shutil
import signal
import socket
import sys
from typing import Any, Dict, Optional

from cdl_formatter import CDLPayload, parse_cdl_message
from i18n import set_lang, tr
from resolve_adapter import DaVinciResolveAdapter, DryRunResolveAdapter, ResolveAdapter

logger = logging.getLogger("wheelmagick.bridge")

BONJOUR_SERVICE_TYPE = "_wheelmagick._tcp.local."
BONJOUR_REG_TYPE = "_wheelmagick._tcp"


class BridgeSessionState:
    """実行中の ResolveAdapter とマルチデバイス共有状態（CDL/UI/接続クライアント）を保持する中央ハブ。"""

    def __init__(self, adapter: ResolveAdapter, force_dry_run: bool = False) -> None:
        self.adapter: ResolveAdapter = adapter
        self.force_dry_run: bool = force_dry_run
        self.current_cdl: CDLPayload = CDLPayload.neutral()
        self.ui_state: Dict[str, Any] = {}
        self.is_bypassed: bool = False
        self.connected_clients: set[Any] = set()

    def client_count(self) -> int:
        return len(self.connected_clients)

    def sync_snapshot(self) -> Dict[str, Any]:
        info = self.adapter.status_info()
        return {
            "type": "state_sync",
            "connectedClients": self.client_count(),
            "nodeIndex": self.current_cdl.node_index,
            "isBypassed": self.is_bypassed,
            "clipName": info.get("clipName"),
            "uiState": dict(self.ui_state),
        }

    def merge_cdl_patch(self, data: Dict[str, Any]) -> CDLPayload:
        """受信した部分パッチを現在の合成 CDL へマージして返す（他端末のホイール値を上書きしない）。"""
        raw_node = data.get("nodeIndex", self.current_cdl.node_index)
        try:
            node_index = int(raw_node)
            if node_index < 1:
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError(tr("err_node_index_min")) from exc

        merged_dict: Dict[str, Any] = {
            "nodeIndex": node_index,
            "slope": data["slope"] if "slope" in data and data["slope"] is not None else list(self.current_cdl.slope),
            "offset": data["offset"] if "offset" in data and data["offset"] is not None else list(self.current_cdl.offset),
            "power": data["power"] if "power" in data and data["power"] is not None else list(self.current_cdl.power),
            "saturation": data["saturation"] if "saturation" in data and data["saturation"] is not None else self.current_cdl.saturation,
            "commit": bool(data.get("commit", False)),
        }
        payload = parse_cdl_message(merged_dict)
        self.current_cdl = payload
        ui_patch = data.get("uiPatch")
        if isinstance(ui_patch, dict):
            for key, value in ui_patch.items():
                if value is not None:
                    self.ui_state[key] = value
        return payload

    def reconnect_resolve(self) -> Dict[str, Any]:
        if self.force_dry_run:
            return {
                "type": "status",
                "ok": False,
                "connectedClients": self.client_count(),
                **self.adapter.status_info(),
            }
        live_adapter, reason = DaVinciResolveAdapter.diagnose_and_connect()
        if live_adapter is not None:
            self.adapter = live_adapter
            logger.info("%s", tr("resolve_reconnected_live"))
            return {
                "type": "status",
                "ok": True,
                "connectedClients": self.client_count(),
                **self.adapter.status_info(),
            }
        self.adapter = DryRunResolveAdapter(reason=reason)
        return {
            "type": "status",
            "ok": False,
            "connectedClients": self.client_count(),
            **self.adapter.status_info(),
        }


def handle_raw_message(
    raw_message: str,
    adapter: ResolveAdapter,
    session_state: Optional[BridgeSessionState] = None,
) -> Dict[str, Any]:
    """受信した JSON 文字列を解釈し、アダプタへ適用して応答辞書を返す。"""
    active_adapter = session_state.adapter if session_state is not None else adapter

    try:
        data = json.loads(raw_message)
    except json.JSONDecodeError as exc:
        return {"type": "error", "message": tr("err_invalid_json", error=exc)}

    if not isinstance(data, dict):
        return {"type": "error", "message": tr("err_json_object_required")}

    msg_type = data.get("type", "cdl_update")

    if msg_type == "ping":
        return {
            "type": "pong",
            "connectedClients": session_state.client_count() if session_state else 1,
            **active_adapter.status_info(),
        }

    if msg_type == "reconnect_resolve":
        if session_state is not None:
            return session_state.reconnect_resolve()
        return {"type": "status", "ok": active_adapter.mode_name == "live", **active_adapter.status_info()}

    if msg_type == "reset":
        raw_node = data.get("nodeIndex", 1)
        try:
            node_index = int(raw_node)
            if node_index < 1:
                raise ValueError
        except (TypeError, ValueError):
            return {"type": "error", "message": tr("err_node_index_min")}
        payload = CDLPayload.neutral(node_index=node_index)
        if session_state is not None:
            session_state.current_cdl = payload
            session_state.is_bypassed = False
            session_state.ui_state = {"reset": True, "nodeIndex": node_index, "saturation": 1.0}
        ok, detail = active_adapter.apply_cdl(payload)
        return {
            "type": "ack",
            "action": "reset",
            "ok": ok,
            "detail": detail,
            "commit": True,
            "broadcast": True,
            "mode": active_adapter.mode_name,
        }

    if msg_type == "cdl_patch":
        try:
            if session_state is not None:
                payload = session_state.merge_cdl_patch(data)
            else:
                payload = parse_cdl_message(data)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}
        ok, detail = active_adapter.apply_cdl(payload)
        return {
            "type": "ack",
            "action": "cdl_patch",
            "ok": ok,
            "detail": detail,
            "commit": payload.commit,
            "broadcast": payload.commit,
            "mode": active_adapter.mode_name,
        }

    if msg_type == "cdl_update":
        try:
            payload = parse_cdl_message(data)
        except ValueError as exc:
            return {"type": "error", "message": str(exc)}
        if session_state is not None:
            session_state.current_cdl = payload
            ui_patch = data.get("uiPatch")
            if isinstance(ui_patch, dict):
                for key, value in ui_patch.items():
                    if value is not None:
                        session_state.ui_state[key] = value
        ok, detail = active_adapter.apply_cdl(payload)
        return {
            "type": "ack",
            "ok": ok,
            "detail": detail,
            "commit": payload.commit,
            "broadcast": payload.commit,
            "mode": active_adapter.mode_name,
        }

    if msg_type == "clip_nav":
        direction = data.get("direction")
        if direction not in ("prev", "next"):
            return {"type": "error", "message": tr("err_direction_invalid")}
        ok, detail = active_adapter.navigate_clip(direction)
        return {
            "type": "ack",
            "action": "clip_nav",
            "ok": ok,
            "detail": detail,
            "broadcast": ok,
            "mode": active_adapter.mode_name,
        }

    if msg_type == "bypass":
        raw_enabled = data.get("enabled")
        if not isinstance(raw_enabled, bool):
            return {"type": "error", "message": tr("err_enabled_bool")}
        raw_node = data.get("nodeIndex", 1)
        try:
            node_index = int(raw_node)
            if node_index < 1:
                raise ValueError
        except (TypeError, ValueError):
            return {"type": "error", "message": tr("err_node_index_min")}
        if session_state is not None:
            session_state.is_bypassed = raw_enabled
        ok, detail = active_adapter.set_bypass(raw_enabled, node_index=node_index)
        return {
            "type": "ack",
            "action": "bypass",
            "ok": ok,
            "detail": detail,
            "broadcast": ok,
            "mode": active_adapter.mode_name,
        }

    return {"type": "error", "message": tr("err_unsupported_type", msg_type=msg_type)}


class BonjourAdvertiser:
    """ローカルネットワークへブリッジサーバーを広告する。

    macOS では OS 標準の mDNSResponder (`dns-sd -R`) を優先使用して
    マルチキャスト競合・権限制限を回避し、その他環境では AsyncZeroconf を使用する。
    """

    def __init__(self, port: int, mode: str) -> None:
        self._port = port
        self._mode = mode
        self._aiozc: Any = None
        self._info: Any = None
        self._dns_sd_proc: Optional[asyncio.subprocess.Process] = None

    async def start(self) -> bool:
        hostname = socket.gethostname().removesuffix(".local")
        local_ip = _detect_local_ip()
        display_name = f"WheelMagick ({hostname})"

        if sys.platform == "darwin" and shutil.which("dns-sd"):
            self._dns_sd_proc = await asyncio.create_subprocess_exec(
                "dns-sd",
                "-R",
                display_name,
                BONJOUR_REG_TYPE,
                "local.",
                str(self._port),
                "version=1",
                f"mode={self._mode}",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            logger.info(
                "%s",
                tr("bonjour_registered_mdns", name=display_name, ip=local_ip, port=self._port),
            )
            return True

        try:
            from zeroconf import ServiceInfo  # type: ignore
            from zeroconf.asyncio import AsyncZeroconf  # type: ignore
        except ImportError:
            logger.warning("%s", tr("bonjour_zeroconf_missing"))
            return False

        service_name = f"{display_name}.{BONJOUR_SERVICE_TYPE}"
        self._info = ServiceInfo(
            type_=BONJOUR_SERVICE_TYPE,
            name=service_name,
            addresses=[socket.inet_aton(local_ip)],
            port=self._port,
            properties={"version": "1", "mode": self._mode},
            server=f"{hostname}.local.",
        )
        self._aiozc = AsyncZeroconf()
        await self._aiozc.async_register_service(self._info)
        logger.info(
            "%s",
            tr("bonjour_registered_zeroconf", name=service_name, ip=local_ip, port=self._port),
        )
        return True

    async def stop(self) -> None:
        if self._dns_sd_proc is not None:
            if self._dns_sd_proc.returncode is None:
                self._dns_sd_proc.terminate()
                try:
                    await asyncio.wait_for(self._dns_sd_proc.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    self._dns_sd_proc.kill()
                    await self._dns_sd_proc.wait()
            self._dns_sd_proc = None
            logger.info("%s", tr("bonjour_unregistered_mdns"))

        if self._aiozc is not None and self._info is not None:
            try:
                await self._aiozc.async_unregister_service(self._info)
            finally:
                await self._aiozc.async_close()
                self._aiozc = None
                self._info = None
                logger.info("%s", tr("bonjour_unregistered_zeroconf"))


def _detect_local_ip() -> str:
    """LAN 内で到達可能なローカル IPv4 アドレスを推定する。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


async def run_server(
    host: str,
    port: int,
    adapter: ResolveAdapter,
    enable_bonjour: bool,
    force_dry_run: bool = False,
) -> None:
    try:
        import websockets  # type: ignore
    except ImportError as exc:
        raise RuntimeError(tr("websockets_missing")) from exc

    session_state = BridgeSessionState(adapter=adapter, force_dry_run=force_dry_run)

    async def broadcast_state(exclude: Any = None) -> None:
        if not session_state.connected_clients:
            return
        payload_text = json.dumps(session_state.sync_snapshot())
        targets = [ws for ws in list(session_state.connected_clients) if ws is not exclude]
        for target in targets:
            try:
                await target.send(payload_text)
            except Exception:
                pass

    async def client_handler(websocket: Any) -> None:
        remote = getattr(websocket, "remote_address", ("unknown", 0))
        session_state.connected_clients.add(websocket)
        logger.info("%s", tr("client_connected", remote=remote, count=session_state.client_count()))
        await websocket.send(
            json.dumps(
                {
                    "type": "hello",
                    "version": 2,
                    "connectedClients": session_state.client_count(),
                    "isBypassed": session_state.is_bypassed,
                    "uiState": dict(session_state.ui_state),
                    **session_state.adapter.status_info(),
                }
            )
        )
        # 他端末へ接続台数更新を通知
        await broadcast_state(exclude=websocket)

        # Latest-Wins コアレッシング: Resolve 側 IPC 実行中に届いた古い cdl_update / cdl_patch を間引く
        pending_cdl: Optional[str] = None
        pending_event = asyncio.Event()

        async def cdl_worker() -> None:
            nonlocal pending_cdl
            while True:
                await pending_event.wait()
                pending_event.clear()
                raw = pending_cdl
                pending_cdl = None
                if raw is None:
                    continue
                response = await asyncio.to_thread(
                    handle_raw_message, raw, session_state.adapter, session_state
                )
                if response.get("type") == "error":
                    logger.warning("%s", tr("message_error_log", message=response.get("message"), raw=raw[:200]))
                should_reply = (
                    response.get("type") == "error"
                    or bool(response.get("commit"))
                    or not response.get("ok", True)
                )
                if should_reply:
                    try:
                        await websocket.send(json.dumps(response))
                    except websockets.exceptions.ConnectionClosed:
                        return
                if response.get("broadcast"):
                    await broadcast_state(exclude=websocket)

        worker_task = asyncio.create_task(cdl_worker())
        try:
            async for message in websocket:
                if not isinstance(message, str):
                    logger.warning("%s", tr("non_text_frame", frame_type=type(message)))
                    continue

                is_streaming_cdl = (
                    ('"cdl_update"' in message or '"cdl_patch"' in message)
                    and '"commit": true' not in message
                    and '"commit":true' not in message
                )
                if is_streaming_cdl:
                    pending_cdl = message
                    pending_event.set()
                    continue

                pending_cdl = None
                response = await asyncio.to_thread(
                    handle_raw_message, message, session_state.adapter, session_state
                )
                if response.get("type") == "error":
                    logger.warning("%s", tr("message_error_log", message=response.get("message"), raw=message[:200]))
                should_reply = (
                    response.get("type") in ("pong", "status", "error")
                    or bool(response.get("commit"))
                    or response.get("action") in ("clip_nav", "bypass")
                    or not response.get("ok", True)
                )
                if should_reply:
                    await websocket.send(json.dumps(response))
                if response.get("broadcast"):
                    await broadcast_state(exclude=websocket)
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
            session_state.connected_clients.discard(websocket)
            logger.info("%s", tr("client_disconnected", remote=remote, count=session_state.client_count()))
            await broadcast_state(exclude=websocket)

    advertiser: Optional[BonjourAdvertiser] = None
    if enable_bonjour:
        advertiser = BonjourAdvertiser(port=port, mode=adapter.mode_name)
        await advertiser.start()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, AttributeError):
            pass

    local_ip = _detect_local_ip()
    logger.info(
        "%s",
        tr("bridge_started", mode=adapter.mode_name, host=host, port=port, lan_ip=local_ip),
    )

    try:
        try:
            async with websockets.serve(client_handler, host, port, max_queue=4, ping_interval=None):
                await stop_event.wait()
        except OSError as exc:
            raise RuntimeError(tr("port_in_use", port=port, error=exc)) from exc
    finally:
        if advertiser is not None:
            await advertiser.stop()
        logger.info("%s", tr("bridge_stopped"))


def build_adapter(force_dry_run: bool) -> ResolveAdapter:
    if force_dry_run:
        logger.info("%s", tr("dry_run_flag_start"))
        return DryRunResolveAdapter(reason=tr("dry_run_flag_reason"))

    live_adapter, reason = DaVinciResolveAdapter.diagnose_and_connect()
    if live_adapter is not None:
        logger.info("%s", tr("resolve_connected_live"))
        return live_adapter

    logger.warning("%s", tr("resolve_fallback_dry_run", reason=reason))
    return DryRunResolveAdapter(reason=reason)


_LOG_LEVEL_MAP = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def resolve_log_level(args: argparse.Namespace) -> int:
    """CLI 引数と環境変数からログレベルを決定する（--verbose > --quiet > --log-level > WHEELMAGICK_LOG_LEVEL > INFO）。"""
    if getattr(args, "verbose", False):
        return logging.DEBUG
    if getattr(args, "quiet", False):
        return logging.WARNING
    cli_level = getattr(args, "log_level", None)
    if cli_level:
        return _LOG_LEVEL_MAP.get(str(cli_level).lower(), logging.INFO)
    env_level = os.environ.get("WHEELMAGICK_LOG_LEVEL", "").strip().lower()
    if env_level in _LOG_LEVEL_MAP:
        return _LOG_LEVEL_MAP[env_level]
    return logging.INFO


def configure_logging(level: int) -> None:
    """ロギングを初期化し、非デバッグ時はサードパーティ製 WebSocket ログの冗長出力を抑制する。"""
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )
    target_ws_level = logging.WARNING if level > logging.DEBUG else logging.NOTSET
    for noisy_logger in ("websockets", "websockets.server", "websockets.asyncio.server"):
        logging.getLogger(noisy_logger).setLevel(target_ws_level)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="WheelMagick Mac Bridge WebSocket server for DaVinci Resolve"
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run in mock mode without connecting to DaVinci Resolve",
    )
    parser.add_argument(
        "--no-bonjour",
        action="store_true",
        help="Disable Bonjour (mDNS) service advertisement",
    )
    parser.add_argument(
        "--lang",
        choices=("en", "ja", "auto"),
        default=None,
        help="Display language / 表示言語 (en | ja | auto, default: en)",
    )
    parser.add_argument(
        "--log-level",
        choices=("debug", "info", "warning", "error"),
        default=None,
        help="Log level / ログレベル (debug | info | warning | error, default: info)",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Show only warnings and errors / 警告とエラーのみ表示",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose debug logs / 詳細なデバッグログを表示",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    set_lang(args.lang)
    configure_logging(resolve_log_level(args))
    adapter = build_adapter(force_dry_run=args.dry_run)
    try:
        asyncio.run(
            run_server(
                host=args.host,
                port=args.port,
                adapter=adapter,
                enable_bonjour=not args.no_bonjour,
                force_dry_run=args.dry_run,
            )
        )
    except RuntimeError as exc:
        logger.error("%s", exc)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
