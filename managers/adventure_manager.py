"""统一历练系统：合并原外出历练与探索秘境，支持地图危险度 × 短/中/长途行程双维度。"""

from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from ..config_manager import ConfigManager
from ..core.cultivation_manager import CultivationManager
from ..core.game_settings import GameSettings
from ..core.pill_manager import PillManager
from ..core.storage_ring_manager import StorageRingManager
from ..data.database import DataBase
from ..models import Player, UserStatus
from ..utils.common import did_you_mean, format_duration

# 推荐战力 = 一名无装备修士在地图准入境界时的基准战力（初始属性取中值 + 历次突破属性）
_BASELINE_STATS = {
    "max_spiritual_qi": 340, "max_blood_qi": 195, "magic_damage": 28, "physical_damage": 14,
    "magic_defense": 16, "physical_defense": 11, "mental_power": 110,
}


class AdventureManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        settings: GameSettings,
        ring_manager: StorageRingManager,
        pill_manager: PillManager,
        cultivation_manager: Optional[CultivationManager] = None,
        equipment_manager: Any = None,
    ):
        self.db = db
        self.config_manager = config_manager
        self.settings = settings
        self.ring_manager = ring_manager
        self.pill_manager = pill_manager
        self.cultivation_manager = cultivation_manager
        self.equipment_manager = equipment_manager
        self._rec_power_cache: Dict[int, int] = {}

    @property
    def maps(self) -> List[Dict[str, Any]]:
        return self.config_manager.adventure_config.get("maps", [])

    @property
    def durations(self) -> Dict[str, Dict[str, Any]]:
        return self.config_manager.adventure_config.get("durations", {})

    def resolve_map(self, query: str) -> Optional[Dict[str, Any]]:
        q = query.strip().lower()
        for m in self.maps:
            if q in (str(m["id"]), m["key"].lower(), m["name"].lower()):
                return m
        for m in self.maps:
            if q and q in m["name"].lower():
                return m
        return None

    def resolve_duration(self, query: str) -> Optional[Dict[str, Any]]:
        q = query.strip().lower()
        for d in self.durations.values():
            aliases = [a.lower() for a in d.get("aliases", [])]
            if q == d["key"].lower() or q == d["name"].lower() or q in aliases:
                return d
        return None

    def recommended_power(self, map_cfg: Dict[str, Any]) -> int:
        """地图推荐战力：无装备修士刚达到地图准入境界时的基准战力。"""
        req_lv = int(map_cfg.get("required_level", 0))
        if req_lv in self._rec_power_cache:
            return self._rec_power_cache[req_lv]
        from ..core.breakthrough_manager import level_gains

        stats = dict(_BASELINE_STATS)
        levels = self.config_manager.get_level_data("灵修")
        for i in range(1, min(req_lv, len(levels) - 1) + 1):
            for k, v in level_gains(levels[i], "灵修").items():
                stats[k] = stats.get(k, 0) + v
        dummy = Player(
            user_id="_rec", user_name="_rec", level_index=req_lv,
            spiritual_qi=stats["max_spiritual_qi"], blood_qi=stats["max_blood_qi"], **stats,
        )
        power = max(1, dummy.get_combat_power([], None))
        self._rec_power_cache[req_lv] = power
        return power

    def player_power(self, player: Player) -> int:
        eq = self.equipment_manager.get_equipped_items(player) if self.equipment_manager else []
        mults = self.pill_manager.get_active_multipliers(player) if self.pill_manager else None
        return int(player.get_combat_power(eq, mults))

    def danger_reduction(self, power: int, map_cfg: Dict[str, Any]) -> float:
        """战力超出推荐越多遇险越少：达到推荐的 N 倍（默认 2 倍）时减免达到上限（默认 50%）。"""
        rec = self.recommended_power(map_cfg)
        full = max(1.01, float(self.settings.adventure_power_full_ratio))
        ratio = max(0.0, min(1.0, (power / rec - 1.0) / (full - 1.0)))
        return round(ratio * float(self.settings.adventure_power_reduction_cap), 4)

    def calc_probabilities(
        self, map_cfg: Dict[str, Any], dur_cfg: Dict[str, Any], danger_reduction: float = 0.0
    ) -> Tuple[float, float, float]:
        """返回 (奇遇率, 遇险率, 常规率)，地图越险、时间越长，奇遇与遇险概率越高；战力越高遇险越少。"""
        encounter = min(
            0.60,
            float(map_cfg.get("base_encounter_rate", 0.10)) + float(dur_cfg.get("encounter_bonus", 0.0)),
        )
        danger = min(
            0.45,
            float(map_cfg.get("base_danger_rate", 0.06)) + float(dur_cfg.get("danger_bonus", 0.0)),
        )
        if encounter + danger > 0.90:
            scale = 0.90 / (encounter + danger)
            encounter *= scale
            danger *= scale
        danger *= max(0.0, 1.0 - float(danger_reduction))
        normal = max(0.10, 1.0 - encounter - danger)
        return round(encounter, 4), round(danger, 4), round(normal, 4)

    def format_overview(self, player: Player) -> str:
        if not self.maps or not self.durations:
            return "历练地图配置暂未就绪，请联系管理员检查配置。"
        short_d = self.durations.get("short") or next(iter(self.durations.values()))
        long_d = self.durations.get("long") or short_d
        my_power = self.player_power(player)
        lines = [
            "🗺️ 【历练系统 · 地图与行程一览】",
            "用法：修仙历练 <地图名或编号> [短途|中途|长途]",
            "说明：地图越险、行程越长，遭遇奇遇（爆极品道具）与遇险（收益减半）的概率越高！",
            (
                f"战力超过地图推荐战力可降低遇险率，达到推荐的 {self.settings.adventure_power_full_ratio:g} 倍时"
                f"遇险率降低 {self.settings.adventure_power_reduction_cap:.0%}。"
            ) if self.settings.adventure_power_reduction_cap > 0 else "当前未开启战力减免遇险。",
            f"你的战力：{my_power:,}",
            "",
            "【行程档位】",
        ]
        for key in ("short", "medium", "long"):
            d = self.durations.get(key)
            if not d:
                continue
            mins = max(1, int(round(d["minutes"] * self.settings.adventure_duration_scale)))
            lines.append(
                f"• {d['name']}（{mins}分钟）｜收益×{d['reward_mult']:.2f}｜"
                f"奇遇+{int(d['encounter_bonus']*100)}%｜遇险+{int(d['danger_bonus']*100)}%"
            )

        lines.append("")
        lines.append("【历练地图】")
        for m in self.maps:
            req_lv = int(m.get("required_level", 0))
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            lock = "✅" if player.level_index >= req_lv else f"🔒需{req_name}"
            red = self.danger_reduction(my_power, m)
            enc_s, dan_s, _ = self.calc_probabilities(m, short_d, red)
            enc_l, dan_l, _ = self.calc_probabilities(m, long_d, red)
            red_tag = f"｜遇险-{red:.0%}" if red > 0 else ""
            lines.append(
                f"{m['id']}. {m['name']} [{m['danger_label']}] {lock}｜推荐战力 {self.recommended_power(m):,}{red_tag}\n"
                f"   短途(奇遇{int(enc_s*100)}%/遇险{int(dan_s*100)}%) → 长途(奇遇{int(enc_l*100)}%/遇险{int(dan_l*100)}%)\n"
                f"   {m['description']}"
            )
        lines.append("")
        lines.append("在途中再发「修仙历练」可查看进度，到点自动结算；「修仙历练 取消」中途撤回")
        return "\n".join(lines)

    async def start_adventure(
        self, user_id: str, map_query: Optional[str] = None, dur_query: Optional[str] = None
    ) -> Tuple[bool, str]:
        if not self.maps or not self.durations:
            return False, "历练地图配置暂未就绪，请联系管理员检查配置。"
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"

            cd = await self.db.get_user_cd(user_id)
            if cd.type == UserStatus.CULTIVATING:
                return False, "你正在闭关修炼，请先发送「修仙出关」后再外出历练。"
            if cd.type == UserStatus.ADVENTURING:
                return False, "你正在历练途中！发送「修仙历练」查看进度或到点结算。"

            now = int(time.time())
            cooldown_until = await self.db.get_adventure_cooldown(user_id)
            if cooldown_until > now:
                return False, f"刚历练归来尚需休整，还需等待 {format_duration(cooldown_until - now)}。"

            # 选择地图
            if map_query:
                map_cfg = self.resolve_map(map_query)
                if not map_cfg:
                    hint = did_you_mean(map_query, [m["name"] for m in self.maps])
                    return False, (
                        f"未找到历练地图「{map_query}」。{hint}\n"
                        f"可填地图名或编号（1~{len(self.maps)}），发送「修仙历练」查看全部地图。"
                    )
            else:
                # 默认取当前境界可进入的最高级地图
                unlocked = [m for m in self.maps if player.level_index >= int(m.get("required_level", 0))]
                map_cfg = unlocked[-1] if unlocked else self.maps[0]

            req_lv = int(map_cfg.get("required_level", 0))
            if player.level_index < req_lv:
                need_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
                return False, f"「{map_cfg['name']}」凶险异常，需要达到【{need_name}】境界方可前往。"

            dur_cfg = self.resolve_duration(dur_query) if dur_query else self.durations.get("short")
            if not dur_cfg:
                return False, f"无效行程档位「{dur_query}」，请填：短途 / 中途 / 长途。"

            actual_seconds = max(
                10,
                int(round(int(dur_cfg["minutes"]) * 60 * self.settings.adventure_duration_scale)),
            )
            finish_at = now + actual_seconds
            power = self.player_power(player)
            reduction = self.danger_reduction(power, map_cfg)
            enc_p, dan_p, _ = self.calc_probabilities(map_cfg, dur_cfg, reduction)
            rec_power = self.recommended_power(map_cfg)
            if reduction > 0:
                power_line = f"战力 {power:,} / 推荐 {rec_power:,}，遇险率降低 {reduction:.0%}\n"
            else:
                power_line = f"战力 {power:,} / 推荐 {rec_power:,}，战力未超推荐，遇险率无减免\n"

            await self.db.set_user_cd(
                user_id,
                UserStatus.ADVENTURING,
                scheduled_time=finish_at,
                extra_data={
                    "map_key": map_cfg["key"],
                    "map_name": map_cfg["name"],
                    "duration_key": dur_cfg["key"],
                    "duration_name": dur_cfg["name"],
                    "base_minutes": int(dur_cfg["minutes"]),
                    "danger_reduction": reduction,
                },
            )
            player.state = "历练中"
            await self.db.update_player(player)

            return (
                True,
                (
                    f"🧭 已启程前往【{map_cfg['name']}】进行【{dur_cfg['name']}历练】！\n"
                    f"预计耗时：{format_duration(actual_seconds)}\n"
                    f"本次概率：奇遇 {enc_p:.0%}（爆极品）｜遇险 {dan_p:.0%}（收益减半）\n"
                    f"{power_line}"
                    f"时间到后再发「修仙历练」领取收获，中途撤退可发「修仙历练 取消」。"
                ),
            )

    async def get_status(self, user_id: str) -> str:
        cd = await self.db.get_user_cd(user_id)
        if cd.type != UserStatus.ADVENTURING:
            now = int(time.time())
            cool = await self.db.get_adventure_cooldown(user_id)
            if cool > now:
                return f"当前未在历练中，休整冷却剩余：{format_duration(cool - now)}。"
            return "当前未在历练中，发送「修仙历练」即可查看地图并出发。"

        now = int(time.time())
        extra = cd.extra_data
        mname = extra.get("map_name", "未知地图")
        dname = extra.get("duration_name", "历练")
        if now >= cd.scheduled_time:
            return f"✅ 你在【{mname}】的【{dname}历练】已完成！请发送「修仙历练」揭晓收获。"
        left = cd.scheduled_time - now
        return f"🧭 正在【{mname}】进行【{dname}历练】，距离归来还剩：{format_duration(left)}。"

    async def cancel_adventure(self, user_id: str) -> Tuple[bool, str]:
        if not self.maps or not self.durations:
            return False, "历练地图配置暂未就绪，请联系管理员检查配置。"
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            cd = await self.db.get_user_cd(user_id)
            if cd.type != UserStatus.ADVENTURING:
                return False, "你当前并不在历练途中。"
            mname = cd.extra_data.get("map_name", "历练地")
            await self.db.clear_user_cd(user_id)
            player.state = "空闲"
            await self.db.update_player(player)
            return True, f"已从【{mname}】提前撤回（本次中途退出无收获）。"

    async def finish_adventure(self, user_id: str) -> Tuple[bool, str]:
        if not self.maps or not self.durations:
            return False, "历练地图配置暂未就绪，请联系管理员检查配置。"
        async with self.db.transaction():
            player = await self.db.get_player(user_id)
            if not player:
                return False, "请先发送「修仙注册」踏入仙途。"
            cd = await self.db.get_user_cd(user_id)
            if cd.type != UserStatus.ADVENTURING:
                return False, "你当前没有进行中的历练。"

            now = int(time.time())
            if now < cd.scheduled_time:
                return False, f"历练尚未结束，还需 {format_duration(cd.scheduled_time - now)} 后方可结算。"

            extra = cd.extra_data
            map_cfg = self.resolve_map(extra.get("map_key", "")) or self.maps[0]
            dur_cfg = self.durations.get(extra.get("duration_key", "short")) or self.durations["short"]
            base_minutes = int(extra.get("base_minutes", dur_cfg["minutes"]))

            enc_p, dan_p, _ = self.calc_probabilities(
                map_cfg, dur_cfg, float(extra.get("danger_reduction", 0.0) or 0.0)
            )
            roll = random.random()

            events_pool = self.config_manager.adventure_config.get("events", {})
            # 历练修为与当前境界闭关基准平滑联动，确保后期历练依然具备竞争力
            if self.cultivation_manager is not None:
                ref_per_min = self.cultivation_manager.get_base_exp_per_minute(
                    player.level_index, player.cultivation_type
                )
                exp_per_min = max(
                    float(map_cfg["base_exp_per_min"]),
                    ref_per_min * float(map_cfg.get("exp_ratio", 0.72)),
                )
            else:
                exp_per_min = float(map_cfg["base_exp_per_min"]) * (1.0 + player.level_index * 0.08)

            base_exp = (
                base_minutes
                * exp_per_min
                * float(dur_cfg["reward_mult"])
                * self.settings.adventure_reward_multiplier
            )
            base_gold = (
                base_minutes
                * float(map_cfg["base_gold_per_min"])
                * (1.0 + player.level_index * 0.08)
                * float(dur_cfg["reward_mult"])
                * self.settings.adventure_reward_multiplier
            )

            drops_text: List[str] = []
            exp_penalty = 0
            gold_penalty = 0
            outcome_tag = ""
            event_title = ""
            event_desc = ""

            if roll < enc_p:
                # 奇遇！爆极品
                ev = random.choice(events_pool.get("encounter", [{"title": "天降奇遇", "desc": "机缘巧合获宝！", "mult_min": 1.6, "mult_max": 2.0}]))
                mult = random.uniform(float(ev.get("mult_min", 1.6)), float(ev.get("mult_max", 2.0)))
                exp_gain = max(10, int(base_exp * mult))
                gold_gain = max(10, int(base_gold * mult))
                outcome_tag = "✨ 【奇遇大爆】"
                event_title = ev["title"]
                event_desc = ev["desc"]

                # 必掉 1 件极品道具
                rare_pool = map_cfg.get("rare_drops", [])
                if rare_pool:
                    rare_pick = random.choices(rare_pool, weights=[x["weight"] for x in rare_pool], k=1)[0]
                    rname = rare_pick["item"]
                    if rare_pick.get("kind") == "pill" or self.config_manager.is_pill(rname):
                        self.pill_manager.add_pill(player, rname, 1)
                        drops_text.append(f"🌟 极品【{rname}】x1（已放入背包）")
                    else:
                        self.ring_manager.add_item(player, rname, 1, force=True)
                        drops_text.append(f"🌟 极品【{rname}】x1")

                # 附加 1 件常规掉落
                self._grant_normal_drop(player, map_cfg, drops_text)

            elif roll < enc_p + dan_p:
                # 遇险！收益减半
                ev = random.choice(events_pool.get("danger", [{"title": "途中遇险", "desc": "险象环生，收益折半！", "mult": 0.5}]))
                mult = float(ev.get("mult", 0.5))
                exp_gain = max(5, int(base_exp * mult))
                gold_gain = max(5, int(base_gold * mult))
                outcome_tag = "⚠️ 【途中遇险 · 收益减半、负伤破财】"
                # 遇险负伤：额外损失「行程时长 × 配置比例」的修为与灵石（按当前境界折算）
                if self.cultivation_manager is not None:
                    exp_penalty = self.cultivation_manager.exp_for_minutes(
                        player.level_index, base_minutes * self.settings.adventure_danger_exp_loss, player.cultivation_type
                    )
                    gold_penalty = self.cultivation_manager.gold_for_minutes(
                        player.level_index, base_minutes * self.settings.adventure_danger_gold_loss
                    )
                event_title = ev["title"]
                event_desc = ev["desc"]
                if random.random() < self.settings.adventure_danger_drop_chance:
                    self._grant_normal_drop(player, map_cfg, drops_text)
            else:
                # 常规保底收获
                ev = random.choice(events_pool.get("normal", [{"title": "满载而归", "desc": "此行安稳顺遂。"}]))
                exp_gain = max(10, int(base_exp))
                gold_gain = max(10, int(base_gold))
                outcome_tag = "📦 【历练归来 · 保底收获】"
                event_title = ev["title"]
                event_desc = ev["desc"]
                if random.random() < float(dur_cfg.get("drop_chance", 0.5)):
                    self._grant_normal_drop(player, map_cfg, drops_text)

            player.experience += exp_gain
            exp_penalty = min(player.experience, exp_penalty)
            player.experience -= exp_penalty
            player.gold += gold_gain
            gold_penalty = min(player.gold, gold_penalty)
            player.gold -= gold_penalty
            player.state = "空闲"

            await self.db.clear_user_cd(user_id)
            if self.settings.adventure_cooldown_minutes > 0:
                await self.db.set_adventure_cooldown(
                    user_id, now + self.settings.adventure_cooldown_minutes * 60
                )
            await self.db.update_player(player)

            lines = [
                f"{outcome_tag} {map_cfg['name']} · {dur_cfg['name']}",
                f"事件：【{event_title}】{event_desc}",
                f"修为 +{exp_gain:,}（当前 {player.experience:,}）"
                if not exp_penalty
                else f"修为 +{exp_gain:,}，负伤损耗 -{exp_penalty:,}（净 {exp_gain - exp_penalty:+,}，当前 {player.experience:,}）",
                f"灵石 +{gold_gain:,}（当前 {player.gold:,}）"
                if not gold_penalty
                else f"灵石 +{gold_gain:,}，疗伤破财 -{gold_penalty:,}（净 {gold_gain - gold_penalty:+,}，当前 {player.gold:,}）",
            ]
            if drops_text:
                lines.append("战利品：" + "、".join(drops_text))
            return True, "\n".join(lines)

    def _grant_normal_drop(
        self, player: Player, map_cfg: Dict[str, Any], drops_text: List[str]
    ) -> None:
        pool = map_cfg.get("normal_drops", [])
        if not pool:
            return
        pick = random.choices(pool, weights=[x["weight"] for x in pool], k=1)[0]
        cnt = random.randint(int(pick.get("min", 1)), int(pick.get("max", 1)))
        name = pick["item"]
        if pick.get("kind") == "pill" or self.config_manager.is_pill(name):
            self.pill_manager.add_pill(player, name, cnt)
            drops_text.append(f"{name} x{cnt}（已放入背包）")
        else:
            self.ring_manager.add_item(player, name, cnt, force=True)
            drops_text.append(f"{name} x{cnt}")
