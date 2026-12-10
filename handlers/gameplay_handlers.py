"""统一历练、独立灵田（QQ农场偷菜+2.5D土地图）、PVP、双修与排行榜指令处理器。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from astrbot.api import logger
from astrbot.api.message_components import Image as MessageImage
from astrbot.api.message_components import Plain

from ..draw import render_farm_image_bytes
from ..utils.common import (
    extract_target_user_id,
    get_command_args,
    parse_strict_positive_int,
)

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class GameplayHandlers:
    def __init__(self, plugin: "CultivationPlugin"):
        self.p = plugin

    async def _reply_with_farm_image(self, event, text: str, owner_id: Optional[str]):
        """发送图文结合的灵田结果（文字回执 + 最新 2.5D 药园土地全景图），绘图异常自动降级纯文本。"""
        if owner_id:
            try:
                snap = await self.p.farm_mgr.build_farm_snapshot(owner_id)
                if snap:
                    img_bytes = render_farm_image_bytes(snap)
                    chain = []
                    if text:
                        chain.append(Plain(text))
                    chain.append(MessageImage.fromBytes(img_bytes))
                    yield event.chain_result(chain)
                    return
            except Exception as exc:
                logger.warning(f"[修仙世界] 灵田土地图渲染失败，降级纯文本: {exc}")
        yield event.plain_result(text)

    # ==================== 统一历练系统 ====================

    async def handle_adventure(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return

        if not args:
            yield event.plain_result(self.p.adventure_mgr.format_overview(player))
            return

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

    # ==================== 独立灵田（QQ农场偷菜 + 2.5D 土地图） ====================

    async def handle_farm_view(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        owner_id = str(target_id or uid)
        is_self = owner_id == uid

        snap = await self.p.farm_mgr.build_farm_snapshot(owner_id)
        if not snap:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。" if is_self else "对方尚未入道，没有随身药园。")
            return

        caption = (
            f"🌿 【{snap['user_name']}的随身药园】{snap['soil_name']}｜{snap['unlocked_plots']}/{snap['max_plots']} 块地"
            if is_self
            else f"👀 【偷看 {snap['user_name']} 的随身药园】可发「修仙偷菜 @对方」「修仙浇水 @对方」「修仙除虫 @对方」"
        )
        try:
            img_bytes = render_farm_image_bytes(snap)
            yield event.chain_result([Plain(caption), MessageImage.fromBytes(img_bytes)])
        except Exception as exc:
            logger.warning(f"[修仙世界] 灵田土地图渲染失败，降级纯文本: {exc}")
            yield event.plain_result(await self.p.farm_mgr.format_farm_view(uid, target_id))

    async def handle_seed_shop(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        yield event.plain_result(self.p.farm_mgr.format_seed_shop(player))

    async def handle_buy_seed(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙买种子 <种子名或灵草名> [数量]")
            return
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        if cnt is None:
            yield event.plain_result("购买数量必须为 1~999 之间的正整数。")
            return
        _, msg = await self.p.farm_mgr.buy_seed(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_plant(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙种植 <种子名或灵草名> [数量]（不填数量则自动种满空地）")
            return
        cnt = parse_strict_positive_int(args[1], default=None, max_val=9) if len(args) > 1 else None
        if len(args) > 1 and cnt is None:
            yield event.plain_result("种植数量必须为 1~9 之间的正整数。")
            return
        ok, msg = await self.p.farm_mgr.plant_seed(uid, args[0], cnt)
        async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
            yield r

    async def handle_harvest(self, event):
        uid = str(event.get_sender_id())
        ok, msg = await self.p.farm_mgr.harvest_all(uid)
        async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
            yield r

    async def handle_clear_pests(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        owner_id = str(target_id or uid)
        ok, msg = await self.p.farm_mgr.clear_pests(uid, target_id)
        async for r in self._reply_with_farm_image(event, msg, owner_id if ok else None):
            yield r

    async def handle_shovel(self, event):
        uid = str(event.get_sender_id())
        ok, msg = await self.p.farm_mgr.shovel_withered(uid)
        async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
            yield r

    async def handle_unlock_plot(self, event):
        uid = str(event.get_sender_id())
        ok, msg = await self.p.farm_mgr.unlock_plot(uid)
        async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
            yield r

    async def handle_upgrade_soil(self, event):
        uid = str(event.get_sender_id())
        ok, msg = await self.p.farm_mgr.upgrade_soil(uid)
        async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
            yield r

    async def handle_water(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙浇水 @道友（帮群友施灵雨减 10% 成熟时间并赚取答谢）")
            return
        ok, msg = await self.p.farm_mgr.water_friend(uid, target_id)
        async for r in self._reply_with_farm_image(event, msg, target_id if ok else None):
            yield r

    async def handle_steal(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙偷菜 @道友（趁群友没收菜时顺手牵羊！）")
            return
        ok, msg = await self.p.farm_mgr.steal_from_friend(uid, target_id)
        async for r in self._reply_with_farm_image(event, msg, target_id if ok else None):
            yield r

    async def handle_lock_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙锁草 <灵草名>（防止一键出售误卖珍稀灵草）")
            return
        _, msg = await self.p.farm_mgr.lock_herb(uid, args[0], lock=True)
        yield event.plain_result(msg)

    async def handle_unlock_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙解草 <灵草名>")
            return
        _, msg = await self.p.farm_mgr.lock_herb(uid, args[0], lock=False)
        yield event.plain_result(msg)

    async def handle_herb_list(self, event):
        uid = str(event.get_sender_id())
        yield event.plain_result(await self.p.farm_mgr.format_herb_inventory(uid))

    async def handle_eat_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙服用灵草 <灵草名> [数量]")
            return
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        if cnt is None:
            yield event.plain_result("服用数量必须为 1~999 之间的正整数。")
            return
        _, msg = await self.p.farm_mgr.eat_herb(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_sell_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙出售灵草 <灵草名|全部> [数量]")
            return
        cnt = parse_strict_positive_int(args[1], default=None, max_val=9999) if len(args) > 1 else None
        if len(args) > 1 and cnt is None:
            yield event.plain_result("出售数量必须为 1~9999 之间的正整数。")
            return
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
