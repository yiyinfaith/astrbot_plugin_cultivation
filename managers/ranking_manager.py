"""排行榜管理器：仅保留境界榜、战力榜、灵石榜与灵田偷菜榜。"""

from __future__ import annotations

from typing import Any, Dict, List

from ..config_manager import ConfigManager
from ..core.equipment_manager import EquipmentManager
from ..core.pill_manager import PillManager
from ..data.database import DataBase


class RankingManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        equipment_manager: EquipmentManager,
        pill_manager: PillManager,
    ):
        self.db = db
        self.config_manager = config_manager
        self.equipment_manager = equipment_manager
        self.pill_manager = pill_manager

    RANK_KINDS = frozenset({
        "境界", "修为", "等级", "战力", "战斗", "power", "灵石", "财富", "gold", "偷菜", "灵田", "药园",
    })

    async def get_ranking(self, kind: str = "境界", limit: int = 10) -> List[Dict[str, Any]]:
        k = kind.strip()
        if k in ("偷菜", "灵田", "药园"):
            rows = await self.db.get_all_farm_summaries()
            rows.sort(
                key=lambda x: (x["steal_success_count"], x["water_help_count"], x["unlocked_plots"]),
                reverse=True,
            )
            return [
                {
                    "rank": idx + 1,
                    "user_id": r["user_id"],
                    "user_name": r["user_name"],
                    "steal_success": r["steal_success_count"],
                    "water_help": r["water_help_count"],
                    "unlocked_plots": r["unlocked_plots"],
                    "soil_level": r["soil_level"],
                }
                for idx, r in enumerate(rows[:limit])
            ]

        players = await self.db.get_all_players()
        enriched: List[Dict[str, Any]] = []
        for p in players:
            eq = self.equipment_manager.get_equipped_items(p)
            mults = self.pill_manager.get_active_multipliers(p)
            power = p.get_combat_power(eq, mults)
            asc = int(p.ascension or 0)
            lv_name = p.get_level(self.config_manager)
            enriched.append(
                {
                    "user_id": p.user_id,
                    "user_name": p.user_name,
                    "level_index": p.level_index,
                    "ascension": asc,
                    "level_name": f"{asc}转·{lv_name}" if asc > 0 else lv_name,
                    "cultivation_type": p.cultivation_type,
                    "experience": p.experience,
                    "gold": p.gold,
                    "power": power,
                }
            )

        if k in ("战力", "战斗", "power"):
            enriched.sort(key=lambda x: (x["power"], x["ascension"], x["level_index"]), reverse=True)
        elif k in ("灵石", "财富", "gold"):
            enriched.sort(key=lambda x: (x["gold"], x["ascension"], x["level_index"]), reverse=True)
        else:
            enriched.sort(key=lambda x: (x["ascension"], x["level_index"], x["experience"]), reverse=True)

        for idx, item in enumerate(enriched[:limit]):
            item["rank"] = idx + 1
        return enriched[:limit]

    async def format_ranking_text(self, kind: str = "境界", limit: int = 10) -> str:
        k = kind.strip() or "境界"
        rows = await self.get_ranking(k, limit)
        if not rows:
            return "目前尚无修士入榜。"

        medals = ["🥇", "🥈", "🥉"]
        if k in ("偷菜", "灵田", "药园"):
            lines = ["🥬 【修仙偷菜榜 · 药园妙手】"]
            for r in rows:
                prefix = medals[r["rank"] - 1] if r["rank"] <= 3 else f"{r['rank']}."
                soil = self.config_manager.get_soil_level(r["soil_level"])["name"]
                lines.append(
                    f"{prefix} {r['user_name']}｜顺手牵羊 {r['steal_success']} 次｜浇水 {r['water_help']} 次｜{r['unlocked_plots']}块{soil}"
                )
            return "\n".join(lines)

        if k in ("战力", "战斗", "power"):
            title = "⚔️ 【修仙战力榜】"
            fmt = lambda r: f"{r['user_name']}｜战力 {r['power']:,}（{r['level_name']}）"
        elif k in ("灵石", "财富", "gold"):
            title = "💎 【修仙灵石榜】"
            fmt = lambda r: f"{r['user_name']}｜{r['gold']:,} 灵石（{r['level_name']}）"
        else:
            title = "🏔️ 【修仙境界榜】"
            fmt = lambda r: f"{r['user_name']}｜{r['level_name']}（修为 {r['experience']:,}）"

        lines = [title]
        for r in rows:
            prefix = medals[r["rank"] - 1] if r["rank"] <= 3 else f"{r['rank']}."
            lines.append(f"{prefix} {fmt(r)}")
        lines.append("\n可查看：修仙排行 境界 / 战力 / 灵石 / 偷菜")
        return "\n".join(lines)
