"""PVP 切磋与决斗管理器：统一使用面板总属性与战力，无传承/Boss残留。"""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.equipment_manager import EquipmentManager
from ..core.pill_manager import PillManager
from ..data.database import DataBase
from ..models import Player
from ..utils.common import format_duration, today_str

if TYPE_CHECKING:
    from ..core.cultivation_manager import CultivationManager


class CombatManager:
    SPAR_COOLDOWN = 60
    DUEL_COOLDOWN = 300
    DAILY_DUEL_REWARD_LIMIT = 5
    DAILY_DEFEND_LOSS_LIMIT = 3     # 被挑战方每日最多被击败 3 次，之后免战
    MAX_LEVEL_GAP = 5               # 挑战方境界高出对方超过 5 个小境界时禁止决斗
    DUEL_EXP_MINUTES = 15
    DUEL_LOOT_MINUTES = 20
    WINNER_RESOURCE_COST = 0.10
    LOSER_RESOURCE_COST = 0.30

    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        equipment_manager: EquipmentManager,
        pill_manager: PillManager,
        cultivation_mgr: Optional["CultivationManager"] = None,
    ):
        self.db = db
        self.config_manager = config_manager
        self.equipment_manager = equipment_manager
        self.pill_manager = pill_manager
        self.cultivation_mgr = cultivation_mgr

    def _exp_minutes(self, player: Player, minutes: float) -> int:
        if self.cultivation_mgr is None:
            return int(120 + player.level_index * 30)
        return self.cultivation_mgr.exp_for_minutes(player.level_index, minutes, player.cultivation_type)

    def _gold_minutes(self, player: Player, minutes: float) -> int:
        if self.cultivation_mgr is None:
            return 500
        return self.cultivation_mgr.gold_for_minutes(player.level_index, minutes)

    def _build_fighter(self, player: Player, use_current: bool = False) -> Dict:
        eq = self.equipment_manager.get_equipped_items(player)
        mults = self.pill_manager.get_active_multipliers(player)
        attrs = player.get_total_attributes(eq, mults)
        if player.cultivation_type == "灵修":
            max_hp = max(120, attrs["max_spiritual_qi"] * 2 + attrs["max_blood_qi"])
            atk = max(20, attrs["magic_damage"] * 2 + attrs["physical_damage"] // 2)
            defense = max(10, attrs["magic_defense"] + attrs["physical_defense"] // 2)
        else:
            max_hp = max(150, attrs["max_blood_qi"] * 2 + attrs["max_spiritual_qi"])
            atk = max(20, attrs["physical_damage"] * 2 + attrs["magic_damage"] // 2)
            defense = max(10, attrs["physical_defense"] + attrs["magic_defense"] // 2)
        crit = min(0.45, 0.10 + attrs["mental_power"] / 2500.0)
        # 决斗按当前主修资源比例入场（最低 20%），切磋满状态
        hp = max(1, int(max_hp * max(0.2, player.main_resource_ratio()))) if use_current else max_hp
        return {
            "name": player.user_name,
            "hp": hp,
            "max_hp": max_hp,
            "atk": atk,
            "defense": defense,
            "crit": crit,
            "power": player.get_combat_power(eq, mults),
        }

    def _simulate(self, f1: Dict, f2: Dict) -> Tuple[int, List[str]]:
        hp1, hp2 = f1["hp"], f2["hp"]
        if hp1 <= 0 or hp2 <= 0:
            return (1 if hp1 >= hp2 else 2), []
        logs: List[str] = []
        for rnd in range(1, 16):
            # f1 攻击 f2
            dmg1 = self._calc_damage(f1, f2)
            hp2 = max(0, hp2 - dmg1[0])
            logs.append(f"第{rnd}回合：{f1['name']}{'暴击' if dmg1[1] else '出手'}造成 {dmg1[0]} 伤害（{f2['name']} 余血 {hp2}）")
            if hp2 <= 0:
                return 1, logs
            # f2 反击 f1
            dmg2 = self._calc_damage(f2, f1)
            hp1 = max(0, hp1 - dmg2[0])
            logs.append(f"第{rnd}回合：{f2['name']}{'暴击' if dmg2[1] else '反击'}造成 {dmg2[0]} 伤害（{f1['name']} 余血 {hp1}）")
            if hp1 <= 0:
                return 2, logs
        return (1 if hp1 / f1["max_hp"] >= hp2 / f2["max_hp"] else 2), logs

    @staticmethod
    def _calc_damage(attacker: Dict, defender: Dict) -> Tuple[int, bool]:
        raw = attacker["atk"] - defender["defense"] * 0.45
        base = max(int(attacker["atk"] * 0.2), int(raw))
        variance = random.uniform(0.9, 1.12)
        is_crit = random.random() < attacker["crit"]
        dmg = int(base * variance * (1.6 if is_crit else 1.0))
        return max(8, dmg), is_crit

    async def spar(self, user_id: str, target_id: str) -> Tuple[bool, str]:
        if str(user_id) == str(target_id):
            return False, "左右互搏可不算切磋，请 @ 一位其他道友。"
        async with self.db.transaction():
            p1 = await self.db.get_player(user_id)
            p2 = await self.db.get_player(target_id)
            if not p1:
                return False, "请先发送「修仙注册」踏入仙途。"
            if not p2:
                return False, "对方尚未入道，无法切磋。"

            now = int(time.time())
            _, last_spar = await self.db.get_combat_cooldown(user_id)
            if now - last_spar < self.SPAR_COOLDOWN:
                return False, f"切磋冷却中，还需等待 {format_duration(self.SPAR_COOLDOWN - (now - last_spar))}。"

            f1 = self._build_fighter(p1)
            f2 = self._build_fighter(p2)
            winner, logs = self._simulate(f1, f2)
            await self.db.set_combat_cooldown(user_id, spar_time=now)

            win_name = p1.user_name if winner == 1 else p2.user_name
            summary = "\n".join(logs[-6:])
            return (
                True,
                (
                    f"⚔️ 【以武会友 · 切磋】\n"
                    f"{p1.user_name}(战力 {f1['power']:,}) VS {p2.user_name}(战力 {f2['power']:,})\n"
                    f"{summary}\n"
                    f"🏆 【{win_name}】更胜一筹！（切磋点到为止，双方无损耗）"
                ),
            )

    async def duel(self, user_id: str, target_id: str) -> Tuple[bool, str]:
        if str(user_id) == str(target_id):
            return False, "无法与自己决斗，请 @ 其他道友。"
        async with self.db.transaction():
            p1 = await self.db.get_player(user_id)
            p2 = await self.db.get_player(target_id)
            if not p1:
                return False, "请先发送「修仙注册」踏入仙途。"
            if not p2:
                return False, "对方尚未入道，无法决斗。"

            now = int(time.time())
            last_duel, _ = await self.db.get_combat_cooldown(user_id)
            if now - last_duel < self.DUEL_COOLDOWN:
                return False, f"决斗冷却中，还需等待 {format_duration(self.DUEL_COOLDOWN - (now - last_duel))}。"

            if p1.level_index - p2.level_index > self.MAX_LEVEL_GAP:
                return False, f"以大欺小非君子所为！你的境界高出对方 {p1.level_index - p2.level_index} 个小境界（上限 {self.MAX_LEVEL_GAP}），请改用「修仙切磋」。"
            day = today_str()
            defend_loss = await self.db.get_daily_counter(p2.user_id, "duel_defend_loss", day)
            if defend_loss >= self.DAILY_DEFEND_LOSS_LIMIT:
                return False, f"【{p2.user_name}】今日已败阵 {defend_loss} 场，正闭门疗伤（免战），明日再来。"

            f1 = self._build_fighter(p1, use_current=True)
            f2 = self._build_fighter(p2, use_current=True)
            winner, logs = self._simulate(f1, f2)
            win_p, lose_p = (p1, p2) if winner == 1 else (p2, p1)
            if winner == 1:
                await self.db.increment_daily_counter(p2.user_id, "duel_defend_loss", day, 1)

            # 决斗战利品：按胜者统计每日最多领奖 5 次，杜绝多小号挑衅送死刷大号
            used = await self.db.get_daily_counter(win_p.user_id, "duel_reward", day)
            if used < self.DAILY_DUEL_REWARD_LIMIT:
                loot = max(0, min(int(lose_p.gold * 0.05), self._gold_minutes(lose_p, self.DUEL_LOOT_MINUTES)))
                lose_p.gold = max(0, lose_p.gold - loot)
                win_p.gold += loot
                exp_bonus = self._exp_minutes(win_p, self.DUEL_EXP_MINUTES)
                win_p.experience += exp_bonus
                await self.db.increment_daily_counter(win_p.user_id, "duel_reward", day, 1)
                reward_line = f"🏆 【{win_p.user_name}】大获全胜！夺得战利品 {loot:,} 灵石、修为 +{exp_bonus:,}（胜者今日决斗领奖 {used + 1}/{self.DAILY_DUEL_REWARD_LIMIT}）"
            else:
                reward_line = f"🏆 【{win_p.user_name}】大获全胜！（胜者今日决斗领奖次数已满 {self.DAILY_DUEL_REWARD_LIMIT} 次，本场不计战利品）"

            # 决斗损耗主修资源：胜者 -10%、败者 -30%（按上限计，不低于 0）
            win_p.change_main_resource(-int(win_p.get_main_resource()[1] * self.WINNER_RESOURCE_COST))
            lose_p.change_main_resource(-int(lose_p.get_main_resource()[1] * self.LOSER_RESOURCE_COST))

            await self.db.update_player(win_p)
            await self.db.update_player(lose_p)
            await self.db.set_combat_cooldown(user_id, duel_time=now)

            summary = "\n".join(logs[-6:])
            return (
                True,
                (
                    f"🔥 【生死擂台 · 决斗】\n"
                    f"{p1.user_name}(战力 {f1['power']:,}) VS {p2.user_name}(战力 {f2['power']:,})\n"
                    f"{summary}\n"
                    f"{reward_line}\n"
                    f"（决斗损耗：胜者{win_p.main_resource_name()} -10%、败者{lose_p.main_resource_name()} -30%）"
                ),
            )
