"""突破管理器：精准读取境界属性增量、道心连败保底与破境丹真实消耗。"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player
from .game_settings import GameSettings
from .pill_manager import PillManager


class BreakthroughManager:
    MAX_PITY_BONUS = 45   # 灵草 + 失败悟道保底最高累计 +45% 成功率
    FAIL_PITY_STEP = 5    # 每次突破失败积累 +5% 悟道成功率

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
        pity_bonus = min(self.MAX_PITY_BONUS / 100.0, max(0, player.level_up_rate) / 100.0)
        pill_mults = self.pill_manager.get_active_multipliers(player)
        temp_bonus = float(pill_mults.get("breakthrough_bonus", 0.0))
        total_rate = min(0.95, max(0.01, base_rate + pity_bonus + temp_bonus))

        inv = player.get_pills_inventory()
        matching_pills: List[str] = []
        for pname, cnt in inv.items():
            if cnt <= 0:
                continue
            p = self.config_manager.get_pill_by_name(pname)
            if p and p.get("subtype") == "breakthrough":
                tlv = p.get("target_level_index")
                if tlv is None or int(tlv) == player.level_index + 1:
                    matching_pills.append(
                        f"{pname}(x{cnt}, +{int(float(p.get('breakthrough_bonus', 0.15)) * 100)}%)"
                    )

        return {
            "maxed": False,
            "current_level": cur_name,
            "next_level": nxt.get("level_name", "未知境界"),
            "required_exp": req_exp,
            "current_exp": player.experience,
            "can_break": player.experience >= req_exp,
            "base_rate": base_rate,
            "herb_bonus": pity_bonus,
            "temp_bonus": temp_bonus,
            "total_rate": total_rate,
            "matching_pills": matching_pills,
        }

    def attempt_breakthrough(
        self, player: Player, pill_name: Optional[str] = None
    ) -> Tuple[bool, str, bool]:
        """执行突破。返回 (操作是否有效, 结果文案, 是否触发陨落跌境)。"""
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
            ok, msg, pill_bonus, max_rate = self.pill_manager.consume_breakthrough_pill(
                player, pill_name
            )
            if not ok:
                return False, msg, False
            pill_note = f"{msg}（成功率 +{pill_bonus:.0%}）\n"

        final_rate = min(max_rate, max(0.01, info["total_rate"] + pill_bonus))

        if random.random() <= final_rate:
            levels = self.config_manager.get_level_data(player.cultivation_type)
            nxt = levels[player.level_index + 1]
            player.level_index += 1
            player.level_up_rate = 0

            # 精准读取 level_config.json / body_level_config.json 真实属性增量字段
            lifespan_gain = int(nxt.get("breakthrough_lifespan_gain", 30))
            sq_gain = int(nxt.get("breakthrough_spiritual_qi_gain", 0))
            bq_gain = int(nxt.get("breakthrough_blood_qi_gain", 0))
            pd_gain = int(nxt.get("breakthrough_physical_damage_gain", 0))
            md_gain = int(nxt.get("breakthrough_magic_damage_gain", 0))
            pdef_gain = int(nxt.get("breakthrough_physical_defense_gain", 0))
            mdef_gain = int(nxt.get("breakthrough_magic_defense_gain", 0))
            mp_gain = int(nxt.get("breakthrough_mental_power_gain", 15))

            player.lifespan += lifespan_gain
            player.mental_power += mp_gain
            player.physical_damage += pd_gain
            player.magic_damage += md_gain
            player.physical_defense += pdef_gain
            player.magic_defense += mdef_gain

            if player.cultivation_type == "灵修":
                player.max_spiritual_qi += max(10, sq_gain)
                player.spiritual_qi = player.max_spiritual_qi
                player.max_blood_qi += max(5, bq_gain or sq_gain // 3)
                player.blood_qi = player.max_blood_qi
            else:
                player.max_blood_qi += max(10, bq_gain)
                player.blood_qi = player.max_blood_qi
                player.max_spiritual_qi += max(5, sq_gain or bq_gain // 3)
                player.spiritual_qi = player.max_spiritual_qi

            return (
                True,
                (
                    f"{pill_note}⚡ 雷劫散尽，破境成功！\n"
                    f"境界跃升：【{info['current_level']}】→【{info['next_level']}】\n"
                    f"属性精进：寿元+{lifespan_gain}｜法伤+{md_gain} 物伤+{pd_gain}｜法防+{mdef_gain} 物防+{pdef_gain}｜神识+{mp_gain}\n"
                    f"本次成功率：{final_rate:.1%}，灵气气血已全部回满！"
                ),
                False,
            )

        # 突破失败：损失 10% 当前修为，并积累 +5% 悟道保底成功率
        exp_loss = max(50, int(player.experience * 0.10))
        player.experience = max(0, player.experience - exp_loss)
        player.level_up_rate = min(self.MAX_PITY_BONUS, player.level_up_rate + self.FAIL_PITY_STEP)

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
                        f"千钧一发之际，丹田内的【回生丹】金光护主，保住了你的境界与性命！\n"
                        f"（修为折损 {exp_loss:,}，悟道保底已提升至 +{player.level_up_rate}%，回生丹效果已消耗）"
                    ),
                    False,
                )
            old_lv = player.get_level(self.config_manager)
            if player.level_index > 0:
                player.level_index -= 1
            new_lv = player.get_level(self.config_manager)
            return (
                True,
                (
                    f"{pill_note}☠️ 突破【{info['next_level']}】失败，天劫反噬伤及道基！\n"
                    f"境界跌落：【{old_lv}】→【{new_lv}】，损失修为 {exp_loss:,}（悟道保底 +{player.level_up_rate}%）。\n"
                    f"（提示：常备回生丹可免受破境反噬）"
                ),
                True,
            )

        return (
            True,
            (
                f"{pill_note}💨 突破【{info['next_level']}】失败（本次成功率 {final_rate:.1%}）。\n"
                f"灵力反震损失修为 {exp_loss:,}，但对大道领悟更深——下次破境保底加成已升至 +{player.level_up_rate}%！"
            ),
            False,
        )
