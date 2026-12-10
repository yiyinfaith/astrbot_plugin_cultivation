"""集中解析与校验插件配置，与 _conf_schema.json 严格保持一致。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Set

from astrbot.api import logger


def _parse_int(val: Any, default: int, min_v: int | None = None, max_v: int | None = None) -> int:
    try:
        num = int(val)
    except (TypeError, ValueError):
        logger.warning(f"[修仙配置] 整数参数无效 ({val!r})，回退默认值 {default}")
        return default
    if min_v is not None and num < min_v:
        return min_v
    if max_v is not None and num > max_v:
        return max_v
    return num


def _parse_float(
    val: Any,
    default: float,
    min_v: float | None = None,
    max_v: float | None = None,
) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        logger.warning(f"[修仙配置] 浮点参数无效 ({val!r})，回退默认值 {default}")
        return default
    if min_v is not None and num < min_v:
        return min_v
    if max_v is not None and num > max_v:
        return max_v
    return num


@dataclass
class GameSettings:
    # access
    whitelist_groups: Set[str] = field(default_factory=set)

    # cultivation
    initial_gold: int = 500
    base_exp_per_minute: int = 100
    check_in_gold_min: int = 100
    check_in_gold_max: int = 500
    breakthrough_death_min: float = 0.01
    breakthrough_death_max: float = 0.1
    rebirth_cooldown_days: int = 7

    # shop
    shop_refresh_hours: int = 6
    shop_pill_count: int = 10
    shop_weapon_count: int = 10
    shop_treasure_count: int = 15
    shop_discount_min: float = 0.8
    shop_discount_max: float = 1.2

    # adventure
    adventure_reward_multiplier: float = 1.0
    adventure_duration_scale: float = 1.0
    adventure_cooldown_minutes: int = 5

    # farm
    farm_growth_speed_multiplier: float = 1.0
    farm_daily_water_limit: int = 10
    farm_daily_steal_limit: int = 8
    farm_steal_fail_rate: float = 0.25

    # spirit_root weights
    spirit_root_weights: Dict[str, int] = field(
        default_factory=lambda: {
            "pseudo": 2,
            "four": 12,
            "three": 35,
            "double": 100,
            "single": 180,
            "variant": 25,
            "heaven": 8,
            "legend": 4,
        }
    )

    @classmethod
    def from_config(cls, raw: Dict[str, Any] | None) -> "GameSettings":
        cfg = raw if isinstance(raw, dict) else {}
        access = cfg.get("access") if isinstance(cfg.get("access"), dict) else {}
        cult = cfg.get("cultivation") if isinstance(cfg.get("cultivation"), dict) else {}
        shop = cfg.get("shop") if isinstance(cfg.get("shop"), dict) else {}
        adv = cfg.get("adventure") if isinstance(cfg.get("adventure"), dict) else {}
        farm = cfg.get("farm") if isinstance(cfg.get("farm"), dict) else {}
        root = cfg.get("spirit_root") if isinstance(cfg.get("spirit_root"), dict) else {}

        raw_wl = access.get("whitelist_groups", [])
        whitelist: Set[str] = set()
        if isinstance(raw_wl, list):
            for item in raw_wl:
                text = str(item).strip()
                if text:
                    whitelist.add(text)

        gold_min = _parse_int(cult.get("check_in_gold_min", 100), 100, 1, 1_000_000)
        gold_max = _parse_int(cult.get("check_in_gold_max", 500), 500, 1, 10_000_000)
        if gold_max < gold_min:
            gold_max = gold_min

        death_min = _parse_float(cult.get("breakthrough_death_min", 0.01), 0.01, 0.0, 0.9)
        death_max = _parse_float(cult.get("breakthrough_death_max", 0.1), 0.1, 0.0, 0.95)
        if death_max < death_min:
            death_max = death_min

        disc_min = _parse_float(shop.get("discount_min", 0.8), 0.8, 0.1, 5.0)
        disc_max = _parse_float(shop.get("discount_max", 1.2), 1.2, 0.1, 5.0)
        if disc_max < disc_min:
            disc_max = disc_min

        weights = {
            "pseudo": _parse_int(root.get("weight_pseudo", 2), 2, 0, 10000),
            "four": _parse_int(root.get("weight_four", 12), 12, 0, 10000),
            "three": _parse_int(root.get("weight_three", 35), 35, 0, 10000),
            "double": _parse_int(root.get("weight_double", 100), 100, 0, 10000),
            "single": _parse_int(root.get("weight_single", 180), 180, 0, 10000),
            "variant": _parse_int(root.get("weight_variant", 25), 25, 0, 10000),
            "heaven": _parse_int(root.get("weight_heaven", 8), 8, 0, 10000),
            "legend": _parse_int(root.get("weight_legend", 4), 4, 0, 10000),
        }
        if sum(weights.values()) <= 0:
            weights["single"] = 100

        return cls(
            whitelist_groups=whitelist,
            initial_gold=_parse_int(cult.get("initial_gold", 500), 500, 0, 100_000_000),
            base_exp_per_minute=_parse_int(cult.get("base_exp_per_minute", 100), 100, 1, 1_000_000),
            check_in_gold_min=gold_min,
            check_in_gold_max=gold_max,
            breakthrough_death_min=death_min,
            breakthrough_death_max=death_max,
            rebirth_cooldown_days=_parse_int(cult.get("rebirth_cooldown_days", 7), 7, 0, 365),
            shop_refresh_hours=_parse_int(shop.get("refresh_hours", 6), 6, 1, 168),
            shop_pill_count=_parse_int(shop.get("pill_count", 10), 10, 1, 50),
            shop_weapon_count=_parse_int(shop.get("weapon_count", 10), 10, 1, 50),
            shop_treasure_count=_parse_int(shop.get("treasure_count", 15), 15, 1, 50),
            shop_discount_min=disc_min,
            shop_discount_max=disc_max,
            adventure_reward_multiplier=_parse_float(
                adv.get("reward_multiplier", 1.0), 1.0, 0.1, 20.0
            ),
            adventure_duration_scale=_parse_float(
                adv.get("duration_scale", 1.0), 1.0, 0.01, 10.0
            ),
            adventure_cooldown_minutes=_parse_int(adv.get("cooldown_minutes", 5), 5, 0, 1440),
            farm_growth_speed_multiplier=_parse_float(
                farm.get("growth_speed_multiplier", 1.0), 1.0, 0.1, 50.0
            ),
            farm_daily_water_limit=_parse_int(farm.get("daily_water_limit", 10), 10, 1, 100),
            farm_daily_steal_limit=_parse_int(farm.get("daily_steal_limit", 8), 8, 1, 100),
            farm_steal_fail_rate=_parse_float(farm.get("steal_fail_rate", 0.25), 0.25, 0.0, 0.95),
            spirit_root_weights=weights,
        )

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "whitelist_groups": sorted(self.whitelist_groups),
            "initial_gold": self.initial_gold,
            "base_exp_per_minute": self.base_exp_per_minute,
            "check_in_gold_min": self.check_in_gold_min,
            "check_in_gold_max": self.check_in_gold_max,
            "shop_refresh_hours": self.shop_refresh_hours,
            "adventure_reward_multiplier": self.adventure_reward_multiplier,
            "adventure_duration_scale": self.adventure_duration_scale,
            "adventure_cooldown_minutes": self.adventure_cooldown_minutes,
            "farm_growth_speed_multiplier": self.farm_growth_speed_multiplier,
            "farm_daily_water_limit": self.farm_daily_water_limit,
            "farm_daily_steal_limit": self.farm_daily_steal_limit,
            "farm_steal_fail_rate": self.farm_steal_fail_rate,
        }
