"""丹药管理器：破境丹、修为丹、功能丹与旧版丹药的全部效果。

设计约定：
- 修炼/战斗类增益一律限时，同名丹药再次服用只刷新持续时间，同类效果只取最强增益与最重减益，不连乘叠加。
- 永久属性丹有服用上限，逐颗递减（100%/80%/60%/40%/20%），换血丹可洗去已得属性并重置次数。
- 寿元消耗类丹药按「每分钟消耗 × 持续分钟」一次性扣除，寿元不足时拒绝服用。
"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player

DOSE_DECAY = (1.0, 0.8, 0.6, 0.4, 0.2)
DEFAULT_MAX_DOSES = 5
LEGACY_BREAKTHROUGH_MINUTES = 120

STAT_MULT_KEYS = (
    ("physical_damage_multiplier", "physical_damage", "物伤"),
    ("magic_damage_multiplier", "magic_damage", "法伤"),
    ("physical_defense_multiplier", "physical_defense", "物防"),
    ("magic_defense_multiplier", "magic_defense", "法防"),
)

PERMANENT_KEYS = (
    ("physical_damage_gain", "physical_damage", "物伤"),
    ("magic_damage_gain", "magic_damage", "法伤"),
    ("physical_defense_gain", "physical_defense", "物防"),
    ("magic_defense_gain", "magic_defense", "法防"),
    ("max_spiritual_qi_gain", "max_spiritual_qi", "灵气上限"),
    ("spiritual_qi_gain", "max_spiritual_qi", "灵气上限"),
    ("max_blood_qi_gain", "max_blood_qi", "气血上限"),
    ("blood_qi_gain", "max_blood_qi", "气血上限"),
    ("mental_power_gain", "mental_power", "神识"),
)

ATTR_FLOOR = {
    "physical_damage": 1,
    "magic_damage": 1,
    "physical_defense": 1,
    "magic_defense": 1,
    "max_spiritual_qi": 10,
    "max_blood_qi": 10,
    "mental_power": 1,
}

# 效果类型 -> 影响的倍率键
EFFECT_TARGETS = {
    "exp_mult": ("exp",),
    "physical_damage": ("physical_damage",),
    "magic_damage": ("magic_damage",),
    "physical_defense": ("physical_defense",),
    "magic_defense": ("magic_defense",),
    "all_attack": ("physical_damage", "magic_damage"),
    "all_defense": ("physical_defense", "magic_defense"),
}

DEBUFF_SUBTYPES = ("debuff", "breakthrough_debuff")


def _delta_to_mult(raw_val: Any) -> float:
    """增量倍率转总乘数：0.5 -> 1.5x，-0.3 -> 0.7x。"""
    return max(0.1, round(1.0 + float(raw_val), 4))


def _fmt_pct(v: float) -> str:
    return f"{v:+.0%}"


def _pill_duration(pill: Dict[str, Any]) -> int:
    return int(pill.get("duration_minutes", pill.get("duration", 60)) or 60)


def _strongest(values: List[float], neutral: float) -> float:
    """同类效果：最强增益 × 最重减益（乘数）或 最强增益 + 最重减益（加数）。"""
    ups = [v for v in values if v > neutral]
    downs = [v for v in values if v < neutral]
    up = max(ups) if ups else neutral
    down = min(downs) if downs else neutral
    if neutral == 1.0:
        return max(0.1, up * down)
    return up + down


class PillManager:
    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager

    # ------------------------------------------------------------------ 背包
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

    # ------------------------------------------------------------------ 临时效果
    def prune_expired_effects(self, player: Player, now: Optional[int] = None) -> List[Dict[str, Any]]:
        ts = int(now if now is not None else time.time())
        active = [eff for eff in player.get_active_pill_effects() if int(eff.get("expires_at", 0)) > ts]
        player.set_active_pill_effects(active)
        return active

    @staticmethod
    def _collect(effects: List[Dict[str, Any]]) -> Dict[str, List[float]]:
        buckets: Dict[str, List[float]] = {}
        for eff in effects:
            etype = eff.get("type", "")
            val = float(eff.get("value", 0))
            if etype == "breakthrough_bonus":
                buckets.setdefault("breakthrough_bonus", []).append(val)
                continue
            for key in EFFECT_TARGETS.get(etype, ()):
                buckets.setdefault(key, []).append(val)
        return buckets

    def get_active_multipliers(self, player: Player, now: Optional[int] = None) -> Dict[str, float]:
        active = self.prune_expired_effects(player, now)
        buckets = self._collect(active)
        mults = {
            "exp": 1.0,
            "physical_damage": 1.0,
            "magic_damage": 1.0,
            "physical_defense": 1.0,
            "magic_defense": 1.0,
            "breakthrough_bonus": 0.0,
        }
        for key in mults:
            vals = buckets.get(key)
            if vals:
                mults[key] = _strongest(vals, 0.0 if key == "breakthrough_bonus" else 1.0)
        return mults

    def get_cultivation_overlap_multiplier(self, player: Player, start_time: int, end_time: int) -> float:
        """按丹药生效区间与闭关区间分段计算平均修为倍率：同类只取最强，不重叠部分不计。"""
        start_time, end_time = int(start_time), int(end_time)
        total_sec = max(1, end_time - start_time)
        effs = []
        for eff in player.get_active_pill_effects():
            if eff.get("type") != "exp_mult":
                continue
            exp_at = int(eff.get("expires_at", 0))
            st_at = int(eff.get("started_at", exp_at - 3600))
            lo, hi = max(start_time, st_at), min(end_time, exp_at)
            if hi > lo:
                effs.append((lo, hi, max(0.1, float(eff.get("value", 1.0)))))
        weighted = 0.0
        if effs:
            points = sorted({start_time, end_time, *[e[0] for e in effs], *[e[1] for e in effs]})
            for a, b in zip(points, points[1:]):
                if b <= a:
                    continue
                mid = (a + b) / 2.0
                vals = [v for lo, hi, v in effs if lo <= mid < hi]
                if vals:
                    weighted += (_strongest(vals, 1.0) - 1.0) * (b - a)
        self.prune_expired_effects(player, end_time)
        return max(0.1, 1.0 + weighted / total_sec)

    def _add_temp_effect(
        self, player: Player, pill_name: str, eff_type: str, value: float, duration_minutes: int
    ) -> bool:
        """添加限时效果；同名同类效果只刷新持续时间，返回是否为刷新。"""
        now = int(time.time())
        active = self.prune_expired_effects(player, now)
        dur_sec = max(60, int(duration_minutes) * 60)
        for eff in active:
            if eff.get("name") == pill_name and eff.get("type") == eff_type:
                eff["value"] = float(value)
                eff["started_at"] = min(int(eff.get("started_at", now)), now)
                eff["expires_at"] = now + dur_sec
                player.set_active_pill_effects(active)
                return True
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
        return False

    def _apply_stat_multipliers(self, player: Player, pill: Dict[str, Any], dur_min: int) -> List[str]:
        notes: List[str] = []
        for pkey, etype, label in STAT_MULT_KEYS:
            delta = float(pill.get(pkey) or 0)
            if delta == 0:
                continue
            self._add_temp_effect(player, pill["name"], etype, _delta_to_mult(delta), dur_min)
            notes.append(f"{label}{_fmt_pct(delta)}")
        return notes

    # ------------------------------------------------------------------ 破境丹
    def consume_breakthrough_pill(self, player: Player, pill_name: str) -> Tuple[bool, str, float, float]:
        """校验并真实消耗一枚破境丹，返回 (成功, 提示, 成功率加成, 丹药封顶)。"""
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

    # ------------------------------------------------------------------ 服用次数
    @staticmethod
    def _dose_book(gains: Dict[str, Any], key: str) -> Dict[str, int]:
        book = gains.get(key)
        return dict(book) if isinstance(book, dict) else {}

    @staticmethod
    def max_doses_of(pill: Dict[str, Any]) -> Optional[int]:
        """永久类丹药的服用上限；只加寿元的续命丹不限次数。"""
        if pill.get("max_doses") is not None:
            return max(1, int(pill["max_doses"]))
        subtype = pill.get("subtype", "")
        if subtype in ("special", "death_protection"):
            return 1
        if subtype in ("permanent_attribute", "permanent_buff"):
            if any(int(pill.get(k) or 0) for k, _, _ in PERMANENT_KEYS):
                return DEFAULT_MAX_DOSES
            return None
        return None

    @staticmethod
    def dose_factor(taken: int) -> float:
        if taken < len(DOSE_DECAY):
            return DOSE_DECAY[taken]
        return DOSE_DECAY[-1]

    def doses_taken(self, player: Player, pill_name: str) -> int:
        gains = player.get_permanent_pill_gains()
        pill = self.config_manager.get_pill_by_name(pill_name) or {}
        key = "_special_doses" if pill.get("subtype") in ("special", "death_protection") else "_doses"
        return int(self._dose_book(gains, key).get(pill_name, 0))

    def _apply_permanent(
        self, player: Player, gains: Dict[str, Any], deltas: List[Tuple[str, str, int]], factor: float
    ) -> List[str]:
        """按递减系数施加永久属性：增益乘系数，副作用（负值）全额生效。"""
        notes: List[str] = []
        for attr, label, raw in deltas:
            if raw == 0:
                continue
            val = int(round(raw * factor)) if raw > 0 else int(raw)
            if raw > 0:
                val = max(1, val)
            cur = int(getattr(player, attr))
            nxt = max(ATTR_FLOOR.get(attr, 0), cur + val)
            actual = nxt - cur
            if actual == 0:
                continue
            setattr(player, attr, nxt)
            gains[attr] = int(gains.get(attr, 0)) + actual
            if attr == "max_spiritual_qi" and actual > 0:
                player.spiritual_qi = min(player.max_spiritual_qi, player.spiritual_qi + actual)
            elif attr == "max_blood_qi" and actual > 0:
                player.blood_qi = min(player.max_blood_qi, player.blood_qi + actual)
            notes.append(f"{label}{actual:+,}")
        player.clamp_resources()
        return notes

    # ------------------------------------------------------------------ 服用入口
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
        if subtype in DEBUFF_SUBTYPES:
            return False, f"「{pill_name}」是害人的毒丹，自己服用毫无益处。请发送「修仙施毒 @道友 {pill_name}」对他人使用。"

        req_lv = int(pill.get("required_level_index", 0))
        if player.level_index < req_lv:
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            return False, f"服用「{pill_name}」需要达到【{req_name}】境界。"

        # 修为丹：批量服用
        if subtype == "exp" or (pill.get("exp_gain") and pill.get("pill_category") != "legacy"):
            ok, err = self.remove_pill(player, pill_name, count)
            if not ok:
                return False, err
            total_gain = int(pill.get("exp_gain", 500)) * count
            player.experience += total_gain
            return True, f"服下【{pill_name}】x{count}，滚滚药力化作修为 +{total_gain:,}（当前修为：{player.experience:,}）。"

        batchable = pill.get("pill_category") == "legacy" or subtype in (
            "instant_restore",
            "permanent_attribute",
            "permanent_buff",
            "regeneration",
        )
        if count > 1 and not batchable:
            return False, f"「{pill_name}」药效同名不叠加，每次只能服用 1 颗（再次服用会刷新持续时间）。"

        msgs: List[str] = []
        used = 0
        for _ in range(min(count, 99)):
            ok, msg = self._use_one(player, pill)
            if not ok:
                if used == 0:
                    return False, msg
                msgs.append(f"（第 {used + 1} 颗未能服用：{msg}）")
                break
            used += 1
            msgs.append(msg)
        if len(msgs) > 3:
            msgs = [msgs[0], f"……共服下 {used} 颗……", msgs[-1]]
        return True, "\n".join(msgs)

    def _use_one(self, player: Player, pill: Dict[str, Any]) -> Tuple[bool, str]:
        pill_name = pill["name"]
        subtype = str(pill.get("subtype", ""))
        dur_min = _pill_duration(pill)

        if pill.get("pill_category") == "legacy" or isinstance(pill.get("effect"), dict):
            return self._use_legacy(player, pill)

        # 前置校验（不消耗丹药）
        life_cost = int(float(pill.get("lifespan_cost_per_minute") or 0) * dur_min)
        if life_cost > 0 and int(player.lifespan) <= life_cost:
            return False, f"「{pill_name}」需燃烧寿元 {life_cost:,} 年，你的寿元仅剩 {player.lifespan:,} 年，强行服用必将身死道消！"
        if subtype == "resurrection" and player.has_resurrection_pill:
            return False, "丹田内已有护魂金光，回生之力无法叠加，待消耗后再服用。"
        if subtype in ("protection", "debuff_shield") and player.has_debuff_shield:
            return False, "定魂护盾仍在，无法叠加，待抵挡一次毒丹后再服用。"

        gains = player.get_permanent_pill_gains()
        max_doses = self.max_doses_of(pill)
        dose_key = "_special_doses" if subtype in ("special", "death_protection") else "_doses"
        book = self._dose_book(gains, dose_key)
        taken = int(book.get(pill_name, 0))
        if max_doses is not None and taken >= max_doses:
            hint = "" if dose_key == "_special_doses" else "，服用换血丹可洗去丹毒、重置次数"
            return False, f"「{pill_name}」已服用 {taken}/{max_doses} 颗，丹毒积身、药力不再生效{hint}。"

        ok, err = self.remove_pill(player, pill_name, 1)
        if not ok:
            return False, err
        if life_cost > 0:
            player.lifespan = max(0, int(player.lifespan) - life_cost)
        cost_note = f"（燃烧寿元 {life_cost:,} 年，剩余 {player.lifespan:,} 年）" if life_cost > 0 else ""

        if subtype == "resurrection" or pill.get("resurrects"):
            player.has_resurrection_pill = True
            life_add = int(pill.get("lifespan_gain") or 0)
            extra = ""
            if life_add > 0:
                player.lifespan += life_add
                extra = f"，寿元 +{life_add:,} 年"
            return True, f"服下【{pill_name}】，一道护魂金光萦绕丹田，可抵御一次破境反噬跌境{extra}！"

        if subtype in ("protection", "debuff_shield") or pill.get("blocks_next_debuff"):
            player.has_debuff_shield = True
            return True, f"服下【{pill_name}】，神魂稳固，可抵挡下一次他人施放的毒丹！"

        if subtype == "instant_restore":
            notes = []
            for raw_key, cur_attr, max_attr, label in (
                ("spiritual_qi_restore", "spiritual_qi", "max_spiritual_qi", "灵气"),
                ("blood_qi_restore", "blood_qi", "max_blood_qi", "气血"),
            ):
                raw = float(pill.get(raw_key) or 0)
                if raw == 0:
                    continue
                mx = int(getattr(player, max_attr))
                add = mx if raw < 0 else (int(mx * raw) if raw <= 1 else int(raw))
                setattr(player, cur_attr, min(mx, int(getattr(player, cur_attr)) + add))
                notes.append(f"{label} {int(getattr(player, cur_attr)):,}/{mx:,}")
            if not notes:
                player.change_main_resource(int(player.get_main_resource()[1] * 0.5))
                cur, mx = player.get_main_resource()
                notes.append(f"{player.main_resource_name()} {cur:,}/{mx:,}")
            return True, f"服下【{pill_name}】，{'、'.join(notes)}。"

        if subtype in ("permanent_attribute", "permanent_buff"):
            factor = self.dose_factor(taken) if max_doses is not None else 1.0
            deltas = [(attr, label, int(pill.get(k) or 0)) for k, attr, label in PERMANENT_KEYS]
            notes = self._apply_permanent(player, gains, deltas, factor)
            life = int(pill.get("lifespan_gain") or 0)
            if life:
                player.lifespan = max(0, int(player.lifespan) + life)
                notes.append(f"寿元{life:+,}")
            side = ""
            cm = float(pill.get("cultivation_multiplier") or 0)
            if cm:
                self._add_temp_effect(player, pill_name, "exp_mult", _delta_to_mult(cm), dur_min)
                side = f"\n⚠️ 药毒未散：修炼速度{_fmt_pct(cm)}（持续 {dur_min} 分钟）"
            if max_doses is not None:
                book[pill_name] = taken + 1
                gains["_doses"] = book
            player.set_permanent_pill_gains(gains)
            dose_note = (
                f"（第 {taken + 1}/{max_doses} 颗，药效 {factor:.0%}）" if max_doses is not None else ""
            )
            return True, f"服下【{pill_name}】，药力融入筋骨：{'、'.join(notes) or '无变化'}{dose_note}{side}"

        if subtype == "special":
            inc = float(pill.get("base_attribute_limit_increase", 0.05) or 0.05)
            gains["_limit_bonus"] = round(float(gains.get("_limit_bonus", 0.0) or 0.0) + inc, 4)
            book[pill_name] = taken + 1
            gains["_special_doses"] = book
            player.set_permanent_pill_gains(gains)
            return True, f"服下【{pill_name}】，洗筋伐髓、潜能拓宽：全面板属性 +{inc:.0%}（累计 +{gains['_limit_bonus']:.0%}，飞升后保留）！"

        if subtype == "death_protection":
            mult = float(pill.get("death_protection_multiplier", 0.5) or 0.5)
            gains["_death_protect"] = round(float(gains.get("_death_protect", 1.0) or 1.0) * mult, 4)
            book[pill_name] = taken + 1
            gains["_special_doses"] = book
            player.set_permanent_pill_gains(gains)
            return True, f"服下【{pill_name}】，道基坚如磐石：突破失败的跌境概率永久降至原来的 {gains['_death_protect']:.0%}（飞升后保留）！"

        if subtype == "reset":
            removed: List[str] = []
            for attr, label in (
                ("physical_damage", "物伤"),
                ("magic_damage", "法伤"),
                ("physical_defense", "物防"),
                ("magic_defense", "法防"),
                ("max_spiritual_qi", "灵气上限"),
                ("max_blood_qi", "气血上限"),
                ("mental_power", "神识"),
            ):
                val = int(gains.pop(attr, 0) or 0)
                if val == 0:
                    continue
                cur = int(getattr(player, attr))
                setattr(player, attr, max(ATTR_FLOOR.get(attr, 1), cur - val))
                removed.append(f"{label}{-val:+,}")
            gains.pop("_doses", None)
            gains.pop("lifespan", None)
            player.clamp_resources()
            player.set_permanent_pill_gains(gains)
            detail = "、".join(removed) if removed else "此前未服用过永久丹药"
            return True, f"服下【{pill_name}】，洗去周身丹毒：{detail}。所有永久属性丹的服用次数已重置，可重新规划丹道！"

        if subtype == "regeneration":
            notes = []
            life_rate = float(pill.get("lifespan_regen_per_minute") or 0)
            if life_rate > 0:
                life_add = int(life_rate * dur_min)
                player.lifespan += life_add
                notes.append(f"寿元 +{life_add:,} 年")
            for key, cur_attr, max_attr, label in (
                ("spiritual_qi_regen_per_minute", "spiritual_qi", "max_spiritual_qi", "灵气"),
                ("blood_qi_regen_per_minute", "blood_qi", "max_blood_qi", "气血"),
            ):
                rate = float(pill.get(key) or 0)
                if rate <= 0:
                    continue
                mx = int(getattr(player, max_attr))
                setattr(player, cur_attr, min(mx, int(getattr(player, cur_attr)) + int(rate * dur_min)))
                notes.append(f"{label} {int(getattr(player, cur_attr)):,}/{mx:,}")
            return True, f"服下【{pill_name}】，生机勃发：{'、'.join(notes) or '气血调和'}。"

        if subtype == "chaos_boost":
            if random.random() < 0.55:
                self._add_temp_effect(player, pill_name, "all_attack", 1.35, dur_min)
                return True, f"🎲 服下【{pill_name}】，煞气爆发！攻势 +35%（持续 {dur_min} 分钟）！"
            self._add_temp_effect(player, pill_name, "all_defense", 0.75, dur_min)
            return True, f"🎲 服下【{pill_name}】，药力失控！防御 -25%（持续 {dur_min} 分钟）！"

        if subtype == "cultivation_boost":
            delta = float(pill.get("cultivation_multiplier", 0.3) or 0.3)
            refreshed = self._add_temp_effect(player, pill_name, "exp_mult", _delta_to_mult(delta), dur_min)
            side = self._apply_stat_multipliers(player, pill, dur_min)
            side_note = f"\n⚠️ 副作用：{'、'.join(side)}（同时长）" if side else ""
            ref_note = "（同名药效已刷新时长，不叠加）" if refreshed else ""
            return True, f"✨ 服下【{pill_name}】，闭关修炼速度 {_fmt_pct(delta)}，持续 {dur_min} 分钟{ref_note}{cost_note}{side_note}"

        if subtype in ("combat_boost", "defensive_boost"):
            notes = self._apply_stat_multipliers(player, pill, dur_min)
            if not notes:
                fallback = "all_attack" if subtype == "combat_boost" else "all_defense"
                self._add_temp_effect(player, pill_name, fallback, 1.2, dur_min)
                notes = ["攻势+20%" if subtype == "combat_boost" else "防御+20%"]
            prefix = "⚔️" if subtype == "combat_boost" else "🛡️"
            return True, f"{prefix} 服下【{pill_name}】：{'、'.join(notes)}（持续 {dur_min} 分钟，同名不叠加）{cost_note}"

        if subtype == "breakthrough_boost":
            bonus = float(pill.get("breakthrough_bonus", 0.10) or 0.10)
            self._add_temp_effect(player, pill_name, "breakthrough_bonus", bonus, dur_min)
            return True, f"🍀 服下【{pill_name}】，气运加身：破境成功率 +{bonus:.0%}（持续 {dur_min} 分钟，同类只取最高）！"

        # 未知类型：给出最温和的限时增益
        self._add_temp_effect(player, pill_name, "exp_mult", 1.1, dur_min)
        return True, f"服下【{pill_name}】，修炼速度 +10%（持续 {dur_min} 分钟）。"

    # ------------------------------------------------------------------ 旧版丹药（items.json effect 字段）
    def _use_legacy(self, player: Player, pill: Dict[str, Any]) -> Tuple[bool, str]:
        pill_name = pill["name"]
        eff = pill.get("effect") or {}
        gold_cost = -int(eff.get("add_gold", 0) or 0)
        if gold_cost > 0 and player.gold < gold_cost:
            return False, f"「{pill_name}」需以 {gold_cost:,} 灵石为药引，你的灵石不足。"

        gains = player.get_permanent_pill_gains()
        max_doses = int(pill.get("max_doses") or DEFAULT_MAX_DOSES)
        book = self._dose_book(gains, "_doses")
        taken = int(book.get(pill_name, 0))
        _, main_max = player.main_resource_fields()
        perm_deltas: List[Tuple[str, str, int]] = []
        atk = int(eff.get("add_attack", 0) or 0)
        dfn = int(eff.get("add_defense", 0) or 0)
        perm_deltas += [("physical_damage", "物伤", atk), ("magic_damage", "法伤", atk)]
        perm_deltas += [("physical_defense", "物防", dfn), ("magic_defense", "法防", dfn)]
        perm_deltas.append((main_max, f"{player.main_resource_name()}上限", int(eff.get("add_max_hp", 0) or 0)))
        perm_deltas.append(("max_spiritual_qi", "灵气上限", int(eff.get("add_spiritual_power", 0) or 0)))
        perm_deltas.append(("mental_power", "神识", int(eff.get("add_mental_power", 0) or 0)))
        has_perm = any(v for _, _, v in perm_deltas)
        exp = int(eff.get("add_experience", 0) or 0)
        hp = int(eff.get("add_hp", 0) or 0)
        bt = float(eff.get("add_breakthrough_bonus", 0) or 0)
        perm_exhausted = has_perm and taken >= max_doses
        if perm_exhausted and not (exp > 0 or hp > 0):
            return False, f"「{pill_name}」已服用 {taken}/{max_doses} 颗，丹毒积身、药力不再生效，服用换血丹可重置。"

        ok, err = self.remove_pill(player, pill_name, 1)
        if not ok:
            return False, err

        notes: List[str] = []
        if exp:
            player.experience = max(0, player.experience + exp)
            notes.append(f"修为{exp:+,}")
        if has_perm and not perm_exhausted:
            factor = self.dose_factor(taken)
            notes += self._apply_permanent(player, gains, perm_deltas, factor)
            book[pill_name] = taken + 1
            gains["_doses"] = book
            player.set_permanent_pill_gains(gains)
        if hp:
            actual = player.change_main_resource(hp)
            notes.append(f"{player.main_resource_name()}{actual:+,}")
        if bt:
            self._add_temp_effect(player, pill_name, "breakthrough_bonus", bt, LEGACY_BREAKTHROUGH_MINUTES)
            notes.append(f"破境成功率{bt:+.0%}（{LEGACY_BREAKTHROUGH_MINUTES} 分钟）")
        if gold_cost > 0:
            player.gold -= gold_cost
            notes.append(f"耗费灵石 {gold_cost:,}")
        tail = ""
        if has_perm:
            tail = (
                f"（永久药力第 {taken + 1}/{max_doses} 颗，药效 {self.dose_factor(taken):.0%}）"
                if not perm_exhausted
                else f"（永久药力已达上限 {max_doses} 颗，仅吸收即时药效）"
            )
        return True, f"服下【{pill_name}】：{'、'.join(notes) or '药力平平'}{tail}"

    # ------------------------------------------------------------------ 施毒
    def apply_debuff(self, target: Player, pill: Dict[str, Any]) -> Tuple[bool, str]:
        """对目标施加毒丹效果，返回 (是否命中, 文案)。定魂护盾会抵挡并消耗。"""
        pill_name = pill["name"]
        dur_min = _pill_duration(pill)
        if target.has_debuff_shield:
            target.has_debuff_shield = False
            return False, f"🛡️【{target.user_name}】身上的定魂护盾金光一闪，将【{pill_name}】的毒性化解于无形！（护盾已消耗）"
        if pill.get("subtype") == "breakthrough_debuff":
            pen = -abs(float(pill.get("breakthrough_bonus", -0.15) or -0.15))
            self._add_temp_effect(target, pill_name, "breakthrough_bonus", pen, dur_min)
            return True, f"💀【{target.user_name}】霉运缠身：破境成功率 {pen:.0%}（持续 {dur_min} 分钟）！"
        notes = self._apply_stat_multipliers(target, pill, dur_min)
        if not notes:
            self._add_temp_effect(target, pill_name, "all_attack", 0.8, dur_min)
            notes = ["攻势-20%"]
        return True, f"💀【{target.user_name}】经脉滞涩：{'、'.join(notes)}（持续 {dur_min} 分钟）！"

    # ------------------------------------------------------------------ 文案
    def describe_pill(self, pill: Dict[str, Any]) -> str:
        """根据真实生效字段生成丹药效果说明（丹药信息与配置描述共用）。"""
        subtype = str(pill.get("subtype", ""))
        dur = _pill_duration(pill)
        parts: List[str] = []

        if pill.get("pill_category") == "legacy" or isinstance(pill.get("effect"), dict):
            eff = pill.get("effect") or {}
            if eff.get("add_experience"):
                parts.append(f"修为 {int(eff['add_experience']):+,}")
            if eff.get("add_hp"):
                parts.append(f"主修灵气/气血 {int(eff['add_hp']):+,}")
            perm = []
            if eff.get("add_attack"):
                perm.append(f"双攻 {int(eff['add_attack']):+,}")
            if eff.get("add_defense"):
                perm.append(f"双防 {int(eff['add_defense']):+,}")
            if eff.get("add_max_hp"):
                perm.append(f"主修上限 {int(eff['add_max_hp']):+,}")
            if eff.get("add_spiritual_power"):
                perm.append(f"灵气上限 {int(eff['add_spiritual_power']):+,}")
            if eff.get("add_mental_power"):
                perm.append(f"神识 {int(eff['add_mental_power']):+,}")
            if perm:
                parts.append(f"永久 {'、'.join(perm)}（限 {int(pill.get('max_doses') or DEFAULT_MAX_DOSES)} 颗，逐颗递减）")
            if eff.get("add_breakthrough_bonus"):
                parts.append(f"破境成功率 {float(eff['add_breakthrough_bonus']):+.0%}（{LEGACY_BREAKTHROUGH_MINUTES} 分钟）")
            if eff.get("add_gold"):
                parts.append(f"需灵石药引 {-int(eff['add_gold']):,}")
            return "；".join(parts) or "药力平平"

        if subtype == "breakthrough":
            cap = float(pill.get("max_success_rate", 0.95))
            return f"突破时服用：成功率 +{float(pill.get('breakthrough_bonus', 0.15)):.0%}（丹药加成后最高 {cap:.0%}，不会低于不服丹）"
        if subtype == "exp" or pill.get("exp_gain"):
            return f"服用后修为 +{int(pill.get('exp_gain', 0)):,}，可批量服用"
        if subtype in DEBUFF_SUBTYPES:
            if subtype == "breakthrough_debuff":
                body = f"破境成功率 {-abs(float(pill.get('breakthrough_bonus', 0.15))):.0%}"
            else:
                body = "、".join(
                    f"{label}{_fmt_pct(float(pill[k]))}" for k, _, label in STAT_MULT_KEYS if pill.get(k)
                ) or "攻势-20%"
            return f"毒丹，用「修仙施毒」对他人使用：{body}，持续 {dur} 分钟；定魂丹可抵挡"
        if subtype == "resurrection":
            life = int(pill.get("lifespan_gain") or 0)
            return "护魂：抵挡一次破境失败的跌境" + (f"，并增加寿元 {life:,} 年" if life else "") + "；不可叠加"
        if subtype in ("protection", "debuff_shield"):
            return "定魂护盾：抵挡下一次他人施放的毒丹；不可叠加"
        if subtype == "instant_restore":
            for key, label in (("spiritual_qi_restore", "灵气"), ("blood_qi_restore", "气血")):
                raw = float(pill.get(key) or 0)
                if raw < 0:
                    parts.append(f"{label}瞬间回满")
                elif 0 < raw <= 1:
                    parts.append(f"恢复 {raw:.0%} {label}")
                elif raw > 1:
                    parts.append(f"恢复 {int(raw):,} {label}")
            return "、".join(parts) or "恢复 50% 主修资源"
        if subtype in ("permanent_attribute", "permanent_buff"):
            for k, _, label in PERMANENT_KEYS:
                v = int(pill.get(k) or 0)
                if v:
                    parts.append(f"{label} {v:+,}")
            body = "永久 " + "、".join(parts) if parts else ""
            life = int(pill.get("lifespan_gain") or 0)
            if life:
                body = (body + "；" if body else "") + f"寿元 {life:+,} 年"
            md = self.max_doses_of(pill)
            if md is not None:
                body += f"（限 {md} 颗，药效逐颗递减 100/80/60/40/20%）"
            cm = float(pill.get("cultivation_multiplier") or 0)
            if cm:
                body += f"；副作用：修炼速度 {_fmt_pct(cm)}，持续 {dur} 分钟"
            return body or "药力平平"
        if subtype == "special":
            return f"潜能 +{float(pill.get('base_attribute_limit_increase', 0.05)):.0%}（全面板属性按比例提升，限 {self.max_doses_of(pill)} 颗，飞升保留）"
        if subtype == "death_protection":
            return f"突破失败的跌境概率永久 ×{float(pill.get('death_protection_multiplier', 0.5)):.0%}（限 {self.max_doses_of(pill)} 颗，飞升保留）"
        if subtype == "reset":
            return "洗去所有永久属性丹带来的属性并重置服用次数（寿元不退）"
        if subtype == "regeneration":
            life = float(pill.get("lifespan_regen_per_minute") or 0)
            if life:
                parts.append(f"寿元 +{int(life * dur):,} 年")
            sq = float(pill.get("spiritual_qi_regen_per_minute") or 0)
            if sq:
                parts.append(f"灵气 +{int(sq * dur):,}")
            bq = float(pill.get("blood_qi_regen_per_minute") or 0)
            if bq:
                parts.append(f"气血 +{int(bq * dur):,}")
            return "服用后立即" + "、".join(parts) if parts else "调和气血"
        if subtype == "chaos_boost":
            return f"55% 概率攻势 +35%，否则防御 -25%，持续 {dur} 分钟"

        life_cost = int(float(pill.get("lifespan_cost_per_minute") or 0) * dur)
        cost = f"；燃烧寿元 {life_cost:,} 年" if life_cost else ""
        stats = "、".join(f"{label}{_fmt_pct(float(pill[k]))}" for k, _, label in STAT_MULT_KEYS if pill.get(k))
        if subtype == "cultivation_boost":
            body = f"闭关修炼速度 {_fmt_pct(float(pill.get('cultivation_multiplier', 0.3) or 0.3))}，持续 {dur} 分钟"
            if stats:
                body += f"；副作用：{stats}"
            return body + cost + "；同名刷新时长，同类取最强"
        if subtype in ("combat_boost", "defensive_boost"):
            return f"{stats or ('攻势+20%' if subtype == 'combat_boost' else '防御+20%')}，持续 {dur} 分钟{cost}；同名刷新时长，同类取最强"
        if subtype == "breakthrough_boost":
            return f"破境成功率 +{float(pill.get('breakthrough_bonus', 0.1)):.0%}，持续 {dur} 分钟；同类取最高"
        return f"修炼速度 +10%，持续 {dur} 分钟"
