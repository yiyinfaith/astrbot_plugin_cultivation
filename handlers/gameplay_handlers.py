"""统一历练、独立灵田（QQ农场偷菜）、PVP、双修与排行榜指令处理器。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..utils.common import extract_target_user_id, get_command_args, parse_positive_int

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class GameplayHandlers:
    def __init__(self, plugin: "CultivationPlugin"):
        self.p = plugin

    # ==================== 统一历练系统 ====================

    async def handle_adventure(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙入道」踏入仙途。")
            return

        if not args:
            yield event.plain_result(self.p.adventure_mgr.format_overview(player))
            return

        # 兼容单参直接填“短途/中途/长途”或“地图名”，双参填“地图 档位”
        map_q = None
        dur_q = None
        if len(args) == 1:
            if self.p.adventure_mgr.resolve_duration(args[0]):
                dur_q = args[0]
            else:
                map_q = args[0]
        else:
            if self.p.adventure_mgr.resolve_duration(args[0]):
                dur_q, map_q = args[0], args[1]
            else:
                map_q, dur_q = args[0], args[1]

        _, msg = await self.p.adventure_mgr.start_adventure(uid, map_q, dur_q)
        yield event.plain_result(msg)

    async def handle_adventure_status(self, event):
        uid = str(event.get_sender_id())
        yield event.plain_result(await self.p.adventure_mgr.get_status(uid))

    async def handle_adventure_finish(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.adventure_mgr.finish_adventure(uid)
        yield event.plain_result(msg)

    async def handle_adventure_cancel(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.adventure_mgr.cancel_adventure(uid)
        yield event.plain_result(msg)

    # ==================== 独立灵田（QQ农场偷菜） ====================

    async def handle_farm_view(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        yield event.plain_result(await self.p.farm_mgr.format_farm_view(uid, target_id))

    async def handle_seed_shop(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙入道」踏入仙途。")
            return
        yield event.plain_result(self.p.farm_mgr.format_seed_shop(player))

    async def handle_buy_seed(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙买种子 <种子名或灵草名> [数量]")
            return
        cnt = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        _, msg = await self.p.farm_mgr.buy_seed(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_plant(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙种植 <种子名或灵草名> [数量]（不填数量则自动种满空地）")
            return
        cnt = parse_positive_int(args[1], default=1, max_val=9) if len(args) > 1 else None
        _, msg = await self.p.farm_mgr.plant_seed(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_harvest(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.farm_mgr.harvest_all(uid)
        yield event.plain_result(msg)

    async def handle_unlock_plot(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.farm_mgr.unlock_plot(uid)
        yield event.plain_result(msg)

    async def handle_upgrade_soil(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.farm_mgr.upgrade_soil(uid)
        yield event.plain_result(msg)

    async def handle_water(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙浇水 @道友（帮群友施灵雨减 10% 成熟时间并赚取答谢）")
            return
        _, msg = await self.p.farm_mgr.water_friend(uid, target_id)
        yield event.plain_result(msg)

    async def handle_steal(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙偷菜 @道友（趁群友没收菜时顺手牵羊！）")
            return
        _, msg = await self.p.farm_mgr.steal_from_friend(uid, target_id)
        yield event.plain_result(msg)

    async def handle_eat_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙服用灵草 <灵草名> [数量]")
            return
        cnt = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        _, msg = await self.p.farm_mgr.eat_herb(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_sell_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙出售灵草 <灵草名|全部> [数量]")
            return
        cnt = parse_positive_int(args[1], default=1, max_val=9999) if len(args) > 1 else None
        _, msg = await self.p.farm_mgr.sell_herb(uid, args[0], cnt)
        yield event.plain_result(msg)

    # ==================== PVP / 双修 / 排行 ====================

    async def handle_spar(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙切磋 @道友")
            return
        _, msg = await self.p.combat_mgr.spar(uid, target_id)
        yield event.plain_result(msg)

    async def handle_duel(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙决斗 @道友")
            return
        _, msg = await self.p.combat_mgr.duel(uid, target_id)
        yield event.plain_result(msg)

    async def handle_dual_request(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙双修 @道友")
            return
        _, msg = await self.p.dual_mgr.send_request(uid, target_id)
        yield event.plain_result(msg)

    async def handle_dual_accept(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.dual_mgr.accept_request(uid)
        yield event.plain_result(msg)

    async def handle_dual_reject(self, event):
        uid = str(event.get_sender_id())
        _, msg = await self.p.dual_mgr.reject_request(uid)
        yield event.plain_result(msg)

    async def handle_ranking(self, event):
        args = get_command_args(event)
        kind = args[0] if args else "境界"
        yield event.plain_result(await self.p.ranking_mgr.format_ranking_text(kind))
