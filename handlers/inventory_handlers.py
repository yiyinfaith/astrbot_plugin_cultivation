"""装备、丹药、炼丹、三阁商店、储物戒与赠予指令处理器。"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Dict, List

from ..core.shop_manager import PAVILIONS
from ..utils.common import (
    extract_target_user_id,
    format_duration,
    get_command_args,
    parse_positive_int,
)

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class InventoryHandlers:
    def __init__(self, plugin: "CultivationPlugin"):
        self.p = plugin

    # ==================== 装备 ====================

    async def handle_equipment_list(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        techs = player.get_techniques_list()
        lines = [
            f"🛡️ 【{player.user_name}的装备栏】",
            f"兵器：{player.weapon or '空'}",
            f"防具：{player.armor or '空'}",
            f"主修心法：{player.main_technique or '空'}",
            f"辅修功法（{len(techs)}/3）：{'、'.join(techs) if techs else '空'}",
            "",
            "用法：修仙装备 <物品名> / 修仙卸下 <部位或物品名>",
        ]
        yield event.plain_result("\n".join(lines))

    async def handle_equip(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙装备 <物品名>")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            ok, msg = self.p.equipment_mgr.equip(player, args[0])
            if ok:
                await self.p.db.update_player(player)
        yield event.plain_result(msg)

    async def handle_unequip(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙卸下 <武器|防具|心法|装备名>")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            ok, msg = self.p.equipment_mgr.unequip(player, args[0])
            if ok:
                await self.p.db.update_player(player)
        yield event.plain_result(msg)

    # ==================== 丹药与炼丹 ====================

    async def handle_pills(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        inv = player.get_pills_inventory()
        if not inv:
            yield event.plain_result("你的丹药背包空空如也。可前往「修仙丹阁」购置或通过「修仙炼丹」自炼。")
            return
        lines = [f"💊 【{player.user_name}的丹药背包】"]
        for name, cnt in sorted(inv.items()):
            info = self.p.config_manager.get_pill_by_name(name)
            rank = f"[{info.get('rank', '凡品')}]" if info else ""
            lines.append(f"• {name} {rank} x{cnt}")
        lines.append("\n用法：修仙服丹 <丹药名> [数量]｜修仙丹药信息 <丹药名>")
        yield event.plain_result("\n".join(lines))

    async def handle_use_pill(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙服丹 <丹药名> [数量]")
            return
        pill_name = args[0]
        count = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            ok, msg = self.p.pill_mgr.use_pill(player, pill_name, count)
            if ok:
                await self.p.db.update_player(player)
        yield event.plain_result(msg)

    async def handle_pill_info(self, event):
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙丹药信息 <丹药名>")
            return
        pill = self.p.config_manager.get_pill_by_name(args[0])
        if not pill:
            yield event.plain_result(f"未找到丹药「{args[0]}」。")
            return
        lines = [
            f"💊 【{pill['name']}】[{pill.get('rank', '凡品')}]",
            f"描述：{pill.get('description', '暂无描述')}",
            f"参考价：{pill.get('price', 0):,} 灵石",
        ]
        if pill.get("exp_gain"):
            lines.append(f"修为增益：+{int(pill['exp_gain']):,}")
        if pill.get("breakthrough_bonus"):
            lines.append(f"破境加成：+{float(pill['breakthrough_bonus']):.0%}")
        yield event.plain_result("\n".join(lines))

    async def handle_recipes(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        yield event.plain_result(self.p.alchemy_mgr.format_recipes(player))

    async def handle_craft(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙炼丹 <丹药名或编号> [炼制次数]")
            return
        times = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=20)
        _, msg = await self.p.alchemy_mgr.craft(uid, args[0], times)
        yield event.plain_result(msg)

    # ==================== 三阁商店 ====================

    async def _show_pavilion(self, event, shop_id: str):
        ts, items = await self.p.shop_mgr.get_or_refresh_pavilion(shop_id)
        next_refresh = ts + self.p.settings.shop_refresh_hours * 3600
        left = max(0, next_refresh - int(time.time()))
        title = PAVILIONS.get(shop_id, "商店")
        lines = [
            f"🏮 【修仙{title}】距下次刷新：{format_duration(left)}",
            "用法：修仙购买 <物品名> [数量]｜修仙物品信息 <物品名>",
            "",
        ]
        for idx, it in enumerate(items, 1):
            disc = it.get("discount", 1.0)
            tag = f"({disc*10:.1f}折)" if disc < 0.99 else ""
            lines.append(
                f"{idx}. {it['name']} [{it.get('rank', '凡品')}] — {it['price']:,} 灵石 {tag}｜余 {it['stock']}"
            )
        yield event.plain_result("\n".join(lines))

    async def handle_pill_pavilion(self, event):
        async for r in self._show_pavilion(event, "pill_pavilion"):
            yield r

    async def handle_weapon_pavilion(self, event):
        async for r in self._show_pavilion(event, "weapon_pavilion"):
            yield r

    async def handle_treasure_pavilion(self, event):
        async for r in self._show_pavilion(event, "treasure_pavilion"):
            yield r

    async def handle_buy(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙购买 <物品名> [数量]")
            return
        cnt = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=99)
        _, msg = await self.p.shop_mgr.buy_item(uid, args[0], cnt)
        yield event.plain_result(msg)

    async def handle_item_info(self, event):
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙物品信息 <物品名>")
            return
        name = args[0]
        info = self.p.config_manager.get_item_by_name(name)
        if not info:
            yield event.plain_result(f"未查询到物品「{name}」的典籍记录。")
            return
        lines = [
            f"📖 【{info.get('name', name)}】[{info.get('rank', '凡品')}]",
            f"类型：{info.get('type', info.get('category', '珍宝'))}｜参考价：{int(info.get('price', 0)):,} 灵石",
            f"简介：{info.get('description', '暂无简介')}",
        ]
        eq = self.p.equipment_mgr.resolve_item(name)
        if eq:
            lines.append(f"属性：{eq.get_attribute_display()}")
        herb = self.p.config_manager.get_herb_info(name)
        if herb:
            extra = f"、下次破境+{herb['breakthrough_bonus']}%" if herb["breakthrough_bonus"] else ""
            lines.append(f"灵草效用：坊市售价 {herb['sell_price']} 灵石｜直接服用 +{herb['eat_exp']} 修为{extra}")
        yield event.plain_result("\n".join(lines))

    # ==================== 储物戒与赠予 ====================

    async def handle_storage_ring(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        page = parse_positive_int(args[0] if args else None, default=1, max_val=99)

        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        items = player.get_storage_ring_items()
        cap = self.p.ring_mgr.get_capacity(player)
        if not items:
            yield event.plain_result(f"💍 【{player.storage_ring}】(0/{cap} 格) 空空如也。")
            return

        grouped: List[str] = []
        by_cat: Dict[str, List[str]] = {}
        for name, cnt in sorted(items.items()):
            cat = self.p.ring_mgr.classify_item(name)
            by_cat.setdefault(cat, []).append(f"{name} ×{cnt}")
        for cat, entries in by_cat.items():
            grouped.append(f"【{cat}】" + "、".join(entries))

        per_page = 12
        total_pages = max(1, (len(grouped) + per_page - 1) // per_page)
        page = min(page, total_pages)
        chunk = grouped[(page - 1) * per_page : page * per_page]

        lines = [
            f"💍 【{player.user_name}的{player.storage_ring}】({len(items)}/{cap} 格｜第 {page}/{total_pages} 页)",
            *chunk,
            "",
            "提示：丹药请发「修仙丹药」查看；换戒「修仙换戒 <戒名>」；赠予「修仙赠予 @道友 <名> [数]」",
        ]
        yield event.plain_result("\n".join(lines))

    async def handle_upgrade_ring(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            rings = self.p.config_manager.storage_rings_config
            lines = ["💍 【储物戒图鉴】用法：修仙换戒 <储物戒名>"]
            for r in rings:
                lines.append(f"• {r['name']}（{r['capacity']}格｜参考价 {int(r.get('price', 0)):,} 灵石）")
            yield event.plain_result("\n".join(lines))
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            ok, msg = self.p.ring_mgr.upgrade_ring(player, args[0])
            if ok:
                await self.p.db.update_player(player)
        yield event.plain_result(msg)

    async def handle_discard(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙丢弃 <物品名> [数量]")
            return
        cnt = parse_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=9999)
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            ok, msg = self.p.ring_mgr.remove_item(player, args[0], cnt)
            if ok:
                await self.p.db.update_player(player)
                msg = f"🗑️ 已丢弃储物戒中的【{args[0]}】x{cnt}。"
        yield event.plain_result(msg)

    async def handle_search(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙搜物 <关键词>")
            return
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        found = self.p.ring_mgr.search_items(player, args[0])
        if not found:
            yield event.plain_result(f"未在储物戒与丹药背包中找到包含「{args[0]}」的物品。")
            return
        lines = [f"🔍 搜索「{args[0]}」结果："]
        for name, cnt, where in found[:25]:
            lines.append(f"• {name} x{cnt}（{where}）")
        yield event.plain_result("\n".join(lines))

    async def handle_gift(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args)
        # 过滤掉作为 target_id 的数字 token，提取物品名和数量
        clean_args = [a for a in args if a.lstrip("@") != target_id]
        if not target_id or not clean_args:
            yield event.plain_result("用法：修仙赠予 @道友 <物品名> [数量]")
            return
        if target_id == uid:
            yield event.plain_result("不能给自己赠予物品。")
            return
        item_name = clean_args[0]
        count = parse_positive_int(clean_args[1] if len(clean_args) > 1 else None, default=1, max_val=999)

        async with self.p.db.transaction():
            sender = await self.p.db.get_player(uid)
            receiver = await self.p.db.get_player(target_id)
            if not sender:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            if not receiver:
                yield event.plain_result("对方尚未入道，无法赠予。")
                return

            if self.p.config_manager.is_pill(item_name):
                ok, err = self.p.pill_mgr.remove_pill(sender, item_name, count)
            else:
                ok, err = self.p.ring_mgr.remove_item(sender, item_name, count)
            if not ok:
                yield event.plain_result(err)
                return

            gid = await self.p.db.create_pending_gift(
                receiver_id=target_id,
                sender_id=uid,
                sender_name=sender.user_name,
                item_name=item_name,
                count=count,
            )
            await self.p.db.update_player(sender)

        yield event.plain_result(
            f"🎁 已向【{receiver.user_name}】寄出【{item_name}】x{count}（编号 #{gid}，24小时内有效）。\n"
            f"请对方发送「修仙接收 {gid}」或「修仙拒绝 {gid}」。"
        )

    async def handle_accept_gift(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            gifts = await self.p.db.get_pending_gifts(uid)
            if not gifts:
                yield event.plain_result("当前没有待接收的道友赠礼。")
                return
            target_gift = gifts[0]
            if args and args[0].isdigit():
                gid = int(args[0])
                matched = [g for g in gifts if g["id"] == gid]
                if not matched:
                    yield event.plain_result(f"未找到编号为 #{gid} 的待接收赠礼。")
                    return
                target_gift = matched[0]

            iname = target_gift["item_name"]
            cnt = int(target_gift["count"])
            if self.p.config_manager.is_pill(iname):
                self.p.pill_mgr.add_pill(player, iname, cnt)
                dest = "丹药背包"
            else:
                ok, err = self.p.ring_mgr.add_item(player, iname, cnt)
                if not ok:
                    yield event.plain_result(err)
                    return
                dest = "储物戒"

            await self.p.db.delete_pending_gift(target_gift["id"])
            await self.p.db.update_player(player)

        yield event.plain_result(
            f"🎁 已收下【{target_gift['sender_name']}】赠予的【{iname}】x{cnt}（已入{dest}）！"
        )

    async def handle_reject_gift(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        async with self.p.db.transaction():
            gifts = await self.p.db.get_pending_gifts(uid)
            if not gifts:
                yield event.plain_result("当前没有待处理的道友赠礼。")
                return
            target_gift = gifts[0]
            if args and args[0].isdigit():
                gid = int(args[0])
                matched = [g for g in gifts if g["id"] == gid]
                if not matched:
                    yield event.plain_result(f"未找到编号为 #{gid} 的待处理赠礼。")
                    return
                target_gift = matched[0]

            sender = await self.p.db.get_player(target_gift["sender_id"])
            if sender:
                iname = target_gift["item_name"]
                cnt = int(target_gift["count"])
                if self.p.config_manager.is_pill(iname):
                    self.p.pill_mgr.add_pill(sender, iname, cnt)
                else:
                    self.p.ring_mgr.add_item(sender, iname, cnt, force=True)
                await self.p.db.update_player(sender)
            await self.p.db.delete_pending_gift(target_gift["id"])

        yield event.plain_result(
            f"已婉拒【{target_gift['sender_name']}】赠予的【{target_gift['item_name']}】x{target_gift['count']}，物品已原路退回。"
        )
