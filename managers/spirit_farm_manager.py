"""独立随身药园灵田系统（QQ农场偷菜 + 2.5D 土地可视化 + 除虫/铲除/锁草）。"""

from __future__ import annotations

import hashlib
import random
import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.breakthrough_manager import pity_cap
from ..core.game_settings import GameSettings
from ..core.storage_ring_manager import StorageRingManager
from ..data.database import DataBase
from ..models import Player, SpiritFarmPlot, SpiritFarmProfile
from ..utils.common import format_duration, today_str

if TYPE_CHECKING:
    from ..core.cultivation_manager import CultivationManager


class SpiritFarmManager:
    PEST_MIN_ELAPSED_RATIO = 0.30  # 生长超过 30% 后开始可能滋生噬灵虫
    PEST_RESPAWN_SECONDS = 1800    # 除虫后至少 30 分钟内不再滋生

    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        settings: GameSettings,
        ring_manager: StorageRingManager,
        cultivation_mgr: Optional["CultivationManager"] = None,
    ):
        from ..core.cultivation_manager import CultivationManager

        self.db = db
        self.config_manager = config_manager
        self.settings = settings
        self.ring_manager = ring_manager
        self.cultivation_mgr = cultivation_mgr or CultivationManager(config_manager, settings)

    def _exp_minutes(self, player: Player, key: str, default: float) -> int:
        """按「当前境界 N 分钟闭关」折算修为奖励，奖励随境界同步成长。"""
        minutes = float(self.cfg.get(key, default))
        return self.cultivation_mgr.exp_for_minutes(player.level_index, minutes, player.cultivation_type)

    def _gold_minutes(self, player: Player, key: str, default: float) -> int:
        minutes = float(self.cfg.get(key, default))
        return self.cultivation_mgr.gold_for_minutes(player.level_index, minutes)

    @property
    def cfg(self) -> Dict[str, Any]:
        return self.config_manager.farm_config

    @property
    def initial_plots(self) -> int:
        return int(self.cfg.get("initial_plots", 2))

    @property
    def max_plots(self) -> int:
        return int(self.cfg.get("max_plots", 9))

    def compute_pest_count(self, plot: SpiritFarmPlot, now: Optional[int] = None) -> int:
        """离线确定性噬灵虫推演（不写库、不随机闪烁，除虫后立即清零）。"""
        if not plot.seed_id or plot.is_withered:
            return 0
        ts = int(now if now is not None else time.time())
        span = max(60, plot.mature_time - plot.plant_time)
        elapsed = max(0, ts - plot.plant_time)
        if elapsed < int(span * self.PEST_MIN_ELAPSED_RATIO):
            return 0
        if plot.pests_cleared_at > 0 and (ts - plot.pests_cleared_at) < self.PEST_RESPAWN_SECONDS:
            return 0
        # 已经成熟后如果之前已除过虫则不再新滋生
        if ts >= plot.mature_time and plot.pests_cleared_at >= plot.mature_time:
            return 0
        # 基于地块与种植时间戳做确定性哈希
        bucket = max(1, (ts - max(plot.plant_time, plot.pests_cleared_at)) // 1800)
        digest = hashlib.sha256(
            f"{plot.user_id}:{plot.plot_index}:{plot.plant_time}:{bucket}".encode("utf-8")
        ).digest()
        roll = digest[0] % 100
        if roll < 52:
            return 0
        if roll < 80:
            return 1
        if roll < 94:
            return 2
        return 3

    async def build_farm_snapshot(self, owner_id: str) -> Optional[Dict[str, Any]]:
        """生成用于 2.5D 灵田土地图片渲染的完整快照。"""
        player = await self.db.get_player(owner_id)
        if not player:
            return None
        profile = await self.db.get_or_create_farm_profile(owner_id, self.initial_plots)
        plots = await self.db.get_farm_plots(owner_id)
        plot_map = {p.plot_index: p for p in plots}
        soil = self.config_manager.get_soil_level(profile.soil_level)
        now = int(time.time())

        plot_views: List[Dict[str, Any]] = []
        mature_count = 0
        growing_count = 0
        withered_count = 0
        pest_total = 0

        for idx in range(1, self.max_plots + 1):
            unlocked = idx <= profile.unlocked_plots
            p = plot_map.get(idx)
            if not unlocked:
                plot_views.append(
                    {
                        "plot_index": idx,
                        "unlocked": False,
                        "is_next_unlock": idx == profile.unlocked_plots + 1,
                        "status": "locked",
                    }
                )
                continue

            if not p or (not p.seed_id and not p.is_withered):
                plot_views.append(
                    {
                        "plot_index": idx,
                        "unlocked": True,
                        "status": "empty",
                    }
                )
                continue

            seed = self.config_manager.get_seed_by_id(p.seed_id)
            herb_name = seed["herb_name"] if seed else (p.seed_id or "灵草")

            if p.is_withered:
                withered_count += 1
                plot_views.append(
                    {
                        "plot_index": idx,
                        "unlocked": True,
                        "status": "withered",
                        "seed_id": p.seed_id,
                        "herb_name": herb_name,
                    }
                )
                continue

            pests = self.compute_pest_count(p, now)
            pest_total += pests
            span = max(1, p.mature_time - p.plant_time)
            if now >= p.mature_time:
                mature_count += 1
                remain = max(1, p.base_yield - p.stolen_count)
                plot_views.append(
                    {
                        "plot_index": idx,
                        "unlocked": True,
                        "status": "mature",
                        "seed_id": p.seed_id,
                        "herb_name": herb_name,
                        "stage": 3,
                        "progress": 1.0,
                        "remaining_seconds": 0,
                        "expected_yield": remain,
                        "stolen_count": p.stolen_count,
                        "water_count": p.water_count,
                        "pests": pests,
                    }
                )
            else:
                growing_count += 1
                elapsed = max(0, now - p.plant_time)
                progress = min(0.99, elapsed / span)
                stage = 0 if progress < 0.28 else (1 if progress < 0.65 else 2)
                plot_views.append(
                    {
                        "plot_index": idx,
                        "unlocked": True,
                        "status": "growing",
                        "seed_id": p.seed_id,
                        "herb_name": herb_name,
                        "stage": stage,
                        "progress": progress,
                        "remaining_seconds": max(0, p.mature_time - now),
                        "expected_yield": p.base_yield,
                        "stolen_count": 0,
                        "water_count": p.water_count,
                        "pests": pests,
                    }
                )

        return {
            "user_id": player.user_id,
            "user_name": player.user_name,
            "level_name": player.get_level(self.config_manager),
            "cultivation_type": player.cultivation_type,
            "experience": player.experience,
            "required_exp": player.get_required_exp(self.config_manager),
            "gold": player.gold,
            "unlocked_plots": profile.unlocked_plots,
            "max_plots": self.max_plots,
            "soil_level": profile.soil_level,
            "soil_name": soil["name"],
            "steal_success_count": profile.steal_success_count,
            "water_help_count": profile.water_help_count,
            "mature_count": mature_count,
            "growing_count": growing_count,
            "withered_count": withered_count,
            "pest_total": pest_total,
            "plots": plot_views,
        }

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

    async def format_herb_inventory(self, user_id: str) -> str:
        """快捷展示玩家持有的全部普通与变异灵草、单价、锁定状态及总估值。"""
        player = await self.db.get_player(user_id)
        if not player:
            return "请先发送「修仙注册」踏入仙途。"
        profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
        locked = set(profile.locked_herbs)
        items = player.get_storage_ring_items()

        rows: List[str] = []
        total_val = 0
        for hname in self.config_manager.get_all_herb_names():
            qty = items.get(hname, 0)
            if qty <= 0:
                continue
            info = self.config_manager.get_herb_info(hname)
            if not info:
                continue
            val = int(info["sell_price"]) * qty
            total_val += val
            lk = "🔒" if hname in locked else ""
            rare = "✨" if info["is_rare"] else ""
            bt = f"｜破境+{info['breakthrough_bonus']}%" if info["breakthrough_bonus"] else ""
            rows.append(
                f"• {lk}{rare}{hname} ×{qty}｜卖 {info['sell_price']}石/株｜吃 +{info['eat_exp']}修为{bt}"
            )
        if not rows:
            return "🌿 你的储物戒中目前还没有灵田灵草，快去「修仙种植」和「修仙收获」吧！"
        lines = [
            f"🌿 【{player.user_name}的灵草仓库】总估值：{total_val:,} 灵石",
            *rows,
            "",
            "快捷操作：修仙服用灵草 <名> [数]｜修仙出售灵草 <名|全部>｜修仙锁草/修仙解草 <名>",
        ]
        return "\n".join(lines)

    async def format_farm_view(self, viewer_id: str, target_id: Optional[str] = None) -> str:
        uid = str(target_id or viewer_id)
        is_self = uid == str(viewer_id)
        snap = await self.build_farm_snapshot(uid)
        if not snap:
            return "请先发送「修仙注册」踏入仙途。" if is_self else "对方尚未入道，没有随身药园。"

        header = f"🌿 【{snap['user_name']}的随身药园】" if is_self else f"👀 【偷看 {snap['user_name']} 的随身药园】"
        lines = [
            header,
            f"灵土：{snap['soil_name']}（Lv.{snap['soil_level']}）｜地块：{snap['unlocked_plots']}/{snap['max_plots']} 已开垦",
            f"概览：成熟 {snap['mature_count']}｜生长中 {snap['growing_count']}｜枯萎 {snap['withered_count']}｜虫害 {snap['pest_total']} 只",
        ]
        for pv in snap["plots"]:
            if not pv["unlocked"]:
                continue
            idx = pv["plot_index"]
            st = pv["status"]
            if st == "empty":
                lines.append(f"[{idx}号] 空闲")
            elif st == "withered":
                lines.append(f"[{idx}号] 🥀 {pv['herb_name']}（已枯萎，发「修仙铲除」翻土）")
            elif st == "mature":
                pest_s = f" 🐛×{pv['pests']}" if pv["pests"] else ""
                steal_s = f" 被偷×{pv['stolen_count']}" if pv["stolen_count"] else ""
                lines.append(f"[{idx}号] ✨ {pv['herb_name']}【已成熟】约 {pv['expected_yield']} 株{steal_s}{pest_s}")
            else:
                pest_s = f" 🐛×{pv['pests']}" if pv["pests"] else ""
                lines.append(f"[{idx}号] 🌱 {pv['herb_name']} 剩 {format_duration(pv['remaining_seconds'])}{pest_s}")
        return "\n".join(lines)

    async def buy_seed(self, user_id: str, seed_query: str, count: int = 1) -> Tuple[bool, str]:
        count = max(1, min(999, int(count)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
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
                return False, "请先发送「修仙注册」踏入仙途。"
            seed = self.config_manager.get_seed_by_name(seed_query)
            if not seed:
                return False, f"未找到种子「{seed_query}」，请发送「修仙种子」查看目录。"

            seed_name = seed["seed_name"]
            have = self.ring_manager.get_item_count(player, seed_name)
            if have <= 0:
                return False, f"储物戒中没有【{seed_name}】，请先发送「修仙买种子 {seed_name}」购买。"

            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            plots = await self.db.get_farm_plots(user_id)
            occupied = {p.plot_index for p in plots if p.seed_id or p.is_withered}
            withered_cnt = sum(1 for p in plots if p.is_withered)
            empty_slots = [i for i in range(1, profile.unlocked_plots + 1) if i not in occupied]
            if not empty_slots:
                if withered_cnt > 0:
                    return False, f"药园有 {withered_cnt} 块已枯萎地块占着空位，请先发送「修仙铲除」翻土清理后再播种！"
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
                        is_withered=False,
                        pests_cleared_at=0,
                    )
                )
            await self.db.update_player(player)

            slots_str = "、".join(f"{i}号" for i in planted_indices)
            return (
                True,
                (
                    f"🌱 播种成功！已在 {slots_str} 地块种下【{seed_name}】x{actual}。\n"
                    f"预计成熟：{format_duration(grow_sec)}（{soil['name']}加持，每块预计产 {expected_yield} 株）"
                ),
            )

    async def harvest_all(self, user_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            plots = await self.db.get_farm_plots(user_id)
            now = int(time.time())

            mature_plots = [
                p
                for p in plots
                if p.plot_index <= profile.unlocked_plots
                and p.seed_id
                and not p.is_withered
                and now >= p.mature_time
            ]
            if not mature_plots:
                growing = [p for p in plots if p.seed_id and not p.is_withered and now < p.mature_time]
                if not growing:
                    withered = [p for p in plots if p.is_withered]
                    if withered:
                        return False, f"药园共有 {len(withered)} 块枯萎地，请先发送「修仙铲除」翻土后再播种。"
                    return False, "随身药园空空如也，先去「修仙种植」播下灵草吧。"
                soonest = min(p.mature_time - now for p in growing)
                return False, f"灵草尚未成熟，最快的一株还需 {format_duration(soonest)}。"

            soil = self.config_manager.get_soil_level(profile.soil_level)
            mutation_rate = float(soil.get("mutation_rate", 0.06))
            min_keep = int(self.cfg.get("steal_min_keep", 1))

            gained_herbs: Dict[str, int] = {}
            rare_hits: List[str] = []
            stolen_total = 0
            pest_penalty_plots = 0

            for plot in mature_plots:
                seed = self.config_manager.get_seed_by_id(plot.seed_id)
                if not seed:
                    await self.db.delete_farm_plot(user_id, plot.plot_index)
                    continue
                pests = self.compute_pest_count(plot, now)
                raw_qty = max(min_keep, plot.base_yield - plot.stolen_count)
                if pests > 0:
                    pest_penalty_plots += 1
                    qty = max(min_keep, int(round(raw_qty * max(0.55, 1.0 - pests * 0.12))))
                else:
                    qty = raw_qty
                stolen_total += plot.stolen_count
                herb_name = seed["herb_name"]
                gained_herbs[herb_name] = gained_herbs.get(herb_name, 0) + qty

                if seed.get("rare_herb_name") and random.random() < mutation_rate:
                    rname = seed["rare_herb_name"]
                    gained_herbs[rname] = gained_herbs.get(rname, 0) + 1
                    rare_hits.append(rname)

                # 收获后进入枯萎状态，等待「修仙铲除」翻土
                plot.is_withered = True
                plot.stolen_count = 0
                plot.stolen_by = []
                plot.watered_by = []
                plot.water_count = 0
                await self.db.save_farm_plot(plot)

            for hname, cnt in gained_herbs.items():
                self.ring_manager.add_item(player, hname, cnt, force=True)

            await self.db.update_player(player)

            gain_str = "、".join(f"{k} x{v}" for k, v in gained_herbs.items())
            lines = [
                f"🧺 【药园丰收】一键收获了 {len(mature_plots)} 块灵田！",
                f"收获灵草：{gain_str}（已存入储物戒）",
            ]
            if rare_hits:
                lines.append(f"✨ 灵土孕奇变异，额外喜获：{'、'.join(rare_hits)}！")
            if pest_penalty_plots > 0:
                lines.append(f"🐛 有 {pest_penalty_plots} 块地收获前未除虫，产量略有折损（下次记得先发「修仙除虫」）。")
            if stolen_total > 0:
                lines.append(f"😤 成熟期间共被狡猾群友顺走了 {stolen_total} 株。")
            lines.append("🥀 收获后的地块已枯萎，发送「修仙铲除」一键翻土赚修为！")
            return True, "\n".join(lines)

    async def shovel_withered(self, user_id: str) -> Tuple[bool, str]:
        """一键铲除全部枯萎地块并翻土获修为。"""
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            plots = await self.db.get_farm_plots(user_id)
            withered = [p for p in plots if p.is_withered]
            if not withered:
                return False, "药园里没有需要铲除的枯萎地块。"
            for p in withered:
                await self.db.delete_farm_plot(user_id, p.plot_index)
            exp_gain = len(withered) * self._exp_minutes(player, "shovel_exp_minutes", 0.5)
            player.experience += exp_gain
            await self.db.update_player(player)
            return (
                True,
                f"🧹 已翻土铲除 {len(withered)} 块枯萎灵田，地块恢复空闲并获劳作修为 +{exp_gain:,}！",
            )

    async def clear_pests(self, actor_id: str, target_id: Optional[str] = None) -> Tuple[bool, str]:
        """一键清除自己或群友药园里的噬灵虫。"""
        owner_id = str(target_id or actor_id)
        is_self = owner_id == str(actor_id)
        async with self.db.transaction():
            actor = await self.db.get_player(actor_id)
            if not actor:
                return False, "请先发送「修仙注册」踏入仙途。"
            owner = actor if is_self else await self.db.get_player(owner_id)
            if not owner:
                return False, "对方尚未入道，没有随身药园。"

            owner_profile = await self.db.get_or_create_farm_profile(owner_id, self.initial_plots)
            plots = await self.db.get_farm_plots(owner_id)
            now = int(time.time())
            total_bugs = 0
            affected_plots = 0
            for p in plots:
                if p.plot_index > owner_profile.unlocked_plots:
                    continue
                cnt = self.compute_pest_count(p, now)
                if cnt > 0:
                    total_bugs += cnt
                    affected_plots += 1
                    p.pests_cleared_at = now
                    await self.db.save_farm_plot(p)

            if total_bugs == 0:
                who = "你的" if is_self else f"【{owner.user_name}】的"
                return False, f"{who}随身药园干干净净，目前没有噬灵虫作祟。"

            if is_self:
                exp_gain = total_bugs * self._exp_minutes(actor, "pest_self_exp_minutes", 1)
                actor.experience += exp_gain
                await self.db.update_player(actor)
                return True, f"🪲 已施法清除 {affected_plots} 块地共 {total_bugs} 只噬灵虫，修为 +{exp_gain:,}！"

            limit = int(self.settings.farm_daily_pest_reward_limit)
            day = today_str()
            used = await self.db.get_daily_counter(actor_id, "pest_help", day)
            if used >= limit:
                return (
                    True,
                    f"🪲 你帮【{owner.user_name}】清除了 {affected_plots} 块地共 {total_bugs} 只噬灵虫！\n"
                    f"（今日除虫答谢已达上限 {limit} 次，纯粹助人为乐！）",
                )
            await self.db.increment_daily_counter(actor_id, "pest_help", day)
            exp_gain = total_bugs * self._exp_minutes(actor, "pest_help_exp_minutes", 2)
            gold_gain = total_bugs * self._gold_minutes(actor, "pest_help_gold_minutes", 1)
            actor.experience += exp_gain
            actor.gold += gold_gain
            await self.db.update_player(actor)
            return (
                True,
                f"🪲 你帮【{owner.user_name}】清除了 {affected_plots} 块地共 {total_bugs} 只噬灵虫，"
                f"获答谢：修为 +{exp_gain:,}、灵石 +{gold_gain:,}（今日 {used + 1}/{limit}）！",
            )

    async def unlock_plot(self, user_id: str) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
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
                return False, "请先发送「修仙注册」踏入仙途。"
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

            # 对照经典农场机制：改良土地时灵气灌顶，当前生长中的灵草立即成熟
            now = int(time.time())
            ripened = 0
            for p in await self.db.get_farm_plots(user_id):
                if p.seed_id and not p.is_withered and p.mature_time > now:
                    p.mature_time = now - 1
                    await self.db.save_farm_plot(p)
                    ripened += 1

            ripen_note = f"\n⚡ 灵土晋升引发灵气灌顶，当前 {ripened} 块生长中的灵草已瞬间成熟！" if ripened else ""
            return (
                True,
                (
                    f"✨ 灵土改良成功！药园土质晋升为【{next_soil['name']}】！\n"
                    f"新加成：成熟时间 -{int(next_soil['time_reduction']*100)}%｜每块额外产量 +{next_soil['yield_bonus']} 株｜变异率 {int(next_soil['mutation_rate']*100)}%\n"
                    f"消耗：{cost:,} 灵石｜剩余：{player.gold:,} 灵石{ripen_note}"
                ),
            )

    async def water_friend(self, actor_id: str, target_id: str) -> Tuple[bool, str]:
        if str(actor_id) == str(target_id):
            return False, "浇水施灵雨是群友互助功能，请 @ 一位道友帮 TA 浇水吧！"
        async with self.db.transaction():
            actor = await self.db.get_player(actor_id)
            target = await self.db.get_player(target_id)
            if not actor:
                return False, "请先发送「修仙注册」踏入仙途。"
            if not target:
                return False, "对方尚未入道，没有随身药园。"

            target_profile = await self.db.get_or_create_farm_profile(target_id, self.initial_plots)
            plots = await self.db.get_farm_plots(target_id)
            now = int(time.time())
            max_water = int(self.cfg.get("max_water_per_plot", 3))
            reduce_ratio = float(self.cfg.get("water_reduce_ratio", 0.10))

            watered_plots = 0
            total_reduced_sec = 0
            for plot in plots:
                if plot.plot_index > target_profile.unlocked_plots:
                    continue
                if not plot.seed_id or plot.is_withered or now >= plot.mature_time:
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
                exp_r = self._exp_minutes(actor, "water_reward_exp_minutes", 6)
                gold_r = self._gold_minutes(actor, "water_reward_gold_minutes", 3)
                actor.experience += exp_r
                actor.gold += gold_r
                await self.db.update_player(actor)
                reward_note = f"天道感念善举，你获得答谢：修为 +{exp_r:,}、灵石 +{gold_r:,}（今日 {water_used + 1}/{self.settings.farm_daily_water_limit}）。"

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
                return False, "请先发送「修仙注册」踏入仙途。"
            if not target:
                return False, "对方尚未入道，没有药园可偷。"

            day = today_str()
            _, steal_used = await self.db.get_farm_daily(thief_id, day)
            if steal_used >= self.settings.farm_daily_steal_limit:
                return False, f"今日顺手牵羊次数已用尽（{steal_used}/{self.settings.farm_daily_steal_limit}），明日再来踩点吧！"

            target_profile = await self.db.get_or_create_farm_profile(target_id, self.initial_plots)
            plots = await self.db.get_farm_plots(target_id)
            now = int(time.time())
            min_keep = int(self.cfg.get("steal_min_keep", 1))
            max_steal_per_plot = int(self.cfg.get("steal_max_per_plot", 2))

            candidates: List[SpiritFarmPlot] = []
            for p in plots:
                if p.plot_index > target_profile.unlocked_plots:
                    continue
                if not p.seed_id or p.is_withered or now < p.mature_time:
                    continue
                if str(thief_id) in p.stolen_by:
                    continue
                if p.base_yield - p.stolen_count <= min_keep:
                    continue
                if p.stolen_count >= max_steal_per_plot:
                    continue
                candidates.append(p)

            if not candidates:
                return False, f"【{target.user_name}】的药园眼下无菜可偷（要么未成熟、要么你已偷过、要么只剩保底灵草啦）。"

            thief_profile = await self.db.get_or_create_farm_profile(thief_id, self.initial_plots)
            await self.db.increment_farm_daily(thief_id, day, steal_delta=1)

            if random.random() < self.settings.farm_steal_fail_rate:
                thief_profile.steal_fail_count += 1
                gold_pen = min(thief.gold, self._gold_minutes(thief, "steal_fail_gold_minutes", 5))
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

    async def lock_herb(self, user_id: str, herb_query: str, *, lock: bool) -> Tuple[bool, str]:
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            info = self.config_manager.get_herb_info(herb_query)
            if not info:
                return False, f"「{herb_query}」不是灵田灵草，无法{'加锁' if lock else '解锁'}。"
            hname = info["name"]
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            locked = list(profile.locked_herbs)
            if lock:
                if hname in locked:
                    return False, f"【{hname}】已在保护锁中，一键出售时会自动跳过。"
                locked.append(hname)
                profile.locked_herbs = locked
                await self.db.update_farm_profile(profile)
                return True, f"🔒 已为【{hname}】加锁！执行「修仙出售灵草 全部」时会自动跳过它。"
            if hname not in locked:
                return False, f"【{hname}】并未加锁。"
            locked.remove(hname)
            profile.locked_herbs = locked
            await self.db.update_farm_profile(profile)
            return True, f"🔓 已解除【{hname}】的出售保护锁。"

    async def eat_herb(self, user_id: str, herb_name: str, count: int = 1) -> Tuple[bool, str]:
        count = max(1, min(999, int(count)))
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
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
                cap = pity_cap(player.level_index + 1)
                old_rate = player.level_up_rate
                new_rate = max(old_rate, min(cap, old_rate + bonus_each * count))
                player.level_up_rate = new_rate
                added = new_rate - old_rate
                if added > 0:
                    bonus_note = f"\n✨ 稀有灵草精华护体：下次突破成功率 +{added}%（当前总破境保底 {player.level_up_rate}%/上限{cap}%）"
                else:
                    bonus_note = f"\n✨ 破境保底已达上限（{player.level_up_rate}%/{cap}%），本次仅吸收修为。"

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
                return False, "请先发送「修仙注册」踏入仙途。"
            profile = await self.db.get_or_create_farm_profile(user_id, self.initial_plots)
            locked_set = set(profile.locked_herbs)
            items = player.get_storage_ring_items()

            if herb_query.strip() in ("全部", "所有", "all"):
                sold_lines: List[str] = []
                skipped_locked: List[str] = []
                total_gold = 0
                for hname in self.config_manager.get_all_herb_names():
                    qty = items.get(hname, 0)
                    if qty <= 0:
                        continue
                    if hname in locked_set:
                        skipped_locked.append(hname)
                        continue
                    info = self.config_manager.get_herb_info(hname)
                    if not info:
                        continue
                    gain = int(info["sell_price"]) * qty
                    total_gold += gain
                    self.ring_manager.remove_item(player, hname, qty)
                    sold_lines.append(f"{hname}×{qty}({gain:,})")
                if not sold_lines:
                    if skipped_locked:
                        return False, f"储物戒中所有灵草均已加锁（{'、'.join(skipped_locked)}），可先发「修仙解草」后再卖。"
                    return False, "储物戒中目前没有可出售的灵草。"
                player.gold += total_gold
                await self.db.update_player(player)
                skip_note = f"\n🔒 已跳过加锁灵草：{'、'.join(skipped_locked)}" if skipped_locked else ""
                return (
                    True,
                    f"💰 【坊市一键卖草】\n售出：{'、'.join(sold_lines)}\n共得灵石 +{total_gold:,}（当前灵石：{player.gold:,}）{skip_note}",
                )

            info = self.config_manager.get_herb_info(herb_query)
            if not info:
                return False, f"「{herb_query}」不是灵田灵草，若想一键卖出全部灵草请发送「修仙出售灵草 全部」。"
            hname = info["name"]
            if hname in locked_set:
                return False, f"【{hname}】已加锁保护，请先发送「修仙解草 {hname}」后再出售。"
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
