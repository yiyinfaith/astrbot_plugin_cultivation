"""修仙商店管理器（丹药区、兵器区、百宝区三个货架）：完整读取 GameSettings 配置并原子扣库存。"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..data.database import DataBase
from ..models import Player
from ..utils.common import did_you_mean
from .game_settings import GameSettings
from .pill_manager import PillManager
from .storage_ring_manager import StorageRingManager


PAVILIONS = {
    "pill_pavilion": "丹药区",
    "weapon_pavilion": "兵器区",
    "treasure_pavilion": "百宝区",
}

# 每次货架刷新内单人限购：丹药、材料按「消耗品」限购，其余按「其他商品」限购（均可配置）
CONSUMABLE_CATEGORIES = ("丹药", "材料")


class ShopManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        settings: GameSettings,
        ring_manager: StorageRingManager,
        pill_manager: PillManager,
    ):
        self.db = db
        self.config_manager = config_manager
        self.settings = settings
        self.ring_manager = ring_manager
        self.pill_manager = pill_manager

    def personal_limit(self, category: str) -> int:
        if category in CONSUMABLE_CATEGORIES:
            return int(self.settings.shop_limit_consumable)
        return int(self.settings.shop_limit_other)

    def _build_pool(self, shop_id: str) -> List[Dict[str, Any]]:
        if shop_id == "pill_pavilion":
            pool = []
            legacy = [
                it for it in self.config_manager.items_config.values()
                if it.get("type") == "丹药" and it.get("name")
            ]
            for p in (
                *self.config_manager.pills_config,
                *self.config_manager.exp_pills_config,
                *self.config_manager.utility_pills_config,
                *legacy,
            ):
                if int(p.get("price", 0)) > 0 and int(p.get("shop_weight", 100)) > 0:
                    pool.append(
                        {
                            "name": p["name"],
                            "rank": p.get("rank", "凡品"),
                            "base_price": int(p["price"]),
                            "weight": max(1, int(p.get("shop_weight", 100))),
                            "category": "丹药",
                            "description": self.pill_manager.describe_pill(
                                self.config_manager.get_pill_by_name(p["name"]) or p
                            ),
                        }
                    )
            return pool

        if shop_id == "weapon_pavilion":
            return [
                {
                    "name": w["name"],
                    "rank": w.get("rank", "凡品"),
                    "base_price": max(50, int(w.get("price", 500))),
                    "weight": max(1, int(w.get("shop_weight", 100))),
                    "category": "兵器",
                    "description": w.get("description", ""),
                }
                for w in self.config_manager.weapons_config
                if w.get("name")
            ]

        # 百宝区：防具/法器/功法/背包/部分高级材料
        pool = []
        for r in self.config_manager.storage_rings_config:
            if int(r.get("price", 0)) > 0:
                pool.append(
                    {
                        "name": r["name"],
                        "rank": r.get("rank", "灵品"),
                        "base_price": int(r["price"]),
                        "weight": max(10, int(r.get("shop_weight", 200))),
                        "category": "背包",
                        "description": f"容量 {r.get('capacity', 20)} 格",
                    }
                )
        for item in self.config_manager.items_config.values():
            t = item.get("type", "")
            w = int(item.get("shop_weight", 0))
            if t in ("法器", "功法", "材料") and w > 0 and int(item.get("price", 0)) > 0:
                pool.append(
                    {
                        "name": item["name"],
                        "rank": item.get("rank", "凡品"),
                        "base_price": int(item["price"]),
                        "weight": w,
                        "category": t,
                        "description": item.get("description", ""),
                    }
                )
        return pool

    def _target_count(self, shop_id: str) -> int:
        if shop_id == "pill_pavilion":
            return self.settings.shop_pill_count
        if shop_id == "weapon_pavilion":
            return self.settings.shop_weapon_count
        return self.settings.shop_treasure_count

    def _generate_items(self, shop_id: str) -> List[Dict[str, Any]]:
        pool = self._build_pool(shop_id)
        if not pool:
            return []
        count = min(self._target_count(shop_id), len(pool))
        selected: List[Dict[str, Any]] = []
        remaining = list(pool)
        for _ in range(count):
            weights = [x["weight"] for x in remaining]
            pick = random.choices(remaining, weights=weights, k=1)[0]
            remaining.remove(pick)
            discount = round(
                random.uniform(self.settings.shop_discount_min, self.settings.shop_discount_max), 2
            )
            price = max(10, int(pick["base_price"] * discount))
            st = self.settings
            if pick["category"] == "丹药":
                stock = random.randint(st.shop_pill_stock_min, st.shop_pill_stock_max)
            else:
                stock = random.randint(st.shop_other_stock_min, st.shop_other_stock_max)
            selected.append(
                {
                    "name": pick["name"],
                    "rank": pick["rank"],
                    "category": pick["category"],
                    "base_price": pick["base_price"],
                    "price": price,
                    "discount": discount,
                    "stock": stock,
                    "description": pick["description"],
                }
            )
        return selected

    async def get_or_refresh_pavilion(
        self, shop_id: str, *, force_refresh: bool = False
    ) -> Tuple[int, List[Dict[str, Any]]]:
        now = int(time.time())
        refresh_interval = self.settings.shop_refresh_hours * 3600
        last_ts, items = await self.db.get_shop_data(shop_id)
        if force_refresh or not items or (now - last_ts) >= refresh_interval:
            items = self._generate_items(shop_id)
            await self.db.save_shop_data(shop_id, now, items)
            return now, items
        return last_ts, items

    async def refresh_all(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for sid in PAVILIONS:
            _, items = await self.get_or_refresh_pavilion(sid, force_refresh=True)
            counts[sid] = len(items)
        return counts

    async def buy_item(self, user_id: str, item_name: str, count: int = 1) -> Tuple[bool, str]:
        if count <= 0:
            return False, "购买数量必须大于 0。"
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"

            found_shop_id: Optional[str] = None
            found_items: List[Dict[str, Any]] = []
            found_ts = 0
            target_entry: Optional[Dict[str, Any]] = None

            for sid in PAVILIONS:
                ts, items = await self.get_or_refresh_pavilion(sid)
                for entry in items:
                    if entry.get("name") == item_name:
                        found_shop_id = sid
                        found_items = items
                        found_ts = ts
                        target_entry = entry
                        break
                if target_entry:
                    break

            if not target_entry or not found_shop_id:
                cm = self.config_manager
                if cm.resolve_item_name(item_name):
                    return False, (
                        f"「{item_name}」现在不在货架上（货架每 {self.settings.shop_refresh_hours} 小时刷新，"
                        "有些物品只能靠历练或炼丹获得），可发送「修仙商店」查看当前货架。"
                    )
                hint = did_you_mean(item_name, cm.all_item_names())
                return False, f"商店里没有「{item_name}」这件物品。{hint or '可发送「修仙商店」查看当前货架。'}"

            stock = int(target_entry.get("stock", 0))
            if stock < count:
                return False, f"「{item_name}」库存不足（剩余 {stock}）。"

            limit = self.personal_limit(str(target_entry.get("category", "")))
            counter_key = f"shop_buy:{found_shop_id}:{item_name}"
            bought = await self.db.get_daily_counter(user_id, counter_key, str(found_ts))
            if bought + count > limit:
                left = max(0, limit - bought)
                return False, f"「{item_name}」本轮货架每人限购 {limit} 件，你已购 {bought} 件，还可购 {left} 件，待货架刷新后再来。"

            total_cost = int(target_entry["price"]) * count
            if player.gold < total_cost:
                return False, f"灵石不足！购买 {item_name} x{count} 需要 {total_cost:,} 灵石（当前 {player.gold:,}）。"

            # 发放物品（丹药与其他物品都放入背包）
            if self.config_manager.is_pill(item_name):
                self.pill_manager.add_pill(player, item_name, count)
                dest = "背包"
            else:
                ok, err = self.ring_manager.add_item(player, item_name, count)
                if not ok:
                    return False, err
                dest = "背包"

            player.gold -= total_cost
            target_entry["stock"] = stock - count
            await self.db.increment_daily_counter(user_id, counter_key, str(found_ts), count)
            await self.db.save_shop_data(found_shop_id, found_ts, found_items)
            await self.db.update_player(player)

            return (
                True,
                (
                    f"🛒 购买成功！\n"
                    f"获得：{item_name} x{count}（已存入{dest}）\n"
                    f"消耗：{total_cost:,} 灵石｜剩余灵石：{player.gold:,}"
                ),
            )
