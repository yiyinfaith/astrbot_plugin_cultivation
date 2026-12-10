"""双修系统：支持邀请、接受、拒绝与 6 小时双修冷却。"""

from __future__ import annotations

import time
from typing import Tuple

from ..config_manager import ConfigManager
from ..data.database import DataBase
from ..utils.common import format_duration


class DualCultivationManager:
    COOLDOWN_SECONDS = 6 * 3600

    def __init__(self, db: DataBase, config_manager: ConfigManager):
        self.db = db
        self.config_manager = config_manager

    async def send_request(self, from_id: str, target_id: str) -> Tuple[bool, str]:
        if str(from_id) == str(target_id):
            return False, "无法向自己发起双修邀请。"
        async with self.db.transaction():
            p1 = await self.db.get_player(from_id)
            p2 = await self.db.get_player(target_id)
            if not p1:
                return False, "请先发送「修仙注册」踏入仙途。"
            if not p2:
                return False, "对方尚未入道，无法双修。"

            now = int(time.time())
            last1 = await self.db.get_last_dual_time(from_id)
            if now - last1 < self.COOLDOWN_SECONDS:
                return False, f"你的双修冷却尚未结束，还需 {format_duration(self.COOLDOWN_SECONDS - (now - last1))}。"
            last2 = await self.db.get_last_dual_time(target_id)
            if now - last2 < self.COOLDOWN_SECONDS:
                return False, f"道友【{p2.user_name}】元气未复，暂不可双修。"

            await self.db.create_dual_request(from_id, p1.user_name, target_id, ttl_seconds=300)
            return (
                True,
                f"💫 已向道友【{p2.user_name}】发出双修邀请（5 分钟内有效）。\n请对方发送「修仙接受双修」或「修仙拒绝双修」。",
            )

    async def accept_request(self, target_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            req = await self.db.get_latest_dual_request(target_id)
            if not req:
                return False, "当前没有待处理的双修邀请。"
            p1 = await self.db.get_player(req["from_id"])
            p2 = await self.db.get_player(target_id)
            if not p1 or not p2:
                await self.db.delete_dual_request(req["id"])
                return False, "邀请方或你的修士档案不存在。"

            now = int(time.time())
            if now - await self.db.get_last_dual_time(p1.user_id) < self.COOLDOWN_SECONDS:
                await self.db.delete_dual_request(req["id"])
                return False, f"【{p1.user_name}】正在双修冷却中，邀请已失效。"
            if now - await self.db.get_last_dual_time(p2.user_id) < self.COOLDOWN_SECONDS:
                await self.db.delete_dual_request(req["id"])
                return False, "你正在双修冷却中，暂无法接受。"

            avg_level = (p1.level_index + p2.level_index) / 2.0
            exp_gain = int(800 + avg_level * 450)
            p1.experience += exp_gain
            p2.experience += exp_gain

            await self.db.update_player(p1)
            await self.db.update_player(p2)
            await self.db.set_last_dual_time(p1.user_id, now)
            await self.db.set_last_dual_time(p2.user_id, now)
            await self.db.delete_dual_request(req["id"])

            return (
                True,
                (
                    f"💞 【阴阳调和 · 双修圆满】\n"
                    f"【{p1.user_name}】与【{p2.user_name}】共参大道，灵气交融！\n"
                    f"双方各自获得修为 +{exp_gain:,}！"
                ),
            )

    async def reject_request(self, target_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            req = await self.db.get_latest_dual_request(target_id)
            if not req:
                return False, "当前没有待处理的双修邀请。"
            await self.db.delete_dual_request(req["id"])
            return True, f"已婉拒【{req['from_name']}】的双修邀请。"
