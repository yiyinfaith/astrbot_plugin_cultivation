"""统一历练、独立灵田（QQ农场偷菜+2.5D土地图）、PVP、双修与排行榜指令处理器。"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING, Optional

from astrbot.api import logger
from astrbot.api.message_components import Image as MessageImage
from astrbot.api.message_components import Plain

from ..draw import render_farm_image_bytes
from ..models import UserStatus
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
                    img_bytes = await asyncio.to_thread(render_farm_image_bytes, snap)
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

        sub = args[0] if args else ""
        if sub in ("取消", "撤回"):
            _, msg = await self.p.adventure_mgr.cancel_adventure(uid)
            yield event.plain_result(msg)
            return
        cd = await self.p.db.get_user_cd(uid)
        adventuring = cd.type == UserStatus.ADVENTURING
        if adventuring and (not args or sub in ("状态", "结算", "进度")):
            # 在途：到点直接结算，未到点显示进度
            if cd.scheduled_time <= int(time.time()):
                _, msg = await self.p.adventure_mgr.finish_adventure(uid)
            else:
                msg = await self.p.adventure_mgr.get_status(uid) + "\n（到点后再发「修仙历练」即可结算，「修仙历练 取消」可中途撤回）"
            yield event.plain_result(msg)
            return
        if not args or sub in ("状态", "结算", "进度"):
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

    async def handle_farm_view(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        sub = args[0] if args else ""
        if sub in ("开垦", "扩建"):
            ok, msg = await self.p.farm_mgr.unlock_plot(uid)
            async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
                yield r
            return
        if sub in ("改良", "升级"):
            ok, msg = await self.p.farm_mgr.upgrade_soil(uid)
            async for r in self._reply_with_farm_image(event, msg, uid if ok else None):
                yield r
            return
        target_id = extract_target_user_id(event, args)
        if args and not target_id:
            yield event.plain_result(
                f"没有「{sub}」这个操作。用法：修仙灵田（看自家）｜修仙灵田 @道友｜修仙灵田 开垦｜修仙灵田 改良"
            )
            return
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
            img_bytes = await asyncio.to_thread(render_farm_image_bytes, snap)
            yield event.chain_result([Plain(caption), MessageImage.fromBytes(img_bytes)])
        except Exception as exc:
            logger.warning(f"[修仙世界] 灵田土地图渲染失败，降级纯文本: {exc}")
            yield event.plain_result(await self.p.farm_mgr.format_farm_view(uid, target_id))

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
        """一键打理自家灵田：先除虫（避免减产），再收成熟灵草，最后铲掉枯萎地，各项奖励照发。"""
        uid = str(event.get_sender_id())
        done, fails = [], []
        for step in (
            lambda: self.p.farm_mgr.clear_pests(uid, None),
            lambda: self.p.farm_mgr.harvest_all(uid),
            lambda: self.p.farm_mgr.shovel_withered(uid),
        ):
            ok, msg = await step()
            (done if ok else fails).append(msg)
        if done:
            text = "\n\n".join(done)
        else:
            text = fails[1] if len(fails) > 1 else (fails[0] if fails else "灵田暂无可打理的地块。")
        async for r in self._reply_with_farm_image(event, text, uid if done else None):
            yield r

    async def handle_clear_pests(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        if args and not target_id:
            yield event.plain_result("用法：修仙除虫（清自家药园）｜修仙除虫 @道友（帮群友除虫）")
            return
        owner_id = str(target_id or uid)
        ok, msg = await self.p.farm_mgr.clear_pests(uid, target_id)
        async for r in self._reply_with_farm_image(event, msg, owner_id if ok else None):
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

    async def handle_eat_herb(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙使用 <灵草名> [数量]")
            return
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        if cnt is None:
            yield event.plain_result("服用数量必须为 1~999 之间的正整数。")
            return
        _, msg = await self.p.farm_mgr.eat_herb(uid, args[0], cnt)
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
        sub = args[0] if args else ""
        if sub in ("接受", "同意"):
            _, msg = await self.p.dual_mgr.accept_request(uid)
            yield event.plain_result(msg)
            return
        if sub in ("拒绝", "婉拒"):
            _, msg = await self.p.dual_mgr.reject_request(uid)
            yield event.plain_result(msg)
            return
        target_id = extract_target_user_id(event, args)
        if not target_id:
            yield event.plain_result("用法：修仙双修 @道友（发起邀请）｜修仙双修 接受｜修仙双修 拒绝")
            return
        _, msg = await self.p.dual_mgr.send_request(uid, target_id)
        yield event.plain_result(msg)

    async def handle_ranking(self, event):
        args = get_command_args(event)
        kind = args[0] if args else "境界"
        if kind not in self.p.ranking_mgr.RANK_KINDS:
            yield event.plain_result(f"没有「{kind}」榜。可选：修仙排行 境界 / 战力 / 灵石 / 偷菜")
            return
        yield event.plain_result(await self.p.ranking_mgr.format_ranking_text(kind))
