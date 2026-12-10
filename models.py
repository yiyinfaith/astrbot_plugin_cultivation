"""核心数据模型：修士、装备物品、冷却状态、随身灵田与赠送。"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from .config_manager import ConfigManager


# 飞升规则（每转全属性加成、最多计几转），插件启动时按配置 configure_ascension() 覆盖
ASCENSION_RULE = {"bonus": 0.10, "cap": 10}


def configure_ascension(bonus: float, cap: int) -> None:
    ASCENSION_RULE["bonus"] = float(bonus)
    ASCENSION_RULE["cap"] = int(cap)


class UserStatus(IntEnum):
    IDLE = 0          # 空闲
    CULTIVATING = 1   # 闭关中
    ADVENTURING = 2   # 历练中

    @classmethod
    def get_name(cls, status: int) -> str:
        return {
            cls.IDLE: "空闲",
            cls.CULTIVATING: "闭关中",
            cls.ADVENTURING: "历练中",
        }.get(status, "未知状态")


@dataclass
class Item:
    """装备/功法模型"""

    item_id: str
    name: str
    item_type: str  # weapon | armor | main_technique | technique
    description: str = ""
    rank: str = ""
    required_level_index: int = 0
    weapon_category: str = ""

    magic_damage: int = 0
    physical_damage: int = 0
    magic_defense: int = 0
    physical_defense: int = 0
    mental_power: int = 0

    exp_multiplier: float = 0.0
    spiritual_qi: int = 0
    blood_qi: int = 0

    def get_attribute_display(self) -> str:
        attrs = []
        if self.magic_damage > 0:
            attrs.append(f"法伤+{self.magic_damage}")
        if self.physical_damage > 0:
            attrs.append(f"物伤+{self.physical_damage}")
        if self.magic_defense > 0:
            attrs.append(f"法防+{self.magic_defense}")
        if self.physical_defense > 0:
            attrs.append(f"物防+{self.physical_defense}")
        if self.mental_power > 0:
            attrs.append(f"精神力+{self.mental_power}")
        if self.exp_multiplier > 0:
            attrs.append(f"修炼速度+{self.exp_multiplier:.0%}")
        if self.spiritual_qi > 0:
            attrs.append(f"灵气上限+{self.spiritual_qi}")
        if self.blood_qi > 0:
            attrs.append(f"气血上限+{self.blood_qi}")
        return "、".join(attrs) if attrs else "无额外属性"


@dataclass
class Player:
    """修士核心数据模型（已彻底清理宗门与洞天残留字段）"""

    user_id: str
    user_name: str = ""
    level_index: int = 0
    cultivation_type: str = "灵修"  # 仅灵修一条路线
    spiritual_root: str = "木灵根"

    lifespan: int = 100
    experience: int = 0
    gold: int = 500
    state: str = "空闲"
    cultivation_start_time: int = 0
    last_check_in_date: str = ""
    level_up_rate: int = 0  # 下次突破额外成功率加成（整数百分比）

    # 装备栏
    weapon: str = ""
    armor: str = ""
    main_technique: str = ""
    techniques: str = "[]"

    # 核心属性
    spiritual_qi: int = 300
    max_spiritual_qi: int = 300
    blood_qi: int = 300
    max_blood_qi: int = 300
    magic_damage: int = 20
    physical_damage: int = 20
    magic_defense: int = 10
    physical_defense: int = 10
    mental_power: int = 100

    # 丹药状态与背包
    active_pill_effects: str = "[]"
    permanent_pill_gains: str = "{}"
    has_resurrection_pill: bool = False
    has_debuff_shield: bool = False
    pills_inventory: str = "{}"

    # 背包
    storage_ring: str = "基础背包"
    storage_ring_items: str = "{}"

    # 飞升转数
    ascension: int = 0

    def restore_all_resources(self) -> None:
        self.spiritual_qi = self.max_spiritual_qi
        self.blood_qi = self.max_blood_qi

    def ascension_multiplier(self) -> float:
        turns = max(0, min(int(ASCENSION_RULE["cap"]), int(self.ascension or 0)))
        return 1.0 + float(ASCENSION_RULE["bonus"]) * turns

    def get_level(self, config_manager: "ConfigManager") -> str:
        return config_manager.get_level_name(self.level_index, self.cultivation_type)

    def get_required_exp(self, config_manager: "ConfigManager") -> int:
        levels = config_manager.get_level_data(self.cultivation_type)
        if self.level_index + 1 < len(levels):
            return int(levels[self.level_index + 1].get("exp_needed", 0))
        return 0

    def get_techniques_list(self) -> List[str]:
        try:
            data = json.loads(self.techniques)
            return data if isinstance(data, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    def set_techniques_list(self, items: List[str]) -> None:
        self.techniques = json.dumps(items, ensure_ascii=False)

    def get_active_pill_effects(self) -> List[Dict[str, Any]]:
        try:
            data = json.loads(self.active_pill_effects)
            return data if isinstance(data, list) else []
        except (TypeError, json.JSONDecodeError):
            return []

    def set_active_pill_effects(self, effects: List[Dict[str, Any]]) -> None:
        self.active_pill_effects = json.dumps(effects, ensure_ascii=False)

    def get_permanent_pill_gains(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.permanent_pill_gains)
            return data if isinstance(data, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    def set_permanent_pill_gains(self, gains: Dict[str, Any]) -> None:
        self.permanent_pill_gains = json.dumps(gains, ensure_ascii=False)

    def get_pills_inventory(self) -> Dict[str, int]:
        try:
            data = json.loads(self.pills_inventory)
            if not isinstance(data, dict):
                return {}
            return {str(k): int(v) for k, v in data.items() if int(v) > 0}
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}

    def set_pills_inventory(self, inv: Dict[str, int]) -> None:
        cleaned = {str(k): int(v) for k, v in inv.items() if int(v) > 0}
        self.pills_inventory = json.dumps(cleaned, ensure_ascii=False)

    def get_storage_ring_items(self) -> Dict[str, int]:
        try:
            data = json.loads(self.storage_ring_items)
            if not isinstance(data, dict):
                return {}
            result: Dict[str, int] = {}
            for k, v in data.items():
                count = int(v.get("count", 0)) if isinstance(v, dict) else int(v)
                if count > 0:
                    result[str(k)] = count
            return result
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}

    def set_storage_ring_items(self, items: Dict[str, int]) -> None:
        cleaned = {str(k): int(v) for k, v in items.items() if int(v) > 0}
        self.storage_ring_items = json.dumps(cleaned, ensure_ascii=False)

    def get_total_attributes(
        self,
        equipped_items: List[Item],
        pill_multipliers: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        total = {
            "spiritual_qi": self.spiritual_qi,
            "max_spiritual_qi": self.max_spiritual_qi,
            "blood_qi": self.blood_qi,
            "max_blood_qi": self.max_blood_qi,
            "magic_damage": self.magic_damage,
            "physical_damage": self.physical_damage,
            "magic_defense": self.magic_defense,
            "physical_defense": self.physical_defense,
            "mental_power": self.mental_power,
            "exp_multiplier": 0.0,
        }
        for item in equipped_items:
            total["magic_damage"] += item.magic_damage
            total["physical_damage"] += item.physical_damage
            total["magic_defense"] += item.magic_defense
            total["physical_defense"] += item.physical_defense
            total["mental_power"] += item.mental_power
            total["max_spiritual_qi"] += item.spiritual_qi
            total["max_blood_qi"] += item.blood_qi
            if item.item_type == "main_technique":
                total["exp_multiplier"] += item.exp_multiplier

        # 洗髓/易筋潜能加成与飞升道果加成：按比例放大面板属性
        try:
            limit_bonus = float(self.get_permanent_pill_gains().get("_limit_bonus", 0.0) or 0.0)
        except (TypeError, ValueError):
            limit_bonus = 0.0
        scale = self.ascension_multiplier() + max(0.0, limit_bonus)
        if scale != 1.0:
            for key in (
                "magic_damage",
                "physical_damage",
                "magic_defense",
                "physical_defense",
                "mental_power",
                "max_spiritual_qi",
                "max_blood_qi",
            ):
                total[key] = int(total[key] * scale)
        total["spiritual_qi"] = total["max_spiritual_qi"]
        total["blood_qi"] = total["max_blood_qi"]

        if pill_multipliers:
            total["physical_damage"] = int(
                total["physical_damage"] * pill_multipliers.get("physical_damage", 1.0)
            )
            total["magic_damage"] = int(
                total["magic_damage"] * pill_multipliers.get("magic_damage", 1.0)
            )
            total["physical_defense"] = int(
                total["physical_defense"] * pill_multipliers.get("physical_defense", 1.0)
            )
            total["magic_defense"] = int(
                total["magic_defense"] * pill_multipliers.get("magic_defense", 1.0)
            )
        return total

    def get_combat_power(
        self,
        equipped_items: List[Item],
        pill_multipliers: Optional[Dict[str, float]] = None,
    ) -> int:
        """统一面板战力公式，PVP 战力与排行榜完全一致。"""
        attrs = self.get_total_attributes(equipped_items, pill_multipliers)
        main_atk = attrs["magic_damage"]
        sub_atk = attrs["physical_damage"]
        vitality = attrs["max_spiritual_qi"]
        defense = attrs["magic_defense"] + attrs["physical_defense"]
        return int(
            main_atk * 4
            + sub_atk * 1.5
            + defense * 3
            + vitality * 0.6
            + attrs["mental_power"] * 0.8
            + (self.level_index + int(self.ascension or 0) * 36) * 120
        )


@dataclass
class UserCd:
    user_id: str
    type: int = 0
    create_time: int = 0
    scheduled_time: int = 0
    extra_data: Dict[str, Any] = field(default_factory=dict)

    def is_busy(self) -> bool:
        return self.type != UserStatus.IDLE


@dataclass
class SpiritFarmProfile:
    """玩家随身药园概况（完全解耦洞府，直接关联 user_id）"""

    user_id: str
    unlocked_plots: int = 2
    soil_level: int = 1
    steal_success_count: int = 0
    steal_fail_count: int = 0
    water_help_count: int = 0
    # 通用物品锁（数据库沿用历史列名 locked_herbs）：锁住的物品不能出售、丢弃或赠送
    locked_items: List[str] = field(default_factory=list)


@dataclass
class SpiritFarmPlot:
    """灵田单块地状态"""

    user_id: str
    plot_index: int
    seed_id: str = ""
    plant_time: int = 0
    mature_time: int = 0
    base_yield: int = 0
    stolen_count: int = 0
    stolen_by: List[str] = field(default_factory=list)
    watered_by: List[str] = field(default_factory=list)
    water_count: int = 0
    is_withered: bool = False
    pests_cleared_at: int = 0
