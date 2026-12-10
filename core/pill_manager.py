"""丹药管理器：完整支持破境丹、修为丹及 utility_pills.json 全 14 类功能丹（含增量语义与副作用）。"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player


def _delta_to_mult(raw_val: Any) -> float:
    """将 utility_pills.json 中的增量倍率统一转换为总乘数：
    例如 0.5 -> 1.5x（+50%），-0.3 -> 0.7x（-30%），1.0 -> 2.0x（+100%）。
    """
    delta = float(raw_val)
    return max(0.1, round(1.0 + delta, 4))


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
        if count <= 0:
            return False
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
                mults["exp"] *= max(0.1, val)
            elif etype in ("physical_damage", "magic_damage", "physical_defense", "magic_defense"):
                mults[etype] *= max(0.1, val)
            elif etype == "all_attack":
                mults["physical_damage"] *= max(0.1, val)
                mults["magic_damage"] *= max(0.1, val)
            elif etype == "all_defense":
                mults["physical_defense"] *= max(0.1, val)
                mults["magic_defense"] *= max(0.1, val)
            elif etype == "breakthrough_bonus":
                mults["breakthrough_bonus"] += val
        return mults

    def get_cultivation_overlap_multiplier(
        self, player: Player, start_time: int, end_time: int
    ) -> float:
        """按丹药生效区间与闭关区间的真实重叠时间加权计算平均修为倍率，既防出关前 1 秒白嫖，也不浪费中途过期丹药。"""
        total_sec = max(1, int(end_time) - int(start_time))
        weighted_bonus = 0.0
        for eff in player.get_active_pill_effects():
            if eff.get("type") != "exp_mult":
                continue
            mult = max(0.1, float(eff.get("value", 1.0)))
            exp_at = int(eff.get("expires_at", 0))
            st_at = int(eff.get("started_at", exp_at - 3600))
            overlap = max(0, min(end_time, exp_at) - max(start_time, st_at))
            if overlap > 0:
                weighted_bonus += (mult - 1.0) * (overlap / total_sec)
        # 计算完成后再清理过期效果
        self.prune_expired_effects(player, end_time)
        return max(0.1, 1.0 + weighted_bonus)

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
            need_from = self.config_manager.get_level_name(
                max(0, int(target_lv) - 1), player.cultivation_type
            )
            need_to = self.config_manager.get_level_name(int(target_lv), player.cultivation_type)
            return False, f"「{pill_name}」适用于【{need_from} → {need_to}】突破，与你当前境界不符。", 0.0, 0.95

        ok, msg = self.remove_pill(player, pill_name, 1)
        if not ok:
            return False, msg, 0.0, 0.95

        bonus = float(pill.get("breakthrough_bonus", 0.15))
        max_rate = float(pill.get("max_success_rate", 0.95))
        return True, f"已服下破境丹【{pill_name}】", bonus, max_rate

    def _add_temp_effect(
        self, player: Player, pill_name: str, eff_type: str, value: float, duration_minutes: int
    ) -> None:
        now = int(time.time())
        active = self.prune_expired_effects(player, now)
        dur_sec = max(300, int(duration_minutes) * 60)
        active.append(
            {
                "name": pill_name,
                "type": eff_type,
                "value": float(value),
                "started_at": now,
                "expires_at": now + dur_sec,
            }
        )
        player.set_active_pill_effects(active)

    def _apply_stat_multipliers_from_pill(
        self, player: Player, pill: Dict[str, Any], dur_min: int
    ) -> List[str]:
        """精确读取丹药中实际定义的四项攻防增量倍率，只加有配置的项（含副作用负值）。"""
        mapping = [
            ("physical_damage_multiplier", "physical_damage", "物伤"),
            ("magic_damage_multiplier", "magic_damage", "法伤"),
            ("physical_defense_multiplier", "physical_defense", "物防"),
            ("magic_defense_multiplier", "magic_defense", "法防"),
        ]
        notes: List[str] = []
        for pkey, etype, label in mapping:
            if pkey not in pill or pill[pkey] is None:
                continue
            delta = float(pill[pkey])
            if delta == 0:
                continue
            mult = _delta_to_mult(delta)
            self._add_temp_effect(player, pill["name"], etype, mult, dur_min)
            notes.append(f"{label}{delta:+.0%}")
        return notes

    def use_pill(self, player: Player, pill_name: str, count: int = 1) -> Tuple[bool, str]:
        if count <= 0:
            return False, "服用数量必须为正整数。"
        pill = self.config_manager.get_pill_by_name(pill_name)
        if not pill:
            return False, f"未找到丹药「{pill_name}」。"
        if not self.has_pill(player, pill_name, count):
            have = player.get_pills_inventory().get(pill_name, 0)
            return False, f"丹药背包中「{pill_name}」不足（拥有 {have}，需要 {count}）。"

        subtype = str(pill.get("subtype", ""))
        if subtype == "breakthrough":
            return False, f"「{pill_name}」是破境丹，请在突破时发送「修仙突破 {pill_name}」使用。"

        req_lv = int(pill.get("required_level_index", 0))
        if player.level_index < req_lv:
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            return False, f"服用「{pill_name}」需要达到【{req_name}】境界。"

        # 1. 修为丹（支持批量）
        if subtype == "exp" or pill.get("exp_gain"):
            ok, err = self.remove_pill(player, pill_name, count)
            if not ok:
                return False, err
            gain_each = int(pill.get("exp_gain", 500))
            total_gain = gain_each * count
            player.experience += total_gain
            return True, f"服下【{pill_name}】x{count}，滚滚药力化作修为 +{total_gain:,}（当前修为：{player.experience:,}）。"

        # 其余功能丹每次服用 1 颗，严格检查扣除结果
        ok, err = self.remove_pill(player, pill_name, 1)
        if not ok:
            return False, err
        dur_min = int(pill.get("duration_minutes", pill.get("duration", 60)) or 60)

        # 2. 回生护魂丹
        if subtype == "resurrection" or pill.get("resurrects"):
            player.has_resurrection_pill = True
            return True, f"服下【{pill_name}】，一道护魂金光萦绕丹田，可抵御一次破境反噬跌境！"

        # 3. 定魂护盾丹（protection）
        if subtype in ("protection", "debuff_shield") or pill.get("blocks_next_debuff"):
            player.has_debuff_shield = True
            return True, f"服下【{pill_name}】，神魂稳固，获得一次负面丹药效果免疫护盾！"

        # 4. 瞬时恢复丹（instant_restore：-1 代表瞬回至满，(0,1] 代表比例，>1 代表固定值）
        if subtype == "instant_restore":
            sq_raw = float(pill.get("spiritual_qi_restore", 0) or 0)
            bq_raw = float(pill.get("blood_qi_restore", 0) or 0)
            sq_add = player.max_spiritual_qi if sq_raw < 0 else (int(player.max_spiritual_qi * sq_raw) if 0 < sq_raw <= 1 else int(sq_raw))
            bq_add = player.max_blood_qi if bq_raw < 0 else (int(player.max_blood_qi * bq_raw) if 0 < bq_raw <= 1 else int(bq_raw))
            if sq_add == 0 and bq_add == 0:
                sq_add = int(player.max_spiritual_qi * 0.5)
                bq_add = int(player.max_blood_qi * 0.5)
            player.spiritual_qi = min(player.max_spiritual_qi, player.spiritual_qi + sq_add)
            player.blood_qi = min(player.max_blood_qi, player.blood_qi + bq_add)
            return True, f"服下【{pill_name}】，灵气恢复至 {player.spiritual_qi}/{player.max_spiritual_qi}，气血恢复至 {player.blood_qi}/{player.max_blood_qi}。"

        # 5. 永久属性丹（permanent_attribute，精准兼容 max_spiritual_qi_gain/max_blood_qi_gain 及副作用负值）
        if subtype in ("permanent_attribute", "permanent_buff"):
            gains = player.get_permanent_pill_gains()
            attr_spec = [
                ("physical_damage_gain", "physical_damage", "物伤", 1),
                ("magic_damage_gain", "magic_damage", "法伤", 1),
                ("physical_defense_gain", "physical_defense", "物防", 1),
                ("magic_defense_gain", "magic_defense", "法防", 1),
                ("max_spiritual_qi_gain", "max_spiritual_qi", "灵气上限", 50),
                ("spiritual_qi_gain", "max_spiritual_qi", "灵气上限", 50),
                ("max_blood_qi_gain", "max_blood_qi", "气血上限", 50),
                ("blood_qi_gain", "max_blood_qi", "气血上限", 50),
                ("mental_power_gain", "mental_power", "神识", 10),
                ("lifespan_gain", "lifespan", "寿元", 10),
            ]
            notes: List[str] = []
            for pkey, attr, label, floor_val in attr_spec:
                val = int(pill.get(pkey, 0) or 0)
                if val == 0:
                    continue
                cur = int(getattr(player, attr))
                nxt = max(floor_val, cur + val)
                actual = nxt - cur
                setattr(player, attr, nxt)
                gains[attr] = int(gains.get(attr, 0)) + actual
                if attr == "max_spiritual_qi" and actual > 0:
                    player.spiritual_qi = min(player.max_spiritual_qi, player.spiritual_qi + actual)
                elif attr == "max_blood_qi" and actual > 0:
                    player.blood_qi = min(player.max_blood_qi, player.blood_qi + actual)
                notes.append(f"{label}{actual:+d}")
            if not notes:
                player.magic_damage += 10
                player.physical_damage += 10
                notes.append("攻势+10")
            player.set_permanent_pill_gains(gains)
            return True, f"服下【{pill_name}】，药力彻底融入筋骨：{'、'.join(notes)}！"

        # 6. 特殊洗髓/易筋 & 重置丹（special / reset）
        if subtype == "special":
            inc = float(pill.get("base_attribute_limit_increase", 0.1) or 0.1)
            gains = player.get_permanent_pill_gains()
            gains["_limit_bonus"] = round(float(gains.get("_limit_bonus", 0.0)) + inc, 3)
            player.set_permanent_pill_gains(gains)
            player.mental_power += 30
            return True, f"服下【{pill_name}】，经脉拓宽（潜能上限 +{inc:.0%}，神识 +30）！"

        if subtype == "reset":
            player.set_permanent_pill_gains({})
            return True, f"服下【{pill_name}】，洗去过往丹毒印记，可重新服用永久潜能丹药！"

        # 7. 恢复/续命丹（regeneration）
        if subtype == "regeneration":
            life_add = max(5, int(float(pill.get("lifespan_regen_per_minute", 1) or 1) * min(dur_min, 30)))
            player.lifespan += life_add
            player.spiritual_qi = player.max_spiritual_qi
            player.blood_qi = player.max_blood_qi
            return True, f"服下【{pill_name}】，生机勃发：寿元 +{life_add} 年，灵气与气血瞬间回满！"

        # 8. 负面丹药（debuff / breakthrough_debuff）—— 检查定魂护盾！
        if subtype in ("debuff", "breakthrough_debuff"):
            if player.has_debuff_shield:
                player.has_debuff_shield = False
                return True, f"🛡️ 你误服了负面丹药【{pill_name}】，但【定魂护盾】金光一闪将其彻底化解！（护盾已消耗）"
            if subtype == "breakthrough_debuff":
                pen = float(pill.get("breakthrough_bonus", -0.15) or -0.15)
                if pen > 0:
                    pen = -pen
                self._add_temp_effect(player, pill_name, "breakthrough_bonus", pen, dur_min)
                return True, f"💀 服下【{pill_name}】，霉运缠身：破境成功率 {pen:.0%}（持续 {dur_min} 分钟）！"
            notes = self._apply_stat_multipliers_from_pill(player, pill, dur_min)
            if not notes:
                self._add_temp_effect(player, pill_name, "all_attack", 0.8, dur_min)
                notes = ["攻势-20%"]
            return True, f"💀 服下【{pill_name}】，经脉滞涩：{'、'.join(notes)}（持续 {dur_min} 分钟）！"

        # 9. 随机狂乱丹（chaos_boost）
        if subtype == "chaos_boost":
            if random.random() < 0.55:
                self._add_temp_effect(player, pill_name, "all_attack", 1.35, dur_min)
                return True, f"🎲 服下【{pill_name}】，煞气爆发！攻势暴涨 +35%（持续 {dur_min} 分钟）！"
            if player.has_debuff_shield:
                player.has_debuff_shield = False
                return True, f"🎲 服下【{pill_name}】药力反噬，幸得【定魂护盾】护住心脉！"
            self._add_temp_effect(player, pill_name, "all_defense", 0.75, dur_min)
            return True, f"🎲 服下【{pill_name}】，药力失控！防御下降 25%（持续 {dur_min} 分钟）！"

        # 10. 修炼加速丹（cultivation_boost：cultivation_multiplier 为增量，0.5 -> 1.5x）
        if subtype == "cultivation_boost":
            delta = float(pill.get("cultivation_multiplier", 0.3) or 0.3)
            mult = _delta_to_mult(delta)
            self._add_temp_effect(player, pill_name, "exp_mult", mult, dur_min)
            return True, f"✨ 服下【{pill_name}】，闭关修炼速度变为 {mult:.2f}x（{delta:+.0%}，持续 {dur_min} 分钟）！"

        # 11. 攻防增幅丹（combat_boost / defensive_boost：按实际配置增量生效）
        if subtype in ("combat_boost", "defensive_boost"):
            notes = self._apply_stat_multipliers_from_pill(player, pill, dur_min)
            if not notes:
                fallback = "all_attack" if subtype == "combat_boost" else "all_defense"
                self._add_temp_effect(player, pill_name, fallback, 1.2, dur_min)
                notes = ["攻势+20%" if subtype == "combat_boost" else "防御+20%"]
            prefix = "⚔️" if subtype == "combat_boost" else "🛡️"
            return True, f"{prefix} 服下【{pill_name}】，药力激荡：{'、'.join(notes)}（持续 {dur_min} 分钟）！"

        # 12. 破境增益丹（breakthrough_boost，如幸运丹）
        if subtype == "breakthrough_boost":
            bonus = float(pill.get("breakthrough_bonus", 0.10) or 0.10)
            self._add_temp_effect(player, pill_name, "breakthrough_bonus", bonus, dur_min)
            return True, f"🍀 服下【{pill_name}】，气运加身：临时破境成功率 +{bonus:.0%}（持续 {dur_min} 分钟）！"

        # 兜底
        self._add_temp_effect(player, pill_name, "exp_mult", 1.2, dur_min)
        return True, f"服下【{pill_name}】，药力已生效（持续 {dur_min} 分钟）。"
