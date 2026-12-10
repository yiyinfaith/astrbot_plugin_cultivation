"""修炼与灵根核心管理器：入道建角、灵根随机与自适应平滑境界闭关成长曲线。"""

from __future__ import annotations

import random
import time
from typing import Dict, List, Tuple

from ..config_manager import ConfigManager
from ..models import Player
from .game_settings import GameSettings


# 灵根倍率收窄到 0.7x~1.6x：好灵根有明显优势，但不至于让差灵根永远追不上
SPIRIT_ROOT_POOLS: List[Tuple[str, float, List[str]]] = [
    ("pseudo", 0.7, ["金木水火土伪灵根"]),
    ("four", 0.8, ["金木水火四灵根", "金木水土四灵根", "木水火土四灵根"]),
    ("three", 0.9, ["金木水三灵根", "木火土三灵根", "水火金三灵根", "金水土三灵根"]),
    ("double", 1.0, ["金木双灵根", "水木双灵根", "火土双灵根", "金火双灵根", "水土双灵根"]),
    ("single", 1.1, ["金灵根", "木灵根", "水灵根", "火灵根", "土灵根"]),
    ("variant", 1.2, ["风灵根", "雷灵根", "冰灵根", "光灵根", "暗灵根"]),
    ("heaven", 1.35, ["天金灵根", "天木灵根", "天水灵根", "天火灵根", "天土灵根"]),
    ("legend", 1.5, ["混沌灵根", "五行道体", "先天道体"]),
]

ROOT_SPEED_MAP: Dict[str, float] = {}
for _tier_key, _spd, _names in SPIRIT_ROOT_POOLS:
    for _name in _names:
        ROOT_SPEED_MAP[_name] = _spd
ROOT_SPEED_MAP["先天道体"] = 1.6
ROOT_SPEED_MAP["五行道体"] = 1.55

# 寿元：闭关/历练每修行 1 小时消耗 1 年；耗尽后修为收益减半、破境成功率 -10%
LIFESPAN_YEARS_PER_HOUR = 1.0
EXHAUSTED_EXP_MULT = 0.5
EXHAUSTED_BREAKTHROUGH_PENALTY = 0.10


