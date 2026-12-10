"""修仙世界指令帮助图片渲染模块（参考 astrbot_plugin_fishing 视觉风格）。"""

from __future__ import annotations

import math
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw, ImageFont

DRAW_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = DRAW_DIR.parent
FONT_PATH = DRAW_DIR / "resource" / "DouyinSansBold.otf"

COLOR_BG_TOP = (236, 246, 255)
COLOR_BG_BOT = (255, 255, 255)
COLOR_PRIMARY = (42, 118, 186)
COLOR_TITLE = (26, 78, 148)
COLOR_SUBTITLE = (108, 122, 137)
COLOR_CMD = (32, 39, 48)
COLOR_DESC = (102, 112, 126)
COLOR_CARD_BG = (255, 255, 255)
COLOR_CARD_BORDER = (218, 228, 240)
COLOR_CARD_SHADOW = (224, 232, 242)

_FONT_CACHE: Dict[int, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if size not in _FONT_CACHE:
        try:
            _FONT_CACHE[size] = ImageFont.truetype(str(FONT_PATH), size)
        except OSError:
            try:
                _FONT_CACHE[size] = ImageFont.load_default(size=size)
            except TypeError:
                _FONT_CACHE[size] = ImageFont.load_default()
    return _FONT_CACHE[size]


def _create_vertical_gradient(
    width: int, height: int, top: Tuple[int, int, int], bot: Tuple[int, int, int]
) -> Image.Image:
    base = Image.new("RGB", (1, height))
    pixels = []
    denom = max(1, height - 1)
    for y in range(height):
        t = y / denom
        r = int(top[0] + (bot[0] - top[0]) * t)
        g = int(top[1] + (bot[1] - top[1]) * t)
        b = int(top[2] + (bot[2] - top[2]) * t)
        pixels.append((r, g, b))
    base.putdata(pixels)
    return base.resize((width, height), Image.Resampling.NEAREST)


HELP_SECTIONS: List[Tuple[str, int, List[Tuple[str, str]]]] = [
    (
        "基础与修炼",
        3,
        [
            ("修仙注册 [灵修|体修]", "踏入仙途随机灵根\n赠 2 块灵田与种子"),
            ("修仙状态", "查看境界、灵根属性\n战力与药园概况"),
            ("修仙签到", "每日签到领灵石修为\n并回满灵气气血"),
            ("修仙闭关", "开始挂机吐纳修炼\n随境界提升计息上限"),
            ("修仙出关", "结算修为并消耗寿元\n满 30 分钟回满灵气气血"),
            ("修仙突破信息", "查看下阶修为需求\n成功率与可用破境丹"),
            ("修仙突破 [破境丹]", "尝试突破当前境界\n服破境丹大幅提概率"),
            ("修仙改名 <新道号>", "修改修士道号\n长度 1 至 12 字"),
            ("修仙重开", "弃道重开重抽灵根\n发「修仙重开 确认」"),
            ("修仙飞升", "圆满后转世重修\n保留物品、永久属性加成"),
        ],
    ),
    (
        "历练系统",
        3,
        [
            ("修仙历练", "查看 8 大地图与\n短/中/长途概率矩阵"),
            ("修仙历练 <地图> [档位]", "短/中/长途耗灵气气血\n15%/25%/40%，越长越险"),
            ("修仙历练状态", "查看当前历练地图\n与剩余归来时间"),
            ("修仙历练结算", "到点开盲盒领收益\n奇遇爆极品/遇险减半"),
            ("修仙取消历练", "中途提前撤回\n解除忙碌状态无奖励"),
        ],
    ),
    (
        "随身灵田",
        3,
        [
            ("修仙灵田 [@道友]", "返回 2.5D 药园土地图\n支持偷看群友成熟状态"),
            ("修仙种子", "查看 6 档灵草种子\n售价、耗时与产出"),
            ("修仙买种子 <名> [数]", "购买灵草种子\n存入储物戒待播种"),
            ("修仙种植 <名> [数]", "一键播种到空闲地块\n返回最新药园土地图"),
            ("修仙收获", "一键收获全部成熟灵草\n灵土可触发稀有变异"),
            ("修仙除虫 [@道友]", "清除自己或群友噬灵虫\n防止减产并获修为答谢"),
            ("修仙铲除", "一键翻土清理枯萎地\n恢复空闲并获劳作修为"),
            ("修仙开垦灵田", "横向扩建药园地块\n初始 2 块上限 9 块"),
            ("修仙改良灵土", "凡土→灵土→息壤→仙土\n提速增产且灵草瞬熟"),
            ("修仙浇水 @道友", "施灵雨减 10% 成熟时间\n自己获修为灵石答谢"),
            ("修仙偷菜 @道友", "顺手牵羊成熟灵草\n设保底｜失败全群通报"),
            ("修仙服用灵草 <名> [数]", "直接吃换修为\n变异灵草加破境概率"),
            ("修仙出售灵草 <名|全部>", "坊市低买高卖变现\n一键卖会自动跳过加锁"),
            ("修仙灵草", "速览储物戒全部灵草\n单价、修为与锁定态"),
            ("修仙锁草 <灵草名>", "锁定珍稀灵草防误卖\n一键出售时自动跳过"),
            ("修仙解草 <灵草名>", "解除灵草保护锁\n恢复正常坊市出售"),
        ],
    ),
    (
        "三阁商店、丹道与储物戒",
        3,
        [
            ("修仙丹阁", "查看丹阁随机货架\n破境丹与功能丹药"),
            ("修仙器阁", "查看器阁随机货架\n各阶神兵利器"),
            ("修仙百宝阁", "查看百宝阁货架\n防具、功法与储物戒"),
            ("修仙购买 <名> [数]", "从三阁购置丹药\n兵器、功法或储物戒"),
            ("修仙物品信息 <名>", "查询兵器、灵草、法宝\n属性与参考价格"),
            ("修仙丹药", "查看丹药背包库存\n展示品级与数量"),
            ("修仙服丹 <名> [数]", "服用修为丹、回生丹\n及各类属性增益丹"),
            ("修仙丹药信息 <名>", "查看丹药真实效果\n与已服用次数上限"),
            ("修仙丹方", "查看全阶炼丹配方\n直连灵田产出灵草"),
            ("修仙炼丹 <丹名> [次]", "消耗灵草与灵石炼丹\n支持最多 20 炉连炼"),
            ("修仙装备栏", "查看当前穿戴兵器\n防具、心法与 3 功法"),
            ("修仙装备 <物品名>", "穿戴储物戒中的\n兵器、防具或功法"),
            ("修仙卸下 <部位|名>", "卸下装备放回储物戒\n部位：武器/防具/心法"),
            ("修仙储物戒 [页码]", "分类查看储物戒物品\n同种物品自动堆叠"),
            ("修仙换戒 <戒名>", "更换更高阶储物戒\n不填名查看戒图鉴"),
            ("修仙丢弃 <名> [数]", "丢弃不需要的物品\n释放储物戒空间"),
            ("修仙出售 <名> [数]", "淘汰装备材料 5 折回收\n灵草自动按全价出售"),
            ("修仙搜物 <关键词>", "跨储物戒与丹药背包\n快速检索物品数量"),
            ("修仙赠予 @道友 <名>", "炼气三层起每日 5 次\n赠礼直接到账无需同意"),
        ],
    ),
    (
        "切磋、双修与排行榜",
        3,
        [
            ("修仙切磋 @道友", "以武会友切磋较量\n点到为止零损耗"),
            ("修仙决斗 @道友", "按当前状态真刀交锋\n败方每日最多输 3 场"),
            ("修仙施毒 @道友 <丹>", "施放虚弱丹等毒丹\n定魂丹护盾可抵挡"),
            ("修仙双修 @道友", "发起双修共参大道\n每 6 小时可双修一次"),
            ("修仙接受双修", "同意道友发来的\n双修邀请共增修为"),
            ("修仙拒绝双修", "婉拒道友发来的\n双修邀请"),
            ("修仙排行 [类型]", "类型：境界 / 战力 /\n灵石 / 偷菜"),
        ],
    ),
]


def render_help_image() -> Image.Image:
    width = 840
    margin_x = 28
    card_gap = 12
    card_h = 84

    title_font = load_font(34)
    subtitle_font = load_font(15)
    section_font = load_font(22)
    cmd_font = load_font(17)
    desc_font = load_font(14)
    footer_font = load_font(14)

    header_y = 26
    logo_size = 104
    y_cursor = header_y + logo_size + 28
    for _title, cols, cmds in HELP_SECTIONS:
        rows = math.ceil(len(cmds) / cols)
        y_cursor += 38 + rows * (card_h + card_gap) + 22
    footer_h = 46
    total_height = y_cursor + footer_h

    img = _create_vertical_gradient(width, total_height, COLOR_BG_TOP, COLOR_BG_BOT)
    draw = ImageDraw.Draw(img)

    logo_path = PLUGIN_ROOT / "logo.png"
    try:
        logo = Image.open(logo_path).convert("RGBA").resize((logo_size, logo_size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (logo_size, logo_size), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, logo_size - 1, logo_size - 1), radius=22, fill=255
        )
        img.paste(logo, (margin_x, header_y), mask)
    except OSError:
        draw.rounded_rectangle(
            (margin_x, header_y, margin_x + logo_size, header_y + logo_size),
            radius=22,
            fill=(220, 236, 250),
            outline=COLOR_PRIMARY,
            width=2,
        )

    text_x = margin_x + logo_size + 22
    draw.text((text_x, header_y + 22), "修仙世界 · 指令帮助", fill=COLOR_TITLE, font=title_font)
    draw.text(
        (text_x, header_y + 68),
        "所有指令统一以「修仙」开头｜管理面板入口：AstrBot 插件详情页「修仙管理」",
        fill=COLOR_SUBTITLE,
        font=subtitle_font,
    )

    sep_y = header_y + logo_size + 14
    draw.line([(margin_x, sep_y), (width - margin_x, sep_y)], fill=COLOR_CARD_BORDER, width=1)

    y = sep_y + 20
    usable_w = width - margin_x * 2
    for sec_title, cols, cmds in HELP_SECTIONS:
        draw.rounded_rectangle([margin_x, y + 3, margin_x + 6, y + 25], radius=3, fill=COLOR_PRIMARY)
        draw.text((margin_x + 16, y), sec_title, fill=COLOR_TITLE, font=section_font)
        y += 38

        card_w = (usable_w - card_gap * (cols - 1)) // cols
        for idx, (cmd, desc) in enumerate(cmds):
            col = idx % cols
            row = idx // cols
            x0 = margin_x + col * (card_w + card_gap)
            y0 = y + row * (card_h + card_gap)
            x1 = x0 + card_w
            y1 = y0 + card_h

            draw.rounded_rectangle(
                [x0 + 2, y0 + 3, x1 + 2, y1 + 3], radius=14, fill=COLOR_CARD_SHADOW
            )
            draw.rounded_rectangle(
                [x0, y0, x1, y1],
                radius=14,
                fill=COLOR_CARD_BG,
                outline=COLOR_CARD_BORDER,
                width=1,
            )

            cx = (x0 + x1) // 2
            draw.text((cx, y0 + 16), cmd, fill=COLOR_CMD, font=cmd_font, anchor="mt")
            lines = desc.split("\n")
            for li, line in enumerate(lines):
                draw.text((cx, y0 + 43 + li * 18), line, fill=COLOR_DESC, font=desc_font, anchor="mt")

        rows = math.ceil(len(cmds) / cols)
        y += rows * (card_h + card_gap) + 22

    draw.text(
        (width // 2, total_height - 26),
        "提示：<参数> 表示必填，[参数] 表示可选｜命令别名：修仙帮助 / 修仙菜单 / 修仙指令",
        fill=COLOR_SUBTITLE,
        font=footer_font,
        anchor="mm",
    )
    return img


@lru_cache(maxsize=1)
def get_help_image_bytes() -> bytes:
    img = render_help_image()
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
