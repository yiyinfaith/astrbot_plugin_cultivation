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
from ..utils.common import format_duration

# 历练出发消耗主修资源比例（可在 adventure_config.json 的 durations.*.resource_cost 覆盖）
RESOURCE_COST = {"short": 0.15, "medium": 0.25, "long": 0.40}


class AdventureManager:
    def __init__(
        self,
        db: DataBase,
        config_manager: ConfigManager,
        settings: GameSettings,
        ring_manager: StorageRingManager,
        pill_manager: PillManager,
        cultivation_manager: Optional[CultivationManager] = None,
    ):
        self.db = db
        self.config_manager = config_manager
        self.settings = settings
        self.ring_manager = ring_manager
        self.pill_manager = pill_manager
        self.cultivation_manager = cultivation_manager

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

    def calc_probabilities(self, map_cfg: Dict[str, Any], dur_cfg: Dict[str, Any]) -> Tuple[float, float, float]:
        """返回 (奇遇率, 遇险率, 常规率)，地图越险、时间越长，奇遇与遇险概率越高。"""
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
        normal = max(0.10, 1.0 - encounter - danger)
        return round(encounter, 4), round(danger, 4), round(normal, 4)

    def format_overview(self, player: Player) -> str:
        if not self.maps or not self.durations:
            return "历练地图配置暂未就绪，请联系管理员检查配置。"
        short_d = self.durations.get("short") or next(iter(self.durations.values()))
        long_d = self.durations.get("long") or short_d
        lines = [
            "🗺️ 【历练系统 · 地图与行程一览】",
            "用法：修仙历练 <地图名或编号> [短途|中途|长途]",
            "说明：地图越险、行程越长，遭遇奇遇（爆极品道具）与遇险（收益减半）的概率越高！",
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
                f"奇遇+{int(d['encounter_bonus']*100)}%｜遇险+{int(d['danger_bonus']*100)}%｜"
                f"耗{player.main_resource_name()}{float(d.get('resource_cost', RESOURCE_COST.get(key, 0.15))):.0%}"
            )

        lines.append("")
        lines.append("【历练地图】")
        for m in self.maps:
            req_lv = int(m.get("required_level", 0))
            req_name = self.config_manager.get_level_name(req_lv, player.cultivation_type)
            lock = "✅" if player.level_index >= req_lv else f"🔒需{req_name}"
            enc_s, dan_s, _ = self.calc_probabilities(m, short_d)
            enc_l, dan_l, _ = self.calc_probabilities(m, long_d)
            lines.append(
                f"{m['id']}. {m['name']} [{m['danger_label']}] {lock}\n"
                f"   短途(奇遇{int(enc_s*100)}%/遇险{int(dan_s*100)}%) → 长途(奇遇{int(enc_l*100)}%/遇险{int(dan_l*100)}%)\n"
                f"   {m['description']}"
            )
        lines.append("")
        lines.append("其他指令：修仙历练状态 / 修仙历练结算 / 修仙取消历练")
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
                return False, "你正在历练途中！可发送「修仙历练状态」查看进度，或「修仙历练结算」收菜。"

            now = int(time.time())
            cooldown_until = await self.db.get_adventure_cooldown(user_id)
            if cooldown_until > now:
                return False, f"刚历练归来尚需休整，还需等待 {format_duration(cooldown_until - now)}。"

            # 选择地图
            if map_query:
                map_cfg = self.resolve_map(map_query)
                if not map_cfg:
                    return False, f"未找到历练地图「{map_query}」，发送「修仙历练」查看全部地图。"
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

            # 出发消耗主修资源（灵气/气血），行程越长消耗越多
            cost_ratio = float(dur_cfg.get("resource_cost", RESOURCE_COST.get(dur_cfg.get("key", "short"), 0.15)))
            res_cur, res_max = player.get_main_resource()
            res_cost = int(res_max * cost_ratio)
            rname = player.main_resource_name()
            if res_cur < res_cost:
                return (
                    False,
                    f"{rname}不足！【{dur_cfg['name']}】需消耗 {res_cost:,} {rname}（上限的 {cost_ratio:.0%}），"
                    f"当前仅 {res_cur:,}。闭关满 30 分钟出关、服用回复丹或静候自然恢复后再出发。",
                )
            player.change_main_resource(-res_cost)

            actual_seconds = max(
                10,
                int(round(int(dur_cfg["minutes"]) * 60 * self.settings.adventure_duration_scale)),
            )
            finish_at = now + actual_seconds
            enc_p, dan_p, _ = self.calc_probabilities(map_cfg, dur_cfg)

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
                },
            )
            player.state = "历练中"
            await self.db.update_player(player)

            return (
                True,
                (
                    f"🧭 已启程前往【{map_cfg['name']}】进行【{dur_cfg['name']}历练】！\n"
                    f"预计耗时：{format_duration(actual_seconds)}｜消耗{rname} {res_cost:,}\n"
                    f"本次概率：奇遇 {enc_p:.0%}（爆极品）｜遇险 {dan_p:.0%}（收益减半）\n"
                    f"时间到后发送「修仙历练结算」领取收获，中途撤退可发「修仙取消历练」。"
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
            return f"✅ 你在【{mname}】的【{dname}历练】已完成！请发送「修仙历练结算」揭晓收获。"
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

            enc_p, dan_p, _ = self.calc_probabilities(map_cfg, dur_cfg)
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
                        drops_text.append(f"🌟 极品【{rname}】x1（已入丹药背包）")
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
                outcome_tag = "⚠️ 【途中遇险 · 收益减半】"
                event_title = ev["title"]
                event_desc = ev["desc"]
                # 扣除少量当前灵气/气血（不致死，残血时不反向回血）
                if player.cultivation_type == "灵修":
                    sq_floor = int(player.max_spiritual_qi * 0.2)
                    player.spiritual_qi = min(player.spiritual_qi, max(sq_floor, int(player.spiritual_qi * 0.8)))
                else:
                    bq_floor = int(player.max_blood_qi * 0.2)
                    player.blood_qi = min(player.blood_qi, max(bq_floor, int(player.blood_qi * 0.8)))
                if random.random() < 0.25:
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
            player.gold += gold_gain
            player.state = "空闲"
            life_used = 0
            if self.cultivation_manager is not None:
                life_used = self.cultivation_manager.consume_lifespan(player, base_minutes)

            await self.db.clear_user_cd(user_id)
            if self.settings.adventure_cooldown_minutes > 0:
                await self.db.set_adventure_cooldown(
                    user_id, now + self.settings.adventure_cooldown_minutes * 60
                )
            await self.db.update_player(player)

            lines = [
                f"{outcome_tag} {map_cfg['name']} · {dur_cfg['name']}",
                f"事件：【{event_title}】{event_desc}",
                f"修为 +{exp_gain:,}（当前 {player.experience:,}）",
                f"灵石 +{gold_gain:,}（当前 {player.gold:,}）",
            ]
            if life_used:
                lines.append(f"风霜岁月：寿元 -{life_used} 年（剩余 {player.lifespan:,} 年）")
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
            drops_text.append(f"{name} x{cnt}（已入丹药背包）")
        else:
            self.ring_manager.add_item(player, name, cnt, force=True)
            drops_text.append(f"{name} x{cnt}")