class CultivationManager:
    def __init__(self, config_manager: ConfigManager, settings: GameSettings):
        self.config_manager = config_manager
        self.settings = settings

    def roll_spiritual_root(self) -> Tuple[str, float]:
        weights = [self.settings.spirit_root_weights.get(tier, 1) for tier, _, _ in SPIRIT_ROOT_POOLS]
        if sum(weights) <= 0:
            weights = [1] * len(SPIRIT_ROOT_POOLS)
        chosen = random.choices(SPIRIT_ROOT_POOLS, weights=weights, k=1)[0]
        root_name = random.choice(chosen[2])
        return root_name, self.get_root_speed(root_name)

    def get_root_speed(self, root_name: str) -> float:
        return ROOT_SPEED_MAP.get(root_name, 1.0)

    def create_new_player(
        self,
        user_id: str,
        user_name: str,
        cultivation_type: str = "灵修",
    ) -> Player:
        ctype = "体修" if cultivation_type == "体修" else "灵修"
        root_name, _ = self.roll_spiritual_root()

        if ctype == "灵修":
            max_sq = random.randint(260, 420)
            max_bq = random.randint(150, 240)
            m_dmg = random.randint(22, 34)
            p_dmg = random.randint(10, 18)
            m_def = random.randint(12, 20)
            p_def = random.randint(8, 14)
        else:
            max_sq = random.randint(140, 220)
            max_bq = random.randint(320, 500)
            m_dmg = random.randint(10, 18)
            p_dmg = random.randint(24, 38)
            m_def = random.randint(8, 14)
            p_def = random.randint(14, 24)

        player = Player(
            user_id=str(user_id),
            user_name=user_name.strip() or f"修士{str(user_id)[-4:]}",
            level_index=0,
            cultivation_type=ctype,
            spiritual_root=root_name,
            lifespan=100,
            experience=0,
            gold=self.settings.initial_gold,
            state="空闲",
            spiritual_qi=max_sq,
            max_spiritual_qi=max_sq,
            blood_qi=max_bq,
            max_blood_qi=max_bq,
            magic_damage=m_dmg,
            physical_damage=p_dmg,
            magic_defense=m_def,
            physical_defense=p_def,
            mental_power=random.randint(90, 130),
        )
        player.set_storage_ring_items({"青灵草种": 2})
        player.qi_updated_at = int(time.time())
        return player

    # ---------- 统一奖励折算：所有日常/社交奖励按「当前境界 N 分钟闭关」计算 ----------
    def exp_for_minutes(self, level_index: int, minutes: float, cultivation_type: str = "灵修") -> int:
        """当前境界 1.0x 灵根下闭关 minutes 分钟的修为，保证奖励随境界同步成长。"""
        return max(1, int(round(self.get_base_exp_per_minute(level_index, cultivation_type) * float(minutes))))

    def gold_per_minute(self, level_index: int) -> float:
        """当前境界可进入的最高历练地图每分钟灵石（不含行程倍率），用作灵石类奖励的统一锚点。"""
        maps = self.config_manager.adventure_config.get("maps", []) or []
        unlocked = [m for m in maps if int(m.get("required_level", 0)) <= level_index] or maps[:1]
        base = float(unlocked[-1].get("base_gold_per_min", 16)) if unlocked else 16.0
        return base * (1.0 + level_index * 0.08)

    def gold_for_minutes(self, level_index: int, minutes: float) -> int:
        return max(1, int(round(self.gold_per_minute(level_index) * float(minutes))))

    # ---------- 寿元 ----------
    @staticmethod
    def lifespan_exhausted(player: Player) -> bool:
        return int(player.lifespan) <= 0

    @staticmethod
    def consume_lifespan(player: Player, minutes: float) -> int:
        """按修行时长扣减寿元（不低于 0），返回实际消耗年数。"""
        years = int(max(0.0, float(minutes)) / 60.0 * LIFESPAN_YEARS_PER_HOUR)
        if years <= 0:
            return 0
        used = min(int(player.lifespan), years)
        player.lifespan = max(0, int(player.lifespan) - years)
        return used

    # ---------- 飞升 ----------
    def ascension_exp_required(self, cultivation_type: str = "灵修") -> int:
        """飞升门槛：圆满后再积累一个大境界跨度的修为。"""
        levels = self.config_manager.get_level_data(cultivation_type)
        if len(levels) < 2:
            return 0
        top = int(levels[-1].get("exp_needed", 0))
        prev = int(levels[-2].get("exp_needed", 0))
        return top + max(1, top - prev)

    def reset_for_ascension(self, player: Player) -> None:
        """飞升重修：境界与基础属性归零重铸，保留灵石、物品、药园、灵根与特殊潜能。"""
        fresh = self.create_new_player(player.user_id, player.user_name, player.cultivation_type)
        player.ascension = int(player.ascension or 0) + 1
        player.level_index = 0
        player.experience = 0
        player.level_up_rate = 0
        player.lifespan = 100 + 200 * player.ascension
        for attr in (
            "max_spiritual_qi",
            "max_blood_qi",
            "magic_damage",
            "physical_damage",
            "magic_defense",
            "physical_defense",
            "mental_power",
        ):
            setattr(player, attr, getattr(fresh, attr))
        player.restore_all_resources()
        gains = player.get_permanent_pill_gains()
        keep = {k: v for k, v in gains.items() if k in ("_limit_bonus", "_death_protect", "_special_doses")}
        player.set_permanent_pill_gains(keep)

    def get_max_cultivation_minutes(self, level_index: int) -> int:
        """闭关最长有效计息分钟数（最低 6 小时，最高 24 小时）。"""
        return min(1440, 360 + level_index * 30)

    @staticmethod
    def _target_hours_for_level(level_index: int) -> float:
        """基准(1.0x 灵根、默认配置)突破当前小境界所需的纯闭关小时数，形成平滑放置曲线。"""
        if level_index < 10:
            # 炼气 1~10 层：合计约 10.5 小时（1.0x 灵根，第 1 天即可体验筑基）
            return 0.45 + level_index * 0.13
        if level_index < 13:
            # 筑基 3 层：约 21 小时（约 2 天金丹）
            return 5.0 + (level_index - 10) * 2.0
        if level_index < 16:
            # 金丹 3 层：约 48 小时（约 4 天元婴）
            return 12.0 + (level_index - 13) * 4.0
        if level_index < 19:
            # 元婴 3 层：约 75 小时（约 6 天化神）
            return 20.0 + (level_index - 16) * 5.0
        if level_index < 31:
            # 化神~大乘：每小层 28~61 小时（每大境界约 7~12 天）
            return 28.0 + (level_index - 19) * 3.0
        # 渡劫~仙境：约 12~16 天登顶混元大罗金仙
        return 65.0 + (level_index - 31) * 12.0

    def get_base_exp_per_minute(self, level_index: int, cultivation_type: str = "灵修") -> float:
        """按当前境界修为跨度平滑锚定每分钟基础修为，根治后期指数级卡死。"""
        levels = self.config_manager.get_level_data(cultivation_type)
        cfg_scale = self.settings.base_exp_per_minute / 100.0
        if not levels:
            return max(1.0, float(self.settings.base_exp_per_minute))

        idx = max(0, min(level_index, len(levels) - 1))
        if idx + 1 < len(levels):
            cur_need = int(levels[idx].get("exp_needed", 0))
            nxt_need = int(levels[idx + 1].get("exp_needed", cur_need + 500))
            delta = max(400, nxt_need - cur_need)
        else:
            prev_need = int(levels[max(0, idx - 1)].get("exp_needed", 0))
            cur_need = int(levels[idx].get("exp_needed", 1000))
            delta = max(1000, cur_need - prev_need)

        target_mins = self._target_hours_for_level(idx) * 60.0
        return max(10.0, (delta / target_mins) * cfg_scale)

    def calculate_cultivation_exp(
        self,
        player: Player,
        end_time: int | None = None,
        technique_bonus: float = 0.0,
        pill_exp_multiplier: float = 1.0,
    ) -> Tuple[int, int, int]:
        """计算闭关修为收益，返回 (有效分钟数, 总获得修为, 实际耗时秒数)。"""
        now = int(end_time if end_time is not None else time.time())
        elapsed_sec = max(0, now - int(player.cultivation_start_time))
        elapsed_min = elapsed_sec // 60
        max_min = self.get_max_cultivation_minutes(player.level_index)
        effective_min = min(elapsed_min, max_min)
        if effective_min <= 0:
            return 0, 0, elapsed_sec

        base_per_min = self.get_base_exp_per_minute(player.level_index, player.cultivation_type)
        root_speed = self.get_root_speed(player.spiritual_root)
        total_mult = root_speed * (1.0 + max(0.0, technique_bonus)) * max(0.1, pill_exp_multiplier)
        # 寿元耗尽后的时段修为减半（闭关途中耗尽时按分钟拆分计算）
        full_min = min(effective_min, max(0, int(player.lifespan)) * 60.0 / LIFESPAN_YEARS_PER_HOUR)
        weighted_min = full_min + (effective_min - full_min) * EXHAUSTED_EXP_MULT
        gained = int(weighted_min * base_per_min * total_mult)
        return effective_min, max(1, gained), elapsed_sec
