"""装备与功法管理器：完整解析 weapons.json、items.json 的 equip_effects 及全品级功法。"""

from __future__ import annotations

from typing import List, Optional, Tuple

from ..config_manager import ConfigManager
from ..models import Item, Player
from .game_settings import GameSettings
from .storage_ring_manager import StorageRingManager


class EquipmentManager:
    def __init__(
        self,
        config_manager: ConfigManager,
        ring_manager: StorageRingManager,
        settings: Optional[GameSettings] = None,
    ):
        self.config_manager = config_manager
        self.ring_manager = ring_manager
        self.settings = settings or GameSettings()

    @property
    def max_techniques(self) -> int:
        return int(self.settings.max_techniques)

    def resolve_item(self, item_name: str) -> Optional[Item]:
        if not item_name:
            return None
        weapon = self.config_manager.get_weapon_by_name(item_name)
        if weapon:
            return Item(
                item_id=str(weapon.get("id", item_name)),
                name=weapon["name"],
                item_type="weapon",
                description=weapon.get("description", ""),
                rank=weapon.get("rank", "凡品"),
                required_level_index=int(weapon.get("required_level_index", 0)),
                weapon_category=weapon.get("weapon_category", weapon.get("category", "")),
                magic_damage=int(weapon.get("magic_damage", 0)),
                physical_damage=int(weapon.get("physical_damage", 0)),
                magic_defense=int(weapon.get("magic_defense", 0)),
                physical_defense=int(weapon.get("physical_defense", 0)),
                mental_power=int(weapon.get("mental_power", 0)),
            )

        raw = self.config_manager.get_item_by_name(item_name)
        if not raw:
            return None

        itype = raw.get("type", "")
        subtype = raw.get("subtype", "")
        if itype == "法器":
            effects = raw.get("equip_effects") if isinstance(raw.get("equip_effects"), dict) else {}
            atk_eff = int(effects.get("attack", raw.get("atk", 0)))
            def_eff = int(effects.get("defense", raw.get("def", 0)))
            hp_eff = int(effects.get("max_hp", 0))

            # 精准区分兵器/防具槽位：防具归 armor，武器或攻势饰品归 weapon，防守饰品归 armor
            if subtype in ("防具", "armor") or any(k in item_name for k in ("甲", "袍", "衣", "铠", "盾")):
                mapped = "armor"
            elif subtype in ("武器", "weapon"):
                mapped = "weapon"
            else:
                mapped = "weapon" if atk_eff >= def_eff else "armor"

            return Item(
                item_id=str(raw.get("id", item_name)),
                name=raw["name"],
                item_type=mapped,
                description=raw.get("description", ""),
                rank=raw.get("rank", "凡品"),
                required_level_index=int(raw.get("required_level_index", 0)),
                magic_damage=int(raw.get("magic_damage", atk_eff)),
                physical_damage=int(raw.get("physical_damage", atk_eff)),
                magic_defense=int(raw.get("magic_defense", def_eff)),
                physical_defense=int(raw.get("physical_defense", def_eff)),
                mental_power=int(raw.get("mental_power", 0)),
                spiritual_qi=int(raw.get("spiritual_qi", hp_eff)),
                blood_qi=int(raw.get("blood_qi", hp_eff)),
            )

        if itype == "功法":
            rank_bonus = {
                "凡品": (0.05, 4, 45),
                "灵品": (0.08, 12, 80),
                "珍品": (0.10, 22, 110),
                "地品": (0.15, 60, 300),
                "天品": (0.18, 120, 500),
                "圣品": (0.20, 250, 850),
                "皇品": (0.25, 900, 3000),
                "帝品": (0.30, 3100, 9800),
            }
            exp_m, dmg_b, qi_b = rank_bonus.get(raw.get("rank", "凡品"), (0.05, 4, 45))
            is_main = subtype == "main_technique" or any(k in item_name for k in ("经", "诀", "大法"))
            return Item(
                item_id=str(raw.get("id", item_name)),
                name=raw["name"],
                item_type="main_technique" if is_main else "technique",
                description=raw.get("description", ""),
                rank=raw.get("rank", "凡品"),
                required_level_index=int(raw.get("required_level_index", 0)),
                magic_damage=int(raw.get("magic_damage", dmg_b)),
                physical_damage=int(raw.get("physical_damage", dmg_b)),
                magic_defense=int(raw.get("magic_defense", dmg_b // 2)),
                physical_defense=int(raw.get("physical_defense", dmg_b // 2)),
                exp_multiplier=float(raw.get("exp_multiplier", exp_m)),
                spiritual_qi=int(raw.get("spiritual_qi", qi_b)),
                blood_qi=int(raw.get("blood_qi", qi_b)),
            )
        return None

    def get_equipped_items(self, player: Player) -> List[Item]:
        # 管理员调小辅修槽位后，超出部分不再生效（保留最新装备的几本，与装满替换最早一本的规则一致）
        techs = player.get_techniques_list()
        techs = techs[max(0, len(techs) - self.max_techniques):] if self.max_techniques > 0 else []
        names = [player.weapon, player.armor, player.main_technique, *techs]
        items: List[Item] = []
        for n in names:
            if not n:
                continue
            item = self.resolve_item(n)
            if item:
                items.append(item)
        return items

    def equip(self, player: Player, item_name: str) -> Tuple[bool, str]:
        if not self.ring_manager.has_item(player, item_name, 1):
            return False, f"背包中没有「{item_name}」。"
        item = self.resolve_item(item_name)
        if not item:
            return False, f"「{item_name}」不是可装备的兵器、防具或功法。"
        if player.level_index < item.required_level_index:
            req_name = self.config_manager.get_level_name(
                item.required_level_index, player.cultivation_type
            )
            return False, f"装备「{item_name}」需要达到【{req_name}】境界。"

        ok, msg = self.ring_manager.remove_item(player, item_name, 1)
        if not ok:
            return False, msg

        old_item = ""
        if item.item_type == "weapon":
            old_item = player.weapon
            player.weapon = item_name
        elif item.item_type == "armor":
            old_item = player.armor
            player.armor = item_name
        elif item.item_type == "main_technique":
            old_item = player.main_technique
            player.main_technique = item_name
        else:
            techs = player.get_techniques_list()
            if item_name in techs:
                self.ring_manager.add_item(player, item_name, 1, force=True)
                return False, f"你已经装备了功法「{item_name}」。"
            if self.max_techniques <= 0:
                self.ring_manager.add_item(player, item_name, 1, force=True)
                return False, "当前未开放辅修功法槽位。"
            while len(techs) >= self.max_techniques:
                old_item = techs.pop(0)
                if len(techs) >= self.max_techniques:
                    self.ring_manager.add_item(player, old_item, 1, force=True)
            techs.append(item_name)
            player.set_techniques_list(techs)

        if old_item:
            self.ring_manager.add_item(player, old_item, 1, force=True)
            return True, f"已装备【{item_name}】（{item.get_attribute_display()}），旧装备「{old_item}」已放回背包。"
        return True, f"已装备【{item_name}】（{item.get_attribute_display()}）。"

    def unequip(self, player: Player, target: str) -> Tuple[bool, str]:
        key = target.strip()
        slot_map = {
            "武器": "weapon",
            "兵器": "weapon",
            "防具": "armor",
            "护甲": "armor",
            "心法": "main_technique",
            "主修心法": "main_technique",
        }
        removed_name = ""
        if key in slot_map:
            attr = slot_map[key]
            cur = getattr(player, attr)
            if not cur:
                return False, f"你的{key}槽位目前为空。"
            setattr(player, attr, "")
            removed_name = cur
        elif key == player.weapon and key:
            player.weapon = ""
            removed_name = key
        elif key == player.armor and key:
            player.armor = ""
            removed_name = key
        elif key == player.main_technique and key:
            player.main_technique = ""
            removed_name = key
        else:
            techs = player.get_techniques_list()
            if key in techs:
                techs.remove(key)
                player.set_techniques_list(techs)
                removed_name = key
            else:
                return False, f"未在装备栏中找到「{target}」（可填部位名：武器/防具/心法，或具体装备/功法名）。"

        self.ring_manager.add_item(player, removed_name, 1, force=True)
        return True, f"已卸下「{removed_name}」并放回背包。"
