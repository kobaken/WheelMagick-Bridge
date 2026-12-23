"""mac-bridge の単体テスト。Python 標準ライブラリのみで実行可能。"""

import json
import unittest

from cdl_formatter import CDLPayload, parse_cdl_message
from resolve_adapter import DryRunResolveAdapter
from resolve_bridge import handle_raw_message


class CDLFormatterTests(unittest.TestCase):
    def test_parse_valid_payload_and_format_resolve_map(self) -> None:
        payload = parse_cdl_message(
            {
                "nodeIndex": 2,
                "slope": [1.1, 1.0, 0.9],
                "offset": [0.05, -0.02, 0.0],
                "power": [0.95, 1.0, 1.05],
                "saturation": 1.2,
            }
        )
        cdl_map = payload.to_resolve_cdl_map()
        self.assertEqual(cdl_map["NodeIndex"], "2")
        self.assertEqual(cdl_map["Slope"], "1.100000 1.000000 0.900000")
        self.assertEqual(cdl_map["Offset"], "0.050000 -0.020000 0.000000")
        self.assertEqual(cdl_map["Power"], "0.950000 1.000000 1.050000")
        self.assertEqual(cdl_map["Saturation"], "1.200000")

    def test_clamps_out_of_range_values(self) -> None:
        payload = parse_cdl_message(
            {
                "slope": [-1.0, 10.0, 1.0],
                "offset": [-5.0, 5.0, 0.0],
                "power": [0.0, 9.0, 1.0],
                "saturation": -0.5,
            }
        )
        self.assertEqual(payload.slope, (0.0, 4.0, 1.0))
        self.assertEqual(payload.offset, (-1.0, 1.0, 0.0))
        self.assertEqual(payload.power, (0.1, 4.0, 1.0))
        self.assertEqual(payload.saturation, 0.0)

    def test_invalid_rgb_length_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_cdl_message({"slope": [1.0, 1.0]})

    def test_invalid_node_index_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_cdl_message({"nodeIndex": 0})


class BridgeMessageHandlerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = DryRunResolveAdapter()

    def test_cdl_update_applies_to_adapter(self) -> None:
        msg = json.dumps(
            {
                "type": "cdl_update",
                "nodeIndex": 1,
                "slope": [1.05, 1.0, 0.95],
                "offset": [0.01, 0.0, -0.01],
                "power": [1.0, 1.0, 1.0],
                "saturation": 1.1,
            }
        )
        resp = handle_raw_message(msg, self.adapter)
        self.assertEqual(resp["type"], "ack")
        self.assertTrue(resp["ok"])
        self.assertEqual(self.adapter.applied_count, 1)
        self.assertIsNotNone(self.adapter.last_payload)
        assert self.adapter.last_payload is not None
        self.assertAlmostEqual(self.adapter.last_payload.saturation, 1.1)

    def test_reset_applies_neutral_cdl(self) -> None:
        msg = json.dumps({"type": "reset", "nodeIndex": 3})
        resp = handle_raw_message(msg, self.adapter)
        self.assertTrue(resp["ok"])
        self.assertEqual(self.adapter.last_payload, CDLPayload.neutral(node_index=3))

    def test_ping_returns_pong(self) -> None:
        resp = handle_raw_message(json.dumps({"type": "ping"}), self.adapter)
        self.assertEqual(resp["type"], "pong")
        self.assertEqual(resp["mode"], "dry-run")

    def test_malformed_json_returns_error(self) -> None:
        resp = handle_raw_message("{bad json", self.adapter)
        self.assertEqual(resp["type"], "error")

    def test_cdl_update_with_commit_true_tracks_commit(self) -> None:
        msg = json.dumps(
            {
                "type": "cdl_update",
                "nodeIndex": 1,
                "slope": [1.1, 1.0, 0.9],
                "offset": [0.0, 0.0, 0.0],
                "power": [1.0, 1.0, 1.0],
                "saturation": 1.05,
                "commit": True,
            }
        )
        resp = handle_raw_message(msg, self.adapter)
        self.assertEqual(resp["type"], "ack")
        self.assertTrue(resp["ok"])
        self.assertTrue(resp["commit"])
        self.assertEqual(self.adapter.commit_count, 1)

    def test_clip_nav_moves_between_clips(self) -> None:
        resp_next = handle_raw_message(
            json.dumps({"type": "clip_nav", "direction": "next"}), self.adapter
        )
        self.assertTrue(resp_next["ok"])
        self.assertEqual(resp_next["action"], "clip_nav")
        self.assertEqual(self.adapter.current_clip_index, 1)

        resp_prev = handle_raw_message(
            json.dumps({"type": "clip_nav", "direction": "prev"}), self.adapter
        )
        self.assertTrue(resp_prev["ok"])
        self.assertEqual(self.adapter.current_clip_index, 0)

        resp_invalid = handle_raw_message(
            json.dumps({"type": "clip_nav", "direction": "jump"}), self.adapter
        )
        self.assertEqual(resp_invalid["type"], "error")

    def test_bypass_toggles_adapter_state(self) -> None:
        resp = handle_raw_message(
            json.dumps({"type": "bypass", "enabled": True, "nodeIndex": 2}),
            self.adapter,
        )
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["action"], "bypass")
        self.assertTrue(self.adapter.bypass_enabled)

        resp_bad = handle_raw_message(
            json.dumps({"type": "bypass", "enabled": "yes", "nodeIndex": 1}),
            self.adapter,
        )
        self.assertEqual(resp_bad["type"], "error")

    def test_i18n_switches_between_en_and_ja(self) -> None:
        import os
        from unittest.mock import patch
        from i18n import get_lang, set_lang, tr

        try:
            with patch.dict(os.environ, {"LANG": "ja_JP.UTF-8"}, clear=False):
                os.environ.pop("WHEELMAGICK_LANG", None)
                self.assertEqual(set_lang(None), "en")
                self.assertEqual(get_lang(), "en")
                self.assertEqual(set_lang("auto"), "ja")
            with patch.dict(os.environ, {"WHEELMAGICK_LANG": "ja"}, clear=False):
                self.assertEqual(set_lang(None), "ja")
            set_lang("en")
            self.assertIn("DaVinci Resolve", tr("resolve_connected"))
            set_lang("ja")
            self.assertIn("ライブ接続済み", tr("resolve_connected"))
        finally:
            set_lang(None)

    def test_en_mode_has_no_japanese_in_errors_and_messages(self) -> None:
        import re
        from i18n import set_lang

        ja_pattern = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
        try:
            set_lang("en")
            with self.assertRaises(ValueError) as ctx_rgb:
                parse_cdl_message({"slope": [1.0, 1.0]})
            self.assertIsNone(ja_pattern.search(str(ctx_rgb.exception)))

            resp_json = handle_raw_message("{bad", self.adapter)
            self.assertEqual(resp_json["type"], "error")
            self.assertIsNone(ja_pattern.search(resp_json["message"]))

            resp_dir = handle_raw_message(
                json.dumps({"type": "clip_nav", "direction": "jump"}),
                self.adapter,
            )
            self.assertEqual(resp_dir["type"], "error")
            self.assertIsNone(ja_pattern.search(resp_dir["message"]))
        finally:
            set_lang("auto")

    def test_dry_run_apply_cdl_logs_debug_on_stream_and_info_on_commit(self) -> None:
        stream_payload = CDLPayload(commit=False)
        with self.assertLogs("resolve_adapter", level="DEBUG") as cm_stream:
            self.adapter.apply_cdl(stream_payload)
        self.assertTrue(any("DEBUG:resolve_adapter:" in line for line in cm_stream.output))

        commit_payload = CDLPayload(commit=True)
        with self.assertLogs("resolve_adapter", level="INFO") as cm_commit:
            self.adapter.apply_cdl(commit_payload)
        self.assertTrue(any("INFO:resolve_adapter:" in line and "COMMIT" in line for line in cm_commit.output))

    def test_resolve_log_level_and_configure_logging(self) -> None:
        import logging
        import os
        from unittest.mock import patch
        from resolve_bridge import configure_logging, parse_args, resolve_log_level

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WHEELMAGICK_LOG_LEVEL", None)
            self.assertEqual(resolve_log_level(parse_args([])), logging.INFO)
            self.assertEqual(resolve_log_level(parse_args(["--verbose"])), logging.DEBUG)
            self.assertEqual(resolve_log_level(parse_args(["--quiet"])), logging.WARNING)
            self.assertEqual(resolve_log_level(parse_args(["--log-level", "error"])), logging.ERROR)

        with patch.dict(os.environ, {"WHEELMAGICK_LOG_LEVEL": "warning"}):
            self.assertEqual(resolve_log_level(parse_args([])), logging.WARNING)
            self.assertEqual(resolve_log_level(parse_args(["--log-level", "info"])), logging.INFO)

        configure_logging(logging.INFO)
        self.assertEqual(logging.getLogger("websockets").level, logging.WARNING)
        configure_logging(logging.DEBUG)
        self.assertEqual(logging.getLogger("websockets").level, logging.NOTSET)


if __name__ == "__main__":
    unittest.main()
