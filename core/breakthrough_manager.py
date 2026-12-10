"""突破管理器：精准读取境界属性增量、道心连败保底与破境丹真实消耗。"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player
from .cultivation_manager import EXHAUSTED_BREAKTHROUGH_PENALTY
from .game_settings import GameSettings
from .pill_manager import PillManager


MAX_PITY_BONUS = 45          # 化神前灵草 + 失败悟道保底最高累计 +45% 成功率
MIN_PITY_BONUS = 25          # 仙境后保底上限不低于 +25%
BREAKTHROUGH_MIN_RESOURCE = 0.5   # 突破需主修资源（灵气/气血）不少于上限 50%
BREAKTHROUGH_FAIL_RESOURCE_LOSS = 0.4  # 突破失败额外损耗 40% 主修资源上限


def pity_cap(next_level_index: int) -> int:
    """悟道保底上限：化神（19）之前 45%，之后每层 -1.25%，最低 25%，避免高阶突破被保底完全抹平。"""
    lv = int(next_level_index)
    if lv <= 19:
        return MAX_PITY_BONUS
    return int(max(MIN_PITY_BONUS, MAX_PITY_BONUS - (lv - 19) * 1.25))


def level_gains(level_cfg: Dict, cultivation_type: str) -> Dict[str, int]:
    """某一境界的突破属性增量。突破时加上、跌境时按同一数值扣回，保证可逆。"""
    sq_gain = int(level_cfg.get("breakthrough_spiritual_qi_gain", 0))
    bq_gain = int(level_cfg.get("breakthrough_blood_qi_gain", 0))
    gains = {
        "lifespan": int(level_cfg.get("breakthrough_lifespan_gain", 30)),
        "mental_power": int(level_cfg.get("breakthrough_mental_power_gain", 15)),
        "physical_damage": int(level_cfg.get("breakthrough_physical_damage_gain", 0)),
        "magic_damage": int(level_cfg.get("breakthrough_magic_damage_gain", 0)),
        "physical_defense": int(level_cfg.get("breakthrough_physical_defense_gain", 0)),
        "magic_defense": int(level_cfg.get("breakthrough_magic_defense_gain", 0)),
    }
    if cultivation_type == "体修":
        gains["max_blood_qi"] = max(10, bq_gain)
        gains["max_spiritual_qi"] = max(5, sq_gain or bq_gain // 3)
    else:
        gains["max_spiritual_qi"] = max(10, sq_gain)
        gains["max_blood_qi"] = max(5, bq_gain or sq_gain // 3)
    return gains


class BreakthroughManager:
    MAX_PITY_BONUS = MAX_PITY_BONUS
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
        cap = pity_cap(player.level_index + 1)
        pity_bonus = min(cap / 100.0, max(0, player.level_up_rate) / 100.0)
        pill_mults = self.pill_manager.get_active_multipliers(player)
        temp_bonus = float(pill_mults.get("breakthrough_bonus", 0.0))
        exhausted_penalty = EXHAUSTED_BREAKTHROUGH_PENALTY if int(player.lifespan) <= 0 else 0.0
        total_rate = min(0.95, max(0.01, base_rate + pity_bonus + temp_bonus - exhausted_penalty))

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
            "pity_cap": cap,
            "temp_bonus": temp_bonus,
            "exhausted_penalty": exhausted_penalty,
            "resource_name": player.main_resource_name(),
            "resource_ratio": player.main_resource_ratio(),
            "resource_ok": player.main_resource_ratio() >= BREAKTHROUGH_MIN_RESOURCE,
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

        if not info["resource_ok"]:
            rname = info["resource_name"]
            return (
                False,
                f"{rname}不足！破境需{rname}不少于上限的 {BREAKTHROUGH_MIN_RESOURCE:.0%}"
                f"（当前 {info['resource_ratio']:.0%}）。闭关满 30 分钟出关、服用回复丹或静候自然恢复后再来。",
                False,
            )

        pill_bonus = 0.0
        pill_cap = 0.95
        pill_note = ""
        if pill_name:
            ok, msg, pill_bonus, pill_cap = self.pill_manager.consume_breakthrough_pill(
                player, pill_name
            )
            if not ok:
                return False, msg, False
            pill_note = f"{msg}（成功率 +{pill_bonus:.0%}）\n"

        base_total = info["total_rate"]
        if pill_name:
            # 破境丹封顶只约束丹药带来的增量：服丹后的成功率绝不低于不服丹
            final_rate = max(base_total, min(pill_cap, base_total + pill_bonus))
        else:
            final_rate = base_total
        final_rate = min(0.95, max(0.01, final_rate))

        levels = self.config_manager.get_level_data(player.cultivation_type)
        if random.random() <= final_rate:
            nxt = levels[player.level_index + 1]
            player.level_index += 1
            player.level_up_rate = 0
            gains = level_gains(nxt, player.cultivation_type)
            for attr, val in gains.items():
                setattr(player, attr, int(getattr(player, attr)) + val)
            player.restore_all_resources()

            return (
                True,
                (
                    f"{pill_note}⚡ 雷劫散尽，破境成功！\n"
                    f"境界跃升：【{info['current_level']}】→【{info['next_level']}】\n"
                    f"属性精进：寿元+{gains['lifespan']}｜法伤+{gains['magic_damage']} 物伤+{gains['physical_damage']}｜"
                    f"法防+{gains['magic_defense']} 物防+{gains['physical_defense']}｜神识+{gains['mental_power']}\n"
                    f"本次成功率：{final_rate:.1%}，灵气气血已全部回满！"
                ),
                False,
            )

        # 突破失败：损失 10% 当前修为与 40% 主修资源，并积累 +5% 悟道保底成功率
        exp_loss = max(50, int(player.experience * 0.10))
        player.experience = max(0, player.experience - exp_loss)
        cap = info["pity_cap"]
        player.level_up_rate = min(cap, max(player.level_up_rate, 0) + self.FAIL_PITY_STEP)
        _, res_max = player.get_main_resource()
        player.change_main_resource(-int(res_max * BREAKTHROUGH_FAIL_RESOURCE_LOSS))
        rname = info["resource_name"]

        death_prob = random.uniform(
            self.settings.breakthrough_death_min,
            self.settings.breakthrough_death_max,
        )
        try:
            protect = float(player.get_permanent_pill_gains().get("_death_protect", 1.0) or 1.0)
        except (TypeError, ValueError):
            protect = 1.0
        death_prob *= max(0.0, min(1.0, protect))
        if random.random() < death_prob:
            if player.has_resurrection_pill:
                player.has_resurrection_pill = False
                return (
                    True,
                    (
                        f"{pill_note}💥 突破【{info['next_level']}】失败并引发心魔反噬！\n"
                        f"千钧一发之际，丹田内的【回生丹】金光护主，保住了你的境界与性命！\n"
                        f"（修为折损 {exp_loss:,}，{rname}大损，悟道保底已提升至 +{player.level_up_rate}%，回生丹效果已消耗）"
                    ),
                    False,
                )
            old_lv = player.get_level(self.config_manager)
            lost_note = ""
            if player.level_index > 0:
                # 跌境：扣回当前境界突破时获得的全部属性，杜绝「跌境—再突破」刷属性
                lost = level_gains(levels[player.level_index], player.cultivation_type)
                for attr, val in lost.items():
                    floor_val = 0 if attr == "lifespan" else 1
                    setattr(player, attr, max(floor_val, int(getattr(player, attr)) - val))
                player.clamp_resources()
                player.level_index -= 1
                lost_note = (
                    f"\n道基受损：法伤-{lost['magic_damage']} 物伤-{lost['physical_damage']}｜"
                    f"法防-{lost['magic_defense']} 物防-{lost['physical_defense']}｜神识-{lost['mental_power']}｜寿元-{lost['lifespan']}"
                )
            new_lv = player.get_level(self.config_manager)
            return (
                True,
                (
                    f"{pill_note}☠️ 突破【{info['next_level']}】失败，天劫反噬伤及道基！\n"
                    f"境界跌落：【{old_lv}】→【{new_lv}】，损失修为 {exp_loss:,}（悟道保底 +{player.level_up_rate}%）。"
                    f"{lost_note}\n"
                    f"（提示：常备回生丹可免受破境反噬，破劫丹可永久降低反噬概率）"
                ),
                True,
            )

        return (
            True,
            (
                f"{pill_note}💨 突破【{info['next_level']}】失败（本次成功率 {final_rate:.1%}）。\n"
                f"灵力反震损失修为 {exp_loss:,}、{rname}大损，但对大道领悟更深——下次破境保底加成已升至 +{player.level_up_rate}%！"
            ),
            False,
        )
