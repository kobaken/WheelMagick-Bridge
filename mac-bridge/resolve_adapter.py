"""DaVinci Resolve Scripting API への接続およびドライラン（モック）アダプタ。"""

from abc import ABC, abstractmethod
import logging
import os
import sys
from typing import Any, Dict, Optional, Tuple

from cdl_formatter import CDLPayload
from i18n import tr

logger = logging.getLogger(__name__)

DEFAULT_MAC_RESOLVE_API_PATH = (
    "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
)


class ResolveAdapter(ABC):
    """Resolve への CDL 適用を抽象化する基底クラス。"""

    @property
    @abstractmethod
    def mode_name(self) -> str:
        """現在の動作モード名（live / dry-run）。"""

    @abstractmethod
    def apply_cdl(self, payload: CDLPayload) -> Tuple[bool, str]:
        """現在のタイムラインクリップへ CDL を適用する。"""

    @abstractmethod
    def navigate_clip(self, direction: str) -> Tuple[bool, str]:
        """タイムライン上の前後クリップへ移動する（direction: 'prev' | 'next'）。"""

    @abstractmethod
    def set_bypass(self, enabled: bool, node_index: int = 1) -> Tuple[bool, str]:
        """Before/After 比較のためのノードバイパスを切り替える。"""

    @abstractmethod
    def status_info(self) -> Dict[str, Any]:
        """現在の接続状態・診断理由・現在クリップ情報を返す。"""


class DryRunResolveAdapter(ResolveAdapter):
    """DaVinci Resolve 未起動時でも通信検証できるモックアダプタ。"""

    def __init__(self, reason: Optional[str] = None) -> None:
        self.last_payload: Optional[CDLPayload] = None
        self.applied_count: int = 0
        self.commit_count: int = 0
        self.reason: str = reason or tr("dry_run_default")
        self.clip_names = [
            "A001_C001_GoldenHour",
            "A001_C002_NeonAlley",
            "A001_C003_StudioChart",
            "A001_C004_Interview",
            "A001_C005_WideEstablishing",
        ]
        self.current_clip_index: int = 0
        self.bypass_enabled: bool = False

    @property
    def mode_name(self) -> str:
        return "dry-run"

    def status_info(self) -> Dict[str, Any]:
        return {
            "mode": self.mode_name,
            "resolveConnected": False,
            "reason": self.reason,
            "clipName": self.clip_names[self.current_clip_index],
        }

    def apply_cdl(self, payload: CDLPayload) -> Tuple[bool, str]:
        self.last_payload = payload
        self.applied_count += 1
        if payload.commit:
            self.commit_count += 1
        cdl_map = payload.to_resolve_cdl_map()
        log_fn = logger.info if payload.commit else logger.debug
        log_fn(
            "[DRY-RUN #%d%s] SetCDL(Node=%s) Slope=(%s) Offset=(%s) Power=(%s) Sat=%s",
            self.applied_count,
            " COMMIT" if payload.commit else "",
            cdl_map["NodeIndex"],
            cdl_map["Slope"],
            cdl_map["Offset"],
            cdl_map["Power"],
            cdl_map["Saturation"],
        )
        return True, f"dry-run applied ({self.clip_names[self.current_clip_index]})"

    def navigate_clip(self, direction: str) -> Tuple[bool, str]:
        if direction == "next":
            self.current_clip_index = (self.current_clip_index + 1) % len(self.clip_names)
        elif direction == "prev":
            self.current_clip_index = (self.current_clip_index - 1) % len(self.clip_names)
        else:
            return False, tr("err_unsupported_direction", direction=direction)
        clip_name = self.clip_names[self.current_clip_index]
        logger.info("[DRY-RUN] Clip -> %s (%s)", clip_name, direction)
        return True, clip_name

    def set_bypass(self, enabled: bool, node_index: int = 1) -> Tuple[bool, str]:
        self.bypass_enabled = bool(enabled)
        logger.info("[DRY-RUN] Bypass(Node=%d) -> %s", node_index, self.bypass_enabled)
        return True, f"bypass={'on' if self.bypass_enabled else 'off'}"


