"""炼丹系统：全面消耗随身灵田灵草，原子扣材产出丹药，彻底修复白嫖漏洞。"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.pill_manager import PillManager
from ..core.storage_ring_manager import StorageRingManager
from ..data.database import DataBase
from ..models import Player


class AlchemyManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        ring_manager: StorageRingManager,
        pill_manager: PillManager,
    ):
        self.db = db
        self.config_manager = config_manager
        self.ring_manager = ring_manager
        self.pill_manager = pill_manager

    def format_recipes(self, player: Player) -> str:
        recipes = self.config_manager.alchemy_recipes
        if not recipes:
            return "当前暂无可用丹方。"
        lines = ["🔥 【丹道配方一览】", "用法：修仙炼丹 <丹药名> [炼制次数]", ""]
        for r in recipes:
            req_lv = int(r.get("level_required", 0))
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            lock = "✅" if player.level_index >= req_lv else f"🔒需{req_name}"
            mats = " + ".join(f"{k}×{v}" for k, v in r.get("materials", {}).items())
            lines.append(
                f"{r['id']}. {r['name']}（成功率 {r['success_rate']}%）{lock}\n"
                f"   配方：{mats}"
            )
        return "\n".join(lines)

    def _find_recipe(self, query: str) -> Optional[Dict[str, Any]]:
        q = query.strip()
        for r in self.config_manager.alchemy_recipes:
            if q == r["name"] or q == str(r["id"]):
                return r
        return None

    async def craft(self, user_id: str, recipe_query: str, times: int = 1) -> Tuple[bool, str]:
        times = max(1, min(20, int(times)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            recipe = self._find_recipe(recipe_query)
            if not recipe:
                return False, f"未找到丹方「{recipe_query}」，请发送「修仙丹方」查看。"

            req_lv = int(recipe.get("level_required", 0))
            if player.level_index < req_lv:
                need = self.config_manager.get_level_name(req_lv, player.cultivation_type)
                return False, f"炼制【{recipe['name']}】需要达到【{need}】境界。"

            mats: Dict[str, int] = recipe.get("materials", {})
            gold_need = int(mats.get("灵石", 0)) * times
            if player.gold < gold_need:
                return False, f"灵石不足！炼制 {times} 炉需要 {gold_need:,} 灵石（当前 {player.gold:,}）。"

            for mat_name, per_cnt in mats.items():
                if mat_name == "灵石":
                    continue
                total_need = int(per_cnt) * times
                have = self.ring_manager.get_item_count(player, mat_name)
                if have < total_need:
                    return (
                        False,
                        f"储物戒中【{mat_name}】不足！需要 {total_need}，当前仅有 {have}（可通过随身灵田种植获取）。",
                    )

            # 原子扣除全部材料与灵石
            player.gold -= gold_need
            for mat_name, per_cnt in mats.items():
                if mat_name == "灵石":
                    continue
                self.ring_manager.remove_item(player, mat_name, int(per_cnt) * times)

            # 境界略微提高成丹率（封顶 96%）
            rate = min(96, int(recipe.get("success_rate", 75)) + max(0, player.level_index - req_lv))
            success_cnt = sum(1 for _ in range(times) if random.randint(1, 100) <= rate)
            fail_cnt = times - success_cnt
            if success_cnt > 0:
                self.pill_manager.add_pill(player, recipe["name"], success_cnt)

            await self.db.update_player(player)

            if times == 1:
                if success_cnt == 1:
                    return True, f"🔥 丹火熄灭，丹香四溢！成功炼成【{recipe['name']}】x1（已存入丹药背包）。"
                return True, f"💨 炉火失控，一炉【{recipe['name']}】化作焦灰，材料已损耗。"
            return (
                True,
                (
                    f"🔥 批量炼制【{recipe['name']}】{times} 炉完成（单炉成功率 {rate}%）：\n"
                    f"成丹：{success_cnt} 颗（已存入丹药背包）｜炸炉：{fail_cnt} 次"
                ),
            )
