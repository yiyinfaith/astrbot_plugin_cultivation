"""基础角色、修炼、签到与突破指令处理器（严禁在事务块内 yield）。"""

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


QI_DEVIATION_CHANCE = 0.08   # 出关走火入魔概率
QI_DEVIATION_PENALTY = 0.20  # 走火入魔额外倒扣本次应得修为的比例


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
            "• 修仙注册 — 踏入仙途开启修行",
            "• 修仙状态 — 境界、修为、灵石、装备、增益、灵田、今日次数与冷却一页看全",
            "• 修仙签到 — 每日签到领灵石与修为",
            "• 修仙闭关 / 修仙出关 — 挂机吐纳修炼",
            "• 修仙突破信息 / 修仙突破 [破境丹] — 查看并尝试破境",
            "• 修仙改名 <新道号> — 修改道号",
            "• 修仙飞升 — 圆满后转世重修，保留物品并获永久全属性加成",
            "",
            "【历练系统】",
            "• 修仙历练 [地图] [短途|中途|长途] — 查看地图或启程历练",
            "• 修仙历练状态 / 修仙历练结算 / 修仙取消历练",
            "",
            "【随身灵田】",
            "• 修仙灵田 [@道友] — 查看自己或偷看群友药园（返回 2.5D 土地图）",
            "• 修仙种子 — 逛种子铺（用「修仙购买 <种子名> [数]」购买）",
            "• 修仙种植 <名> [数] / 修仙收获 — 播种与一键丰收",
            "• 修仙除虫 [@道友] / 修仙铲除 — 清噬灵虫与翻土清枯",
            "• 修仙开垦灵田 / 修仙改良灵土 — 扩地与升级土质（升级瞬熟灵草）",
            "• 修仙浇水 @道友 / 修仙偷菜 @道友 — 施灵雨互助与顺手牵羊",
            "• 修仙出售灵草 <名|全部> [数] — 按全价卖灵草",
            "• 修仙灵草 — 灵草速览（单价、修为与锁定状态）",
            "",
            "【商店、丹道与背包】",
            "• 修仙商店 [丹药|兵器|百宝] / 修仙购买 <名> [数] — 商店货物与种子统一购买",
            "• 修仙使用 <名> [数] — 服丹、装备、换背包、吃灵草、种种子",
            "• 修仙丹方 / 修仙炼丹 <丹名> [次数]",
            "• 修仙卸下 <部位|名> — 卸下兵器、防具或功法",
            "• 修仙背包 [页码] — 物品、丹药与身上装备一个背包看全部",
            "• 修仙出售 <名> [数] / 修仙丢弃 <名> [数]",
            "• 修仙搜索 <关键词> / 修仙物品信息 <名> — 查任意物品、丹药、灵草、种子",
            "• 修仙锁定 [名] / 修仙解锁 <名> — 锁住的物品不会被出售、丢弃或赠送",
            "• 修仙赠予 @道友 <名> [数] — 直接送达对方背包",
            "",
            "【社交与排行】",
            "• 修仙决斗 @道友 — 败者损失修为与灵石",
            "• 修仙施毒 @道友 <毒丹> — 对群友施放虚弱丹等毒丹",
            "• 修仙双修 @道友 / 修仙接受双修 / 修仙拒绝双修",
            "• 修仙排行 [境界|战力|灵石|偷菜]",
        ]
        yield event.plain_result("\n".join(lines))

    async def handle_register(self, event):
        uid = str(event.get_sender_id())
        ctype = "灵修"
        sender_name = getattr(event, "get_sender_name", lambda: "")() or f"修士{uid[-4:]}"

        async with self.p.db.transaction():
            existing = await self.p.db.get_player(uid)
            if existing:
                reply = f"道友【{existing.user_name}】早已踏入仙途，当前境界【{existing.get_level(self.p.config_manager)}】。"
            else:
                player = self.p.cultivation_mgr.create_new_player(uid, sender_name, ctype)
                await self.p.db.create_player(player, initial_plots=self.p.farm_mgr.initial_plots)
                speed = self.p.cultivation_mgr.get_root_speed(player.spiritual_root)
                reply = (
                    f"✨ 恭喜【{player.user_name}】正式踏入仙途！\n"
                    f"灵根：{player.spiritual_root}（修炼倍率 {speed:.2f}x）\n"
                    f"境界：{player.get_level(self.p.config_manager)}｜初始灵石：{player.gold:,}\n"
                    f"🎁 随身药园（须弥灵戒）已开启：自带 {self.p.farm_mgr.initial_plots} 块凡土与 青灵草种 x2！\n"
                    f"发送「修仙帮助」查看全部玩法，或直接「修仙种植 青灵草种」「修仙闭关」。"
                )
        yield event.plain_result(reply)

    async def handle_status(self, event):
        """修士玉简：境界、资源、行动、属性、装备、背包、增益、灵田、今日次数与冷却一页看全。"""
        uid = str(event.get_sender_id())
        player = await self.p.db.get_player(uid)
        if not player:
            yield event.plain_result("你尚未入道，请先发送「修仙注册」。")
            return

        db, cm, now = self.p.db, self.p.config_manager, int(time.time())
        day = today_str()
        cd = await db.get_user_cd(uid)
        eq_items = self.p.equipment_mgr.get_equipped_items(player)
        mults = self.p.pill_mgr.get_active_multipliers(player)
        attrs = player.get_total_attributes(eq_items, mults)
        power = player.get_combat_power(eq_items, mults)
        req_exp = player.get_required_exp(cm)
        speed = self.p.cultivation_mgr.get_root_speed(player.spiritual_root)
        bt = self.p.breakthrough_mgr.get_breakthrough_info(player)
        rank, total = await db.get_realm_rank(player.level_index, player.experience, int(player.ascension or 0))
        async with db.transaction():
            snap = await self.p.farm_mgr.build_farm_snapshot(uid)

        # —— 境界与修为 ——
        level_text = player.get_level(cm)
        if int(player.ascension or 0) > 0:
            level_text = f"{player.ascension}转·{level_text}"
        if bt.get("maxed"):
            need = self.p.cultivation_mgr.ascension_exp_required(player.cultivation_type)
            exp_line = f"修为：{player.experience:,}（已登绝巅，飞升进度 {min(1.0, player.experience / max(1, need)):.0%}）"
        elif req_exp > 0:
            pct = min(1.0, player.experience / max(1, req_exp))
            ready = "，✅可突破" if player.experience >= req_exp else ""
            exp_line = f"修为：{player.experience:,} / {req_exp:,}（{pct:.0%}{ready}）｜突破成功率 {bt['total_rate']:.0%}"
        else:
            exp_line = f"修为：{player.experience:,}"

        # —— 当前行动 ——
        if cd.type == UserStatus.CULTIVATING and player.cultivation_start_time > 0:
            elapsed = max(0, now - player.cultivation_start_time)
            cap_min = self.p.cultivation_mgr.get_max_cultivation_minutes(player.level_index)
            full = "，已达计息上限，建议出关" if elapsed // 60 >= cap_min else ""
            doing = f"闭关中（已 {format_duration(elapsed)}，计息上限 {format_duration(cap_min * 60)}{full}）"
        elif cd.type == UserStatus.ADVENTURING:
            left = max(0, cd.scheduled_time - now)
            mname = cd.extra_data.get("map_name", "历练地")
            doing = f"历练中·{mname}（{'✅可结算' if left == 0 else '剩 ' + format_duration(left)}）"
        else:
            doing = UserStatus.get_name(cd.type)

        # —— 装备与背包 ——
        techs = player.get_techniques_list()
        ring_items = player.get_storage_ring_items()
        pills = player.get_pills_inventory()
        cap = self.p.ring_mgr.get_capacity(player)
        profile = await db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)

        # —— 增益与护持 ——
        effect_labels = {
            "exp_mult": "修炼", "physical_damage": "物伤", "magic_damage": "法伤",
            "physical_defense": "物防", "magic_defense": "法防",
            "all_attack": "全攻击", "all_defense": "全防御", "breakthrough_bonus": "破境",
        }
        buffs, debuffs = [], []
        for eff in player.get_active_pill_effects():
            left = int(eff.get("expires_at", 0)) - now
            if left <= 0:
                continue
            etype, val = eff.get("type", ""), float(eff.get("value", 0) or 0)
            delta = val if etype == "breakthrough_bonus" else val - 1.0
            label = effect_labels.get(etype, "")
            text = f"{eff.get('name', '丹药')}·{label}{delta:+.0%}（{format_duration(left)}）" if label else eff.get("name", "丹药")
            (debuffs if delta < 0 else buffs).append(text)
        guards = []
        if player.has_resurrection_pill:
            guards.append("回生护魂")
        if player.has_debuff_shield:
            guards.append("定魂护盾（挡一次毒丹/走火入魔）")
        if player.level_up_rate > 0:
            guards.append(f"破境保底 +{player.level_up_rate}%")
        gains = player.get_permanent_pill_gains()
        if float(gains.get("_limit_bonus", 0) or 0) > 0:
            guards.append(f"潜能 +{float(gains['_limit_bonus']):.0%}")
        if float(gains.get("_death_protect", 1.0) or 1.0) < 1.0:
            guards.append(f"跌境概率 ×{float(gains['_death_protect']):.0%}")
        perm_kinds = [k for k, v in gains.items() if not str(k).startswith("_") and v]

        # —— 今日次数与冷却 ——
        from ..managers.combat_manager import CombatManager
        from ..managers.dual_cultivation_manager import DualCultivationManager
        from .inventory_handlers import InventoryHandlers

        st = self.p.settings
        water_used, steal_used = await db.get_farm_daily(uid, day)
        duel_reward = await db.get_daily_counter(uid, "duel_reward", day)
        defend_loss = await db.get_daily_counter(uid, "duel_defend_loss", day)
        gift_used = await db.get_daily_counter(uid, "gift_send", day)
        poison_used = await db.get_daily_counter(uid, "poison_cast", day)
        pest_used = await db.get_daily_counter(uid, "pest_help", day)
        today_bits = [
            f"签到 {'✅' if player.last_check_in_date == day else '❌未签'}",
            f"决斗奖励 {duel_reward}/{CombatManager.DAILY_DUEL_REWARD_LIMIT}",
            f"被击败 {defend_loss}/{CombatManager.DAILY_DEFEND_LOSS_LIMIT}",
            f"浇水 {water_used}/{st.farm_daily_water_limit}",
            f"偷菜 {steal_used}/{st.farm_daily_steal_limit}",
            f"帮除虫 {pest_used}/{st.farm_daily_pest_reward_limit}",
            f"赠予 {gift_used}/{InventoryHandlers.DAILY_GIFT_LIMIT}",
            f"施毒 {poison_used}/{InventoryHandlers.DAILY_POISON_LIMIT}",
        ]
        cds = []
        last_duel, _ = await db.get_combat_cooldown(uid)
        if now - last_duel < CombatManager.DUEL_COOLDOWN:
            cds.append(f"决斗 {format_duration(CombatManager.DUEL_COOLDOWN - (now - last_duel))}")
        last_dual = await db.get_last_dual_time(uid)
        if now - last_dual < DualCultivationManager.COOLDOWN_SECONDS:
            cds.append(f"双修 {format_duration(DualCultivationManager.COOLDOWN_SECONDS - (now - last_dual))}")
        adv_cd = await db.get_adventure_cooldown(uid)
        if adv_cd > now:
            cds.append(f"历练休整 {format_duration(adv_cd - now)}")
        dual_req = await db.get_latest_dual_request(uid)

        lines = [
            f"📜 【修士玉简 · {player.user_name}】",
            f"境界：{level_text}｜全服第 {rank}/{total} 名",
            exp_line,
            f"灵根：{player.spiritual_root}（修炼 {speed:.2f}x）｜战力：{power:,}",
            f"灵石：{player.gold:,}",
            f"当前：{doing}",
            "",
            "【属性】",
            f"灵气 {attrs['max_spiritual_qi']:,}｜气血 {attrs['max_blood_qi']:,}｜神识 {attrs['mental_power']:,}",
            f"法伤 {attrs['magic_damage']:,}｜物伤 {attrs['physical_damage']:,}｜法防 {attrs['magic_defense']:,}｜物防 {attrs['physical_defense']:,}",
            "",
            "【装备】",
            f"兵器：{player.weapon or '无'}｜防具：{player.armor or '无'}",
            f"主修心法：{player.main_technique or '无'}｜辅修功法（{len(techs)}/3）：{'、'.join(techs) if techs else '无'}",
            f"背包：{player.storage_ring}（物品 {len(ring_items)}/{cap} 格｜丹药 {len(pills)} 种 {sum(pills.values())} 颗｜锁定 {len(profile.locked_items)} 种）",
        ]
        lines += ["", "【增益与护持】"]
        lines.append("增益：" + ("、".join(buffs) if buffs else "无"))
        if debuffs:
            lines.append("减益：" + "、".join(debuffs))
        if guards:
            lines.append("护持：" + "、".join(guards))
        if perm_kinds:
            lines.append(f"永久丹药：已服 {len(perm_kinds)} 类属性丹")
        if snap:
            farm_bits = [f"{snap['unlocked_plots']}/{snap['max_plots']} 块{snap['soil_name']}"]
            farm_bits.append(f"成熟 {snap['mature_count']}｜生长 {snap['growing_count']}")
            if snap["withered_count"]:
                farm_bits.append(f"枯萎 {snap['withered_count']}")
            if snap["pest_total"]:
                farm_bits.append(f"虫害 {snap['pest_total']}")
            lines += ["", "【灵田】" + "｜".join(farm_bits)]
        lines += ["", "【今日】" + "｜".join(today_bits)]
        lines.append("【冷却】" + ("｜".join(cds) if cds else "无"))
        if dual_req:
            lines.append(f"💞 待处理：【{dual_req.get('from_name', '道友')}】邀你双修（修仙接受双修 / 修仙拒绝双修）")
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
                await self.p.db.update_player(player)
                reply = (
                    f"📅 【仙途签到成功】\n"
                    f"获得灵石 +{gold_gain:,}｜修为 +{exp_gain:,}\n"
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
                    # 走火入魔：8% 概率本次修为作废并倒扣 20%，定魂护盾可抵挡一次
                    deviation_note = ""
                    if gained > 0 and random.random() < QI_DEVIATION_CHANCE:
                        if player.has_debuff_shield:
                            player.has_debuff_shield = False
                            deviation_note = "\n🛡️ 出关时心魔骤起，幸得定魂护盾镇住神魂，修为无损！（护盾已消耗）"
                        else:
                            penalty = min(player.experience, int(gained * QI_DEVIATION_PENALTY))
                            player.experience -= penalty
                            deviation_note = (
                                f"\n😵 走火入魔！本次 {gained:,} 修为尽数溃散，并倒扣 {penalty:,} 修为"
                                f"（当前 {player.experience:,}）。服用定魂丹可抵挡一次。"
                            )
                            gained = 0
                    player.experience += gained
                    player.state = "空闲"
                    player.cultivation_start_time = 0
                    await self.p.db.clear_user_cd(uid)
                    await self.p.db.update_player(player)

                    if eff_min <= 0:
                        reply = f"你刚闭关 {format_duration(elapsed_sec)}（不足 1 分钟）便起身出关，未获修为。"
                    else:
                        reply = (
                            f"{'🌑 【出关 · 走火入魔】' if deviation_note.startswith(chr(10) + '😵') else '🌅 【出关圆满】'}\n"
                            f"本次闭关 {format_duration(elapsed_sec)}（有效计息 {eff_min} 分钟）\n"
                            f"获得修为 +{gained:,}｜当前修为：{player.experience:,}{deviation_note}"
                        )
        yield event.plain_result(reply)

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
            f"（上限 {info['pity_cap']}%） + 临时丹药 {info['temp_bonus']:+.0%}）",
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
                        f"• 灵石、背包物品、丹药、药园全部保留；身上装备放回背包\n"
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
                        f"境界归于{player.get_level(self.p.config_manager)}，永久全属性 +{bonus:.0%}。\n"
                        f"装备已放回背包，待境界恢复后可重新穿戴。"
                    )
        yield event.plain_result(reply)
