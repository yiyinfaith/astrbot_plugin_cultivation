"""双修系统：邀请、接受、拒绝；每人每日限次（发起与接受都计入），不设冷却。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.game_settings import GameSettings
from ..data.database import DataBase
from ..utils.common import today_str

if TYPE_CHECKING:
    from ..core.cultivation_manager import CultivationManager


class DualCultivationManager:
    COUNTER_KEY = "dual_done"

    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        cultivation_mgr: Optional["CultivationManager"] = None,
        settings: Optional[GameSettings] = None,
    ):
        from ..core.cultivation_manager import CultivationManager

        self.db = db
        self.config_manager = config_manager
        self.settings = settings or GameSettings()
        self.cultivation_mgr = cultivation_mgr or CultivationManager(config_manager, self.settings)

    @property
    def daily_limit(self) -> int:
        return int(self.settings.dual_daily_limit)

    async def used_today(self, user_id: str) -> int:
        return await self.db.get_daily_counter(str(user_id), self.COUNTER_KEY, today_str())

    async def send_request(self, from_id: str, target_id: str) -> Tuple[bool, str]:
        if str(from_id) == str(target_id):
            return False, "无法向自己发起双修邀请。"
        if self.daily_limit <= 0:
            return False, "双修玩法当前未开放。"
        async with self.db.transaction():
            p1 = await self.db.get_player(from_id)
            p2 = await self.db.get_player(target_id)
            if not p1:
                return False, "请先发送「修仙注册」踏入仙途。"
            if not p2:
                return False, "对方尚未入道，无法双修。"
            if await self.used_today(from_id) >= self.daily_limit:
                return False, f"你今日已双修 {self.daily_limit} 次，明日再来。"
            if await self.used_today(target_id) >= self.daily_limit:
                return False, f"道友【{p2.user_name}】今日双修次数已满，明日再约。"

            minutes = int(self.settings.dual_request_minutes)
            await self.db.create_dual_request(from_id, p1.user_name, target_id, ttl_seconds=minutes * 60)
            return (
                True,
                f"💫 已向道友【{p2.user_name}】发出双修邀请（{minutes} 分钟内有效）。\n请对方发送「修仙双修 接受」或「修仙双修 拒绝」。",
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
            if self.daily_limit <= 0:
                await self.db.delete_dual_request(req["id"])
                return False, "双修玩法当前未开放。"

            day = today_str()
            used1 = await self.db.get_daily_counter(p1.user_id, self.COUNTER_KEY, day)
            used2 = await self.db.get_daily_counter(p2.user_id, self.COUNTER_KEY, day)
            if used1 >= self.daily_limit:
                await self.db.delete_dual_request(req["id"])
                return False, f"【{p1.user_name}】今日双修次数已满，邀请已失效。"
            if used2 >= self.daily_limit:
                await self.db.delete_dual_request(req["id"])
                return False, f"你今日已双修 {self.daily_limit} 次，明日再来。"

            cm = self.cultivation_mgr
            minutes = float(self.settings.dual_reward_minutes)
            gain1 = cm.exp_for_minutes(p1.level_index, minutes, p1.cultivation_type) if minutes > 0 else 0
            gain2 = cm.exp_for_minutes(p2.level_index, minutes, p2.cultivation_type) if minutes > 0 else 0
            p1.experience += gain1
            p2.experience += gain2

            await self.db.update_player(p1)
            await self.db.update_player(p2)
            await self.db.increment_daily_counter(p1.user_id, self.COUNTER_KEY, day)
            await self.db.increment_daily_counter(p2.user_id, self.COUNTER_KEY, day)
            await self.db.delete_dual_request(req["id"])

            hours = f"{minutes / 60:g} 小时"
            return (
                True,
                (
                    f"💞 【阴阳调和 · 双修圆满】\n"
                    f"【{p1.user_name}】与【{p2.user_name}】共参大道，灵气交融！\n"
                    f"【{p1.user_name}】修为 +{gain1:,}｜【{p2.user_name}】修为 +{gain2:,}（各按自身境界折算 {hours}闭关）\n"
                    f"今日双修：【{p1.user_name}】{used1 + 1}/{self.daily_limit}｜【{p2.user_name}】{used2 + 1}/{self.daily_limit}"
                ),
            )

    async def reject_request(self, target_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            req = await self.db.get_latest_dual_request(target_id)
            if not req:
                return False, "当前没有待处理的双修邀请。"
            await self.db.delete_dual_request(req["id"])
            return True, f"已婉拒【{req['from_name']}】的双修邀请。"
