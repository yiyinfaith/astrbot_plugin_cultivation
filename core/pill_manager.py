"""丹药管理器：丹药背包增减、服用效果结算、临时增益汇总与破境丹校验消耗。"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player


class PillManager:
    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager

    def add_pill(self, player: Player, pill_name: str, count: int = 1) -> None:
        if count <= 0:
            return
        inv = player.get_pills_inventory()
        inv[pill_name] = inv.get(pill_name, 0) + int(count)
        player.set_pills_inventory(inv)

    def remove_pill(self, player: Player, pill_name: str, count: int = 1) -> Tuple[bool, str]:
        if count <= 0:
            return False, "数量必须大于 0。"
        inv = player.get_pills_inventory()
        cur = inv.get(pill_name, 0)
        if cur < count:
            return False, f"丹药背包中「{pill_name}」数量不足（当前 {cur}，需要 {count}）。"
        rem = cur - int(count)
        if rem <= 0:
            inv.pop(pill_name, None)
        else:
            inv[pill_name] = rem
        player.set_pills_inventory(inv)
        return True, ""

    def has_pill(self, player: Player, pill_name: str, count: int = 1) -> bool:
        return player.get_pills_inventory().get(pill_name, 0) >= count

    def prune_expired_effects(self, player: Player, now: Optional[int] = None) -> List[Dict[str, Any]]:
        ts = int(now if now is not None else time.time())
        active = [
            eff
            for eff in player.get_active_pill_effects()
            if int(eff.get("expires_at", 0)) > ts
        ]
        player.set_active_pill_effects(active)
        return active

    def get_active_multipliers(self, player: Player, now: Optional[int] = None) -> Dict[str, float]:
        active = self.prune_expired_effects(player, now)
        mults = {
            "exp": 1.0,
            "physical_damage": 1.0,
            "magic_damage": 1.0,
            "physical_defense": 1.0,
            "magic_defense": 1.0,
            "breakthrough_bonus": 0.0,
        }
        for eff in active:
            etype = eff.get("type", "")
            val = float(eff.get("value", 0))
            if etype == "exp_mult":
                mults["exp"] *= val
            elif etype in mults and etype != "breakthrough_bonus":
                mults[etype] *= val
            elif etype == "all_attack":
                mults["physical_damage"] *= val
                mults["magic_damage"] *= val
            elif etype == "all_defense":
                mults["physical_defense"] *= val
                mults["magic_defense"] *= val
            elif etype == "breakthrough_bonus":
                mults["breakthrough_bonus"] += val
        return mults

    def consume_breakthrough_pill(
        self, player: Player, pill_name: str
    ) -> Tuple[bool, str, float, float]:
        """校验并真实消耗一枚破境丹，返回 (成功, 提示, 成功率加成小数, 最大成功率上限)。"""
        pill = self.config_manager.get_pill_by_name(pill_name)
        if not pill or pill.get("subtype") != "breakthrough":
            return False, f"「{pill_name}」不是破境丹。", 0.0, 0.95

        if not self.has_pill(player, pill_name, 1):
            return False, f"你的丹药背包中没有「{pill_name}」，无法服用破境！", 0.0, 0.95

        target_lv = pill.get("target_level_index")
        if target_lv is not None and int(target_lv) != player.level_index + 1:
            need_from = self.config_manager.get_level_name(max(0, int(target_lv) - 1), player.cultivation_type)
            need_to = self.config_manager.get_level_name(int(target_lv), player.cultivation_type)
            return False, f"「{pill_name}」适用于【{need_from} → {need_to}】突破，与你当前境界不符。", 0.0, 0.95

        ok, msg = self.remove_pill(player, pill_name, 1)
        if not ok:
            return False, msg, 0.0, 0.95

        bonus = float(pill.get("breakthrough_bonus", 0.15))
        max_rate = float(pill.get("max_success_rate", 0.95))
        return True, f"已服下破境丹【{pill_name}】", bonus, max_rate

    def use_pill(self, player: Player, pill_name: str, count: int = 1) -> Tuple[bool, str]:
        pill = self.config_manager.get_pill_by_name(pill_name)
        if not pill:
            return False, f"未找到丹药「{pill_name}」。"
        if not self.has_pill(player, pill_name, count):
            have = player.get_pills_inventory().get(pill_name, 0)
            return False, f"丹药背包中「{pill_name}」不足（拥有 {have}，需要 {count}）。"

        subtype = pill.get("subtype", "")
        if subtype == "breakthrough":
            return False, f"「{pill_name}」是破境丹，请在突破时发送「修仙突破 {pill_name}」使用。"

        req_lv = int(pill.get("required_level_index", 0))
        if player.level_index < req_lv:
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            return False, f"服用「{pill_name}」需要达到【{req_name}】境界。"

        # 修为丹支持批量服用
        if subtype == "exp" or pill.get("exp_gain"):
            gain_each = int(pill.get("exp_gain", 500))
            total_gain = gain_each * count
            self.remove_pill(player, pill_name, count)
            player.experience += total_gain
            return True, f"服下【{pill_name}】x{count}，滚滚药力化作修为 +{total_gain:,}（当前修为：{player.experience:,}）。"

        # 其他功能丹每次服 1 颗更稳妥
        if count > 1:
            count = 1
        self.remove_pill(player, pill_name, 1)

        if subtype == "resurrection":
            player.has_resurrection_pill = True
            return True, f"服下【{pill_name}】，一道护魂金光萦绕丹田，可抵御一次破境陨落！"

        if subtype == "debuff_shield":
            player.has_debuff_shield = True
            return True, f"服下【{pill_name}】，神魂稳固，获得一次负面状态免疫护盾！"

        if subtype == "instant_restore":
            restore_sq = int(player.max_spiritual_qi * float(pill.get("spiritual_qi_ratio", 0.5)))
            restore_bq = int(player.max_blood_qi * float(pill.get("blood_qi_ratio", 0.5)))
            player.spiritual_qi = min(player.max_spiritual_qi, player.spiritual_qi + max(50, restore_sq))
            player.blood_qi = min(player.max_blood_qi, player.blood_qi + max(50, restore_bq))
            return True, f"服下【{pill_name}】，灵气恢复至 {player.spiritual_qi}/{player.max_spiritual_qi}，气血恢复至 {player.blood_qi}/{player.max_blood_qi}。"

        if subtype == "permanent_buff" or pill.get("permanent_gain"):
            gains = player.get_permanent_pill_gains()
            attr_map = [
                ("magic_damage", "法伤"),
                ("physical_damage", "物伤"),
                ("magic_defense", "法防"),
                ("physical_defense", "物防"),
                ("mental_power", "精神力"),
                ("lifespan", "寿命"),
            ]
            notes: List[str] = []
            for key, label in attr_map:
                val = int(pill.get(key, 0))
                if val > 0:
                    setattr(player, key, getattr(player, key) + val)
                    gains[key] = int(gains.get(key, 0)) + val
                    notes.append(f"{label}+{val}")
            if not notes:
                player.magic_damage += 15
                player.physical_damage += 15
                notes.append("攻势+15")
            player.set_permanent_pill_gains(gains)
            return True, f"服下【{pill_name}】，药力彻底融入筋骨：{'、'.join(notes)}！"

        # 临时增益丹
        duration_sec = int(pill.get("duration_minutes", pill.get("duration", 60))) * 60
        if duration_sec < 300:
            duration_sec = 3600
        active = self.prune_expired_effects(player)
        eff_type = "exp_mult"
        eff_val = float(pill.get("exp_multiplier", pill.get("multiplier", 1.3)))
        if "攻" in pill_name or "狂" in pill_name or "暴" in pill_name:
            eff_type = "all_attack"
            eff_val = max(1.15, float(pill.get("attack_multiplier", 1.25)))
        elif "防" in pill_name or "铁" in pill_name or "盾" in pill_name:
            eff_type = "all_defense"
            eff_val = max(1.15, float(pill.get("defense_multiplier", 1.25)))
        elif "破" in pill_name or "悟" in pill_name:
            eff_type = "breakthrough_bonus"
            eff_val = float(pill.get("breakthrough_bonus", 0.08))

        active.append(
            {
                "name": pill_name,
                "type": eff_type,
                "value": eff_val,
                "expires_at": int(time.time()) + duration_sec,
            }
        )
        player.set_active_pill_effects(active)
        mins = duration_sec // 60
        return True, f"服下【{pill_name}】，临时药效已激活，持续 {mins} 分钟。"
