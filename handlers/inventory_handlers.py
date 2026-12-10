"""装备、丹药、炼丹、三阁商店、储物戒与赠予指令处理器（严禁在事务块内 yield）。"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Dict, List

from ..core.shop_manager import PAVILIONS, personal_limit
from ..utils.common import (
    extract_target_user_id,
    format_duration,
    get_command_args,
    parse_positive_int,
    parse_strict_positive_int,
    today_str,
)

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class InventoryHandlers:
    DAILY_GIFT_LIMIT = 5
    MIN_GIFT_LEVEL = 2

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
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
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
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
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
        count = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        if count is None:
            yield event.plain_result("数量必须为 1~999 之间的正整数。")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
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
        cm = self.p.config_manager
        req = int(pill.get("required_level_index", 0))
        lines = [
            f"💊 【{pill['name']}】[{pill.get('rank', '凡品')}]",
            f"效果：{self.p.pill_mgr.describe_pill(pill)}",
            f"服用境界：{cm.get_level_name(req)}及以上" if req > 0 else "服用境界：不限",
            f"参考价：{int(pill.get('price', 0)):,} 灵石",
        ]
        tlv = pill.get("target_level_index")
        if pill.get("subtype") == "breakthrough" and tlv is not None:
            lines.append(f"适用突破：{cm.get_level_name(max(0, int(tlv) - 1))} → {cm.get_level_name(int(tlv))}")
        player = await self.p.db.get_player(str(event.get_sender_id()))
        max_doses = self.p.pill_mgr.max_doses_of(pill)
        if pill.get("pill_category") == "legacy" and any(
            k in (pill.get("effect") or {})
            for k in ("add_attack", "add_defense", "add_max_hp", "add_spiritual_power", "add_mental_power")
        ):
            max_doses = int(pill.get("max_doses") or 5)
        if player and max_doses is not None:
            taken = self.p.pill_mgr.doses_taken(player, pill["name"])
            lines.append(f"你已服用：{taken}/{max_doses} 颗")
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
        times = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=20)
        if times is None:
            yield event.plain_result("炼制次数必须为 1~20 之间的正整数。")
            return
        _, msg = await self.p.alchemy_mgr.craft(uid, args[0], times)
        yield event.plain_result(msg)

    # ==================== 三阁商店 ====================

    async def _show_pavilion(self, event, shop_id: str):
        async with self.p.db.transaction():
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
                f"{idx}. {it['name']} [{it.get('rank', '凡品')}] — {it['price']:,} 灵石 {tag}"
                f"｜余 {it['stock']}｜每人限购 {personal_limit(str(it.get('category', '')))}"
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
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=99)
        if cnt is None:
            yield event.plain_result("购买数量必须为 1~99 之间的正整数。")
            return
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

    # ==================== 储物戒、回收与赠予 ====================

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

        # 按物品条目真实分页（每页 18 件），并在本页内按分类汇总展示
        sorted_entries = sorted(
            ((self.p.ring_mgr.classify_item(name), name, cnt) for name, cnt in items.items()),
            key=lambda x: (x[0], x[1]),
        )
        per_page = 18
        total_pages = max(1, (len(sorted_entries) + per_page - 1) // per_page)
        page = min(page, total_pages)
        page_entries = sorted_entries[(page - 1) * per_page : page * per_page]

        by_cat: Dict[str, List[str]] = {}
        for cat, name, cnt in page_entries:
            by_cat.setdefault(cat, []).append(f"{name} ×{cnt}")
        grouped = [f"【{cat}】" + "、".join(vals) for cat, vals in by_cat.items()]

        lines = [
            f"💍 【{player.user_name}的{player.storage_ring}】({len(items)}/{cap} 格｜第 {page}/{total_pages} 页)",
            *grouped,
            "",
            "提示：丹药请发「修仙丹药」；回收「修仙出售 <名> [数]」；换戒「修仙换戒 <名>」；赠予「修仙赠予 @道友 <名> [数]」",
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
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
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
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=9999)
        if cnt is None:
            yield event.plain_result("丢弃数量必须为 1~9999 之间的正整数。")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
                ok, msg = self.p.ring_mgr.remove_item(player, args[0], cnt)
                if ok:
                    await self.p.db.update_player(player)
                    msg = f"🗑️ 已丢弃储物戒中的【{args[0]}】x{cnt}。"
        yield event.plain_result(msg)

    async def handle_sell_item(self, event):
        """回收出售储物戒中的装备、功法、储物戒、历练材料（参考价 50%）；若为灵草自动走坊市全价。"""
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙出售 <物品名> [数量]（淘汰兵器/防具/功法/材料按参考价 50% 回收）")
            return
        item_name = args[0]
        raw_cnt = args[1] if len(args) > 1 else None

        if self.p.config_manager.get_herb_info(item_name) or item_name.lower() in ("全部", "所有", "all"):
            cnt_opt = parse_strict_positive_int(raw_cnt, default=None, max_val=9999)
            if raw_cnt is not None and cnt_opt is None:
                yield event.plain_result("出售数量必须为 1~9999 之间的正整数。")
                return
            _, msg = await self.p.farm_mgr.sell_herb(uid, item_name, cnt_opt)
            yield event.plain_result(msg)
            return

        cnt = parse_strict_positive_int(raw_cnt, default=1, max_val=9999)
        if cnt is None:
            yield event.plain_result("出售数量必须为 1~9999 之间的正整数。")
            return

        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            else:
                have = self.p.ring_mgr.get_item_count(player, item_name)
                if have < cnt:
                    reply = f"储物戒中【{item_name}】不足（当前 {have}，欲售 {cnt}）。"
                else:
                    info = self.p.config_manager.get_item_by_name(item_name) or {}
                    ref_price = int(info.get("price", 0) or 0)
                    unit_price = max(20, ref_price // 2) if ref_price > 0 else 20
                    gain = unit_price * cnt
                    self.p.ring_mgr.remove_item(player, item_name, cnt)
                    player.gold += gain
                    await self.p.db.update_player(player)
                    reply = (
                        f"💰 【坊市回收】已售出【{item_name}】x{cnt}（单价 {unit_price:,} 灵石），获利 +{gain:,} 灵石！\n"
                        f"当前灵石：{player.gold:,}"
                    )
        yield event.plain_result(reply)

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
        target_id = extract_target_user_id(event, args, first_arg_only=True)
        # 仅在首个参数正好是该纯数字 target_id 时剥离 1 次，防止误删后面的数量参数
        clean_args = list(args)
        if target_id and clean_args and clean_args[0].lstrip("@") == target_id:
            clean_args = clean_args[1:]

        if not target_id or not clean_args:
            yield event.plain_result("用法：修仙赠予 @道友 <物品名> [数量]（赠礼直接到账）")
            return
        if target_id == uid:
            yield event.plain_result("不能给自己赠予物品。")
            return
        item_name = clean_args[0]
        count = parse_strict_positive_int(
            clean_args[1] if len(clean_args) > 1 else None, default=1, max_val=999
        )
        if count is None:
            yield event.plain_result("赠予数量必须为 1~999 之间的正整数。")
            return

        async with self.p.db.transaction():
            sender = await self.p.db.get_player(uid)
            receiver = await self.p.db.get_player(target_id)
            if not sender:
                reply = "请先发送「修仙注册」踏入仙途。"
            elif not receiver:
                reply = "对方尚未入道，无法赠予。"
            elif sender.level_index < self.MIN_GIFT_LEVEL:
                need = self.p.config_manager.get_level_name(
                    self.MIN_GIFT_LEVEL, sender.cultivation_type
                )
                reply = f"为防小号套利，赠予物品需先修炼至【{need}】境界。"
            else:
                day = today_str()
                used = await self.p.db.get_daily_counter(uid, "gift_send", day)
                if used >= self.DAILY_GIFT_LIMIT:
                    reply = f"今日赠予次数已达上限（{used}/{self.DAILY_GIFT_LIMIT}），明日再来吧。"
                else:
                    if self.p.config_manager.is_pill(item_name):
                        ok, err = self.p.pill_mgr.remove_pill(sender, item_name, count)
                        dest = "丹药背包"
                        if ok:
                            self.p.pill_mgr.add_pill(receiver, item_name, count)
                    else:
                        ok, err = self.p.ring_mgr.remove_item(sender, item_name, count)
                        dest = "储物戒"
                        if ok:
                            self.p.ring_mgr.add_item(receiver, item_name, count, force=True)

                    if not ok:
                        reply = err
                    else:
                        await self.p.db.increment_daily_counter(uid, "gift_send", day, 1)
                        await self.p.db.update_player(sender)
                        await self.p.db.update_player(receiver)
                        reply = (
                            f"🎁 赠礼已直接送达！（今日已赠 {used + 1}/{self.DAILY_GIFT_LIMIT}）\n"
                            f"【{sender.user_name}】赠予【{receiver.user_name}】的【{item_name}】x{count} 已自动收入对方{dest}。"
                        )
        yield event.plain_result(reply)

    # ==================== 施毒 ====================

    DAILY_POISON_LIMIT = 3
    DAILY_POISONED_LIMIT = 3

    async def handle_poison(self, event):
        """对群友施放毒丹（虚弱丹/衰弱丹/霉运丹等），定魂丹护盾可抵挡。"""
        from ..core.pill_manager import DEBUFF_SUBTYPES

        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args, first_arg_only=True)
        clean_args = list(args)
        if target_id and clean_args and clean_args[0].lstrip("@") == target_id:
            clean_args = clean_args[1:]
        if not target_id or not clean_args:
            yield event.plain_result("用法：修仙施毒 @道友 <毒丹名>（虚弱丹/衰弱丹/霉运丹等，对方的定魂丹护盾可抵挡）")
            return
        if target_id == uid:
            yield event.plain_result("毒丹是用来对付别人的，莫要自残。")
            return
        pill_name = clean_args[0]
        pill = self.p.config_manager.get_pill_by_name(pill_name)
        if not pill or pill.get("subtype") not in DEBUFF_SUBTYPES:
            yield event.plain_result(f"「{pill_name}」不是毒丹，无法施毒。")
            return

        async with self.p.db.transaction():
            actor = await self.p.db.get_player(uid)
            target = await self.p.db.get_player(target_id)
            day = today_str()
            if not actor:
                reply = "请先发送「修仙注册」踏入仙途。"
            elif not target:
                reply = "对方尚未入道。"
            elif actor.level_index < int(pill.get("required_level_index", 0)):
                need = self.p.config_manager.get_level_name(
                    int(pill.get("required_level_index", 0)), actor.cultivation_type
                )
                reply = f"施放「{pill_name}」需要达到【{need}】境界。"
            elif not self.p.pill_mgr.has_pill(actor, pill_name, 1):
                reply = f"你的丹药背包中没有「{pill_name}」。"
            else:
                used = await self.p.db.get_daily_counter(uid, "poison_cast", day)
                hit = await self.p.db.get_daily_counter(target_id, "poisoned", day)
                if used >= self.DAILY_POISON_LIMIT:
                    reply = f"今日施毒次数已用尽（{used}/{self.DAILY_POISON_LIMIT}），明日再来。"
                elif hit >= self.DAILY_POISONED_LIMIT:
                    reply = f"【{target.user_name}】今日已身中数毒，百毒不侵，明日再来。"
                else:
                    self.p.pill_mgr.remove_pill(actor, pill_name, 1)
                    landed, effect_msg = self.p.pill_mgr.apply_debuff(target, pill)
                    await self.p.db.increment_daily_counter(uid, "poison_cast", day, 1)
                    if landed:
                        await self.p.db.increment_daily_counter(target_id, "poisoned", day, 1)
                    await self.p.db.update_player(actor)
                    await self.p.db.update_player(target)
                    reply = (
                        f"🧪 【{actor.user_name}】暗中向【{target.user_name}】施放了【{pill_name}】！\n"
                        f"{effect_msg}\n（今日施毒 {used + 1}/{self.DAILY_POISON_LIMIT}）"
                    )
        yield event.plain_result(reply)
