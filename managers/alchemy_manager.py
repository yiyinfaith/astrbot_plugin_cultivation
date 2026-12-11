"""炼丹系统：全面消耗随身灵田灵草，支持单炉多丹与破境丹自炼，确保炼丹正收益。"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.game_settings import GameSettings
from ..core.pill_manager import PillManager
from ..core.storage_ring_manager import StorageRingManager
from ..data.database import DataBase
from ..models import Player
from ..utils.common import did_you_mean


class AlchemyManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        ring_manager: StorageRingManager,
        pill_manager: PillManager,
        settings: Optional[GameSettings] = None,
    ):
        self.db = db
        self.config_manager = config_manager
        self.ring_manager = ring_manager
        self.pill_manager = pill_manager
        self.settings = settings or GameSettings()

    def format_recipes(self, player: Player, arg: str = "") -> str:
        recipes = list(self.config_manager.alchemy_recipes)
        if not recipes:
            return "当前暂无可用丹方。"
        flt = ""
        picked = []
        for t in (arg or "").split():
            if t in ("可炼", "可炼制", "已解锁"):
                flt = "可炼"
            elif t in ("破境", "突破", "破境丹"):
                flt = "破境"
            else:
                r = self._find_recipe(t)
                if not r:
                    hint = did_you_mean(t, [x["name"] for x in recipes])
                    return (
                        f"没有「{t}」这个丹方或筛选。{hint}\n"
                        "用法：修仙丹方（全部）｜修仙丹方 可炼｜修仙丹方 破境｜修仙丹方 <丹药名或编号>"
                    )
                picked.append(r)
        if picked:
            recipes = picked
        if flt == "可炼":
            recipes = [r for r in recipes if player.level_index >= int(r.get("level_required", 0))]
        elif flt == "破境":
            recipes = [r for r in recipes
                       if (self.config_manager.get_pill_by_name(r["name"]) or {}).get("subtype") == "breakthrough"]
        if not recipes:
            return "没有符合条件的丹方。"
        title = {"可炼": "（可炼制）", "破境": "（破境丹）"}.get(flt, "")
        lines = [f"🔥 【丹道配方一览{title}】共 {len(recipes)} 张",
                 "用法：修仙炼丹 <丹药名或编号> [次数]｜修仙丹方 [可炼|破境|丹药名]", ""]
        for r in recipes:
            req_lv = int(r.get("level_required", 0))
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            lock = "✅" if player.level_index >= req_lv else f"🔒需{req_name}"
            mats = " + ".join(f"{k}×{v}" for k, v in r.get("materials", {}).items())
            out_cnt = int(r.get("output_count", 1))
            out_tag = f"×{out_cnt}" if out_cnt > 1 else ""
            lines.append(
                f"{r['id']}. {r['name']}{out_tag}（成功率 {r['success_rate']}%）{lock}\n"
                f"   配方：{mats}"
            )
        return "\n".join(lines)

    def recipe_for(self, pill_name: str) -> Optional[Dict[str, Any]]:
        return next((r for r in self.config_manager.alchemy_recipes if r.get("name") == pill_name), None)

    def recipes_using(self, material: str) -> List[str]:
        return [r["name"] for r in self.config_manager.alchemy_recipes if material in r.get("materials", {})]

    def format_recipe_line(self, r: Dict[str, Any], player: Optional[Player]) -> str:
        req_lv = int(r.get("level_required", 0))
        req_name = self.config_manager.get_level_name(req_lv)
        mats = " + ".join(f"{k}×{v}" for k, v in r.get("materials", {}).items())
        out_cnt = int(r.get("output_count", 1))
        lock = "" if player is None else ("✅" if player.level_index >= req_lv else f"🔒需{req_name}")
        return f"丹方：{mats}｜一炉 {out_cnt} 颗｜成功率 {r['success_rate']}%｜炼制境界 {req_name if req_lv else '不限'} {lock}".rstrip()

    def _find_recipe(self, query: str) -> Optional[Dict[str, Any]]:
        q = query.strip()
        for r in self.config_manager.alchemy_recipes:
            if q == r["name"] or q == str(r["id"]):
                return r
        return None

    async def craft(self, user_id: str, recipe_query: str, times: int = 1) -> Tuple[bool, str]:
        times = max(1, min(int(self.settings.craft_max_batch), int(times)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            recipe = self._find_recipe(recipe_query)
            if not recipe:
                total = len(self.config_manager.alchemy_recipes)
                hint = did_you_mean(recipe_query, [r["name"] for r in self.config_manager.alchemy_recipes])
                return False, (
                    f"未找到丹方「{recipe_query}」。{hint}\n"
                    f"可填丹药名或丹方编号（1~{total}），发送「修仙丹方」查看全部丹方。"
                )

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
                        f"背包中【{mat_name}】不足！需要 {total_need}，当前仅有 {have}（可通过随身灵田种植获取）。",
                    )

            player.gold -= gold_need
            for mat_name, per_cnt in mats.items():
                if mat_name == "灵石":
                    continue
                self.ring_manager.remove_item(player, mat_name, int(per_cnt) * times)

            st = self.settings
            rate = min(
                int(st.craft_success_cap),
                int(recipe.get("success_rate", 75)) + max(0, player.level_index - req_lv) * int(st.craft_level_bonus),
            )
            per_output = max(1, int(recipe.get("output_count", 1)))
            success_batches = sum(1 for _ in range(times) if random.randint(1, 100) <= rate)
            fail_batches = times - success_batches
            total_pills = success_batches * per_output
            if total_pills > 0:
                self.pill_manager.add_pill(player, recipe["name"], total_pills)

            await self.db.update_player(player)

            if times == 1:
                if success_batches == 1:
                    return True, f"🔥 丹火熄灭，丹香四溢！成功炼成【{recipe['name']}】x{total_pills}（已放入背包）。"
                return True, f"💨 炉火失控，一炉【{recipe['name']}】化作焦灰，材料已损耗。"
            return (
                True,
                (
                    f"🔥 批量炼制【{recipe['name']}】{times} 炉完成（单炉成功率 {rate}%）：\n"
                    f"成炉：{success_batches} 炉，共得【{recipe['name']}】x{total_pills}（已放入背包）｜炸炉：{fail_batches} 次"
                ),
            )
