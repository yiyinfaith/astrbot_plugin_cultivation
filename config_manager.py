"""只读加载插件内置静态游戏配置（境界、兵器、丹药、储物戒、历练、灵田、炼丹）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from astrbot.api import logger


class ConfigManager:
    """集中只读静态配置管理器，绝不向插件源码目录写入任何文件。"""

    def __init__(self, config_dir: str | Path):
        self.config_dir = Path(config_dir)
        self.level_config: List[Dict[str, Any]] = []
        self.items_config: Dict[str, Dict[str, Any]] = {}
        self.weapons_config: List[Dict[str, Any]] = []
        self.pills_config: List[Dict[str, Any]] = []
        self.exp_pills_config: List[Dict[str, Any]] = []
        self.utility_pills_config: List[Dict[str, Any]] = []
        self.storage_rings_config: List[Dict[str, Any]] = []
        self.adventure_config: Dict[str, Any] = {}
        self.farm_config: Dict[str, Any] = {}
        self.alchemy_recipes: List[Dict[str, Any]] = []

        # 名称索引加速查询
        self._pills_by_name: Dict[str, Dict[str, Any]] = {}
        self._items_by_name: Dict[str, Dict[str, Any]] = {}
        self._weapons_by_name: Dict[str, Dict[str, Any]] = {}
        self._rings_by_name: Dict[str, Dict[str, Any]] = {}
        self._seeds_by_id: Dict[str, Dict[str, Any]] = {}
        self._seeds_by_name: Dict[str, Dict[str, Any]] = {}
        self._herbs_by_name: Dict[str, Dict[str, Any]] = {}

        self.load_all()

    def _load_json(self, filename: str, default: Any) -> Any:
        path = self.config_dir / filename
        if not path.exists():
            logger.warning(f"[修仙配置] 缺少静态配置文件: {path}")
            return default
        try:
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            logger.error(f"[修仙配置] 读取 {path} 失败: {exc}")
            return default

    @staticmethod
    def _as_list(raw: Any) -> List[Dict[str, Any]]:
        if isinstance(raw, list):
            return [x for x in raw if isinstance(x, dict)]
        if isinstance(raw, dict):
            return [x for x in raw.values() if isinstance(x, dict)]
        return []

    def load_all(self) -> None:
        self.level_config = self._as_list(self._load_json("level_config.json", []))
        self.items_config = self._load_json("items.json", {})
        self.weapons_config = self._as_list(self._load_json("weapons.json", []))
        self.pills_config = self._as_list(self._load_json("pills.json", []))
        self.exp_pills_config = self._as_list(self._load_json("exp_pills.json", []))
        self.utility_pills_config = self._as_list(self._load_json("utility_pills.json", []))
        self.storage_rings_config = self._as_list(self._load_json("storage_rings.json", []))
        self.adventure_config = self._load_json("adventure_config.json", {})
        self.farm_config = self._load_json("farm_config.json", {})
        self.alchemy_recipes = self._as_list(self._load_json("alchemy_recipes.json", []))

        self._rebuild_indexes()

    def _rebuild_indexes(self) -> None:
        self._pills_by_name.clear()
        for src_kind, pill_list in (
            ("breakthrough", self.pills_config),
            ("exp", self.exp_pills_config),
            ("utility", self.utility_pills_config),
        ):
            for pill in pill_list:
                name = pill.get("name")
                if name:
                    entry = dict(pill)
                    entry.setdefault("pill_category", src_kind)
                    self._pills_by_name[name] = entry

        # 兼容 items.json 中旧格式丹药（仅补充不覆盖新丹药表）
        for item in self.items_config.values():
            name = item.get("name")
            if not name:
                continue
            self._items_by_name[name] = item
            if item.get("type") == "丹药" and name not in self._pills_by_name:
                entry = dict(item)
                entry.setdefault("pill_category", "legacy")
                self._pills_by_name[name] = entry

        self._weapons_by_name = {w["name"]: w for w in self.weapons_config if w.get("name")}
        self._rings_by_name = {r["name"]: r for r in self.storage_rings_config if r.get("name")}

        self._seeds_by_id.clear()
        self._seeds_by_name.clear()
        self._herbs_by_name.clear()
        for seed in self.farm_config.get("seeds", []):
            sid = seed["seed_id"]
            self._seeds_by_id[sid] = seed
            self._seeds_by_name[seed["seed_name"]] = seed
            self._seeds_by_name[seed["herb_name"]] = seed
            self._herbs_by_name[seed["herb_name"]] = {
                "seed": seed,
                "is_rare": False,
                "name": seed["herb_name"],
                "sell_price": int(seed["sell_price"]),
                "eat_exp": int(seed["eat_exp"]),
                "breakthrough_bonus": 0,
            }
            if seed.get("rare_herb_name"):
                self._herbs_by_name[seed["rare_herb_name"]] = {
                    "seed": seed,
                    "is_rare": True,
                    "name": seed["rare_herb_name"],
                    "sell_price": int(seed["rare_sell_price"]),
                    "eat_exp": int(seed["rare_eat_exp"]),
                    "breakthrough_bonus": int(seed.get("rare_breakthrough_bonus", 0)),
                }

    def get_level_data(self, cultivation_type: str = "灵修") -> List[Dict[str, Any]]:
        return self.level_config

    def get_level_name(self, level_index: int, cultivation_type: str = "灵修") -> str:
        levels = self.get_level_data(cultivation_type)
        if 0 <= level_index < len(levels):
            return levels[level_index].get("level_name", f"境界{level_index}")
        return "未知境界"

    def is_pill(self, item_name: str) -> bool:
        return item_name in self._pills_by_name

    def get_pill_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        return self._pills_by_name.get(name)

    def get_all_pills(self) -> List[Dict[str, Any]]:
        return list(self._pills_by_name.values())

    def get_weapon_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        return self._weapons_by_name.get(name)

    def get_ring_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        return self._rings_by_name.get(name)

    def get_item_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        if name in self._weapons_by_name:
            return self._weapons_by_name[name]
        if name in self._rings_by_name:
            return self._rings_by_name[name]
        if name in self._pills_by_name:
            return self._pills_by_name[name]
        return self._items_by_name.get(name)

    def get_seed_by_id(self, seed_id: str) -> Optional[Dict[str, Any]]:
        return self._seeds_by_id.get(seed_id)

    def get_seed_by_name(self, name: str) -> Optional[Dict[str, Any]]:
        return self._seeds_by_name.get(name.strip())

    def get_herb_info(self, herb_name: str) -> Optional[Dict[str, Any]]:
        return self._herbs_by_name.get(herb_name.strip())

    def get_all_herb_names(self) -> List[str]:
        return list(self._herbs_by_name.keys())

    def all_item_names(self) -> List[str]:
        """全部可查询物品名（兵器/防具/功法/储物戒/丹药/材料/灵草/种子），去重保序。"""
        names: Dict[str, None] = {}
        for src in (self._weapons_by_name, self._rings_by_name, self._pills_by_name,
                    self._items_by_name, self._herbs_by_name, self._seeds_by_name):
            for n in src:
                names.setdefault(str(n), None)
        return list(names)

    def resolve_item_name(self, name: str) -> Optional[str]:
        """精确匹配任意物品名，返回规范名；未知物品返回 None。"""
        n = (name or "").strip()
        if not n:
            return None
        if self.get_item_by_name(n) or n in self._herbs_by_name or n in self._seeds_by_name:
            return n
        return None

    def get_soil_level(self, level: int) -> Dict[str, Any]:
        soils = self.farm_config.get("soil_levels", [])
        for s in soils:
            if int(s.get("level", 0)) == int(level):
                return s
        return soils[0] if soils else {
            "level": 1,
            "name": "凡土",
            "upgrade_cost": 0,
            "time_reduction": 0.0,
            "yield_bonus": 0,
            "mutation_rate": 0.05,
        }
