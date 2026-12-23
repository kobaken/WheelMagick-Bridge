"""DaVinci Resolve CDL パラメータのバリデーションおよびフォーマット変換モジュール。"""

from dataclasses import dataclass
from typing import Any, Dict, Tuple

from i18n import tr

SLOPE_RANGE = (0.0, 4.0)
OFFSET_RANGE = (-1.0, 1.0)
POWER_RANGE = (0.1, 4.0)
SATURATION_RANGE = (0.0, 4.0)


@dataclass(frozen=True)
class CDLPayload:
    """正規化・クランプ済みの CDL パラメータ。"""

    node_index: int = 1
    slope: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    power: Tuple[float, float, float] = (1.0, 1.0, 1.0)
    saturation: float = 1.0
    commit: bool = False

    @classmethod
    def neutral(cls, node_index: int = 1, commit: bool = True) -> "CDLPayload":
        """ニュートラル（リセット）状態の CDL を返す。"""
        return cls(node_index=max(1, int(node_index)), commit=commit)

    def to_resolve_cdl_map(self) -> Dict[str, str]:
        """DaVinci Resolve Scripting API の SetCDL() が要求する辞書形式へ変換する。"""
        return {
            "NodeIndex": str(self.node_index),
            "Slope": _format_rgb(self.slope),
            "Offset": _format_rgb(self.offset),
            "Power": _format_rgb(self.power),
            "Saturation": f"{self.saturation:.6f}",
        }


def _clamp(value: float, bounds: Tuple[float, float]) -> float:
    return max(bounds[0], min(bounds[1], float(value)))


def _format_rgb(rgb: Tuple[float, float, float]) -> str:
    return f"{rgb[0]:.6f} {rgb[1]:.6f} {rgb[2]:.6f}"


def _parse_rgb(raw: Any, field_name: str, bounds: Tuple[float, float]) -> Tuple[float, float, float]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        raise ValueError(tr("err_rgb_length", field=field_name))
    try:
        r, g, b = float(raw[0]), float(raw[1]), float(raw[2])
    except (TypeError, ValueError) as exc:
        raise ValueError(tr("err_rgb_numeric", field=field_name)) from exc
    return (
        _clamp(r, bounds),
        _clamp(g, bounds),
        _clamp(b, bounds),
    )


def parse_cdl_message(data: Dict[str, Any]) -> CDLPayload:
    """WebSocket で受信した JSON 辞書を検証し CDLPayload を生成する。"""
    if not isinstance(data, dict):
        raise ValueError(tr("err_json_object_required"))

    raw_node = data.get("nodeIndex", 1)
    try:
        node_index = int(raw_node)
    except (TypeError, ValueError) as exc:
        raise ValueError(tr("err_node_index_int")) from exc
    if node_index < 1:
        raise ValueError(tr("err_node_index_min"))

    slope = _parse_rgb(data.get("slope", [1.0, 1.0, 1.0]), "slope", SLOPE_RANGE)
    offset = _parse_rgb(data.get("offset", [0.0, 0.0, 0.0]), "offset", OFFSET_RANGE)
    power = _parse_rgb(data.get("power", [1.0, 1.0, 1.0]), "power", POWER_RANGE)

    raw_sat = data.get("saturation", 1.0)
    try:
        saturation = _clamp(float(raw_sat), SATURATION_RANGE)
    except (TypeError, ValueError) as exc:
        raise ValueError(tr("err_saturation_numeric")) from exc

    commit = bool(data.get("commit", False))

    return CDLPayload(
        node_index=node_index,
        slope=slope,
        offset=offset,
        power=power,
        saturation=saturation,
        commit=commit,
    )
