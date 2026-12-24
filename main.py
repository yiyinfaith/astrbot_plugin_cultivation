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
from .models import configure_ascension
from .utils.forward import maybe_forward
from .webui import CultivationAdminAPI

PLUGIN_NAME = "astrbot_plugin_cultivation"
PLUGIN_VERSION = "1.0.2"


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
        configure_ascension(self.settings.ascension_attr_bonus, self.settings.ascension_bonus_cap)
        self.config_manager = ConfigManager(self.plugin_dir / "config")
        self.db = DataBase(self.data_dir / "cultivation.db")

        # 核心与玩法管理器
        self.cultivation_mgr = CultivationManager(self.config_manager, self.settings)
        self.ring_mgr = StorageRingManager(self.config_manager)
        self.equipment_mgr = EquipmentManager(self.config_manager, self.ring_mgr, self.settings)
        self.pill_mgr = PillManager(self.config_manager, self.settings)
        self.breakthrough_mgr = BreakthroughManager(
            self.config_manager, self.settings, self.pill_mgr
        )
        self.shop_mgr = ShopManager(
            self.db, self.config_manager, self.settings, self.ring_mgr, self.pill_mgr
        )
        self.alchemy_mgr = AlchemyManager(
            self.db, self.config_manager, self.ring_mgr, self.pill_mgr, self.settings
        )
        self.adventure_mgr = AdventureManager(
            self.db,
            self.config_manager,
            self.settings,
            self.ring_mgr,
            self.pill_mgr,
            self.cultivation_mgr,
            self.equipment_mgr,
        )
        self.farm_mgr = SpiritFarmManager(
            self.db, self.config_manager, self.settings, self.ring_mgr, self.cultivation_mgr
        )
        self.combat_mgr = CombatManager(
            self.db, self.config_manager, self.equipment_mgr, self.pill_mgr, self.cultivation_mgr,
            settings=self.settings,
        )
        self.dual_mgr = DualCultivationManager(
            self.db, self.config_manager, self.cultivation_mgr, settings=self.settings
        )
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
                yield maybe_forward(
                    event, item, self.settings.forward_min_lines, self.settings.forward_max_chars
                )
        except OverflowError:
            yield event.plain_result("输入数值过大，请缩小后重试。")
        except Exception as exc:
            logger.error(f"[{PLUGIN_NAME}] 指令执行异常: {exc}", exc_info=True)
            yield event.plain_result("天机略有波动，指令执行失败，请稍后重试。")

    # ==================== 基础与修炼指令 ====================

    @filter.command("修仙帮助", alias={"修仙菜单", "修仙指令"})
    async def cmd_help(self, event: AstrMessageEvent):
        """查看修仙世界全部指令的帮助图"""
        async for r in self._guard(event, self.player_h.handle_help(event)):
            yield r

    @filter.command("修仙注册")
    async def cmd_register(self, event: AstrMessageEvent):
        """踏入仙途，随机灵根并获赠灵田与种子（道号默认取昵称）"""
        async for r in self._guard(event, self.player_h.handle_register(event)):
            yield r

    @filter.command("修仙状态")
    async def cmd_status(self, event: AstrMessageEvent):
        """查看境界、修为、装备、灵石、增益、今日次数与冷却"""
        async for r in self._guard(event, self.player_h.handle_status(event)):
            yield r

    @filter.command("修仙签到")
    async def cmd_check_in(self, event: AstrMessageEvent):
        """每日签到，领取灵石与修为"""
        async for r in self._guard(event, self.player_h.handle_check_in(event)):
            yield r

    @filter.command("修仙改名")
    async def cmd_rename(self, event: AstrMessageEvent):
        """修改道号。用法：修仙改名 <新道号>"""
        async for r in self._guard(event, self.player_h.handle_rename(event)):
            yield r

    @filter.command("修仙闭关")
    async def cmd_start_cultivation(self, event: AstrMessageEvent):
        """开始闭关，挂机积累修为"""
        async for r in self._guard(event, self.player_h.handle_start_cultivation(event)):
            yield r

    @filter.command("修仙出关")
    async def cmd_end_cultivation(self, event: AstrMessageEvent):
        """结束闭关并结算修为"""
        async for r in self._guard(event, self.player_h.handle_end_cultivation(event)):
            yield r

    @filter.command("修仙飞升")
    async def cmd_ascend(self, event: AstrMessageEvent):
        """登顶圆满后转世重修，保留物品并获永久属性加成"""
        async for r in self._guard(event, self.player_h.handle_ascend(event)):
            yield r

    @filter.command("修仙突破")
    async def cmd_breakthrough(self, event: AstrMessageEvent):
        """尝试突破当前境界，可服破境丹提高成功率。用法：修仙突破 [破境丹名]"""
        async for r in self._guard(event, self.player_h.handle_breakthrough(event)):
            yield r

    # ==================== 装备、丹药与炼丹指令 ====================

    @filter.command("修仙使用")
    async def cmd_use(self, event: AstrMessageEvent):
        """服用丹药、穿戴装备、更换背包、吃灵草或播种。用法：修仙使用 <名> [数量]"""
        async for r in self._guard(event, self.inventory_h.handle_use(event)):
            yield r

    @filter.command("修仙卸下")
    async def cmd_unequip(self, event: AstrMessageEvent):
        """卸下装备放回背包。用法：修仙卸下 <部位|名>"""
        async for r in self._guard(event, self.inventory_h.handle_unequip(event)):
            yield r

    @filter.command("修仙丹方")
    async def cmd_recipes(self, event: AstrMessageEvent):
        """查看丹方与所需材料。用法：修仙丹方 [可炼|破境|丹药名]"""
        async for r in self._guard(event, self.inventory_h.handle_recipes(event)):
            yield r

    @filter.command("修仙炼丹")
    async def cmd_craft(self, event: AstrMessageEvent):
        """消耗材料与灵石炼制丹药。用法：修仙炼丹 <丹药名|编号> [次数]"""
        async for r in self._guard(event, self.inventory_h.handle_craft(event)):
            yield r

    # ==================== 商店与背包指令 ====================

    @filter.command("修仙商店")
    async def cmd_shop(self, event: AstrMessageEvent):
        """查看商店货架与价格。用法：修仙商店 [丹药|兵器|百宝|种子]"""
        async for r in self._guard(event, self.inventory_h.handle_shop(event)):
            yield r

    @filter.command("修仙购买")
    async def cmd_buy(self, event: AstrMessageEvent):
        """购买商店货物或灵草种子。用法：修仙购买 <名> [数量]"""
        async for r in self._guard(event, self.inventory_h.handle_buy(event)):
            yield r

    @filter.command("修仙物品信息")
    async def cmd_item_info(self, event: AstrMessageEvent):
        """查询任意物品的效果、回收价与持有数。用法：修仙物品信息 <名>"""
        async for r in self._guard(event, self.inventory_h.handle_item_info(event)):
            yield r

    @filter.command("修仙背包")
    async def cmd_storage_ring(self, event: AstrMessageEvent):
        """查看背包物品与可回收灵石。用法：修仙背包 [分类|关键词]"""
        async for r in self._guard(event, self.inventory_h.handle_storage_ring(event)):
            yield r

    @filter.command("修仙出售")
    async def cmd_sell_item(self, event: AstrMessageEvent):
        """出售物品，不写数量只卖 1 个。用法：修仙出售 <名> [数量]，或 修仙出售 全部灵草"""
        async for r in self._guard(event, self.inventory_h.handle_sell_item(event)):
            yield r

    @filter.command("修仙锁定")
    async def cmd_lock_item(self, event: AstrMessageEvent):
        """锁定物品，防止误卖误送；不填名查看已锁定列表。用法：修仙锁定 [名]"""
        async for r in self._guard(event, self.inventory_h.handle_lock_item(event)):
            yield r

    @filter.command("修仙解锁")
    async def cmd_unlock_item(self, event: AstrMessageEvent):
        """解除物品锁定。用法：修仙解锁 <名>"""
        async for r in self._guard(event, self.inventory_h.handle_unlock_item(event)):
            yield r

    @filter.command("修仙赠送")
    async def cmd_gift(self, event: AstrMessageEvent):
        """赠送物品给道友。用法：修仙赠送 @道友 <名> [数量]"""
        async for r in self._guard(event, self.inventory_h.handle_gift(event)):
            yield r

    # ==================== 统一历练系统指令 ====================

    @filter.command("修仙历练")
    async def cmd_adventure(self, event: AstrMessageEvent):
        """查看地图、启程历练或结算收获。用法：修仙历练 [地图] [短途|中途|长途]，或 修仙历练 取消"""
        async for r in self._guard(event, self.gameplay_h.handle_adventure(event)):
            yield r

    # ==================== 独立随身灵田指令（QQ农场偷菜） ====================

    @filter.command("修仙灵田")
    async def cmd_farm_view(self, event: AstrMessageEvent):
        """查看自己或道友的灵田，可扩地升级。用法：修仙灵田 [@道友|开垦|改良]"""
        async for r in self._guard(event, self.gameplay_h.handle_farm_view(event)):
            yield r

    @filter.command("修仙种植")
    async def cmd_plant(self, event: AstrMessageEvent):
        """在空闲地块播种灵草。用法：修仙种植 <名> [数量]"""
        async for r in self._guard(event, self.gameplay_h.handle_plant(event)):
            yield r

    @filter.command("修仙收获")
    async def cmd_harvest(self, event: AstrMessageEvent):
        """一键除虫、收获成熟灵草并清理枯萎地块"""
        async for r in self._guard(event, self.gameplay_h.handle_harvest(event)):
            yield r

    @filter.command("修仙除虫")
    async def cmd_clear_pests(self, event: AstrMessageEvent):
        """帮道友清除灵田害虫，获得答谢。用法：修仙除虫 @道友"""
        async for r in self._guard(event, self.gameplay_h.handle_clear_pests(event)):
            yield r

    @filter.command("修仙浇水")
    async def cmd_water(self, event: AstrMessageEvent):
        """帮道友的灵草加速成熟，获得答谢。用法：修仙浇水 @道友"""
        async for r in self._guard(event, self.gameplay_h.handle_water(event)):
            yield r

    @filter.command("修仙偷菜")
    async def cmd_steal(self, event: AstrMessageEvent):
        """偷取道友灵田里的成熟灵草，失败会被通报。用法：修仙偷菜 @道友"""
        async for r in self._guard(event, self.gameplay_h.handle_steal(event)):
            yield r

    # ==================== PVP / 双修 / 排行榜指令 ====================

    @filter.command("修仙决斗")
    async def cmd_duel(self, event: AstrMessageEvent):
        """与道友按战力切磋，败者损失修为与灵石。用法：修仙决斗 @道友"""
        async for r in self._guard(event, self.gameplay_h.handle_duel(event)):
            yield r

    @filter.command("修仙施毒")
    async def cmd_poison(self, event: AstrMessageEvent):
        """对道友施放毒丹。用法：修仙施毒 @道友 <毒丹名>"""
        async for r in self._guard(event, self.inventory_h.handle_poison(event)):
            yield r

    @filter.command("修仙双修")
    async def cmd_dual_request(self, event: AstrMessageEvent):
        """邀请道友双修，双方同得修为。用法：修仙双修 @道友，或 修仙双修 接受|拒绝"""
        async for r in self._guard(event, self.gameplay_h.handle_dual_request(event)):
            yield r

    @filter.command("修仙排行")
    async def cmd_ranking(self, event: AstrMessageEvent):
        """查看全服排行榜。用法：修仙排行 [境界|战力|灵石|偷菜]"""
        async for r in self._guard(event, self.gameplay_h.handle_ranking(event)):
            yield r
