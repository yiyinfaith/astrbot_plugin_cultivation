"""使用/卸下、炼丹、商店、背包、通用锁与赠送指令处理器（严禁在事务块内 yield）。"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Dict, List

from ..core.shop_manager import PAVILIONS
from ..utils.common import (
    did_you_mean,
    extract_target_user_id,
    format_duration,
    get_command_args,
    parse_strict_positive_int,
    suggest_names,
    today_str,
)

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class InventoryHandlers:
    def __init__(self, plugin: "CultivationPlugin"):
        self.p = plugin

    # ==================== 使用与卸下 ====================

    async def handle_use(self, event):
        """统一使用：丹药服用、兵器/防具/功法穿戴、换背包、灵草服用、种子播种。"""
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result(
                "用法：修仙使用 <物品名> [数量]\n"
                "丹药=服用，兵器/防具/功法=装备，背包=换上，灵草=吃下，种子=播种"
            )
            return
        name = args[0]
        cm = self.p.config_manager

        if cm.get_herb_info(name):
            async for r in self.p.gameplay_h.handle_eat_herb(event):
                yield r
            return
        seed = cm.get_seed_by_name(name)
        if seed and seed.get("seed_name") == name:
            async for r in self.p.gameplay_h.handle_plant(event):
                yield r
            return

        count = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=999)
        if count is None:
            yield event.plain_result("数量必须为 1~999 之间的正整数。")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
                if cm.is_pill(name):
                    ok, msg = self.p.pill_mgr.use_pill(player, name, count)
                elif cm.get_ring_by_name(name):
                    ok, msg = self.p.ring_mgr.upgrade_ring(player, name)
                elif self.p.equipment_mgr.resolve_item(name):
                    ok, msg = self.p.equipment_mgr.equip(player, name)
                    if not ok and not self.p.ring_mgr.has_item(player, name, 1) and self._worn_hint(player, name):
                        msg = f"【{name}】已经装备在身上了。"
                elif cm.resolve_item_name(name):
                    ok, msg = False, f"「{name}」是炼丹材料，不能直接使用，发送「修仙丹方」查看用途。"
                else:
                    ok, msg = False, self._unknown_item_msg(name, player)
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

    # ==================== 炼丹 ====================

    async def handle_recipes(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        yield event.plain_result(self.p.alchemy_mgr.format_recipes(player, " ".join(get_command_args(event))))

    async def handle_craft(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙炼丹 <丹药名或编号> [炼制次数]")
            return
        max_batch = self.p.settings.craft_max_batch
        times = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=max_batch)
        if times is None:
            yield event.plain_result(f"炼制次数必须为 1~{max_batch} 之间的正整数。")
            return
        _, msg = await self.p.alchemy_mgr.craft(uid, args[0], times)
        yield event.plain_result(msg)

    # ==================== 修仙商店 ====================

    SHOP_SECTION_ALIASES = {
        "丹药": "pill_pavilion", "丹": "pill_pavilion", "丹药区": "pill_pavilion",
        "兵器": "weapon_pavilion", "器": "weapon_pavilion", "兵器区": "weapon_pavilion",
        "百宝": "treasure_pavilion", "百宝区": "treasure_pavilion",
        "防具": "treasure_pavilion", "功法": "treasure_pavilion", "背包": "treasure_pavilion",
    }

    def _seed_section_lines(self, player) -> List[str]:
        cm, st = self.p.config_manager, self.p.settings
        lines = ["〔种子区〕不限量、不刷新"]
        for idx, sd in enumerate(self.p.farm_mgr.cfg.get("seeds", []), 1):
            req = int(sd.get("required_level", 0))
            lock = "" if not player or player.level_index >= req else f"｜🔒需{cm.get_level_name(req)}"
            mins = max(1, int(round(int(sd["grow_minutes"]) / st.farm_growth_speed_multiplier)))
            lines.append(
                f"{idx}. {sd['seed_name']} [{sd['rank']}] — {int(sd['seed_price']):,} 灵石"
                f"｜{format_duration(mins * 60)}成熟｜产 {sd['herb_name']}×{sd['base_yield']}{lock}"
            )
        return lines

    async def handle_shop(self, event):
        args = get_command_args(event)
        want_seed = True
        if args:
            if args[0] in ("种子", "种子区", "种子铺"):
                shop_ids = []
            else:
                sid = self.SHOP_SECTION_ALIASES.get(args[0])
                if not sid:
                    yield event.plain_result(
                        f"没有「{args[0]}」这个分区。可选：修仙商店 丹药 / 兵器 / 百宝 / 种子（不填则查看全部货架）"
                    )
                    return
                shop_ids, want_seed = [sid], False
        else:
            shop_ids = list(PAVILIONS)
        shelves = []
        if shop_ids:
            async with self.p.db.transaction():
                shelves = [(sid, *(await self.p.shop_mgr.get_or_refresh_pavilion(sid))) for sid in shop_ids]
        player = await self.p.db.get_player(str(event.get_sender_id()))
        lines = ["🏮 【修仙商店】" + (
            f"距下次刷新：{format_duration(min(max(0, ts + self.p.settings.shop_refresh_hours * 3600 - int(time.time())) for _, ts, _ in shelves))}"
            if shelves else "种子区"
        ), "用法：修仙购买 <名> [数量]｜修仙物品信息 <名>｜修仙商店 [丹药|兵器|百宝|种子]"]
        for sid, _, items in shelves:
            lines.append("")
            lines.append(f"〔{PAVILIONS.get(sid, '货架')}〕")
            if not items:
                lines.append("（暂无货物）")
            for idx, it in enumerate(items, 1):
                disc = it.get("discount", 1.0)
                tag = f"({disc*10:.1f}折)" if disc < 0.99 else ""
                lines.append(
                    f"{idx}. {it['name']} [{it.get('rank', '凡品')}] — {it['price']:,} 灵石 {tag}"
                    f"｜余 {it['stock']}｜限购 {self.p.shop_mgr.personal_limit(str(it.get('category', '')))}"
                )
        if want_seed:
            lines.append("")
            lines += self._seed_section_lines(player)
        yield event.plain_result("\n".join(lines))

    async def handle_buy(self, event):
        """统一购买：灵草种子走种子铺（不限量），其余物品走商店货架。"""
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙购买 <物品名或种子名> [数量]（货架与种子见「修仙商店」）")
            return
        name = args[0]
        cm = self.p.config_manager
        seed = cm.get_seed_by_name(name)
        is_seed = bool(seed and seed.get("seed_name") == name)
        max_cnt = 999 if is_seed else 99
        cnt = parse_strict_positive_int(args[1] if len(args) > 1 else None, default=1, max_val=max_cnt)
        if cnt is None:
            yield event.plain_result(f"购买数量必须为 1~{max_cnt} 之间的正整数。")
            return
        if is_seed:
            _, msg = await self.p.farm_mgr.buy_seed(uid, name, cnt)
        elif cm.get_herb_info(name):
            seed_name = cm.get_herb_info(name)["seed"]["seed_name"]
            msg = f"灵草不能直接购买，可「修仙购买 {seed_name}」自己种出【{name}】。"
        else:
            _, msg = await self.p.shop_mgr.buy_item(uid, name, cnt)
        yield event.plain_result(msg)

    def _pill_info_lines(self, pill, player) -> List[str]:
        cm = self.p.config_manager
        req = int(pill.get("required_level_index", 0))
        lines = [
            f"💊 【{pill['name']}】[{pill.get('rank', '凡品')}]｜丹药",
            f"效果：{self.p.pill_mgr.describe_pill(pill)}",
            f"服用境界：{cm.get_level_name(req)}及以上" if req > 0 else "服用境界：不限",
            f"参考价：{int(pill.get('price', 0)):,} 灵石｜回收价：{self._sell_unit_price(pill['name']):,} 灵石",
        ]
        tlv = pill.get("target_level_index")
        if pill.get("subtype") == "breakthrough" and tlv is not None:
            lines.append(f"适用突破：{cm.get_level_name(max(0, int(tlv) - 1))} → {cm.get_level_name(int(tlv))}")
        max_doses = self.p.pill_mgr.max_doses_of(pill)
        if pill.get("pill_category") == "legacy" and any(
            k in (pill.get("effect") or {})
            for k in ("add_attack", "add_defense", "add_max_hp", "add_spiritual_power", "add_mental_power")
        ):
            max_doses = int(pill.get("max_doses") or 5)
        if player and max_doses is not None:
            lines.append(f"你已服用：{self.p.pill_mgr.doses_taken(player, pill['name'])}/{max_doses} 颗")
        return lines

    async def handle_item_info(self, event):
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙物品信息 <物品名>（兵器、防具、功法、背包、丹药、灵草、种子、材料都能查）")
            return
        cm = self.p.config_manager
        query = args[0].strip()
        name = cm.resolve_item_name(query)
        if not name:
            cands = [n for n in cm.all_item_names() if query in n]
            if len(cands) == 1:
                name = cands[0]
            elif cands:
                more = f" 等 {len(cands)} 项" if len(cands) > 15 else ""
                yield event.plain_result(
                    f"未找到「{query}」，你要找的是不是：{'、'.join(cands[:15])}{more}？\n请发送完整名称查询。"
                )
                return
            else:
                hint = did_you_mean(query, cm.all_item_names())
                yield event.plain_result(
                    f"未查询到物品「{query}」。" + (hint or "可在「修仙商店」「修仙背包」「修仙丹方」里查看物品名称。")
                )
                return

        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        lines: List[str] = []
        pill = cm.get_pill_by_name(name)
        seed = cm.get_seed_by_name(name)
        herb = cm.get_herb_info(name)
        if pill:
            lines = self._pill_info_lines(pill, player)
        elif seed and seed.get("seed_name") == name:
            req = int(seed.get("required_level", 0))
            lines = [
                f"🌱 【{name}】[{seed.get('rank', '凡品')}]｜种子",
                f"种出：{seed.get('herb_name')}（稀有变异：{seed.get('rare_herb_name', '无')}）",
                f"成熟：{format_duration(int(seed.get('grow_minutes', 60)) * 60)}｜每块地基础产量 {seed.get('base_yield', 1)} 株",
                f"种植境界：{cm.get_level_name(req)}及以上" if req > 0 else "种植境界：不限",
                f"种子铺售价：{int(seed.get('seed_price', 0)):,} 灵石｜回收价：{self._sell_unit_price(name):,} 灵石",
            ]
            if seed.get("description"):
                lines.append(f"简介：{seed['description']}")
        elif herb:
            extra = f"｜下次破境 +{herb['breakthrough_bonus']}%" if herb["breakthrough_bonus"] else ""
            lines = [
                f"🌿 【{name}】{'✨稀有' if herb.get('is_rare') else ''}｜灵草",
                f"坊市售价：{herb['sell_price']:,} 灵石/株（按全价出售）",
                f"直接服用：+{herb['eat_exp']:,} 修为{extra}",
                "用途：炼丹材料，也可「修仙使用」吃下或出售",
            ]
        else:
            info = cm.get_item_by_name(name) or {}
            kind = self.p.ring_mgr.classify_item(name)
            lines = [
                f"📖 【{info.get('name', name)}】[{info.get('rank', '凡品')}]｜{kind}",
                f"参考价：{int(info.get('price', 0) or 0):,} 灵石｜回收价：{self._sell_unit_price(name):,} 灵石",
            ]
            ring = cm.get_ring_by_name(name)
            if ring:
                req = int(ring.get("required_level_index", 0))
                lines.append(f"容量：{ring.get('capacity', 20)} 格｜佩戴境界：{cm.get_level_name(req) if req > 0 else '不限'}")
            eq = self.p.equipment_mgr.resolve_item(name)
            if eq:
                lines.append(f"属性：{eq.get_attribute_display()}")
            if info.get("description"):
                lines.append(f"简介：{info['description']}")

        alch = self.p.alchemy_mgr
        recipe = alch.recipe_for(name)
        if recipe:
            lines.append(alch.format_recipe_line(recipe, player) + f"｜炼制：修仙炼丹 {name} [次数]")
        uses = alch.recipes_using(name)
        if uses:
            more = f" 等 {len(uses)} 种" if len(uses) > 8 else ""
            lines.append(f"可炼制：{'、'.join(uses[:8])}{more}")
        if player:
            have = self.p.ring_mgr.get_item_count(player, name) + player.get_pills_inventory().get(name, 0)
            worn = name in (player.weapon, player.armor, player.main_technique, player.storage_ring) or name in player.get_techniques_list()
            locked = name in await self._locked_set(uid)
            tags = []
            if worn:
                tags.append("穿戴中")
            if locked:
                tags.append("🔒已锁定")
            lines.append(f"你持有：{have} 件" + (f"（{'、'.join(tags)}）" if tags else ""))
        yield event.plain_result("\n".join(lines))

    # ==================== 通用锁 ====================

    async def _locked_set(self, uid: str) -> set:
        profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
        return set(profile.locked_items)

    async def handle_lock_item(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            player = await self.p.db.get_player(uid)
            if not player:
                yield event.plain_result("请先发送「修仙注册」踏入仙途。")
                return
            profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
            if not profile.locked_items:
                yield event.plain_result("你还没有锁定任何物品。用法：修仙锁定 <物品名>（锁住后不会被出售或赠送）")
                return
            ring = player.get_storage_ring_items()
            pills = player.get_pills_inventory()
            rows = [f"• 🔒{n} ×{ring.get(n, 0) + pills.get(n, 0)}" for n in profile.locked_items]
            yield event.plain_result("\n".join([f"🔒 【已锁定物品】共 {len(rows)} 种", *rows, "", "解锁：修仙解锁 <物品名>"]))
            return
        async for r in self._set_lock(event, uid, args[0], True):
            yield r

    async def handle_unlock_item(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙解锁 <物品名>")
            return
        async for r in self._set_lock(event, uid, args[0], False):
            yield r

    async def _set_lock(self, event, uid: str, raw_name: str, lock: bool):
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
                profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
                locked = list(profile.locked_items)
                name = self.p.config_manager.resolve_item_name(raw_name) or raw_name.strip()
                owned = self.p.ring_mgr.get_item_count(player, name) + player.get_pills_inventory().get(name, 0)
                if lock:
                    if name in locked:
                        msg = f"【{name}】已经锁定。"
                    elif owned <= 0 and not self.p.config_manager.resolve_item_name(name):
                        msg = self._unknown_item_msg(raw_name, player)
                    else:
                        locked.append(name)
                        profile.locked_items = locked
                        await self.p.db.update_farm_profile(profile)
                        herb_note = "，一键出售也会跳过它" if self.p.config_manager.get_herb_info(name) else ""
                        msg = f"🔒 已锁定【{name}】：不会被出售或赠送{herb_note}。"
                elif name not in locked:
                    msg = f"【{name}】并未锁定。" + (
                        f"当前已锁定：{'、'.join(locked)}" if locked else "你目前没有锁定任何物品。"
                    )
                else:
                    locked.remove(name)
                    profile.locked_items = locked
                    await self.p.db.update_farm_profile(profile)
                    msg = f"🔓 已解锁【{name}】。"
        yield event.plain_result(msg)

    def _sell_unit_price(self, name: str) -> int:
        """回收单价：灵草全价；种子按种子铺价×回收比例；其余按参考价×回收比例（有保底价），
        且始终低于商店最低售价，杜绝低买高卖。"""
        cm = self.p.config_manager
        st = self.p.settings
        herb = cm.get_herb_info(name)
        if herb:
            return int(herb["sell_price"])
        seed = cm.get_seed_by_name(name)
        if seed and seed.get("seed_name") == name:
            seed_price = int(seed.get("seed_price", 0) or 0)
            return min(max(0, seed_price - 1), max(1, int(seed_price * st.shop_sell_ratio)))
        info = cm.get_item_by_name(name) or {}
        ref_price = int(info.get("price", 0) or 0)
        price = max(st.shop_sell_min_price, int(ref_price * st.shop_sell_ratio))
        if ref_price > 0:
            min_buy = max(10, int(ref_price * st.shop_discount_min))
            price = min(price, min_buy - 1)
        return max(0, price)

    def _unknown_item_msg(self, query: str, player=None, selling: bool = False) -> str:
        """未知物品的友好提示：分类名提示一键出售，其余优先从持有物品里找相近的名字。"""
        if selling and query in self.BAG_CATEGORIES:
            return f"「{query}」是种类名。一键卖出这一类请发送「修仙出售 全部{query}」。"
        held = []
        if player:
            held = list(player.get_storage_ring_items()) + list(player.get_pills_inventory())
        cands = suggest_names(query, held) or suggest_names(query, self.p.config_manager.all_item_names())
        if cands:
            return f"未找到物品「{query}」。你要找的是不是：{'、'.join(cands)}？"
        return f"未找到物品「{query}」，可发送「修仙背包」查看持有物品。"

    def _worn_hint(self, player, name: str) -> str:
        if name in (player.weapon, player.armor, player.main_technique) or name in player.get_techniques_list():
            return f"【{name}】正穿在身上，请先「修仙卸下 {name}」。"
        if name == player.storage_ring:
            return f"【{name}】正在使用中，请先「修仙使用」别的背包换下它。"
        return ""

    # ==================== 背包、回收与赠送 ====================

    def _next_bag_hint(self, player) -> str:
        cap = self.p.ring_mgr.get_capacity(player)
        bigger = sorted(
            (r for r in self.p.config_manager.storage_rings_config if int(r.get("capacity", 0)) > cap),
            key=lambda r: int(r.get("capacity", 0)),
        )
        if not bigger:
            return "已是最大的背包"
        nxt = bigger[0]
        req = int(nxt.get("required_level_index", 0))
        lv = self.p.config_manager.get_level_name(req) if req > 0 else "不限"
        return f"下一档：{nxt['name']}（{nxt['capacity']} 格，需{lv}，可在商店百宝区购得）"

    BAG_CATEGORIES = ("丹药", "灵草", "种子", "兵器", "装备", "功法", "材料", "背包", "杂物")

    async def handle_storage_ring(self, event):
        """一个背包看全部：物品、丹药与身上的装备；支持按分类或关键词筛选。"""
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        filt = args[0].strip() if args else ""

        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        items = player.get_storage_ring_items()
        pills = player.get_pills_inventory()
        cap = self.p.ring_mgr.get_capacity(player)
        locked = await self._locked_set(uid)
        cm = self.p.config_manager

        entries = [(self.p.ring_mgr.classify_item(n), n, c) for n, c in items.items()]
        entries += [("丹药", n, c) for n, c in pills.items()]
        if filt in self.BAG_CATEGORIES:
            entries = [e for e in entries if e[0] == filt]
        elif filt:
            kw = filt.lower()
            entries = [e for e in entries if kw in e[1].lower()]
        entries.sort(key=lambda x: (x[0] != "丹药", x[0], x[1]))

        def mark(n: str) -> str:
            return f"{'🔒' if n in locked else ''}{n}"

        if filt:
            title = f"🎒 【{player.user_name}的背包 · {filt}】共 {len(entries)} 种"
            if not entries:
                tip = (
                    "背包里没有该类物品。" if filt in self.BAG_CATEGORIES
                    else f"背包里没有名称含「{filt}」的物品。可按分类筛选：{'/'.join(self.BAG_CATEGORIES)}，或换个关键词。"
                )
                yield event.plain_result(f"{title}\n{tip}")
                return
            lines = [title]
            for cat, name, cnt in entries:
                herb = cm.get_herb_info(name)
                if herb:
                    bt = f"｜破境+{herb['breakthrough_bonus']}%" if herb["breakthrough_bonus"] else ""
                    lines.append(f"• {mark(name)} ×{cnt}｜卖 {herb['sell_price']:,}/株｜吃 +{herb['eat_exp']:,} 修为{bt}")
                else:
                    lines.append(f"• {mark(name)} ×{cnt}（{cat}）")
            if filt in self.BAG_CATEGORIES:
                val = sum(self._sell_unit_price(n) * c for _, n, c in entries if n not in locked)
                if val:
                    lines.append(f"回收估值：{val:,} 灵石（「修仙出售 全部{filt}」一键卖出，锁定的不卖）")
            lines.append("操作：修仙使用 <名> [数]｜修仙出售 <名> [数]｜修仙锁定 <名>｜修仙物品信息 <名>")
            yield event.plain_result("\n".join(lines))
            return

        by_cat: Dict[str, List[str]] = {}
        cat_val: Dict[str, int] = {}
        for cat, name, cnt in entries:
            by_cat.setdefault(cat, []).append(f"{mark(name)} ×{cnt}")
            if name not in locked:
                cat_val[cat] = cat_val.get(cat, 0) + self._sell_unit_price(name) * cnt
        grouped = [
            f"【{cat}】" + "、".join(vals) + (f"（可回收 {cat_val[cat]:,} 灵石）" if cat_val.get(cat) else "")
            for cat, vals in by_cat.items()
        ]

        techs = player.get_techniques_list()
        worn = [
            f"兵器 {player.weapon or '无'}",
            f"防具 {player.armor or '无'}",
            f"心法 {player.main_technique or '无'}",
            f"功法 {'、'.join(techs) if techs else '无'}",
        ]
        lines = [
            f"🎒 【{player.user_name}的背包】{player.storage_ring}（物品 {len(items)}/{cap} 格，丹药不占格）",
            f"【灵石】{player.gold:,}",
            "【穿戴中】" + "｜".join(worn),
            *(grouped or ["（背包空空如也）"]),
            "",
            self._next_bag_hint(player),
            "筛选：修仙背包 <分类|关键词>（分类：丹药/灵草/种子/兵器/装备/功法/材料/背包）",
            "操作：修仙使用 <名> [数]｜修仙卸下 <部位|名>｜修仙出售 <名> [数]｜修仙锁定 <名>｜修仙赠送 @道友 <名> [数]",
            "一键出售：修仙出售 全部<分类>（如 全部灵草、全部材料，锁定的不卖）",
        ]
        yield event.plain_result("\n".join(lines))

    async def handle_sell_item(self, event):
        """出售任意物品：灵草按坊市全价，种子按种子铺价 5 折，丹药与其余物品按参考价 5 折；锁定物品不卖。"""
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result(
                "用法：修仙出售 <物品名> [数量]，或「修仙出售 全部<分类>」一键卖出该类未锁定物品\n"
                f"分类：{self._sell_all_names()}"
            )
            return
        item_name = args[0].strip()
        raw_cnt = args[1] if len(args) > 1 else None

        if item_name.startswith("全部"):
            cat = item_name[2:].strip()
            if not cat and len(args) > 1:
                extra = args[1].strip()
                tail = "" if extra in self.BAG_CATEGORIES else f"\n可选：{self._sell_all_names()}"
                yield event.plain_result(f"「全部」和种类之间不要加空格，请发送「修仙出售 全部{extra}」。{tail}")
                return
            if cat not in self.BAG_CATEGORIES:
                head = "请写明要一键出售的种类，例如「修仙出售 全部灵草」。" if not cat else f"没有「{cat}」这个种类。"
                yield event.plain_result(
                    f"{head}\n可选：{self._sell_all_names()}\n"
                    "已锁定的物品会自动跳过，穿戴中的装备不会被卖。"
                )
                return
            yield event.plain_result(await self._sell_all_category(uid, cat))
            return

        cnt = parse_strict_positive_int(raw_cnt, default=1, max_val=9999)
        if cnt is None:
            yield event.plain_result("出售数量必须为 1~9999 之间的正整数。")
            return

        is_pill = self.p.config_manager.is_pill(item_name)
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            elif item_name in await self._locked_set(uid):
                reply = f"【{item_name}】已锁定，无法出售。如需出售请先「修仙解锁 {item_name}」。"
            else:
                have = (
                    player.get_pills_inventory().get(item_name, 0)
                    if is_pill
                    else self.p.ring_mgr.get_item_count(player, item_name)
                )
                if have < cnt:
                    hint = "" if have > 0 or is_pill else self._worn_hint(player, item_name)
                    if not hint and have <= 0 and not self.p.config_manager.resolve_item_name(item_name):
                        hint = self._unknown_item_msg(item_name, player, selling=True)
                    reply = hint or f"背包中【{item_name}】不足（当前 {have}，欲售 {cnt}）。"
                else:
                    unit_price = self._sell_unit_price(item_name)
                    gain = unit_price * cnt
                    if is_pill:
                        self.p.pill_mgr.remove_pill(player, item_name, cnt)
                    else:
                        self.p.ring_mgr.remove_item(player, item_name, cnt)
                    player.gold += gain
                    await self.p.db.update_player(player)
                    reply = (
                        f"💰 【坊市回收】已售出【{item_name}】x{cnt}（单价 {unit_price:,} 灵石），获利 +{gain:,} 灵石！\n"
                        f"当前灵石：{player.gold:,}"
                    )
        yield event.plain_result(reply)

    def _sell_all_names(self) -> str:
        return "/".join(f"全部{c}" for c in self.BAG_CATEGORIES)

    async def _sell_all_category(self, uid: str, cat: str) -> str:
        """一键卖出某一分类下全部未锁定物品（穿戴中的装备不在背包里，天然不会被卖）。"""
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                return "请先发送「修仙注册」踏入仙途。"
            locked = await self._locked_set(uid)
            if cat == "丹药":
                source = dict(player.get_pills_inventory())
            else:
                source = {
                    n: c for n, c in player.get_storage_ring_items().items()
                    if self.p.ring_mgr.classify_item(n) == cat
                }
            sold: List[str] = []
            skipped: List[str] = []
            total = 0
            for name, cnt in sorted(source.items()):
                cnt = int(cnt or 0)
                if cnt <= 0:
                    continue
                if name in locked:
                    skipped.append(name)
                    continue
                unit = self._sell_unit_price(name)
                if cat == "丹药":
                    ok, _ = self.p.pill_mgr.remove_pill(player, name, cnt)
                else:
                    ok, _ = self.p.ring_mgr.remove_item(player, name, cnt)
                if not ok:
                    continue
                total += unit * cnt
                sold.append(f"• {name} ×{cnt}（单价 {unit:,}，计 {unit * cnt:,}）")
            if not sold:
                if skipped:
                    return f"背包里的{cat}都已锁定（{'、'.join(skipped)}），如需出售请先「修仙解锁 <名>」。"
                return f"背包里没有可出售的{cat}。"
            player.gold += total
            await self.p.db.update_player(player)
        lines = [f"💰 【坊市回收 · 全部{cat}】售出 {len(sold)} 种", *sold, f"共得灵石 +{total:,}（当前灵石：{player.gold:,}）"]
        if skipped:
            lines.append(f"🔒 已跳过锁定：{'、'.join(skipped)}")
        return "\n".join(lines)

    async def handle_gift(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        target_id = extract_target_user_id(event, args, first_arg_only=True)
        # 仅在首个参数正好是该纯数字 target_id 时剥离 1 次，防止误删后面的数量参数
        clean_args = list(args)
        if target_id and clean_args and clean_args[0].lstrip("@") == target_id:
            clean_args = clean_args[1:]

        if not target_id or not clean_args:
            yield event.plain_result("用法：修仙赠送 @道友 <物品名> [数量]（赠礼直接到账）")
            return
        if target_id == uid:
            yield event.plain_result("不能给自己赠送物品。")
            return
        item_name = clean_args[0]
        count = parse_strict_positive_int(
            clean_args[1] if len(clean_args) > 1 else None, default=1, max_val=999
        )
        if count is None:
            yield event.plain_result("赠送数量必须为 1~999 之间的正整数。")
            return

        async with self.p.db.transaction():
            sender = await self.p.db.get_player(uid)
            receiver = await self.p.db.get_player(target_id)
            if not sender:
                reply = "请先发送「修仙注册」踏入仙途。"
            elif not receiver:
                reply = "对方尚未入道，无法赠送。"
            elif not self.p.config_manager.resolve_item_name(item_name) and not (
                self.p.ring_mgr.get_item_count(sender, item_name) or sender.get_pills_inventory().get(item_name)
            ):
                reply = self._unknown_item_msg(item_name, sender)
            elif item_name in await self._locked_set(uid):
                reply = f"【{item_name}】已锁定，无法赠送。如需赠送请先「修仙解锁 {item_name}」。"
            elif sender.level_index < self.p.settings.gift_min_level:
                need = self.p.config_manager.get_level_name(
                    self.p.settings.gift_min_level, sender.cultivation_type
                )
                reply = f"为防小号套利，赠送物品需先修炼至【{need}】境界。"
            else:
                day = today_str()
                used = await self.p.db.get_daily_counter(uid, "gift_send", day)
                gift_limit = self.p.settings.gift_daily_limit
                if used >= gift_limit:
                    reply = (
                        "赠送功能当前未开放。" if gift_limit <= 0
                        else f"今日赠送次数已达上限（{used}/{gift_limit}），明日再来吧。"
                    )
                else:
                    if self.p.config_manager.is_pill(item_name):
                        ok, err = self.p.pill_mgr.remove_pill(sender, item_name, count)
                        dest = "丹药背包"
                        if ok:
                            self.p.pill_mgr.add_pill(receiver, item_name, count)
                    else:
                        ok, err = self.p.ring_mgr.remove_item(sender, item_name, count)
                        dest = "背包"
                        if not ok and not self.p.ring_mgr.has_item(sender, item_name, 1):
                            err = self._worn_hint(sender, item_name) or err
                        if ok:
                            self.p.ring_mgr.add_item(receiver, item_name, count, force=True)

                    if not ok:
                        reply = err
                    else:
                        await self.p.db.increment_daily_counter(uid, "gift_send", day, 1)
                        await self.p.db.update_player(sender)
                        await self.p.db.update_player(receiver)
                        reply = (
                            f"🎁 赠礼已直接送达！（今日已赠 {used + 1}/{gift_limit}）\n"
                            f"【{sender.user_name}】赠送【{receiver.user_name}】的【{item_name}】x{count} 已自动收入对方{dest}。"
                        )
        yield event.plain_result(reply)

    # ==================== 施毒 ====================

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
            cm = self.p.config_manager
            poisons = [
                n for n in cm.all_item_names()
                if (cm.get_pill_by_name(n) or {}).get("subtype") in DEBUFF_SUBTYPES
            ]
            yield event.plain_result(f"「{pill_name}」不是毒丹，无法施毒。可用的毒丹：{'、'.join(poisons)}")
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
                reply = f"你的背包中没有「{pill_name}」。"
            else:
                used = await self.p.db.get_daily_counter(uid, "poison_cast", day)
                hit = await self.p.db.get_daily_counter(target_id, "poisoned", day)
                poison_limit = self.p.settings.poison_daily_limit
                if poison_limit <= 0:
                    reply = "施毒功能当前未开放。"
                elif used >= poison_limit:
                    reply = f"今日施毒次数已用尽（{used}/{poison_limit}），明日再来。"
                elif hit >= self.p.settings.poisoned_daily_limit:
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
                        f"{effect_msg}\n（今日施毒 {used + 1}/{poison_limit}）"
                    )
        yield event.plain_result(reply)
