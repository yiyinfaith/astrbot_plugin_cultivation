"""修炼与灵根核心管理器：入道建角、灵根随机与自适应平滑境界闭关成长曲线。"""

from __future__ import annotations

import random
import time
from typing import Dict, List, Tuple

from ..config_manager import ConfigManager
from ..models import Player
from .game_settings import GameSettings


SPIRIT_ROOT_POOLS: List[Tuple[str, float, List[str]]] = [
    ("pseudo", 0.5, ["金木水火土伪灵根"]),
    ("four", 0.7, ["金木水火四灵根", "金木水土四灵根", "木水火土四灵根"]),
    ("three", 0.9, ["金木水三灵根", "木火土三灵根", "水火金三灵根", "金水土三灵根"]),
    ("double", 1.1, ["金木双灵根", "水木双灵根", "火土双灵根", "金火双灵根", "水土双灵根"]),
    ("single", 1.3, ["金灵根", "木灵根", "水灵根", "火灵根", "土灵根"]),
    ("variant", 1.5, ["风灵根", "雷灵根", "冰灵根", "光灵根", "暗灵根"]),
    ("heaven", 1.8, ["天金灵根", "天木灵根", "天水灵根", "天火灵根", "天土灵根"]),
    ("legend", 2.2, ["混沌灵根", "五行道体", "先天道体"]),
]

ROOT_SPEED_MAP: Dict[str, float] = {}
for _tier_key, _spd, _names in SPIRIT_ROOT_POOLS:
    for _name in _names:
        ROOT_SPEED_MAP[_name] = _spd
ROOT_SPEED_MAP["先天道体"] = 2.5
ROOT_SPEED_MAP["五行道体"] = 2.3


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
        return player

    def get_max_cultivation_minutes(self, level_index: int) -> int:
        """闭关最长有效计息分钟数（最低 6 小时，最高 24 小时）。"""
        return min(1440, 360 + level_index * 30)

    @staticmethod
    def _target_hours_for_level(level_index: int) -> float:
        """基准(1.0x 灵根、默认配置)突破当前小境界所需的纯闭关小时数，形成平滑放置曲线。"""
        if level_index < 10:
            # 炼气 1~10 层：合计约 10.5 小时（单灵根约 8 小时，第 1 天体验筑基）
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
        gained = int(effective_min * base_per_min * total_mult)
        return effective_min, max(1, gained), elapsed_sec
