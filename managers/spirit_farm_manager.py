"""独立随身药园灵田系统（QQ农场偷菜版，完全解耦洞府）。"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.game_settings import GameSettings
from ..core.storage_ring_manager import StorageRingManager
from ..data.database import DataBase
from ..models import Player, SpiritFarmPlot, SpiritFarmProfile
from ..utils.common import format_duration, today_str


class SpiritFarmManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        settings: GameSettings,
        ring_manager: StorageRingManager,
    ):
        self.db = db
        self.config_manager = config_manager
        self.settings = settings
        self.ring_manager = ring_manager

    @property
    def cfg(self) -> Dict[str, Any]:
        return self.config_manager.farm_config

    @property
    def initial_plots(self) -> int:
        return int(self.cfg.get("initial_plots", 2))

    @property
    def max_plots(self) -> int:
        return int(self.cfg.get("max_plots", 9))

    def format_seed_shop(self, player: Player) -> str:
        seeds = self.cfg.get("seeds", [])
        lines = [
            "🌱 【随身药园 · 灵草种子铺】",
            "用法：修仙买种子 <种子名或灵草名> [数量]",
            "",
        ]
        for idx, s in enumerate(seeds, 1):
            req_lv = int(s.get("required_level", 0))
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            lock = "✅" if player.level_index >= req_lv else f"🔒需{req_name}"
            mins = max(1, int(round(int(s["grow_minutes"]) / self.settings.farm_growth_speed_multiplier)))
            lines.append(
                f"{idx}. {s['seed_name']} [{s['rank']}] {lock}\n"
                f"   售价：{s['seed_price']:,} 灵石｜成熟：{format_duration(mins * 60)}｜基础产量：{s['base_yield']} 株\n"
                f"   成药：{s['herb_name']}（卖 {s['sell_price']} 灵石 / 吃 +{s['eat_exp']} 修为）\n"
                f"   变异：{s['rare_herb_name']}（卖 {s['rare_sell_price']} 灵石 / 吃 +{s['rare_eat_exp']} 修为 & 破境+{s['rare_breakthrough_bonus']}%）"
            )
        return "\n".join(lines)

    async def format_farm_view(self, viewer_id: str, target_id: Optional[str] = None) -> str:
        uid = str(target_id or viewer_id)
        is_self = uid == str(viewer_id)
        player = await self.db.get_player(uid)
        if not player:
            return "请先发送「修仙入道」踏入仙途。" if is_self else "对方尚未入道，没有随身药园。"

        profile = await self.db.get_or_create_farm_profile(uid, self.initial_plots)
        plots = await self.db.get_farm_plots(uid)
        plot_map = {p.plot_index: p for p in plots}
        soil = self.config_manager.get_soil_level(profile.soil_level)
        now = int(time.time())

        header = f"🌿 【{player.user_name}的随身药园】" if is_self else f"👀 【偷看 {player.user_name} 的随身药园】"
        lines = [
            header,
            f"灵土：{soil['name']}（成熟-{int(soil['time_reduction']*100)}%｜产量+{soil['yield_bonus']}｜变异{int(soil['mutation_rate']*100)}%）",
            f"地块：{len([p for p in plots if p.seed_id])}/{profile.unlocked_plots} 已种植（上限 {self.max_plots} 块）",
            f"互动战绩：偷菜成功 {profile.steal_success_count} 次｜帮浇水 {profile.water_help_count} 次",
            "",
        ]

        mature_cnt = 0
        growing_cnt = 0
        for idx in range(1, profile.unlocked_plots + 1):
            plot = plot_map.get(idx)
            if not plot or not plot.seed_id:
                lines.append(f"[{idx}号地] 🟫 空闲（等待播种）")
                continue
            seed = self.config_manager.get_seed_by_id(plot.seed_id)
            hname = seed["herb_name"] if seed else plot.seed_id
            if now >= plot.mature_time:
                mature_cnt += 1
                remain = max(1, plot.base_yield - plot.stolen_count)
                steal_tag = f"，已被顺走 {plot.stolen_count} 株" if plot.stolen_count > 0 else ""
                lines.append(f"[{idx}号地] ✨ {hname}【已成熟】预计 {remain} 株{steal_tag}")
            else:
                growing_cnt += 1
                left = format_duration(plot.mature_time - now)
                water_tag = f"（已浇水 {plot.water_count} 次）" if plot.water_count > 0 else ""
                lines.append(f"[{idx}号地] 🌱 {hname}｜生长中，剩余 {left}{water_tag}")

        lines.append("")
        if is_self:
            lines.append("常用：修仙种子 / 修仙买种子 / 修仙种植 / 修仙收获 / 修仙开垦灵田 / 修仙改良灵土")
            lines.append("消化：修仙服用灵草 <名> [数]｜修仙出售灵草 <名|全部> [数]｜修仙炼丹")
        else:
            tips = []
            if mature_cnt > 0:
                tips.append(f"有 {mature_cnt} 块已成熟，可尝试「修仙偷菜 @对方」")
            if growing_cnt > 0:
                tips.append(f"有 {growing_cnt} 块生长中，可发「修仙浇水 @对方」赚答谢")
            lines.append("；".join(tips) if tips else "对方药园空空如也，改日再来串门吧。")
        return "\n".join(lines)

    async def buy_seed(self, user_id: str, seed_query: str, count: int = 1) -> Tuple[bool, str]:
        count = max(1, min(999, int(count)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            seed = self.config_manager.get_seed_by_name(seed_query)
            if not seed:
                return False, f"未找到种子「{seed_query}」，请发送「修仙种子」查看目录。"
            req_lv = int(seed.get("required_level", 0))
            if player.level_index < req_lv:
                need = self.config_manager.get_level_name(req_lv, player.cultivation_type)
                return False, f"购买【{seed['seed_name']}】需要达到【{need}】境界。"

            cost = int(seed["seed_price"]) * count
            if player.gold < cost:
                return False, f"灵石不足！购买 {seed['seed_name']} x{count} 需 {cost:,} 灵石（当前 {player.gold:,}）。"

            ok, err = self.ring_manager.add_item(player, seed["seed_name"], count)
            if not ok:
                return False, err

            player.gold -= cost
            await self.db.update_player(player)
            return (
                True,
                f"🌱 购得【{seed['seed_name']}】x{count}（消耗 {cost:,} 灵石，剩余 {player.gold:,}），已存入储物戒。\n发送「修仙种植 {seed['seed_name']}」即可下种！",
            )

    async def plant_seed(self, user_id: str, seed_query: str, count: Optional[int] = None) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            seed = self.config_manager.get_seed_by_name(seed_query)
            if not seed:
                return False, f"未找到种子「{seed_query}」，请发送「修仙种子」查看目录。"

            seed_name = seed["seed_name"]
            have = self.ring_manager.get_item_count(player, seed_name)
            if have <= 0:
                return False, f"储物戒中没有【{seed_name}】，请先发送「修仙买种子 {seed_name}」购买。"

            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            plots = await self.db.get_farm_plots(user_id)
            occupied = {p.plot_index for p in plots if p.seed_id}
            empty_slots = [i for i in range(1, profile.unlocked_plots + 1) if i not in occupied]
            if not empty_slots:
                return False, f"当前 {profile.unlocked_plots} 块灵田已种满！可等待收获或发送「修仙开垦灵田」扩建。"

            want = len(empty_slots) if count is None else max(1, int(count))
            actual = min(want, have, len(empty_slots))
            soil = self.config_manager.get_soil_level(profile.soil_level)
            base_sec = int(seed["grow_minutes"]) * 60
            reduced_sec = base_sec * (1.0 - float(soil.get("time_reduction", 0.0)))
            grow_sec = max(15, int(round(reduced_sec / self.settings.farm_growth_speed_multiplier)))
            expected_yield = int(seed["base_yield"]) + int(soil.get("yield_bonus", 0))

            now = int(time.time())
            self.ring_manager.remove_item(player, seed_name, actual)
            planted_indices = empty_slots[:actual]
            for idx in planted_indices:
                await self.db.save_farm_plot(
                    SpiritFarmPlot(
                        user_id=str(user_id),
                        plot_index=idx,
                        seed_id=seed["seed_id"],
                        plant_time=now,
                        mature_time=now + grow_sec,
                        base_yield=expected_yield,
                        stolen_count=0,
                        stolen_by=[],
                        watered_by=[],
                        water_count=0,
                    )
                )
            await self.db.update_player(player)

            slots_str = "、".join(f"{i}号" for i in planted_indices)
            return (
                True,
                (
                    f"🌱 播种成功！已在 {slots_str} 地块种下【{seed_name}】x{actual}。\n"
                    f"预计成熟时间：{format_duration(grow_sec)}（{soil['name']}加持，每块预计产 {expected_yield} 株）"
                ),
            )

    async def harvest_all(self, user_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            plots = await self.db.get_farm_plots(user_id)
            now = int(time.time())

            mature_plots = [p for p in plots if p.seed_id and now >= p.mature_time]
            if not mature_plots:
                growing = [p for p in plots if p.seed_id and now < p.mature_time]
                if not growing:
                    return False, "随身药园空空如也，先去「修仙种植」播下灵草吧。"
                soonest = min(p.mature_time - now for p in growing)
                return False, f"灵草尚未成熟，最快的一株还需 {format_duration(soonest)}。"

            soil = self.config_manager.get_soil_level(profile.soil_level)
            mutation_rate = float(soil.get("mutation_rate", 0.06))
            min_keep = int(self.cfg.get("steal_min_keep", 1))

            gained_herbs: Dict[str, int] = {}
            rare_hits: List[str] = []
            stolen_total = 0

            for plot in mature_plots:
                seed = self.config_manager.get_seed_by_id(plot.seed_id)
                if not seed:
                    await self.db.delete_farm_plot(user_id, plot.plot_index)
                    continue
                qty = max(min_keep, plot.base_yield - plot.stolen_count)
                stolen_total += plot.stolen_count
                herb_name = seed["herb_name"]
                gained_herbs[herb_name] = gained_herbs.get(herb_name, 0) + qty

                # 变异判定：每块成熟地有概率额外爆出 1 株稀有变异灵草
                if seed.get("rare_herb_name") and random.random() < mutation_rate:
                    rname = seed["rare_herb_name"]
                    gained_herbs[rname] = gained_herbs.get(rname, 0) + 1
                    rare_hits.append(rname)

                await self.db.delete_farm_plot(user_id, plot.plot_index)

            # 存入储物戒（收获强制入戒不因满格丢草）
            for hname, cnt in gained_herbs.items():
                self.ring_manager.add_item(player, hname, cnt, force=True)

            await self.db.update_player(player)

            gain_str = "、".join(f"{k} x{v}" for k, v in gained_herbs.items())
            lines = [
                f"🧺 【药园丰收】一键收获了 {len(mature_plots)} 块灵田！",
                f"收获灵草：{gain_str}（已全部存入储物戒）",
            ]
            if rare_hits:
                lines.append(f"✨ 灵土孕奇！发生变异，额外喜获稀有灵草：{'、'.join(rare_hits)}！")
            if stolen_total > 0:
                lines.append(f"😤 遗憾的是，成熟期间共被狡猾群友顺走了 {stolen_total} 株。")
            lines.append("提示：灵草可「修仙服用灵草」增修为/破境、「修仙出售灵草」变现，或「修仙炼丹」。")
            return True, "\n".join(lines)

    async def unlock_plot(self, user_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            if profile.unlocked_plots >= self.max_plots:
                return False, f"你的随身药园已开垦至上限（{self.max_plots} 块），无需再扩建！"

            next_idx = profile.unlocked_plots + 1
            unlock_cfg = next(
                (u for u in self.cfg.get("plot_unlocks", []) if int(u["plot_index"]) == next_idx),
                {"plot_index": next_idx, "cost": next_idx * 5000, "required_level": 0},
            )
            req_lv = int(unlock_cfg.get("required_level", 0))
            if player.level_index < req_lv:
                need = self.config_manager.get_level_name(req_lv, player.cultivation_type)
                return False, f"开垦第 {next_idx} 块灵田需要达到【{need}】境界。"
            cost = int(unlock_cfg.get("cost", 1000))
            if player.gold < cost:
                return False, f"灵石不足！开垦第 {next_idx} 块灵田需要 {cost:,} 灵石（当前 {player.gold:,}）。"

            player.gold -= cost
            profile.unlocked_plots = next_idx
            await self.db.update_player(player)
            await self.db.update_farm_profile(profile)
            return (
                True,
                f"⛏️ 开垦成功！随身药园已扩至 {profile.unlocked_plots}/{self.max_plots} 块灵田（消耗 {cost:,} 灵石，剩余 {player.gold:,}）。",
            )

    async def upgrade_soil(self, user_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            soils = self.cfg.get("soil_levels", [])
            max_lv = max(int(s["level"]) for s in soils) if soils else 4
            if profile.soil_level >= max_lv:
                cur_soil = self.config_manager.get_soil_level(profile.soil_level)
                return False, f"你的灵土已达最高品级【{cur_soil['name']}】，堪称仙界极品！"

            next_soil = self.config_manager.get_soil_level(profile.soil_level + 1)
            cost = int(next_soil.get("upgrade_cost", 3000))
            if player.gold < cost:
                return False, f"灵石不足！改良至【{next_soil['name']}】需要 {cost:,} 灵石（当前 {player.gold:,}）。"

            player.gold -= cost
            profile.soil_level = int(next_soil["level"])
            await self.db.update_player(player)
            await self.db.update_farm_profile(profile)
            return (
                True,
                (
                    f"✨ 灵土改良成功！药园土质晋升为【{next_soil['name']}】！\n"
                    f"新加成：成熟时间 -{int(next_soil['time_reduction']*100)}%｜每块额外产量 +{next_soil['yield_bonus']} 株｜变异率 {int(next_soil['mutation_rate']*100)}%\n"
                    f"消耗：{cost:,} 灵石｜剩余：{player.gold:,} 灵石"
                ),
            )

    async def water_friend(self, actor_id: str, target_id: str) -> Tuple[bool, str]:
        if str(actor_id) == str(target_id):
            return False, "浇水施灵雨是群友互助功能，请 @ 一位道友帮 TA 浇水吧！"
        async with self.db.transaction():
            actor = await self.db.get_player(actor_id)
            target = await self.db.get_player(target_id)
            if not actor:
                return False, "请先发送「修仙入道」踏入仙途。"
            if not target:
                return False, "对方尚未入道，没有随身药园。"

            plots = await self.db.get_farm_plots(target_id)
            now = int(time.time())
            max_water = int(self.cfg.get("max_water_per_plot", 3))
            reduce_ratio = float(self.cfg.get("water_reduce_ratio", 0.10))

            watered_plots = 0
            total_reduced_sec = 0
            for plot in plots:
                if not plot.seed_id or now >= plot.mature_time:
                    continue
                if str(actor_id) in plot.watered_by or plot.water_count >= max_water:
                    continue
                total_span = max(60, plot.mature_time - plot.plant_time)
                reduce_sec = max(30, int(total_span * reduce_ratio))
                plot.mature_time = max(now, plot.mature_time - reduce_sec)
                plot.watered_by.append(str(actor_id))
                plot.water_count += 1
                await self.db.save_farm_plot(plot)
                watered_plots += 1
                total_reduced_sec += reduce_sec

            if watered_plots == 0:
                return False, f"【{target.user_name}】的药园暂无可浇水的生长中灵草（可能已成熟或你已浇过这一茬）。"

            day = today_str()
            water_used, _ = await self.db.get_farm_daily(actor_id, day)
            profile = await self.db.get_or_create_farm_profile(actor_id, self.initial_plots)
            profile.water_help_count += 1
            await self.db.update_farm_profile(profile)
            await self.db.increment_farm_daily(actor_id, day, water_delta=1)

            reward_note = "（今日浇水答谢已达上限，纯粹助人为乐！）"
            if water_used < self.settings.farm_daily_water_limit:
                exp_r = int(self.cfg.get("water_reward_exp", 80))
                gold_r = int(self.cfg.get("water_reward_gold", 35))
                actor.experience += exp_r
                actor.gold += gold_r
                await self.db.update_player(actor)
                reward_note = f"天道感念善举，你获得答谢：修为 +{exp_r}、灵石 +{gold_r}（今日 {water_used + 1}/{self.settings.farm_daily_water_limit}）。"

            return (
                True,
                (
                    f"🌧️ 你向【{target.user_name}】的药园施展灵雨术，滋润了 {watered_plots} 块灵田，共缩短成熟时间 {format_duration(total_reduced_sec)}！\n"
                    f"{reward_note}"
                ),
            )

    async def steal_from_friend(self, thief_id: str, target_id: str) -> Tuple[bool, str]:
        if str(thief_id) == str(target_id):
            return False, "监守自盗？自己的灵田直接发「修仙收获」就行了！"
        async with self.db.transaction():
            thief = await self.db.get_player(thief_id)
            target = await self.db.get_player(target_id)
            if not thief:
                return False, "请先发送「修仙入道」踏入仙途。"
            if not target:
                return False, "对方尚未入道，没有药园可偷。"

            day = today_str()
            _, steal_used = await self.db.get_farm_daily(thief_id, day)
            if steal_used >= self.settings.farm_daily_steal_limit:
                return False, f"今日顺手牵羊次数已用尽（{steal_used}/{self.settings.farm_daily_steal_limit}），明日再来踩点吧！"

            plots = await self.db.get_farm_plots(target_id)
            now = int(time.time())
            min_keep = int(self.cfg.get("steal_min_keep", 1))
            max_steal_per_plot = int(self.cfg.get("steal_max_per_plot", 2))

            candidates: List[SpiritFarmPlot] = []
            for p in plots:
                if not p.seed_id or now < p.mature_time:
                    continue
                if str(thief_id) in p.stolen_by:
                    continue
                # 严格保底：剩余产量必须 > min_keep 且未达单块被偷上限
                if p.base_yield - p.stolen_count <= min_keep:
                    continue
                if p.stolen_count >= max_steal_per_plot:
                    continue
                candidates.append(p)

            if not candidates:
                return False, f"【{target.user_name}】的药园眼下无菜可偷（要么未成熟、要么你已偷过、要么只剩保底灵草啦）。"

            thief_profile = await self.db.get_or_create_farm_profile(thief_id, self.initial_plots)
            await self.db.increment_farm_daily(thief_id, day, steal_delta=1)

            # 判定是否被护园灵犬/灵阵抓包
            if random.random() < self.settings.farm_steal_fail_rate:
                thief_profile.steal_fail_count += 1
                gold_pen = min(thief.gold, int(self.cfg.get("steal_fail_gold_penalty", 50)))
                thief.gold -= gold_pen
                loss_ratio = float(self.cfg.get("steal_fail_hp_loss_ratio", 0.12))
                if thief.cultivation_type == "灵修":
                    thief.spiritual_qi = max(10, int(thief.spiritual_qi * (1.0 - loss_ratio)))
                else:
                    thief.blood_qi = max(10, int(thief.blood_qi * (1.0 - loss_ratio)))
                await self.db.update_player(thief)
                await self.db.update_farm_profile(thief_profile)

                templates = self.cfg.get("steal_fail_messages", [
                    "🚨 【药园吃瓜】{thief} 翻墙偷 {target} 的灵草被灵犬咬伤，赔了 {gold} 灵石狼狈逃窜！"
                ])
                msg = random.choice(templates).format(
                    thief=thief.user_name, target=target.user_name, gold=gold_pen
                )
                return True, msg

            # 偷菜成功：选价值最高或随机一块成熟地顺走 1 株
            chosen = random.choice(candidates)
            seed = self.config_manager.get_seed_by_id(chosen.seed_id)
            herb_name = seed["herb_name"] if seed else "青灵草"

            chosen.stolen_count += 1
            chosen.stolen_by.append(str(thief_id))
            await self.db.save_farm_plot(chosen)

            self.ring_manager.add_item(thief, herb_name, 1, force=True)
            thief_profile.steal_success_count += 1
            await self.db.update_player(thief)
            await self.db.update_farm_profile(thief_profile)

            return (
                True,
                (
                    f"🥷 【顺手牵羊成功】\n"
                    f"你趁【{target.user_name}】闭关打盹，悄咪咪摸进 {chosen.plot_index} 号地顺走了【{herb_name}】x1（已存入储物戒）！\n"
                    f"今日偷菜：{steal_used + 1}/{self.settings.farm_daily_steal_limit}"
                ),
            )

    async def eat_herb(self, user_id: str, herb_name: str, count: int = 1) -> Tuple[bool, str]:
        count = max(1, min(999, int(count)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            info = self.config_manager.get_herb_info(herb_name)
            if not info:
                return False, f"「{herb_name}」不是可服用的灵田灵草。"
            have = self.ring_manager.get_item_count(player, herb_name)
            if have < count:
                return False, f"储物戒中【{herb_name}】不足（拥有 {have}，需要 {count}）。"

            self.ring_manager.remove_item(player, herb_name, count)
            exp_gain = int(info["eat_exp"]) * count
            player.experience += exp_gain
            bonus_each = int(info.get("breakthrough_bonus", 0))
            bonus_note = ""
            if bonus_each > 0:
                old_rate = player.level_up_rate
                player.level_up_rate = min(30, player.level_up_rate + bonus_each * count)
                added = player.level_up_rate - old_rate
                bonus_note = f"\n✨ 稀有灵草精华护体：下次突破成功率 +{added}%（当前灵草破境加成 {player.level_up_rate}%/上限30%）"

            await self.db.update_player(player)
            return (
                True,
                f"🍃 服下【{herb_name}】x{count}，清新药力汇入经脉！\n修为 +{exp_gain:,}（当前修为：{player.experience:,}）{bonus_note}",
            )

    async def sell_herb(
        self, user_id: str, herb_query: str, count: Optional[int] = None
    ) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙入道」踏入仙途。"
            items = player.get_storage_ring_items()

            if herb_query.strip() in ("全部", "所有", "all"):
                sold_lines: List[str] = []
                total_gold = 0
                for hname in self.config_manager.get_all_herb_names():
                    qty = items.get(hname, 0)
                    if qty <= 0:
                        continue
                    info = self.config_manager.get_herb_info(hname)
                    if not info:
                        continue
                    gain = int(info["sell_price"]) * qty
                    total_gold += gain
                    self.ring_manager.remove_item(player, hname, qty)
                    sold_lines.append(f"{hname}×{qty}({gain:,})")
                if not sold_lines:
                    return False, "储物戒中目前没有可出售的灵草。"
                player.gold += total_gold
                await self.db.update_player(player)
                return (
                    True,
                    f"💰 【坊市一键卖草】\n售出：{'、'.join(sold_lines)}\n共得灵石 +{total_gold:,}（当前灵石：{player.gold:,}）",
                )

            info = self.config_manager.get_herb_info(herb_query)
            if not info:
                return False, f"「{herb_query}」不是灵田灵草，若想一键卖出全部灵草请发送「修仙出售灵草 全部」。"
            hname = info["name"]
            have = items.get(hname, 0)
            if have <= 0:
                return False, f"储物戒中没有【{hname}】。"
            sell_cnt = have if count is None else min(have, max(1, int(count)))
            gain = int(info["sell_price"]) * sell_cnt
            self.ring_manager.remove_item(player, hname, sell_cnt)
            player.gold += gain
            await self.db.update_player(player)
            return (
                True,
                f"💰 在坊市售出【{hname}】x{sell_cnt}，获利 +{gain:,} 灵石（当前灵石：{player.gold:,}）。",
            )
