"""突破管理器：计算成功率、校验消耗破境丹、执行突破与回生丹护魂。"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player
from .game_settings import GameSettings
from .pill_manager import PillManager


class BreakthroughManager:
    def __init__(
        self,
        config_manager: ConfigManager,
        settings: GameSettings,
        pill_manager: PillManager,
    ):
        self.config_manager = config_manager
        self.settings = settings
        self.pill_manager = pill_manager

    def get_breakthrough_info(self, player: Player) -> Dict:
        levels = self.config_manager.get_level_data(player.cultivation_type)
        cur_name = player.get_level(self.config_manager)
        if player.level_index + 1 >= len(levels):
            return {"maxed": True, "current_level": cur_name}

        nxt = levels[player.level_index + 1]
        req_exp = int(nxt.get("exp_needed", 0))
        base_rate = float(nxt.get("success_rate", 0.6))
        herb_bonus = min(0.30, max(0, player.level_up_rate) / 100.0)
        pill_mults = self.pill_manager.get_active_multipliers(player)
        temp_bonus = float(pill_mults.get("breakthrough_bonus", 0.0))
        total_rate = min(0.95, base_rate + herb_bonus + temp_bonus)

        # 查找背包里可用的对应破境丹
        inv = player.get_pills_inventory()
        matching_pills: List[str] = []
        for pname, cnt in inv.items():
            if cnt <= 0:
                continue
            p = self.config_manager.get_pill_by_name(pname)
            if p and p.get("subtype") == "breakthrough":
                tlv = p.get("target_level_index")
                if tlv is None or int(tlv) == player.level_index + 1:
                    matching_pills.append(f"{pname}(x{cnt}, +{int(float(p.get('breakthrough_bonus', 0.15))*100)}%)")

        return {
            "maxed": False,
            "current_level": cur_name,
            "next_level": nxt.get("level_name", "未知境界"),
            "required_exp": req_exp,
            "current_exp": player.experience,
            "can_break": player.experience >= req_exp,
            "base_rate": base_rate,
            "herb_bonus": herb_bonus,
            "temp_bonus": temp_bonus,
            "total_rate": total_rate,
            "matching_pills": matching_pills,
        }

    def attempt_breakthrough(
        self, player: Player, pill_name: Optional[str] = None
    ) -> Tuple[bool, str, bool]:
        """执行突破。返回 (操作是否有效, 结果文案, 是否触发陨落重置)。"""
        info = self.get_breakthrough_info(player)
        if info.get("maxed"):
            return False, f"你已达到【{info['current_level']}】无上巅峰，无需再破境。", False
        if not info["can_break"]:
            diff = info["required_exp"] - player.experience
            return (
                False,
                f"修为尚未圆满！突破至【{info['next_level']}】需要 {info['required_exp']:,} 修为，还差 {diff:,}。",
                False,
            )

        pill_bonus = 0.0
        max_rate = 0.95
        pill_note = ""
        if pill_name:
            ok, msg, pill_bonus, max_rate = self.pill_manager.consume_breakthrough_pill(player, pill_name)
            if not ok:
                return False, msg, False
            pill_note = f"{msg}（成功率 +{pill_bonus:.0%}）\n"

        final_rate = min(max_rate, info["total_rate"] + pill_bonus)
        # 消耗灵草积累的一次性破境加成
        player.level_up_rate = 0

        if random.random() <= final_rate:
            levels = self.config_manager.get_level_data(player.cultivation_type)
            nxt = levels[player.level_index + 1]
            player.level_index += 1
            player.lifespan += int(nxt.get("lifespan_bonus", 30))
            qi_gain = int(nxt.get("spiritual_qi_bonus", nxt.get("blood_qi_bonus", 120 + player.level_index * 45)))
            dmg_gain = int(nxt.get("damage_bonus", 15 + player.level_index * 8))
            def_gain = int(nxt.get("defense_bonus", 10 + player.level_index * 5))
            if player.cultivation_type == "灵修":
                player.max_spiritual_qi += qi_gain
                player.spiritual_qi = player.max_spiritual_qi
                player.magic_damage += dmg_gain
                player.physical_damage += max(5, dmg_gain // 2)
                player.magic_defense += def_gain
                player.physical_defense += max(4, def_gain // 2)
            else:
                player.max_blood_qi += qi_gain
                player.blood_qi = player.max_blood_qi
                player.physical_damage += dmg_gain
                player.magic_damage += max(5, dmg_gain // 2)
                player.physical_defense += def_gain
                player.magic_defense += max(4, def_gain // 2)
            player.mental_power += 15 + player.level_index * 5

            return (
                True,
                (
                    f"{pill_note}⚡ 雷劫散尽，破境成功！\n"
                    f"境界跃升：【{info['current_level']}】→【{info['next_level']}】\n"
                    f"本次成功率：{final_rate:.1%}｜寿元、灵气与战力全面暴涨！"
                ),
                False,
            )

        # 突破失败：损失 15% 当前修为，小概率触发走火入魔陨落
        exp_loss = max(50, int(player.experience * 0.15))
        player.experience = max(0, player.experience - exp_loss)
        death_prob = random.uniform(
            self.settings.breakthrough_death_min,
            self.settings.breakthrough_death_max,
        )
        if random.random() < death_prob:
            if player.has_resurrection_pill:
                player.has_resurrection_pill = False
                return (
                    True,
                    (
                        f"{pill_note}💥 突破【{info['next_level']}】失败并引发心魔反噬！\n"
                        f"千钧一发之际，丹田内的【回生丹】金光护主，保住了你的性命与境界！\n"
                        f"（修为折损 {exp_loss:,}，回生丹效果已消耗）"
                    ),
                    False,
                )
            # 轻度陨落保护：跌落一个小境界并清空多余修为（不删档，体验更友好）
            old_lv = player.get_level(self.config_manager)
            if player.level_index > 0:
                player.level_index -= 1
            new_lv = player.get_level(self.config_manager)
            return (
                True,
                (
                    f"{pill_note}☠️ 突破【{info['next_level']}】失败，天劫反噬伤及道基！\n"
                    f"境界跌落：【{old_lv}】→【{new_lv}】，损失修为 {exp_loss:,}。\n"
                    f"（提示：常备回生丹可免受破境反噬）"
                ),
                True,
            )

        return (
            True,
            (
                f"{pill_note}💨 突破【{info['next_level']}】失败（本次成功率 {final_rate:.1%}）。\n"
                f"灵力反震损失修为 {exp_loss:,}，当前修为：{player.experience:,}。"
            ),
            False,
        )
