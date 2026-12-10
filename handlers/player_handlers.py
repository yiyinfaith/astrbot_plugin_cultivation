"""基础角色、修炼、签到、重开与突破指令处理器（严禁在事务块内 yield）。"""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.message_components import Image as MessageImage

from ..draw import get_help_image_bytes
from ..models import UserStatus
from ..utils.common import format_duration, get_command_args, today_str

if TYPE_CHECKING:
    from ..main import CultivationPlugin


class PlayerHandlers:
    def __init__(self, plugin: "CultivationPlugin"):
        self.p = plugin

    async def handle_help(self, event):
        try:
            png_bytes = get_help_image_bytes()
            yield event.chain_result([MessageImage.fromBytes(png_bytes)])
            return
        except Exception as exc:
            logger.warning(f"[修仙世界] 帮助图片渲染失败，降级为纯文本: {exc}")

        lines = [
            "🪷 【修仙世界 · 指令速查】",
            "（所有指令统一以「修仙」开头，管理员面板在 AstrBot 插件详情页「修仙管理」）",
            "",
            "【基础与修炼】",
            "• 修仙注册 [灵修|体修] — 踏入仙途开启修行",
            "• 修仙状态 — 查看境界、属性、战力与状态",
            "• 修仙签到 — 每日签到领灵石与修为",
            "• 修仙闭关 / 修仙出关 — 挂机吐纳修炼",
            "• 修仙突破信息 / 修仙突破 [破境丹] — 查看并尝试破境",
            "• 修仙改名 <新道号> / 修仙重开 — 修改道号或弃道重开",
            "• 修仙飞升 — 圆满后转世重修，保留物品并获永久全属性加成",
            "",
            "【历练系统】",
            "• 修仙历练 [地图] [短途|中途|长途] — 查看地图或启程历练",
            "• 修仙历练状态 / 修仙历练结算 / 修仙取消历练",
            "",
            "【随身灵田】",
            "• 修仙灵田 [@道友] — 查看自己或偷看群友药园（返回 2.5D 土地图）",
            "• 修仙种子 / 修仙买种子 <名> [数] — 逛种子铺与买种子",
            "• 修仙种植 <名> [数] / 修仙收获 — 播种与一键丰收",
            "• 修仙除虫 [@道友] / 修仙铲除 — 清噬灵虫与翻土清枯",
            "• 修仙开垦灵田 / 修仙改良灵土 — 扩地与升级土质（升级瞬熟灵草）",
            "• 修仙浇水 @道友 / 修仙偷菜 @道友 — 施灵雨互助与顺手牵羊",
            "• 修仙服用灵草 <名> [数] / 修仙出售灵草 <名|全部> [数]",
            "• 修仙灵草 / 修仙锁草 <名> / 修仙解草 <名> — 灵草速览与防误卖保护",
            "",
            "【三阁、丹道与储物戒】",
            "• 修仙丹阁 / 修仙器阁 / 修仙百宝阁 / 修仙购买 <名> [数]",
            "• 修仙丹药 / 修仙服丹 <名> [数] / 修仙丹药信息 <名>",
            "• 修仙丹方 / 修仙炼丹 <丹名> [次数]",
            "• 修仙装备栏 / 修仙装备 <名> / 修仙卸下 <部位|名>",
            "• 修仙储物戒 [页码] / 修仙换戒 <名> / 修仙出售 <名> [数] / 修仙丢弃 <名> [数]",
            "• 修仙搜物 <关键词> / 修仙物品信息 <名>",
            "• 修仙赠予 @道友 <名> [数] — 直接送达对方背包",
            "",
            "【社交与排行】",
            "• 修仙切磋 @道友 / 修仙决斗 @道友",
            "• 修仙施毒 @道友 <毒丹> — 对群友施放虚弱丹等毒丹",
            "• 修仙双修 @道友 / 修仙接受双修 / 修仙拒绝双修",
            "• 修仙排行 [境界|战力|灵石|偷菜]",
        ]
        yield event.plain_result("\n".join(lines))

    async def handle_register(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        ctype = "体修" if (args and args[0] == "体修") else "灵修"
        sender_name = getattr(event, "get_sender_name", lambda: "")() or f"修士{uid[-4:]}"

        async with self.p.db.transaction():
            existing = await self.p.db.get_player(uid)
            if existing:
                reply = f"道友【{existing.user_name}】早已踏入仙途，当前境界【{existing.get_level(self.p.config_manager)}】。"
            else:
                player = self.p.cultivation_mgr.create_new_player(uid, sender_name, ctype)
                await self.p.db.create_player(player, initial_plots=self.p.farm_mgr.initial_plots)
                # 注册即开始计算重开冷却，杜绝「注册→立刻重开」刷灵根
                await self.p.db.set_system_config(f"rebirth_last_{uid}", str(int(time.time())))
                speed = self.p.cultivation_mgr.get_root_speed(player.spiritual_root)
                reply = (
                    f"✨ 恭喜【{player.user_name}】正式踏入仙途！\n"
                    f"路线：{player.cultivation_type}｜灵根：{player.spiritual_root}（修炼倍率 {speed:.2f}x）\n"
                    f"境界：{player.get_level(self.p.config_manager)}｜初始灵石：{player.gold:,}\n"
                    f"🎁 随身药园（须弥灵戒）已开启：自带 {self.p.farm_mgr.initial_plots} 块凡土与 青灵草种 x2！\n"
                    f"发送「修仙帮助」查看全部玩法，或直接「修仙种植 青灵草种」「修仙闭关」。"
                )
        yield event.plain_result(reply)

    async def handle_status(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("你尚未入道，请先发送「修仙注册 [灵修|体修]」。")
            return

        cd = await self.p.db.get_user_cd(uid)
        eq_items = self.p.equipment_mgr.get_equipped_items(player)
        mults = self.p.pill_mgr.get_active_multipliers(player)
        attrs = player.get_total_attributes(eq_items, mults)
        power = player.get_combat_power(eq_items, mults)
        req_exp = player.get_required_exp(self.p.config_manager)
        speed = self.p.cultivation_mgr.get_root_speed(player.spiritual_root)
        async with self.p.db.transaction():
            profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
        soil = self.p.config_manager.get_soil_level(profile.soil_level)

        status_text = UserStatus.get_name(cd.type)
        if cd.type == UserStatus.CULTIVATING and player.cultivation_start_time > 0:
            elapsed = max(0, int(time.time()) - player.cultivation_start_time)
            status_text = f"闭关中（已闭关 {format_duration(elapsed)}）"
        elif cd.type == UserStatus.ADVENTURING:
            left = max(0, cd.scheduled_time - int(time.time()))
            mname = cd.extra_data.get("map_name", "历练地")
            status_text = f"历练中·{mname}（{'可结算' if left == 0 else '剩 ' + format_duration(left)}）"

        exp_line = f"{player.experience:,} / {req_exp:,}" if req_exp > 0 else f"{player.experience:,}（已达巅峰）"
        buffs = []
        if player.has_resurrection_pill:
            buffs.append("回生护魂")
        if player.has_debuff_shield:
            buffs.append("定魂护盾")
        if player.level_up_rate > 0:
            buffs.append(f"破境保底+{player.level_up_rate}%")
        now_ts = int(time.time())
        for eff in player.get_active_pill_effects():
            left = int(eff.get("expires_at", 0)) - now_ts
            if left > 0:
                buffs.append(f"{eff.get('name', '丹药')}（{format_duration(left)}）")
        gains = player.get_permanent_pill_gains()
        if float(gains.get("_limit_bonus", 0) or 0) > 0:
            buffs.append(f"潜能+{float(gains['_limit_bonus']):.0%}")
        if float(gains.get("_death_protect", 1.0) or 1.0) < 1.0:
            buffs.append(f"跌境概率×{float(gains['_death_protect']):.0%}")
        life_text = f"{player.lifespan:,} 年"
        if self.p.cultivation_mgr.lifespan_exhausted(player):
            life_text = "0 年（寿元耗尽：修炼减半、破境 -10%）"
        level_text = player.get_level(self.p.config_manager)
        if int(player.ascension or 0) > 0:
            level_text = f"{player.ascension}转·{level_text}"

        lines = [
            f"📜 【修士玉简 · {player.user_name}】",
            f"境界：{level_text}（{player.cultivation_type}）",
            f"灵根：{player.spiritual_root}（{speed:.2f}x）｜寿元：{life_text}",
            f"状态：{status_text}",
            f"修为：{exp_line}",
            f"灵石：{player.gold:,}｜综合战力：{power:,}",
            f"灵气：{attrs['spiritual_qi']}/{attrs['max_spiritual_qi']}｜气血：{attrs['blood_qi']}/{attrs['max_blood_qi']}",
            f"攻防：法伤 {attrs['magic_damage']} / 物伤 {attrs['physical_damage']}｜法防 {attrs['magic_defense']} / 物防 {attrs['physical_defense']}",
            f"神识：{attrs['mental_power']}｜药园：{profile.unlocked_plots}块{soil['name']}",
        ]
        if buffs:
            lines.append("增益：" + "、".join(buffs))
        yield event.plain_result("\n".join(lines))

    async def handle_check_in(self, event):
        uid = str(event.get_sender_id())
        today = today_str()
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            elif player.last_check_in_date == today:
                reply = "你今天已经签到领过俸禄啦，明日再来吧！"
            else:
                cm = self.p.cultivation_mgr
                base_gold = random.randint(
                    self.p.settings.check_in_gold_min,
                    self.p.settings.check_in_gold_max,
                )
                # 签到奖励随境界成长：灵石按当阶收入比例放大，修为折算为 60 分钟闭关
                gold_gain = int(base_gold * cm.gold_per_minute(player.level_index) / max(1.0, cm.gold_per_minute(0)))
                exp_gain = cm.exp_for_minutes(player.level_index, 60, player.cultivation_type)
                player.gold += gold_gain
                player.experience += exp_gain
                player.last_check_in_date = today
                player.restore_all_resources()
                await self.p.db.update_player(player)
                reply = (
                    f"📅 【仙途签到成功】\n"
                    f"获得灵石 +{gold_gain:,}｜修为 +{exp_gain:,}｜灵气气血已回满！\n"
                    f"当前灵石：{player.gold:,}｜当前修为：{player.experience:,}"
                )
        yield event.plain_result(reply)

    async def handle_rename(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        if not args:
            yield event.plain_result("用法：修仙改名 <新道号>（1~12 字）")
            return
        new_name = " ".join(args).strip()
        if not (1 <= len(new_name) <= 12):
            yield event.plain_result("道号长度需在 1 到 12 个字之间。")
            return
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            else:
                dup = await self.p.db.get_player_by_name(new_name)
                if dup and dup.user_id != uid:
                    reply = f"道号「{new_name}」已被其他道友占用，请换一个。"
                else:
                    old = player.user_name
                    player.user_name = new_name
                    await self.p.db.update_player(player)
                    reply = f"已将道号由【{old}】更改为【{new_name}】！"
        yield event.plain_result(reply)

    async def handle_start_cultivation(self, event):
        uid = str(event.get_sender_id())
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            else:
                cd = await self.p.db.get_user_cd(uid)
                if cd.type == UserStatus.CULTIVATING:
                    elapsed = max(0, int(time.time()) - player.cultivation_start_time)
                    reply = f"你已经在闭关中（已闭关 {format_duration(elapsed)}），发送「修仙出关」结算修为。"
                elif cd.type == UserStatus.ADVENTURING:
                    reply = "你正在外出历练中，请先完成或取消历练后再闭关。"
                else:
                    now = int(time.time())
                    player.state = "闭关中"
                    player.cultivation_start_time = now
                    await self.p.db.set_user_cd(uid, UserStatus.CULTIVATING, scheduled_time=0)
                    await self.p.db.update_player(player)
                    max_min = self.p.cultivation_mgr.get_max_cultivation_minutes(player.level_index)
                    reply = (
                        f"🧘 【{player.user_name}】盘膝入定，开始闭关修炼！\n"
                        f"本次最长有效计息：{max_min // 60} 小时，发送「修仙出关」即可结算修为。"
                    )
        yield event.plain_result(reply)

    async def handle_end_cultivation(self, event):
        uid = str(event.get_sender_id())
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            else:
                cd = await self.p.db.get_user_cd(uid)
                if cd.type != UserStatus.CULTIVATING or player.cultivation_start_time <= 0:
                    reply = "你当前并未在闭关中。"
                else:
                    now = int(time.time())
                    eq = self.p.equipment_mgr.get_equipped_items(player)
                    attrs = player.get_total_attributes(eq)
                    # 按闭关区间与加速丹实际重叠时长加权计算倍率，防出关前 1 秒吃丹白嫖
                    pill_exp_mult = self.p.pill_mgr.get_cultivation_overlap_multiplier(
                        player, player.cultivation_start_time, now
                    )
                    eff_min, gained, elapsed_sec = self.p.cultivation_mgr.calculate_cultivation_exp(
                        player,
                        end_time=now,
                        technique_bonus=float(attrs.get("exp_multiplier", 0.0)),
                        pill_exp_multiplier=pill_exp_mult,
                    )
                    player.experience += gained
                    player.state = "空闲"
                    player.cultivation_start_time = 0
                    life_used = self.p.cultivation_mgr.consume_lifespan(player, eff_min)
                    restored = eff_min >= 30
                    if restored:
                        player.restore_all_resources()
                    await self.p.db.clear_user_cd(uid)
                    await self.p.db.update_player(player)

                    if eff_min <= 0:
                        reply = f"你刚闭关 {format_duration(elapsed_sec)}（不足 1 分钟）便起身出关，未获修为。"
                    else:
                        life_note = f"寿元 -{life_used} 年（剩余 {player.lifespan:,} 年）" if life_used else f"寿元剩余 {player.lifespan:,} 年"
                        if self.p.cultivation_mgr.lifespan_exhausted(player):
                            life_note += "\n⚠️ 寿元已尽！修炼收益减半、破境成功率 -10%，请服用增寿/回春类丹药续命。"
                        res_note = "灵气与气血已恢复充盈" if restored else "闭关不足 30 分钟，灵气气血未能回满"
                        reply = (
                            f"🌅 【出关圆满】\n"
                            f"本次闭关 {format_duration(elapsed_sec)}（有效计息 {eff_min} 分钟）\n"
                            f"获得修为 +{gained:,}｜当前修为：{player.experience:,}\n"
                            f"{life_note}\n（{res_note}）"
                        )
        yield event.plain_result(reply)

    async def handle_rebirth(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        confirm = bool(args and args[0] == "确认")
        if not confirm:
            yield event.plain_result(
                "⚠️ 弃道重开将清空当前境界、修为、灵石、储物戒与药园数据，重新随机灵根！\n"
                "若确定重开，请发送：「修仙重开 确认」或「修仙重开 确认 体修」"
            )
            return

        ctype = "体修" if (len(args) >= 2 and args[1] == "体修") else "灵修"
        now = int(time.time())
        key = f"rebirth_last_{uid}"
        cd_sec = self.p.settings.rebirth_cooldown_days * 86400

        async with self.p.db.transaction():
            last_str = await self.p.db.get_system_config(key)
            if last_str and cd_sec > 0:
                diff = now - int(last_str)
                if diff < cd_sec:
                    reply = f"重开冷却中，还需等待 {format_duration(cd_sec - diff)}。"
                else:
                    reply = await self._do_rebirth_in_tx(uid, ctype, key, now)
            else:
                reply = await self._do_rebirth_in_tx(uid, ctype, key, now)
        yield event.plain_result(reply)

    async def _do_rebirth_in_tx(self, uid: str, ctype: str, key: str, now: int) -> str:
        old = await self.p.db.get_player(uid)
        if not old:
            return "你尚未入道，直接发送「修仙注册」即可。"
        old_name = old.user_name
        await self.p.db.delete_player_cascade(uid)
        new_player = self.p.cultivation_mgr.create_new_player(uid, old_name, ctype)
        await self.p.db.create_player(new_player, initial_plots=self.p.farm_mgr.initial_plots)
        await self.p.db.set_system_config(key, str(now))
        speed = self.p.cultivation_mgr.get_root_speed(new_player.spiritual_root)
        return (
            f"🔄 【弃道重开成功】\n"
            f"【{new_player.user_name}】散尽旧功，重入【{new_player.cultivation_type}】大道！\n"
            f"新灵根：{new_player.spiritual_root}（{speed:.1f}x）｜初始灵石：{new_player.gold:,}"
        )

    async def handle_breakthrough_info(self, event):
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("请先发送「修仙注册」踏入仙途。")
            return
        info = self.p.breakthrough_mgr.get_breakthrough_info(player)
        if info.get("maxed"):
            need = self.p.cultivation_mgr.ascension_exp_required(player.cultivation_type)
            yield event.plain_result(
                f"你已登临【{info['current_level']}】绝巅，举世无双！\n"
                f"飞升进度：{player.experience:,} / {need:,} 修为"
                + ("，可发送「修仙飞升」转世重修！" if player.experience >= need else "，继续闭关积累修为即可飞升。")
            )
            return

        status = "✅ 修为已满，可立即破境" if info["can_break"] else f"❌ 还差 {info['required_exp'] - info['current_exp']:,} 修为"
        lines = [
            f"⚡ 【破境玉简 · {player.user_name}】",
            f"当前境界：{info['current_level']} → 下一境界：{info['next_level']}",
            f"修为进度：{info['current_exp']:,} / {info['required_exp']:,}（{status}）",
            f"当前成功率：{info['total_rate']:.1%}（基础 {info['base_rate']:.0%} + 灵草/悟道保底 {info['herb_bonus']:.0%}"
            f"（上限 {info['pity_cap']}%） + 临时丹药 {info['temp_bonus']:+.0%}"
            + (f" - 寿元耗尽 {info['exhausted_penalty']:.0%}" if info["exhausted_penalty"] else "")
            + "）",
            f"{info['resource_name']}：{info['resource_ratio']:.0%}（破境需 ≥50%，失败损耗 40%）"
            + ("" if info["resource_ok"] else " ❌ 不足"),
        ]
        if info["matching_pills"]:
            lines.append("背包可用破境丹：" + "、".join(info["matching_pills"]))
            lines.append("提示：发送「修仙突破 <破境丹名>」可服丹助破境！")
        else:
            lines.append("提示：发送「修仙突破」尝试破境，或先服用变异灵草 / 购买破境丹提高成功率。")
        yield event.plain_result("\n".join(lines))

    async def handle_breakthrough(self, event):
        uid = str(event.get_sender_id())
        args = get_command_args(event)
        pill_name = args[0] if args else None

        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                msg = "请先发送「修仙注册」踏入仙途。"
            else:
                cd = await self.p.db.get_user_cd(uid)
                if cd.type != UserStatus.IDLE:
                    msg = f"当前处于【{UserStatus.get_name(cd.type)}】，请先回归空闲状态再破境。"
                else:
                    ok, msg, _ = self.p.breakthrough_mgr.attempt_breakthrough(player, pill_name)
                    if ok:
                        await self.p.db.update_player(player)
        yield event.plain_result(msg)

    async def handle_ascend(self, event):
        """飞升转世：圆满且修为达标后境界归零重修，保留物品与灵石，获得永久全属性加成。"""
        from ..models import ASCENSION_ATTR_BONUS, ASCENSION_BONUS_CAP

        uid = str(event.get_sender_id())
        args = get_command_args(event)
        confirm = bool(args and args[0] == "确认")
        async with self.p.db.transaction():
            player = await self.p.db.get_player(uid)
            if not player:
                reply = "请先发送「修仙注册」踏入仙途。"
            else:
                cm = self.p.cultivation_mgr
                levels = self.p.config_manager.get_level_data(player.cultivation_type)
                need = cm.ascension_exp_required(player.cultivation_type)
                cd = await self.p.db.get_user_cd(uid)
                nxt_turn = int(player.ascension or 0) + 1
                bonus = ASCENSION_ATTR_BONUS * min(ASCENSION_BONUS_CAP, nxt_turn)
                if player.level_index < len(levels) - 1:
                    top = levels[-1].get("level_name", "巅峰")
                    reply = f"飞升需先修至【{top}】并圆满修为（{need:,}），道友还需继续努力。"
                elif player.experience < need:
                    reply = f"修为尚未圆满！飞升需要 {need:,} 修为，当前 {player.experience:,}，还差 {need - player.experience:,}。"
                elif cd.type != UserStatus.IDLE:
                    reply = f"当前处于【{UserStatus.get_name(cd.type)}】，请先回归空闲状态再飞升。"
                elif not confirm:
                    reply = (
                        f"🌌 【飞升须知】第 {nxt_turn} 转\n"
                        f"• 境界、修为、基础属性归零，以凡胎重修（灵根、路线不变）\n"
                        f"• 灵石、储物戒、丹药、药园全部保留；身上装备卸入储物戒\n"
                        f"• 永久全属性 +{bonus:.0%}（每转 +{ASCENSION_ATTR_BONUS:.0%}，最多 {ASCENSION_BONUS_CAP} 转）\n"
                        f"• 洗髓/易筋潜能与破劫丹效果保留，永久属性丹可重新服用\n"
                        f"确认请发送「修仙飞升 确认」"
                    )
                else:
                    for slot in ("weapon", "armor", "main_technique"):
                        name = getattr(player, slot)
                        if name:
                            self.p.ring_mgr.add_item(player, name, 1, force=True)
                            setattr(player, slot, "")
                    for tech in player.get_techniques_list():
                        self.p.ring_mgr.add_item(player, tech, 1, force=True)
                    player.set_techniques_list([])
                    player.set_active_pill_effects([])
                    cm.reset_for_ascension(player)
                    await self.p.db.update_player(player)
                    reply = (
                        f"🌌 【白日飞升】{player.user_name} 破碎虚空，开启第 {player.ascension} 转仙途！\n"
                        f"境界归于{player.get_level(self.p.config_manager)}，永久全属性 +{bonus:.0%}，寿元 {player.lifespan:,} 年。\n"
                        f"装备已卸入储物戒，待境界恢复后可重新穿戴。"
                    )
        yield event.plain_result(reply)
