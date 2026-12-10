"""修仙世界插件主入口（AstrBot v4.30+ 规范，全指令统一「修仙」前缀、内嵌 WebUI 管理面板）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, AsyncIterator

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, StarTools

from .config_manager import ConfigManager
from .core.breakthrough_manager import BreakthroughManager
from .core.cultivation_manager import CultivationManager
from .core.equipment_manager import EquipmentManager
from .core.game_settings import GameSettings
from .core.pill_manager import PillManager
from .core.shop_manager import ShopManager
from .core.storage_ring_manager import StorageRingManager
from .data.database import DataBase
from .handlers import GameplayHandlers, InventoryHandlers, PlayerHandlers
from .managers.adventure_manager import AdventureManager
from .managers.alchemy_manager import AlchemyManager
from .managers.combat_manager import CombatManager
from .managers.dual_cultivation_manager import DualCultivationManager
from .managers.ranking_manager import RankingManager
from .managers.spirit_farm_manager import SpiritFarmManager
from .webui import CultivationAdminAPI

PLUGIN_NAME = "astrbot_plugin_cultivation"
PLUGIN_VERSION = "1.3.0"


class CultivationPlugin(Star):
    """修仙世界主插件"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None):
        super().__init__(context)
        self.plugin_id = PLUGIN_NAME
        self.version = PLUGIN_VERSION
        self.plugin_dir = Path(__file__).resolve().parent
        self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.settings = GameSettings.from_config(config if isinstance(config, dict) else {})
        self.config_manager = ConfigManager(self.plugin_dir / "config")
        self.db = DataBase(self.data_dir / "cultivation.db")

        # 核心与玩法管理器
        self.cultivation_mgr = CultivationManager(self.config_manager, self.settings)
        self.ring_mgr = StorageRingManager(self.config_manager)
        self.equipment_mgr = EquipmentManager(self.config_manager, self.ring_mgr)
        self.pill_mgr = PillManager(self.config_manager)
        self.breakthrough_mgr = BreakthroughManager(
            self.config_manager, self.settings, self.pill_mgr
        )
        self.shop_mgr = ShopManager(
            self.db, self.config_manager, self.settings, self.ring_mgr, self.pill_mgr
        )
        self.alchemy_mgr = AlchemyManager(
            self.db, self.config_manager, self.ring_mgr, self.pill_mgr
        )
        self.adventure_mgr = AdventureManager(
            self.db,
            self.config_manager,
            self.settings,
            self.ring_mgr,
            self.pill_mgr,
            self.cultivation_mgr,
        )
        self.farm_mgr = SpiritFarmManager(
            self.db, self.config_manager, self.settings, self.ring_mgr, self.cultivation_mgr
        )
        self.combat_mgr = CombatManager(
            self.db, self.config_manager, self.equipment_mgr, self.pill_mgr, self.cultivation_mgr
        )
        self.dual_mgr = DualCultivationManager(self.db, self.config_manager, self.cultivation_mgr)
        self.ranking_mgr = RankingManager(
            self.db, self.config_manager, self.equipment_mgr, self.pill_mgr
        )

        # 指令处理器
        self.player_h = PlayerHandlers(self)
        self.inventory_h = InventoryHandlers(self)
        self.gameplay_h = GameplayHandlers(self)

        # 注册内嵌 WebUI 管理接口（热重载前先清理本插件旧路由）
        self.admin_api = CultivationAdminAPI(self)
        self._register_web_apis()

    def _register_web_apis(self) -> None:
        route_prefix = f"/{self.plugin_id}/"
        existing = getattr(self.context, "registered_web_apis", None)
        if isinstance(existing, list):
            existing[:] = [
                api for api in existing if not str(api[0]).startswith(route_prefix)
            ]
        if hasattr(self.context, "register_web_api"):
            self.admin_api.register(self.context, self.plugin_id)

    async def initialize(self) -> None:
        await self.db.connect()
        logger.info(f"[{PLUGIN_NAME}] v{PLUGIN_VERSION} 初始化完成，数据库: {self.db.db_path}")

    async def terminate(self) -> None:
        await self.db.close()
        logger.info(f"[{PLUGIN_NAME}] 已安全卸载并关闭数据库连接。")

    async def _guard(
        self, event: AstrMessageEvent, gen: AsyncIterator[Any]
    ) -> AsyncIterator[Any]:
        if self.db.conn is None:
            await self.db.connect()
        try:
            async for item in gen:
                yield item
        except OverflowError:
            yield event.plain_result("输入数值过大，请缩小后重试。")
        except Exception as exc:
            logger.error(f"[{PLUGIN_NAME}] 指令执行异常: {exc}", exc_info=True)
            yield event.plain_result("天机略有波动，指令执行失败，请稍后重试。")

    # ==================== 基础与修炼指令 ====================

    @filter.command("修仙帮助", alias={"修仙菜单", "修仙指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_help(event)):
            yield r

    @filter.command("修仙注册")
    async def cmd_register(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_register(event)):
            yield r

    @filter.command("修仙状态")
    async def cmd_status(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_status(event)):
            yield r

    @filter.command("修仙签到")
    async def cmd_check_in(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_check_in(event)):
            yield r

    @filter.command("修仙改名")
    async def cmd_rename(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_rename(event)):
            yield r

    @filter.command("修仙闭关")
    async def cmd_start_cultivation(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_start_cultivation(event)):
            yield r

    @filter.command("修仙出关")
    async def cmd_end_cultivation(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_end_cultivation(event)):
            yield r

    @filter.command("修仙重开")
    async def cmd_rebirth(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_rebirth(event)):
            yield r

    @filter.command("修仙飞升")
    async def cmd_ascend(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_ascend(event)):
            yield r

    @filter.command("修仙突破信息")
    async def cmd_breakthrough_info(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_breakthrough_info(event)):
            yield r

    @filter.command("修仙突破")
    async def cmd_breakthrough(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.player_h.handle_breakthrough(event)):
            yield r

    # ==================== 装备、丹药与炼丹指令 ====================

    @filter.command("修仙装备栏")
    async def cmd_equipment_list(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_equipment_list(event)):
            yield r

    @filter.command("修仙装备")
    async def cmd_equip(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_equip(event)):
            yield r

    @filter.command("修仙卸下")
    async def cmd_unequip(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_unequip(event)):
            yield r

    @filter.command("修仙丹药")
    async def cmd_pills(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_pills(event)):
            yield r

    @filter.command("修仙服丹")
    async def cmd_use_pill(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_use_pill(event)):
            yield r

    @filter.command("修仙丹药信息")
    async def cmd_pill_info(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_pill_info(event)):
            yield r

    @filter.command("修仙丹方")
    async def cmd_recipes(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_recipes(event)):
            yield r

    @filter.command("修仙炼丹")
    async def cmd_craft(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_craft(event)):
            yield r

    # ==================== 三阁商店与储物戒指令 ====================

    @filter.command("修仙丹阁")
    async def cmd_pill_pavilion(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_pill_pavilion(event)):
            yield r

    @filter.command("修仙器阁")
    async def cmd_weapon_pavilion(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_weapon_pavilion(event)):
            yield r

    @filter.command("修仙百宝阁")
    async def cmd_treasure_pavilion(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_treasure_pavilion(event)):
            yield r

    @filter.command("修仙购买")
    async def cmd_buy(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_buy(event)):
            yield r

    @filter.command("修仙物品信息")
    async def cmd_item_info(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_item_info(event)):
            yield r

    @filter.command("修仙储物戒")
    async def cmd_storage_ring(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_storage_ring(event)):
            yield r

    @filter.command("修仙换戒")
    async def cmd_upgrade_ring(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_upgrade_ring(event)):
            yield r

    @filter.command("修仙丢弃")
    async def cmd_discard(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_discard(event)):
            yield r

    @filter.command("修仙出售")
    async def cmd_sell_item(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_sell_item(event)):
            yield r

    @filter.command("修仙搜物")
    async def cmd_search(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_search(event)):
            yield r

    @filter.command("修仙赠予")
    async def cmd_gift(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_gift(event)):
            yield r

    # ==================== 统一历练系统指令 ====================

    @filter.command("修仙历练")
    async def cmd_adventure(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_adventure(event)):
            yield r

    @filter.command("修仙历练状态")
    async def cmd_adventure_status(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_adventure_status(event)):
            yield r

    @filter.command("修仙历练结算")
    async def cmd_adventure_finish(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_adventure_finish(event)):
            yield r

    @filter.command("修仙取消历练")
    async def cmd_adventure_cancel(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_adventure_cancel(event)):
            yield r

    # ==================== 独立随身灵田指令（QQ农场偷菜） ====================

    @filter.command("修仙灵田")
    async def cmd_farm_view(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_farm_view(event)):
            yield r

    @filter.command("修仙种子")
    async def cmd_seed_shop(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_seed_shop(event)):
            yield r

    @filter.command("修仙买种子")
    async def cmd_buy_seed(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_buy_seed(event)):
            yield r

    @filter.command("修仙种植")
    async def cmd_plant(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_plant(event)):
            yield r

    @filter.command("修仙收获")
    async def cmd_harvest(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_harvest(event)):
            yield r

    @filter.command("修仙除虫")
    async def cmd_clear_pests(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_clear_pests(event)):
            yield r

    @filter.command("修仙铲除")
    async def cmd_shovel(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_shovel(event)):
            yield r

    @filter.command("修仙开垦灵田")
    async def cmd_unlock_plot(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_unlock_plot(event)):
            yield r

    @filter.command("修仙改良灵土")
    async def cmd_upgrade_soil(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_upgrade_soil(event)):
            yield r

    @filter.command("修仙浇水")
    async def cmd_water(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_water(event)):
            yield r

    @filter.command("修仙偷菜")
    async def cmd_steal(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_steal(event)):
            yield r

    @filter.command("修仙服用灵草")
    async def cmd_eat_herb(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_eat_herb(event)):
            yield r

    @filter.command("修仙出售灵草")
    async def cmd_sell_herb(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_sell_herb(event)):
            yield r

    @filter.command("修仙锁草")
    async def cmd_lock_herb(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_lock_herb(event)):
            yield r

    @filter.command("修仙解草")
    async def cmd_unlock_herb(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_unlock_herb(event)):
            yield r

    @filter.command("修仙灵草")
    async def cmd_herb_list(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_herb_list(event)):
            yield r

    # ==================== PVP / 双修 / 排行榜指令 ====================

    @filter.command("修仙切磋")
    async def cmd_spar(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_spar(event)):
            yield r

    @filter.command("修仙决斗")
    async def cmd_duel(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_duel(event)):
            yield r

    @filter.command("修仙施毒")
    async def cmd_poison(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.inventory_h.handle_poison(event)):
            yield r

    @filter.command("修仙双修")
    async def cmd_dual_request(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_dual_request(event)):
            yield r

    @filter.command("修仙接受双修")
    async def cmd_dual_accept(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_dual_accept(event)):
            yield r

    @filter.command("修仙拒绝双修")
    async def cmd_dual_reject(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_dual_reject(event)):
            yield r

    @filter.command("修仙排行")
    async def cmd_ranking(self, event: AstrMessageEvent):
        async for r in self._guard(event, self.gameplay_h.handle_ranking(event)):
            yield r
