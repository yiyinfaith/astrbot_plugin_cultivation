"""集中解析与校验插件配置，与 _conf_schema.json 严格保持一致。

所有可调数值都登记在 SETTINGS_SPEC 中：同一张表既用于解析配置（写错自动回退默认值、越界自动夹到范围内），
也用于生成 _conf_schema.json（测试会校验两者一致）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from astrbot.api import logger


@dataclass(frozen=True)
class Param:
    group: str            # _conf_schema.json 中的板块
    key: str              # 板块内的配置键
    attr: str             # GameSettings 上的属性名
    kind: str             # int | float | string
    default: Any
    lo: Optional[float]   # 下限（含）
    hi: Optional[float]   # 上限（含）
    desc: str
    hint: str


GROUPS: Dict[str, Tuple[str, str]] = {
    "cultivation": ("修炼与突破", "新修士起步资源、签到、闭关计息、走火入魔、破境与飞升。"),
    "pill": ("丹药与炼丹", "永久属性丹的服用上限与递减、炼丹批量与成功率。"),
    "shop": ("商店与回收", "商店刷新、货架数量与库存、折扣、每人限购与物品回收价。"),
    "adventure": ("历练系统", "历练收益与耗时、遇险损失、战力减免遇险。"),
    "farm": ("随身灵田", "生长速度、浇水/除虫/偷菜的次数与奖励、虫害。"),
    "social": ("决斗、双修、赠送与施毒", "社交玩法的次数上限、冷却与奖惩。"),
    "message": ("消息发送", "长输出的发送方式。"),
}

_P = Param
SETTINGS_SPEC: List[Param] = [
    # ---------------- 修炼与突破 ----------------
    _P("cultivation", "initial_gold", "initial_gold", "int", 500, 0, 100_000_000,
       "初始灵石", "新修士入道时赠送的灵石。"),
    _P("cultivation", "base_exp_per_minute", "base_exp_per_minute", "int", 100, 1, 1_000_000,
       "闭关修为倍率基准", "100 为默认节奏；200 代表所有按闭关折算的修为翻倍（闭关、签到、双修、历练等）。"),
    _P("cultivation", "check_in_gold_min", "check_in_gold_min", "int", 100, 1, 1_000_000,
       "签到最少灵石", "炼气期签到随机灵石下限，境界越高按当阶收入等比放大。"),
    _P("cultivation", "check_in_gold_max", "check_in_gold_max", "int", 500, 1, 10_000_000,
       "签到最多灵石", "炼气期签到随机灵石上限，填得比下限小时按下限算。"),
    _P("cultivation", "check_in_exp_minutes", "check_in_exp_minutes", "float", 60, 0, 1440,
       "签到修为（分钟）", "签到获得相当于当前境界闭关多少分钟的修为。"),
    _P("cultivation", "max_cultivation_base_minutes", "max_cultivation_base_minutes", "int", 360, 1, 10080,
       "闭关计息基础上限（分钟）", "一次闭关最多计入多少分钟修为（炼气一层时）。"),
    _P("cultivation", "max_cultivation_per_level_minutes", "max_cultivation_per_level_minutes", "int", 30, 0, 1440,
       "闭关计息每层增加（分钟）", "境界每高一层，闭关计息上限增加多少分钟。"),
    _P("cultivation", "max_cultivation_cap_minutes", "max_cultivation_cap_minutes", "int", 1440, 1, 10080,
       "闭关计息封顶（分钟）", "无论境界多高，一次闭关最多计入的分钟数。"),
    _P("cultivation", "qi_deviation_chance", "qi_deviation_chance", "float", 0.08, 0, 1,
       "走火入魔概率", "出关时走火入魔的概率（0.08 代表 8%），定魂丹护盾可抵挡一次。"),
    _P("cultivation", "qi_deviation_loss", "qi_deviation_loss", "float", 0.5, 0, 1,
       "走火入魔损失比例", "走火入魔时损失本次闭关所得修为的比例（0.5 代表一半），不会倒扣原有修为。"),
    _P("cultivation", "breakthrough_death_min", "breakthrough_death_min", "float", 0.01, 0, 0.9,
       "跌境最低概率", "突破失败后跌落一个境界的最低概率（0.01 代表 1%）。"),
    _P("cultivation", "breakthrough_death_max", "breakthrough_death_max", "float", 0.1, 0, 0.95,
       "跌境最高概率", "突破失败后跌落一个境界的最高概率，每次在上下限之间随机。"),
    _P("cultivation", "breakthrough_fail_exp_loss", "breakthrough_fail_exp_loss", "float", 0.1, 0, 1,
       "突破失败修为损失", "突破失败时损失当前修为的比例（0.1 代表 10%）。"),
    _P("cultivation", "breakthrough_fail_pity_step", "breakthrough_fail_pity_step", "int", 5, 0, 100,
       "失败悟道加成（%）", "每次突破失败，下次突破成功率增加多少个百分点。"),
    _P("cultivation", "pity_cap_max", "pity_cap_max", "int", 45, 0, 95,
       "悟道保底上限（%）", "化神前，失败悟道与稀有灵草累计的成功率加成上限。"),
    _P("cultivation", "pity_cap_min", "pity_cap_min", "int", 25, 0, 95,
       "悟道保底最低上限（%）", "化神后保底上限每层降 1.25 个百分点，最低降到这里。"),
    _P("cultivation", "ascension_attr_bonus", "ascension_attr_bonus", "float", 0.1, 0, 10,
       "飞升每转属性加成", "每飞升一转，永久全属性增加的比例（0.1 代表 10%）。"),
    _P("cultivation", "ascension_bonus_cap", "ascension_bonus_cap", "int", 10, 0, 1000,
       "飞升加成最多计几转", "超过这个转数后飞升不再增加属性。"),
    _P("cultivation", "max_techniques", "max_techniques", "int", 3, 0, 10,
       "辅修功法槽位", "每人最多同时装备几本辅修功法，装满后再装会替换最早的一本。"),
    # ---------------- 丹药与炼丹 ----------------
    _P("pill", "permanent_max_doses", "permanent_max_doses", "int", 5, 1, 100,
       "永久属性丹服用上限", "每种永久属性丹最多能吃几颗（丹药自己写了上限的以丹药为准）。"),
    _P("pill", "dose_decay", "dose_decay", "string", "1.0,0.8,0.6,0.4,0.2", None, None,
       "永久属性丹逐颗药效", "第 1、2、3… 颗的药效比例，用逗号分隔；超出部分按最后一个数算。"),
    _P("pill", "craft_max_batch", "craft_max_batch", "int", 20, 1, 999,
       "炼丹单次最多炉数", "「修仙炼丹 <丹名> <次数>」一次最多连炼几炉。"),
    _P("pill", "craft_success_cap", "craft_success_cap", "int", 96, 1, 100,
       "炼丹成功率上限（%）", "境界超过丹方要求后成功率会提高，但不会超过这个值。"),
    _P("pill", "craft_level_bonus", "craft_level_bonus", "int", 1, 0, 100,
       "超境界炼丹加成（%）", "境界每高出丹方要求一层，成功率增加多少个百分点。"),
    # ---------------- 商店与回收 ----------------
    _P("shop", "refresh_hours", "shop_refresh_hours", "int", 6, 1, 168,
       "刷新周期（小时）", "每隔多少小时自动刷新一次商店货架。"),
    _P("shop", "pill_count", "shop_pill_count", "int", 10, 1, 50,
       "丹药区商品数量", "每次刷新丹药区上架的商品种类数。"),
    _P("shop", "weapon_count", "shop_weapon_count", "int", 10, 1, 50,
       "兵器区商品数量", "每次刷新兵器区上架的兵器种类数。"),
    _P("shop", "treasure_count", "shop_treasure_count", "int", 15, 1, 50,
       "百宝区商品数量", "每次刷新百宝区上架的防具/功法/背包/材料种类数。"),
    _P("shop", "discount_min", "shop_discount_min", "float", 0.8, 0.1, 5,
       "最低价格倍率", "商店随机折扣下限（0.8 代表 8 折）。"),
    _P("shop", "discount_max", "shop_discount_max", "float", 1.2, 0.1, 5,
       "最高价格倍率", "商店随机溢价上限（1.2 代表 1.2 倍原价）。"),
    _P("shop", "pill_stock_min", "shop_pill_stock_min", "int", 2, 1, 9999,
       "丹药库存下限", "丹药区每件商品刷新时的最少库存。"),
    _P("shop", "pill_stock_max", "shop_pill_stock_max", "int", 8, 1, 9999,
       "丹药库存上限", "丹药区每件商品刷新时的最多库存。"),
    _P("shop", "other_stock_min", "shop_other_stock_min", "int", 1, 1, 9999,
       "其他库存下限", "兵器区、百宝区每件商品刷新时的最少库存。"),
    _P("shop", "other_stock_max", "shop_other_stock_max", "int", 3, 1, 9999,
       "其他库存上限", "兵器区、百宝区每件商品刷新时的最多库存。"),
    _P("shop", "limit_consumable", "shop_limit_consumable", "int", 3, 1, 9999,
       "丹药/材料每人限购", "每轮货架刷新内，每人每种丹药或材料最多买几件。"),
    _P("shop", "limit_other", "shop_limit_other", "int", 1, 1, 9999,
       "其他商品每人限购", "每轮货架刷新内，每人每件兵器、防具、功法、背包最多买几件。"),
    _P("shop", "sell_ratio", "shop_sell_ratio", "float", 0.5, 0, 0.5,
       "回收价比例", "丹药、装备、材料按参考价的多少回收，种子按种子铺价的多少回收；最高 0.5，防止低买高卖。"),
    _P("shop", "sell_min_price", "shop_sell_min_price", "int", 20, 0, 1_000_000,
       "最低回收价", "回收单价不低于这个数（但始终低于商店最低售价）；灵草按坊市全价，不受影响。"),
    # ---------------- 历练系统 ----------------
    _P("adventure", "reward_multiplier", "adventure_reward_multiplier", "float", 1.0, 0.1, 20,
       "历练收益倍率", "全局放大或缩小历练获得的修为和灵石（1.0 为默认）。"),
    _P("adventure", "duration_scale", "adventure_duration_scale", "float", 1.0, 0.01, 10,
       "历练耗时倍率", "缩短或拉长历练时间（0.5 代表时间减半）。"),
    _P("adventure", "cooldown_minutes", "adventure_cooldown_minutes", "int", 5, 0, 1440,
       "历练休整冷却（分钟）", "完成一次历练后多久才能再次出发（0 表示无冷却）。"),
    _P("adventure", "danger_exp_loss_ratio", "adventure_danger_exp_loss", "float", 0.4, 0, 10,
       "遇险修为损失", "遇险时额外损失「行程分钟数 × 该比例」的闭关修为（0.4 代表 40%）。"),
    _P("adventure", "danger_gold_loss_ratio", "adventure_danger_gold_loss", "float", 0.4, 0, 10,
       "遇险灵石损失", "遇险时额外损失「行程分钟数 × 该比例」的灵石收入。"),
    _P("adventure", "danger_drop_chance", "adventure_danger_drop_chance", "float", 0.25, 0, 1,
       "遇险掉落概率", "遇险时仍能带回一件常规战利品的概率。"),
    _P("adventure", "power_reduction_cap", "adventure_power_reduction_cap", "float", 0.5, 0, 1,
       "战力减险上限", "战力超过地图推荐战力时，遇险率最多降低的比例（0.5 代表减半，0 关闭）。"),
    _P("adventure", "power_full_ratio", "adventure_power_full_ratio", "float", 2.0, 1.01, 100,
       "战力减险封顶倍数", "战力达到推荐战力的几倍时，遇险减免达到上限。"),
    # ---------------- 随身灵田 ----------------
    _P("farm", "growth_speed_multiplier", "farm_growth_speed_multiplier", "float", 1.0, 0.1, 50,
       "灵田生长速度倍率", "放大灵草成熟速度（2.0 代表成熟时间缩短一半）。"),
    _P("farm", "daily_water_limit", "farm_daily_water_limit", "int", 10, 0, 1000,
       "每日浇水得奖上限", "每天帮群友浇水最多领几次答谢，超出后仍可浇水但无奖励。"),
    _P("farm", "daily_steal_limit", "farm_daily_steal_limit", "int", 8, 0, 1000,
       "每日偷菜次数", "每天最多尝试偷菜几次（0 表示禁止偷菜）。"),
    _P("farm", "daily_pest_reward_limit", "farm_daily_pest_reward_limit", "int", 10, 0, 1000,
       "每日帮除虫得奖上限", "每天帮群友除虫最多领几次答谢，超出后仍可除虫但无奖励。"),
    _P("farm", "steal_fail_rate", "farm_steal_fail_rate", "float", 0.25, 0, 1,
       "偷菜被抓概率", "偷菜被护园灵犬咬伤并全群通报的概率（0.25 代表 25%）。"),
    _P("farm", "steal_fail_gold_minutes", "farm_steal_fail_gold_minutes", "float", 5, 0, 1440,
       "偷菜被抓罚款（分钟）", "被抓时赔偿相当于当前境界多少分钟历练收入的灵石。"),
    _P("farm", "steal_max_per_plot", "farm_steal_max_per_plot", "int", 2, 0, 100,
       "每块地最多被偷几株", "一块成熟灵田最多被偷走几株。"),
    _P("farm", "steal_min_keep", "farm_steal_min_keep", "int", 1, 0, 100,
       "每块地保底株数", "被偷后每块地至少给主人留下几株。"),
    _P("farm", "max_water_per_plot", "farm_max_water_per_plot", "int", 3, 0, 100,
       "每块地每茬最多浇水次数", "同一茬灵草最多被浇几次水（每人每茬只能浇一次）。"),
    _P("farm", "water_reduce_ratio", "farm_water_reduce_ratio", "float", 0.1, 0, 1,
       "浇水缩短成熟时间", "每次浇水缩短这一茬总生长时间的比例（0.1 代表 10%）。"),
    _P("farm", "water_reward_exp_minutes", "farm_water_exp_minutes", "float", 6, 0, 1440,
       "浇水答谢修为（分钟）", "帮人浇水获得相当于当前境界闭关多少分钟的修为。"),
    _P("farm", "water_reward_gold_minutes", "farm_water_gold_minutes", "float", 3, 0, 1440,
       "浇水答谢灵石（分钟）", "帮人浇水获得相当于当前境界多少分钟历练收入的灵石。"),
    _P("farm", "pest_help_exp_minutes", "farm_pest_help_exp_minutes", "float", 2, 0, 1440,
       "帮除虫修为（分钟/只）", "帮人每除一只虫获得相当于闭关多少分钟的修为。"),
    _P("farm", "pest_help_gold_minutes", "farm_pest_help_gold_minutes", "float", 1, 0, 1440,
       "帮除虫灵石（分钟/只）", "帮人每除一只虫获得相当于多少分钟历练收入的灵石。"),
    _P("farm", "pest_self_exp_minutes", "farm_pest_self_exp_minutes", "float", 1, 0, 1440,
       "自家除虫修为（分钟/只）", "给自己的灵田每除一只虫获得的修为。"),
    _P("farm", "shovel_exp_minutes", "farm_shovel_exp_minutes", "float", 0.5, 0, 1440,
       "翻土修为（分钟/块）", "收获后翻土清理每块枯萎地获得的修为。"),
    _P("farm", "pest_start_ratio", "farm_pest_start_ratio", "float", 0.3, 0, 1,
       "虫害开始时机", "灵草生长到总时长的多少比例后开始可能长虫（1 表示不长虫）。"),
    _P("farm", "pest_respawn_minutes", "farm_pest_respawn_minutes", "int", 30, 0, 10080,
       "除虫后免虫时长（分钟）", "除虫后多久内不会再长虫。"),
    _P("farm", "pest_yield_loss", "farm_pest_yield_loss", "float", 0.12, 0, 1,
       "每只虫减产比例", "收获时每只没除的虫让这块地减产的比例。"),
    _P("farm", "pest_yield_floor", "farm_pest_yield_floor", "float", 0.55, 0, 1,
       "虫害最低产量", "虫再多，这块地的产量也不低于原产量的这个比例。"),
    # ---------------- 决斗、双修、赠送与施毒 ----------------
    _P("social", "duel_cooldown_minutes", "duel_cooldown_minutes", "float", 5, 0, 1440,
       "决斗冷却（分钟）", "发起一次决斗后多久才能再发起。"),
    _P("social", "duel_daily_reward_limit", "duel_daily_reward_limit", "int", 5, 0, 1000,
       "每日决斗领奖次数", "胜者每天最多领取几次战利品与修为奖励。"),
    _P("social", "duel_daily_defend_loss_limit", "duel_daily_defend_loss_limit", "int", 3, 0, 1000,
       "每日被击败上限", "被挑战方每天最多输几场，之后当天免战（0 表示不限）。"),
    _P("social", "duel_max_level_gap", "duel_max_level_gap", "int", 5, 0, 1000,
       "决斗境界差上限", "挑战方境界比对方高出超过这么多层时不能发起决斗。"),
    _P("social", "duel_win_exp_minutes", "duel_win_exp_minutes", "float", 15, 0, 1440,
       "胜者修为（分钟）", "胜者获得相当于当前境界闭关多少分钟的修为。"),
    _P("social", "duel_loss_exp_minutes", "duel_loss_exp_minutes", "float", 30, 0, 1440,
       "败者修为损失（分钟）", "败者损失相当于当前境界闭关多少分钟的修为。"),
    _P("social", "duel_winner_exp_share", "duel_winner_exp_share", "float", 0.5, 0, 1,
       "胜者分得败者修为", "胜者领奖时额外获得败者所失修为的比例。"),
    _P("social", "duel_loot_gold_minutes", "duel_loot_gold_minutes", "float", 20, 0, 1440,
       "战利品灵石（分钟）", "胜者夺得败者的灵石不超过败者当前境界多少分钟的历练收入。"),
    _P("social", "duel_loot_gold_ratio", "duel_loot_gold_ratio", "float", 0.05, 0, 1,
       "战利品灵石比例", "胜者夺得的灵石也不超过败者现有灵石的这个比例。"),
    _P("social", "dual_daily_limit", "dual_daily_limit", "int", 2, 0, 1000,
       "每日双修次数", "每人每天最多双修几次（发起和接受都算，0 表示关闭双修）。"),
    _P("social", "dual_reward_minutes", "dual_reward_minutes", "float", 120, 0, 10080,
       "双修修为（分钟）", "双修双方各得相当于自身境界闭关多少分钟的修为。"),
    _P("social", "dual_request_minutes", "dual_request_minutes", "int", 5, 1, 1440,
       "双修邀请有效期（分钟）", "发出的双修邀请多少分钟内有效。"),
    _P("social", "gift_daily_limit", "gift_daily_limit", "int", 5, 0, 1000,
       "每日赠送次数", "每人每天最多赠送几次物品（0 表示关闭赠送）。"),
    _P("social", "gift_min_level", "gift_min_level", "int", 2, 0, 1000,
       "赠送所需境界", "境界序号达到多少才能赠送（2 代表炼气三层），防止小号套利。"),
    _P("social", "poison_daily_limit", "poison_daily_limit", "int", 3, 0, 1000,
       "每日施毒次数", "每人每天最多施毒几次（0 表示关闭施毒）。"),
    _P("social", "poisoned_daily_limit", "poisoned_daily_limit", "int", 3, 0, 1000,
       "每日最多中毒次数", "每人每天最多被毒中几次，之后当天百毒不侵。"),
    # ---------------- 消息发送 ----------------
    _P("message", "forward_min_lines", "forward_min_lines", "int", 20, 0, 1000,
       "长消息转合并转发行数", "指令的纯文本输出达到这么多行时改为 QQ 合并转发一次发完；仅 QQ(OneBot) 生效，填 0 关闭。"),
    _P("message", "forward_max_chars", "forward_max_chars", "int", 1200, 100, 100000,
       "长消息转合并转发字数", "行数不多但字数超过这个值时也改为合并转发。"),
]

SPIRIT_ROOT_TIERS = ("pseudo", "four", "three", "double", "single", "variant", "heaven", "legend")
SPIRIT_ROOT_DEFAULTS = {
    "pseudo": 2, "four": 12, "three": 35, "double": 100,
    "single": 180, "variant": 25, "heaven": 8, "legend": 4,
}
DEFAULT_DOSE_DECAY = (1.0, 0.8, 0.6, 0.4, 0.2)


def _parse_num(kind: str, val: Any, default: Any, lo: Optional[float], hi: Optional[float], label: str) -> Any:
    try:
        if isinstance(val, bool):
            raise ValueError
        num = int(val) if kind == "int" else float(val)
        if kind == "float" and num != num:  # NaN
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        logger.warning(f"[修仙配置] {label} 参数无效 ({val!r})，回退默认值 {default}")
        return default
    if lo is not None and num < lo:
        num = int(lo) if kind == "int" else float(lo)
    if hi is not None and num > hi:
        num = int(hi) if kind == "int" else float(hi)
    return num


def parse_float_list(raw: Any, default: Tuple[float, ...]) -> Tuple[float, ...]:
    """解析逗号分隔的小数列表，任何一项写错都整体回退默认值。"""
    try:
        parts = [p.strip() for p in str(raw).replace("，", ",").split(",") if p.strip()]
        vals = tuple(max(0.0, min(10.0, float(p))) for p in parts)
    except (TypeError, ValueError):
        vals = ()
    if not vals:
        logger.warning(f"[修仙配置] 列表参数无效 ({raw!r})，回退默认值")
        return default
    return vals


class GameSettings:
    """解析后的游戏参数；属性名见 SETTINGS_SPEC 的 attr 列。"""

    def __init__(self) -> None:
        for p in SETTINGS_SPEC:
            setattr(self, p.attr, p.default)
        self.dose_decay_values: Tuple[float, ...] = DEFAULT_DOSE_DECAY
        self.spirit_root_weights: Dict[str, int] = dict(SPIRIT_ROOT_DEFAULTS)

    @classmethod
    def from_config(cls, raw: Dict[str, Any] | None) -> "GameSettings":
        cfg = raw if isinstance(raw, dict) else {}
        s = cls()
        for p in SETTINGS_SPEC:
            grp = cfg.get(p.group)
            if not isinstance(grp, dict) or p.key not in grp:
                continue
            if p.kind == "string":
                setattr(s, p.attr, str(grp[p.key]))
            else:
                setattr(s, p.attr, _parse_num(p.kind, grp[p.key], p.default, p.lo, p.hi, p.desc))

        # 成对的上下限：填反时以下限为准
        for lo_attr, hi_attr in (
            ("check_in_gold_min", "check_in_gold_max"),
            ("breakthrough_death_min", "breakthrough_death_max"),
            ("shop_discount_min", "shop_discount_max"),
            ("shop_pill_stock_min", "shop_pill_stock_max"),
            ("shop_other_stock_min", "shop_other_stock_max"),
            ("pity_cap_min", "pity_cap_max"),
        ):
            if getattr(s, hi_attr) < getattr(s, lo_attr):
                setattr(s, hi_attr, getattr(s, lo_attr))
        if s.max_cultivation_cap_minutes < s.max_cultivation_base_minutes:
            s.max_cultivation_cap_minutes = s.max_cultivation_base_minutes

        s.dose_decay_values = parse_float_list(s.dose_decay, DEFAULT_DOSE_DECAY)

        root = cfg.get("spirit_root") if isinstance(cfg.get("spirit_root"), dict) else {}
        weights = {
            tier: _parse_num("int", root.get(f"weight_{tier}", SPIRIT_ROOT_DEFAULTS[tier]),
                             SPIRIT_ROOT_DEFAULTS[tier], 0, 10000, f"灵根权重 {tier}")
            for tier in SPIRIT_ROOT_TIERS
        }
        if sum(weights.values()) <= 0:
            weights["single"] = 100
        s.spirit_root_weights = weights
        return s

    # ---------- 派生规则 ----------
    def pity_cap(self, next_level_index: int) -> int:
        """悟道保底上限：化神（19）之前为上限，之后每层 -1.25 个百分点，最低到最低上限。"""
        lv = int(next_level_index)
        if lv <= 19:
            return int(self.pity_cap_max)
        return int(max(self.pity_cap_min, self.pity_cap_max - (lv - 19) * 1.25))

    def max_cultivation_minutes(self, level_index: int) -> int:
        return int(min(
            self.max_cultivation_cap_minutes,
            self.max_cultivation_base_minutes + max(0, int(level_index)) * self.max_cultivation_per_level_minutes,
        ))

    def ascension_multiplier(self, ascension: int) -> float:
        turns = max(0, min(int(self.ascension_bonus_cap), int(ascension or 0)))
        return 1.0 + float(self.ascension_attr_bonus) * turns

    def to_dict(self) -> Dict[str, Any]:
        data = {p.attr: getattr(self, p.attr) for p in SETTINGS_SPEC}
        data["spirit_root_weights"] = dict(self.spirit_root_weights)
        return data


def build_schema(spirit_root_block: Dict[str, Any]) -> Dict[str, Any]:
    """按 SETTINGS_SPEC 生成 _conf_schema.json 内容（灵根权重板块原样保留）。"""
    schema: Dict[str, Any] = {}
    for group, (desc, hint) in GROUPS.items():
        items: Dict[str, Any] = {}
        for p in SETTINGS_SPEC:
            if p.group != group:
                continue
            items[p.key] = {"description": p.desc, "type": p.kind, "hint": p.hint, "default": p.default}
        schema[group] = {"description": desc, "type": "object", "hint": hint, "items": items}
    schema["spirit_root"] = spirit_root_block
    return schema
