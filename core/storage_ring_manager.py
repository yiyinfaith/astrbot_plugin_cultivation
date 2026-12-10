"""背包管理器（不同大小的背包，内部沿用 storage_ring 字段）：所有增删都在同一 Player 对象上原子操作，彻底消除覆盖丢物问题。"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Player


class StorageRingManager:
    def __init__(self, config_manager: ConfigManager):
        self.config_manager = config_manager

    def get_ring_info(self, ring_name: str) -> Dict:
        ring = self.config_manager.get_ring_by_name(ring_name)
        if ring:
            return ring
        rings = self.config_manager.storage_rings_config
        if rings:
            return rings[0]
        return {"name": "基础背包", "capacity": 20, "price": 0, "required_level_index": 0}

    def get_capacity(self, player: Player) -> int:
        return int(self.get_ring_info(player.storage_ring).get("capacity", 20))

    def get_used_slots(self, player: Player) -> int:
        """按物品种类占格（每种物品堆叠占 1 格），大幅提升灵草/种子/材料体验。"""
        return len(player.get_storage_ring_items())

    def add_item(self, player: Player, item_name: str, count: int = 1, *, force: bool = False) -> Tuple[bool, str]:
        if count <= 0:
            return False, "物品数量必须大于 0。"
        items = player.get_storage_ring_items()
        capacity = self.get_capacity(player)
        if not force and item_name not in items and len(items) >= capacity:
            return False, f"背包空间不足（{len(items)}/{capacity} 格），请先清理物品，或「修仙使用」更大的背包。"
        items[item_name] = items.get(item_name, 0) + int(count)
        player.set_storage_ring_items(items)
        return True, f"已存入 {item_name} x{count}。"

    def remove_item(self, player: Player, item_name: str, count: int = 1) -> Tuple[bool, str]:
        if count <= 0:
            return False, "物品数量必须大于 0。"
        items = player.get_storage_ring_items()
        cur = items.get(item_name, 0)
        if cur < count:
            return False, f"背包中「{item_name}」数量不足（当前 {cur}，需要 {count}）。"
        remaining = cur - int(count)
        if remaining <= 0:
            items.pop(item_name, None)
        else:
            items[item_name] = remaining
        player.set_storage_ring_items(items)
        return True, f"已消耗 {item_name} x{count}。"

    def has_item(self, player: Player, item_name: str, count: int = 1) -> bool:
        return player.get_storage_ring_items().get(item_name, 0) >= count

    def get_item_count(self, player: Player, item_name: str) -> int:
        return player.get_storage_ring_items().get(item_name, 0)

    def upgrade_ring(self, player: Player, ring_name: str) -> Tuple[bool, str]:
        target_ring = self.config_manager.get_ring_by_name(ring_name)
        if not target_ring:
            return False, f"未找到背包「{ring_name}」。"
        if player.storage_ring == ring_name:
            return False, f"你正在使用「{ring_name}」。"
        req_lv = int(target_ring.get("required_level_index", 0))
        if player.level_index < req_lv:
            need_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            return False, f"使用「{ring_name}」需要达到【{need_name}】境界。"
        if not self.has_item(player, ring_name, 1):
            return False, f"背包中未找到「{ring_name}」，可在「修仙商店」购置。"
        new_cap = int(target_ring.get("capacity", 20))
        items = player.get_storage_ring_items()
        used = len(items)
        old_ring = player.storage_ring
        # 精确预演换背包后的实际占格数（新背包堆叠>1不减格，旧背包非基础且当前不在背包则+1格）
        delta_slots = 0
        if items.get(ring_name, 0) == 1:
            delta_slots -= 1
        if old_ring and old_ring != "基础背包" and old_ring not in items:
            delta_slots += 1
        if used + delta_slots > new_cap:
            return False, f"换上后预计占格({used + delta_slots})超出新背包容量({new_cap})，请先清理部分物品。"
        self.remove_item(player, ring_name, 1)
        player.storage_ring = ring_name
        if old_ring and old_ring != "基础背包":
            self.add_item(player, old_ring, 1, force=True)
        old_note = f"，换下的【{old_ring}】已收进新背包" if old_ring and old_ring != "基础背包" else ""
        return True, f"🎒 已换上【{ring_name}】，背包变为 {new_cap} 格{old_note}！"

    def search_items(self, player: Player, keyword: str) -> List[Tuple[str, int, str]]:
        kw = keyword.strip().lower()
        results: List[Tuple[str, int, str]] = []
        for name, cnt in player.get_storage_ring_items().items():
            if kw in name.lower():
                results.append((name, cnt, self.classify_item(name)))
        for name, cnt in player.get_pills_inventory().items():
            if kw in name.lower():
                results.append((name, cnt, "丹药"))
        return results

    def classify_item(self, item_name: str) -> str:
        if self.config_manager.get_weapon_by_name(item_name):
            return "兵器"
        if self.config_manager.get_ring_by_name(item_name):
            return "背包"
        if self.config_manager.get_seed_by_name(item_name) and item_name.endswith("种"):
            return "种子"
        if self.config_manager.get_herb_info(item_name):
            return "灵草"
        info = self.config_manager.get_item_by_name(item_name)
        if info:
            t = info.get("type", "")
            if t in ("法器", "装备", "防具", "武器"):
                return "装备"
            if t == "功法":
                return "功法"
            if t in ("灵草", "种子", "材料"):
                return t
        return "杂物"
