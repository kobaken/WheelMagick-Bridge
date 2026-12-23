"""mac-bridge のローカル WebSocket E2E 実通信結合テスト。

127.0.0.1 の空きポートへ実際の websockets サーバーを起動し、
iOS アプリと同じ JSON プロトコル（hello / ping / cdl_update / commit / clip_nav / bypass / reset / reconnect_resolve）
の往復疎通をローカル完結で検証する。
"""

import asyncio
import json
import socket
import unittest

try:
    import websockets  # type: ignore

    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False

from resolve_adapter import DryRunResolveAdapter
from resolve_bridge import BridgeSessionState, handle_raw_message


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@unittest.skipUnless(HAS_WEBSOCKETS, "websockets パッケージが必要です（mac-bridge/.venv で実行）")
class WebSocketE2ETests(unittest.TestCase):
    def test_full_protocol_roundtrip_over_local_websocket(self) -> None:
        async def _scenario() -> None:
            adapter = DryRunResolveAdapter(reason="E2E test dry-run")
            session_state = BridgeSessionState(adapter=adapter, force_dry_run=True)
            port = _find_free_port()

            async def handler(ws):  # type: ignore[no-untyped-def]
                await ws.send(json.dumps({"type": "hello", "version": 1, **session_state.adapter.status_info()}))
                async for msg in ws:
                    resp = handle_raw_message(msg, session_state.adapter, session_state=session_state)
                    should_reply = (
                        resp.get("type") in ("pong", "status", "error")
                        or bool(resp.get("commit"))
                        or resp.get("action") in ("clip_nav", "bypass")
                        or not resp.get("ok", True)
                    )
                    if should_reply:
                        await ws.send(json.dumps(resp))

            async with websockets.serve(handler, "127.0.0.1", port):
                async with websockets.connect(f"ws://127.0.0.1:{port}") as client:
                    # 1. hello（接続状態・診断理由・クリップ名同期）
                    hello = json.loads(await client.recv())
                    self.assertEqual(hello["type"], "hello")
                    self.assertEqual(hello["mode"], "dry-run")
                    self.assertFalse(hello["resolveConnected"])
                    self.assertEqual(hello["reason"], "E2E test dry-run")

                    # 2. ping -> pong
                    await client.send(json.dumps({"type": "ping"}))
                    pong = json.loads(await client.recv())
                    self.assertEqual(pong["type"], "pong")
                    self.assertEqual(pong["mode"], "dry-run")

                    # 3. 60fps ストリーミング送信（commit=False）＋指離し確定送信（commit=True）
                    await client.send(
                        json.dumps(
                            {
                                "type": "cdl_update",
                                "nodeIndex": 1,
                                "slope": [1.05, 1.0, 0.95],
                                "offset": [0.01, 0.0, -0.01],
                                "power": [1.0, 1.0, 1.0],
                                "saturation": 1.1,
                                "commit": False,
                            }
                        )
                    )
                    await client.send(
                        json.dumps(
                            {
                                "type": "cdl_update",
                                "nodeIndex": 1,
                                "slope": [1.12, 1.0, 0.88],
                                "offset": [0.02, 0.0, -0.02],
                                "power": [0.98, 1.0, 1.02],
                                "saturation": 1.15,
                                "commit": True,
                            }
                        )
                    )
                    commit_ack = json.loads(await client.recv())
                    self.assertEqual(commit_ack["type"], "ack")
                    self.assertTrue(commit_ack["ok"])
                    self.assertTrue(commit_ack["commit"])
                    self.assertEqual(adapter.applied_count, 2)
                    self.assertEqual(adapter.commit_count, 1)

                    # 4. clip_nav
                    await client.send(json.dumps({"type": "clip_nav", "direction": "next"}))
                    nav_ack = json.loads(await client.recv())
                    self.assertEqual(nav_ack["action"], "clip_nav")
                    self.assertTrue(nav_ack["ok"])
                    self.assertEqual(nav_ack["detail"], "A001_C002_NeonAlley")

                    # 5. bypass
                    await client.send(json.dumps({"type": "bypass", "enabled": True, "nodeIndex": 1}))
                    bypass_ack = json.loads(await client.recv())
                    self.assertEqual(bypass_ack["action"], "bypass")
                    self.assertTrue(bypass_ack["ok"])
                    self.assertTrue(adapter.bypass_enabled)

                    # 6. reset
                    await client.send(json.dumps({"type": "reset", "nodeIndex": 1}))
                    reset_ack = json.loads(await client.recv())
                    self.assertEqual(reset_ack["type"], "ack")
                    self.assertTrue(reset_ack["ok"])
                    self.assertTrue(reset_ack["commit"])

                    # 7. reconnect_resolve -> status
                    await client.send(json.dumps({"type": "reconnect_resolve"}))
                    status_resp = json.loads(await client.recv())
                    self.assertEqual(status_resp["type"], "status")
                    self.assertIn("reason", status_resp)

        asyncio.run(_scenario())

    def test_dual_device_partial_patch_merges_and_broadcasts_sync(self) -> None:
        """2台同時接続時: 端末A(Lift)と端末B(Gain)が上書きせずマージされ、state_sync が配信される。"""

        async def _scenario() -> None:
            adapter = DryRunResolveAdapter(reason="dual E2E")
            session_state = BridgeSessionState(adapter=adapter, force_dry_run=True)
            port = _find_free_port()

            async def broadcast(exclude=None):  # type: ignore[no-untyped-def]
                text = json.dumps(session_state.sync_snapshot())
                for ws in list(session_state.connected_clients):
                    if ws is not exclude:
                        await ws.send(text)

            async def handler(ws):  # type: ignore[no-untyped-def]
                session_state.connected_clients.add(ws)
                await ws.send(
                    json.dumps(
                        {
                            "type": "hello",
                            "version": 2,
                            "connectedClients": session_state.client_count(),
                            "uiState": dict(session_state.ui_state),
                            **session_state.adapter.status_info(),
                        }
                    )
                )
                await broadcast(exclude=ws)
                try:
                    async for msg in ws:
                        resp = handle_raw_message(msg, session_state.adapter, session_state=session_state)
                        if resp.get("commit") or resp.get("type") in ("pong", "status", "error"):
                            await ws.send(json.dumps(resp))
                        if resp.get("broadcast"):
                            await broadcast(exclude=ws)
                finally:
                    session_state.connected_clients.discard(ws)

            async with websockets.serve(handler, "127.0.0.1", port):
                async with websockets.connect(f"ws://127.0.0.1:{port}") as dev_a:
                    hello_a = json.loads(await dev_a.recv())
                    self.assertEqual(hello_a["connectedClients"], 1)

                    async with websockets.connect(f"ws://127.0.0.1:{port}") as dev_b:
                        hello_b = json.loads(await dev_b.recv())
                        self.assertEqual(hello_b["connectedClients"], 2)
                        # 端末Aにも接続台数2の state_sync が届く
                        sync_a_join = json.loads(await dev_a.recv())
                        self.assertEqual(sync_a_join["type"], "state_sync")
                        self.assertEqual(sync_a_join["connectedClients"], 2)

                        # 端末Aが Lift (offset) のみ送信
                        await dev_a.send(
                            json.dumps(
                                {
                                    "type": "cdl_patch",
                                    "nodeIndex": 1,
                                    "offset": [0.15, 0.0, -0.15],
                                    "uiPatch": {"lift": {"coordinate": {"x": 0.2, "y": -0.1}, "master": 0.0}},
                                    "commit": True,
                                }
                            )
                        )
                        ack_a = json.loads(await dev_a.recv())
                        self.assertTrue(ack_a["ok"])
                        sync_b = json.loads(await dev_b.recv())
                        self.assertEqual(sync_b["type"], "state_sync")
                        self.assertIn("lift", sync_b["uiState"])

                        # 端末Bが Gain (slope) のみ送信 → 端末Aの offset は保持されたままマージされる！
                        await dev_b.send(
                            json.dumps(
                                {
                                    "type": "cdl_patch",
                                    "nodeIndex": 1,
                                    "slope": [1.3, 1.0, 0.8],
                                    "uiPatch": {"gain": {"coordinate": {"x": -0.3, "y": 0.2}, "master": 0.1}},
                                    "commit": True,
                                }
                            )
                        )
                        ack_b = json.loads(await dev_b.recv())
                        self.assertTrue(ack_b["ok"])
                        sync_a = json.loads(await dev_a.recv())
                        self.assertIn("gain", sync_a["uiState"])

                        assert adapter.last_payload is not None
                        self.assertEqual(adapter.last_payload.offset, (0.15, 0.0, -0.15))
                        self.assertEqual(adapter.last_payload.slope, (1.3, 1.0, 0.8))

        asyncio.run(_scenario())


if __name__ == "__main__":
    unittest.main()
