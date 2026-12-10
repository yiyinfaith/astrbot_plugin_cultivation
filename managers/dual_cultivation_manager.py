"""双修系统：支持邀请、接受、拒绝，6 小时冷却且每人每日最多 2 次。"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Optional, Tuple

from ..config_manager import ConfigManager
from ..data.database import DataBase
from ..utils.common import format_duration, today_str

if TYPE_CHECKING:
    from ..core.cultivation_manager import CultivationManager


class DualCultivationManager:
    COOLDOWN_SECONDS = 6 * 3600
    REWARD_MINUTES = 120  # 双方各按自身境界获得 120 分钟闭关修为
    DAILY_LIMIT = 2  # 每人每日最多双修 2 次（发起与接受都计入）
    COUNTER_KEY = "dual_done"

    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        cultivation_mgr: Optional["CultivationManager"] = None,
    ):
        from ..core.cultivation_manager import CultivationManager
        from ..core.game_settings import GameSettings

        self.db = db
        self.config_manager = config_manager
        self.cultivation_mgr = cultivation_mgr or CultivationManager(config_manager, GameSettings.from_config({}))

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

            day = today_str()
            if await self.db.get_daily_counter(from_id, self.COUNTER_KEY, day) >= self.DAILY_LIMIT:
                return False, f"你今日已双修 {self.DAILY_LIMIT} 次，明日再来。"
            if await self.db.get_daily_counter(target_id, self.COUNTER_KEY, day) >= self.DAILY_LIMIT:
                return False, f"道友【{p2.user_name}】今日双修次数已满，明日再约。"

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
                f"💫 已向道友【{p2.user_name}】发出双修邀请（5 分钟内有效）。\n请对方发送「修仙双修 接受」或「修仙双修 拒绝」。",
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

            day = today_str()
            if await self.db.get_daily_counter(p1.user_id, self.COUNTER_KEY, day) >= self.DAILY_LIMIT:
                await self.db.delete_dual_request(req["id"])
                return False, f"【{p1.user_name}】今日双修次数已满，邀请已失效。"
            if await self.db.get_daily_counter(p2.user_id, self.COUNTER_KEY, day) >= self.DAILY_LIMIT:
                await self.db.delete_dual_request(req["id"])
                return False, f"你今日已双修 {self.DAILY_LIMIT} 次，明日再来。"

            now = int(time.time())
            if now - await self.db.get_last_dual_time(p1.user_id) < self.COOLDOWN_SECONDS:
                await self.db.delete_dual_request(req["id"])
                return False, f"【{p1.user_name}】正在双修冷却中，邀请已失效。"
            if now - await self.db.get_last_dual_time(p2.user_id) < self.COOLDOWN_SECONDS:
                await self.db.delete_dual_request(req["id"])
                return False, "你正在双修冷却中，暂无法接受。"

            cm = self.cultivation_mgr
            gain1 = cm.exp_for_minutes(p1.level_index, self.REWARD_MINUTES, p1.cultivation_type)
            gain2 = cm.exp_for_minutes(p2.level_index, self.REWARD_MINUTES, p2.cultivation_type)
            p1.experience += gain1
            p2.experience += gain2

            await self.db.update_player(p1)
            await self.db.update_player(p2)
            await self.db.set_last_dual_time(p1.user_id, now)
            await self.db.set_last_dual_time(p2.user_id, now)
            await self.db.increment_daily_counter(p1.user_id, self.COUNTER_KEY, day)
            await self.db.increment_daily_counter(p2.user_id, self.COUNTER_KEY, day)
            await self.db.delete_dual_request(req["id"])

            return (
                True,
                (
                    f"💞 【阴阳调和 · 双修圆满】\n"
                    f"【{p1.user_name}】与【{p2.user_name}】共参大道，灵气交融！\n"
                    f"【{p1.user_name}】修为 +{gain1:,}｜【{p2.user_name}】修为 +{gain2:,}（各按自身境界折算 2 小时闭关）"
                ),
            )

    async def reject_request(self, target_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            req = await self.db.get_latest_dual_request(target_id)
            if not req:
                return False, "当前没有待处理的双修邀请。"
            await self.db.delete_dual_request(req["id"])
            return True, f"已婉拒【{req['from_name']}】的双修邀请。"