class DaVinciResolveAdapter(ResolveAdapter):
    """DaVinci Resolve Scripting API を使用して実際のクリップへ CDL を反映するアダプタ。"""

    def __init__(self, resolve_app: Any) -> None:
        self._resolve = resolve_app
        self._last_cdl_by_node: Dict[int, CDLPayload] = {}
        self._last_clip_name: Optional[str] = None

    @property
    def mode_name(self) -> str:
        return "live"

    def status_info(self) -> Dict[str, Any]:
        return {
            "mode": self.mode_name,
            "resolveConnected": True,
            "reason": tr("resolve_connected"),
            "clipName": self._last_clip_name or "Resolve Active Clip",
        }

    @classmethod
    def diagnose_and_connect(cls) -> Tuple[Optional["DaVinciResolveAdapter"], str]:
        """DaVinci Resolve Scripting API の読み込みと接続を試み、診断メッセージも返す。"""
        api_root = os.environ.get("RESOLVE_SCRIPT_API", DEFAULT_MAC_RESOLVE_API_PATH)
        modules_dir = os.path.join(api_root, "Modules")
        if os.path.isdir(modules_dir) and modules_dir not in sys.path:
            sys.path.insert(0, modules_dir)

        try:
            import DaVinciResolveScript as dvr_script  # type: ignore
        except ImportError as exc:
            reason = tr("resolve_api_missing")
            logger.warning("%s (%s, RESOLVE_SCRIPT_API=%s)", reason, exc, api_root)
            return None, reason

        resolve_app = dvr_script.scriptapp("Resolve")
        if resolve_app is None:
            reason = tr("resolve_not_running")
            logger.warning("%s", reason)
            return None, reason

        return cls(resolve_app), tr("resolve_connected")

    @classmethod
    def connect(cls) -> Optional["DaVinciResolveAdapter"]:
        """DaVinci Resolve Scripting API の読み込みと接続を試みる。失敗時は None を返す。"""
        adapter, _ = cls.diagnose_and_connect()
        return adapter

    def apply_cdl(self, payload: CDLPayload) -> Tuple[bool, str]:
        project_manager = self._resolve.GetProjectManager()
        if project_manager is None:
            return False, tr("err_no_project_manager")

        project = project_manager.GetCurrentProject()
        if project is None:
            return False, tr("err_no_current_project")

        timeline = project.GetCurrentTimeline()
        if timeline is None:
            return False, tr("err_no_active_timeline")

        video_item = timeline.GetCurrentVideoItem()
        if video_item is None:
            return False, tr("err_no_video_item")

        cdl_map = payload.to_resolve_cdl_map()
        success = bool(video_item.SetCDL(cdl_map))
        if not success:
            return False, tr("err_set_cdl_failed", node_index=payload.node_index)

        self._last_cdl_by_node[payload.node_index] = payload
        clip_name = video_item.GetName() or "Unknown Clip"
        self._last_clip_name = clip_name
        logger.debug("Applied CDL to '%s' (commit=%s): %s", clip_name, payload.commit, cdl_map)
        return True, f"applied to {clip_name}"

    def navigate_clip(self, direction: str) -> Tuple[bool, str]:
        if direction not in ("prev", "next"):
            return False, tr("err_unsupported_direction", direction=direction)

        project_manager = self._resolve.GetProjectManager()
        project = project_manager.GetCurrentProject() if project_manager else None
        timeline = project.GetCurrentTimeline() if project else None
        if timeline is None:
            return False, tr("err_no_active_timeline")

        items = timeline.GetItemListInTrack("video", 1) or []
        if not items:
            return False, tr("err_no_clips_in_track")

        current_item = timeline.GetCurrentVideoItem()
        current_start = current_item.GetStart() if current_item else None
        sorted_items = sorted(items, key=lambda item: item.GetStart())

        target = None
        if current_start is None:
            target = sorted_items[0]
        else:
            idx = 0
            for i, item in enumerate(sorted_items):
                if item.GetStart() == current_start:
                    idx = i
                    break
            next_idx = max(0, min(len(sorted_items) - 1, idx + (1 if direction == "next" else -1)))
            target = sorted_items[next_idx]

        start_frame = target.GetStart()
        fps = float(timeline.GetSetting("timelineFrameRate") or 24.0)
        tc = _frames_to_timecode(int(start_frame), fps)
        moved = bool(timeline.SetCurrentTimecode(tc))
        if not moved:
            return False, tr("err_timecode_move_failed", tc=tc)
        return True, target.GetName() or tc

    def set_bypass(self, enabled: bool, node_index: int = 1) -> Tuple[bool, str]:
        project_manager = self._resolve.GetProjectManager()
        project = project_manager.GetCurrentProject() if project_manager else None
        timeline = project.GetCurrentTimeline() if project else None
        video_item = timeline.GetCurrentVideoItem() if timeline else None
        if video_item is None:
            return False, tr("err_no_video_item")

        set_node_enabled = getattr(video_item, "SetNodeEnabled", None)
        if callable(set_node_enabled):
            ok = bool(set_node_enabled(node_index, not enabled))
            if ok:
                return True, f"node {node_index} bypass={'on' if enabled else 'off'}"

        # SetNodeEnabled 非対応バージョン向けフォールバック: ニュートラル CDL ⇔ 保存済み CDL の切替
        target_payload = (
            CDLPayload.neutral(node_index=node_index)
            if enabled
            else self._last_cdl_by_node.get(node_index, CDLPayload.neutral(node_index=node_index))
        )
        ok = bool(video_item.SetCDL(target_payload.to_resolve_cdl_map()))
        if ok:
            return True, f"node {node_index} bypass(cdl-fallback)={'on' if enabled else 'off'}"
        return False, tr("err_bypass_failed")


def _frames_to_timecode(frame: int, fps: float) -> str:
    """フレーム番号を HH:MM:SS:FF タイムコードへ変換する。"""
    rate = max(1, int(round(fps)))
    total_seconds, rem_frames = divmod(max(0, frame), rate)
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{rem_frames:02d}"
