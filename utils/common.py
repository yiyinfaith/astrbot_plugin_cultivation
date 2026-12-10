"""通用参数解析、目标提取与时间格式化工具。"""

from __future__ import annotations

import datetime
import re
from typing import Any, List, Optional

try:
    from astrbot.api.message_components import At
except ImportError:  # pragma: no cover
    At = None  # type: ignore


def today_str() -> str:
    return datetime.date.today().isoformat()


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    parts: List[str] = []
    if hours:
        parts.append(f"{hours}小时")
    if minutes:
        parts.append(f"{minutes}分钟")
    if secs or not parts:
        parts.append(f"{secs}秒")
    return "".join(parts)


def get_command_args(event: Any) -> List[str]:
    """从消息纯文本中剥离命令头，返回参数列表（跳过纯 @ 昵称片段）。"""
    text = (event.get_message_str() or "").strip()
    if text.startswith("/"):
        text = text[1:].strip()
    parts = text.split()
    if len(parts) <= 1:
        return []
    return [p for p in parts[1:] if p and not p.startswith("@")]


def extract_target_user_id(
    event: Any, extra_args: Optional[List[str]] = None, *, first_arg_only: bool = False
) -> Optional[str]:
    """优先提取 AstrBot At 组件目标（过滤机器人自身），其次遍历全部 CQ:at，最后兜底用户 ID。"""
    self_id = str(getattr(event, "get_self_id", lambda: "")() or "")
    try:
        chain = event.get_messages() or []
    except Exception:
        chain = []

    for seg in chain:
        is_at = (At is not None and isinstance(seg, At)) or type(seg).__name__ == "At"
        if is_at:
            qq = str(getattr(seg, "qq", "") or getattr(seg, "user_id", "") or "").strip()
            if qq and qq != "all" and qq != self_id:
                return qq

    # 兼容原始 CQ 码兜底：遍历全部匹配，跳过机器人自身
    raw = str(getattr(event, "message_str", "") or "")
    for m in re.finditer(r"\[CQ:at,qq=(\d+)\]", raw):
        qq = m.group(1)
        if qq and qq != self_id:
            return qq

    # 兼容参数中直接传用户 ID（过滤 self_id；多参指令如赠送时仅看首位防止把数量误判为 ID）
    candidates = extra_args if extra_args is not None else get_command_args(event)
    scan = candidates[:1] if first_arg_only else candidates
    for token in scan:
        cleaned = token.lstrip("@").strip()
        if cleaned.isdigit() and len(cleaned) >= 5 and cleaned != self_id:
            return cleaned
    return None


def parse_positive_int(text: Optional[str], default: int = 1, max_val: int = 99999) -> int:
    """容错正整数解析（适用于页码等只读展示参数）。"""
    if text is None:
        return default
    s = str(text).strip()
    if not s:
        return default
    try:
        v = int(s)
    except ValueError:
        return default
    if v < 1:
        return default
    return min(v, max_val)


def parse_strict_positive_int(
    text: Optional[str], *, default: Optional[int] = 1, max_val: int = 99999
) -> Optional[int]:
    """严格正整数解析（适用于购买/出售/丢弃/赠送/服丹/炼丹等变更资产的操作）：
    未传参返回 default；传入 0、负数、非数字或超上限时返回 None 交由上层明确报错，绝不静默当 1 处理。
    """
    if text is None or not str(text).strip():
        return default
    s = str(text).strip()
    try:
        v = int(s)
    except ValueError:
        return None
    if v < 1 or v > max_val:
        return None
    return v
