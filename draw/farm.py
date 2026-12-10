"""2.5D 随身药园灵田土地可视化渲染器（纯 Pillow 离线合成，零外链依赖）。"""

from __future__ import annotations

import math
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PIL import Image, ImageDraw

from .help import load_font

DRAW_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = DRAW_DIR.parent
BG_PATH = DRAW_DIR / "resource" / "farm_bg.jpg"

# 4 档灵土 + 未开垦草地配色（顶面色, 立体侧面色, 边框/高光色, 犁沟色）
SOIL_THEMES: Dict[int, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    0: ((122, 178, 86), (92, 140, 62), (168, 212, 128), (108, 160, 74)),     # 未开垦草地
    1: ((180, 129, 79), (132, 88, 50), (218, 176, 124), (150, 102, 58)),     # Lv1 凡土
    2: ((178, 86, 62), (128, 54, 38), (235, 148, 118), (148, 66, 46)),       # Lv2 灵土
    3: ((92, 74, 114), (60, 46, 78), (168, 142, 210), (74, 58, 96)),         # Lv3 息壤
    4: ((216, 162, 52), (162, 112, 26), (255, 228, 128), (186, 134, 36)),    # Lv4 仙土
}

# 6 种灵草专属花叶配色（主叶色, 亮叶色, 花蕊/果色）
HERB_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "qingling": ((44, 168, 88), (112, 224, 136), (190, 255, 180)),   # 青灵草：翠绿灵叶
    "chixue": ((166, 46, 54), (228, 84, 88), (255, 198, 120)),       # 赤血草：赤红灵叶
    "hanyu": ((58, 152, 210), (144, 218, 255), (236, 250, 255)),     # 寒玉莲：冰蓝玉莲
    "chiyan": ((214, 84, 36), (255, 148, 56), (255, 232, 110)),      # 赤焰花：烈焰仙花
    "ziyun": ((124, 72, 186), (182, 132, 240), (255, 218, 138)),     # 紫云参：紫金仙参
    "jiuye": ((52, 178, 144), (126, 236, 200), (255, 220, 92)),      # 九叶仙芝：金碧仙芝
}


@lru_cache(maxsize=1)
def _load_bg_base() -> Image.Image:
    if BG_PATH.exists():
        return Image.open(BG_PATH).convert("RGBA")
    img = Image.new("RGBA", (1280, 720), (146, 200, 112, 255))
    return img


@lru_cache(maxsize=1)
def _load_mini_logo(size: int = 62) -> Image.Image | None:
    path = PLUGIN_ROOT / "logo.png"
    if not path.exists():
        return None
    logo = Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=14, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(logo, (0, 0), mask)
    return out


def _compact_num(val: int) -> str:
    n = int(val or 0)
    if n >= 100_000_000:
        return f"{n / 100_000_000:.1f}亿"
    if n >= 100_000:
        return f"{n / 10_000:.1f}万"
    return f"{n:,}"


def _truncate_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_px: int) -> str:
    try:
        if draw.textlength(text, font=font) <= max_px:
            return text
        out = text
        while len(out) > 1 and draw.textlength(out + "…", font=font) > max_px:
            out = out[:-1]
        return out + "…"
    except Exception:
        return text[:10]


def _short_time(sec: int) -> str:
    sec = max(0, int(sec))
    if sec >= 3600:
        h = sec // 3600
        m = (sec % 3600) // 60
        return f"{h}时{m}分" if m else f"{h}小时"
    if sec >= 60:
        return f"{sec // 60}分"
    return f"{sec}秒"


def _draw_iso_tile(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    soil_key: int,
    unlocked: bool,
) -> None:
    top_c, side_c, edge_c, furrow_c = SOIL_THEMES.get(soil_key if unlocked else 0, SOIL_THEMES[1])
    depth = 13 if unlocked else 7

    top_pts = [
        (cx, cy - half_h),
        (cx + half_w, cy),
        (cx, cy + half_h),
        (cx - half_w, cy),
    ]
    # 柔和落地阴影
    shadow_pts = [(x, y + depth + 5) for x, y in top_pts]
    draw.polygon(shadow_pts, fill=(32, 58, 28, 72))

    # 立体左侧面与右侧面
    left_side = [
        (cx - half_w, cy),
        (cx, cy + half_h),
        (cx, cy + half_h + depth),
        (cx - half_w, cy + depth),
    ]
    right_side = [
        (cx, cy + half_h),
        (cx + half_w, cy),
        (cx + half_w, cy + depth),
        (cx, cy + half_h + depth),
    ]
    dark_side = tuple(max(0, c - 18) for c in side_c)
    draw.polygon(left_side, fill=side_c + (255,))
    draw.polygon(right_side, fill=dark_side + (255,))

    # 顶面菱形
    draw.polygon(top_pts, fill=top_c + (255,), outline=edge_c + (255,))
    # 加强外框线
    draw.line(top_pts + [top_pts[0]], fill=edge_c + (255,), width=2 if unlocked else 1)

    if unlocked:
        # 耕地等距犁沟纹理（沿左下-右上方向 4 道浅沟）
        for frac in (-0.52, -0.18, 0.18, 0.52):
            ox = frac * half_w * 0.42
            oy = frac * half_h * 0.42
            p1 = (cx - half_w * 0.46 + ox, cy + half_h * 0.14 + oy)
            p2 = (cx + half_w * 0.46 + ox, cy - half_h * 0.14 + oy)
            draw.line([p1, p2], fill=furrow_c + (175,), width=3)
        # 仙土额外金色流光星点
        if soil_key == 4:
            for dx, dy in ((-48, -6), (44, -10), (18, 20), (-30, 18)):
                draw.ellipse(
                    (cx + dx - 3, cy + dy - 3, cx + dx + 3, cy + dy + 3),
                    fill=(255, 246, 178, 220),
                )
    else:
        # 未开垦草皮点缀几簇浅绿小草芽
        for dx, dy in ((-32, -8), (26, -4), (-6, 14), (36, 10)):
            draw.line([(cx + dx, cy + dy), (cx + dx - 4, cy + dy - 7)], fill=edge_c + (200,), width=2)
            draw.line([(cx + dx, cy + dy), (cx + dx + 4, cy + dy - 6)], fill=edge_c + (200,), width=2)


def _draw_herb_sprite(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    seed_id: str,
    status: str,
    stage: int,
) -> None:
    leaf_main, leaf_bright, bloom = HERB_PALETTES.get(seed_id, HERB_PALETTES["qingling"])

    if status == "withered":
        # 枯萎干草丛
        base_y = cy + 6
        for dx, h, tilt in ((-18, 20, -8), (-6, 26, -2), (6, 24, 5), (16, 18, 9)):
            draw.line(
                [(cx + dx, base_y), (cx + dx + tilt, base_y - h)],
                fill=(138, 108, 68, 255),
                width=4,
            )
            draw.ellipse(
                (cx + dx + tilt - 5, base_y - h - 3, cx + dx + tilt + 5, base_y - h + 4),
                fill=(166, 136, 86, 255),
            )
        return

    if stage == 0:
        # 阶段0：松土小包 + 灵气种子
        draw.ellipse((cx - 22, cy - 5, cx + 22, cy + 12), fill=(116, 78, 44, 240))
        draw.ellipse((cx - 8, cy - 10, cx + 8, cy + 4), fill=leaf_bright + (255,), outline=(255, 255, 255, 220))
        return

    if stage == 1:
        # 阶段1：破土嫩芽
        draw.line([(cx, cy + 6), (cx, cy - 16)], fill=leaf_main + (255,), width=4)
        draw.pieslice((cx - 18, cy - 26, cx + 2, cy - 8), 160, 340, fill=leaf_bright + (255,), outline=leaf_main + (255,))
        draw.pieslice((cx - 2, cy - 28, cx + 18, cy - 10), 200, 380, fill=leaf_bright + (255,), outline=leaf_main + (255,))
        return

    if stage == 2:
        # 阶段2：枝叶舒展 + 含苞待放
        draw.ellipse((cx - 26, cy - 4, cx + 26, cy + 14), fill=(30, 56, 24, 90))
        for angle_deg, length in ((-42, 30), (-18, 36), (18, 36), (42, 30)):
            rad = math.radians(angle_deg)
            ex = cx + math.sin(rad) * length
            ey = cy + 4 - math.cos(rad) * length
            draw.line([(cx, cy + 6), (ex, ey)], fill=leaf_main + (255,), width=5)
            draw.ellipse((ex - 9, ey - 7, ex + 9, ey + 7), fill=leaf_bright + (255,), outline=leaf_main + (255,))
        # 中央花苞
        draw.ellipse((cx - 9, cy - 36, cx + 9, cy - 18), fill=bloom + (255,), outline=leaf_main + (255,))
        return

    # 阶段3（成熟绽放）：华丽多瓣灵花/仙芝 + 环绕金色灵光
    draw.ellipse((cx - 32, cy - 4, cx + 32, cy + 16), fill=(26, 52, 22, 100))
    # 底层饱满灵叶
    for angle_deg, length in ((-58, 34), (-28, 38), (0, 40), (28, 38), (58, 34)):
        rad = math.radians(angle_deg)
        ex = cx + math.sin(rad) * length
        ey = cy + 6 - math.cos(rad) * length
        draw.line([(cx, cy + 8), (ex, ey)], fill=leaf_main + (255,), width=6)
        draw.ellipse((ex - 11, ey - 8, ex + 11, ey + 8), fill=leaf_bright + (255,), outline=leaf_main + (255,))
    # 顶层灵花盛放
    fcx, fcy = cx, cy - 26
    for k in range(5):
        a = math.radians(k * 72 - 18)
        px = fcx + math.cos(a) * 14
        py = fcy + math.sin(a) * 11
        draw.ellipse((px - 9, py - 9, px + 9, py + 9), fill=bloom + (255,), outline=(255, 255, 255, 230))
    draw.ellipse((fcx - 7, fcy - 7, fcx + 7, fcy + 7), fill=(255, 232, 92, 255), outline=(210, 140, 24, 255))
    # 成熟星芒点缀
    for sx, sy in ((cx - 34, cy - 34), (cx + 32, cy - 30), (cx + 2, cy - 52)):
        draw.line([(sx - 6, sy), (sx + 6, sy)], fill=(255, 245, 160, 255), width=2)
        draw.line([(sx, sy - 6), (sx, sy + 6)], fill=(255, 245, 160, 255), width=2)


def _draw_pests(draw: ImageDraw.ImageDraw, cx: float, cy: float, count: int) -> None:
    offsets = [(36, -14), (48, 2), (24, 14)]
    for i in range(min(3, count)):
        bx, by = cx + offsets[i][0], cy + offsets[i][1]
        draw.ellipse((bx - 7, by - 5, bx + 7, by + 5), fill=(196, 42, 74, 255), outline=(255, 224, 230, 255))
        draw.ellipse((bx - 3, by - 3, bx + 1, by + 1), fill=(255, 228, 96, 255))


def _draw_water_drop(draw: ImageDraw.ImageDraw, x: float, y: float) -> None:
    draw.polygon([(x, y - 9), (x - 6, y + 1), (x + 6, y + 1)], fill=(72, 186, 255, 255))
    draw.ellipse((x - 6, y - 3, x + 6, y + 8), fill=(72, 186, 255, 255), outline=(230, 248, 255, 255))


def render_farm_image(snapshot: Dict[str, Any]) -> Image.Image:
    """根据 build_farm_snapshot() 数据渲染 1280x720 的 2.5D 随身药园全景图。"""
    img = _load_bg_base().copy()
    width, height = img.size
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_name = load_font(22)
    font_small = load_font(15)
    font_tiny = load_font(13)
    font_badge = load_font(14)

    # 1. 计算 3x3 等距菱形灵田坐标（精准落于画面中央草坪）
    origin_x = 640.0
    origin_y = 308.0
    step_x = 128.0   # 等距横向半步
    step_y = 66.0    # 等距纵向半步
    half_w = 112.0
    half_h = 58.0

    soil_level = int(snapshot.get("soil_level", 1))
    plots: List[Dict[str, Any]] = snapshot.get("plots", [])

    # 按深度从后到前（r+c 从小到大）绘制 3x3 网格，保证前后遮挡自然
    ordered = []
    for idx, pv in enumerate(plots[:9]):
        r = idx // 3
        c = idx % 3
        cx = origin_x + (c - r) * step_x
        cy = origin_y + (c + r) * step_y
        ordered.append((r + c, r, c, cx, cy, pv))
    ordered.sort(key=lambda t: (t[0], t[1]))

    for _, _, _, cx, cy, pv in ordered:
        unlocked = bool(pv.get("unlocked"))
        status = pv.get("status", "locked")
        _draw_iso_tile(draw, cx, cy, half_w, half_h, soil_level, unlocked)

        # 左上角地块编号圆章
        num_x, num_y = cx - half_w * 0.56, cy - half_h * 0.28
        num_bg = (255, 244, 204, 235) if unlocked else (216, 238, 198, 220)
        num_fg = (92, 58, 22, 255) if unlocked else (58, 96, 46, 255)
        draw.ellipse((num_x - 13, num_y - 13, num_x + 13, num_y + 13), fill=num_bg, outline=(110, 76, 38, 230), width=2)
        draw.text((num_x, num_y), str(pv["plot_index"]), fill=num_fg, font=font_tiny, anchor="mm")

        if not unlocked:
            if pv.get("is_next_unlock"):
                # 下一块可开垦木牌
                draw.line([(cx, cy + 6), (cx, cy - 18)], fill=(122, 82, 42, 255), width=4)
                draw.rounded_rectangle(
                    (cx - 34, cy - 36, cx + 34, cy - 12),
                    radius=8,
                    fill=(248, 224, 168, 245),
                    outline=(132, 84, 36, 255),
                    width=2,
                )
                draw.text((cx, cy - 24), "可开垦", fill=(98, 56, 20, 255), font=font_tiny, anchor="mm")
            continue

        if status == "empty":
            draw.text((cx, cy + 4), "空闲", fill=(255, 245, 225, 210), font=font_tiny, anchor="mm")
            continue

        # 绘制作物精灵
        _draw_herb_sprite(
            draw,
            cx,
            cy,
            str(pv.get("seed_id", "qingling")),
            status,
            int(pv.get("stage", 0)),
        )

        # 虫害与浇水标志
        pests = int(pv.get("pests", 0))
        if pests > 0:
            _draw_pests(draw, cx, cy, pests)
        if status == "growing" and int(pv.get("water_count", 0)) > 0:
            _draw_water_drop(draw, cx - 42, cy - 22)

        # 成熟角标 / 枯萎角标
        if status == "mature":
            badge_text = f"可收·{pv.get('expected_yield', 1)}株"
            draw.rounded_rectangle(
                (cx - 42, cy - 58, cx + 42, cy - 35),
                radius=11,
                fill=(255, 202, 40, 248),
                outline=(158, 92, 12, 255),
                width=2,
            )
            draw.text((cx, cy - 46), badge_text, fill=(92, 44, 6, 255), font=font_tiny, anchor="mm")
        elif status == "withered":
            draw.rounded_rectangle(
                (cx - 32, cy - 48, cx + 32, cy - 26),
                radius=10,
                fill=(124, 102, 82, 235),
                outline=(225, 208, 186, 235),
                width=1,
            )
            draw.text((cx, cy - 37), "待铲除", fill=(255, 244, 230, 255), font=font_tiny, anchor="mm")

        # 底部作物名称与进度条胶囊
        herb_name = str(pv.get("herb_name", "灵草"))
        if status == "growing":
            label = f"{herb_name} {_short_time(pv.get('remaining_seconds', 0))}"
        elif status == "mature":
            stolen = int(pv.get("stolen_count", 0))
            label = f"{herb_name}" + (f" (被偷{stolen})" if stolen else "")
        else:
            label = f"{herb_name}·枯萎"

        pill_w = max(92, min(148, len(label) * 12 + 20))
        px0, py0, px1, py1 = cx - pill_w / 2, cy + 16, cx + pill_w / 2, cy + 40
        draw.rounded_rectangle((px0, py0, px1, py1), radius=10, fill=(28, 38, 46, 200), outline=(255, 255, 255, 80))
        draw.text((cx, (py0 + py1) / 2), label, fill=(255, 255, 255, 255), font=font_tiny, anchor="mm")

        if status == "growing":
            prog = max(0.05, min(1.0, float(pv.get("progress", 0.1))))
            bar_x0, bar_x1 = px0 + 8, px1 - 8
            bar_y0, bar_y1 = py1 + 2, py1 + 7
            draw.rounded_rectangle((bar_x0, bar_y0, bar_x1, bar_y1), radius=3, fill=(24, 34, 42, 180))
            fill_x1 = bar_x0 + (bar_x1 - bar_x0) * prog
            draw.rounded_rectangle((bar_x0, bar_y0, fill_x1, bar_y1), radius=3, fill=(96, 224, 126, 255))

        if pests > 0:
            # 醒目虫害小红标
            draw.rounded_rectangle(
                (cx + 34, cy - 38, cx + 72, cy - 18),
                radius=9,
                fill=(218, 52, 66, 245),
                outline=(255, 232, 232, 240),
                width=1,
            )
            draw.text((cx + 53, cy - 28), f"虫×{pests}", fill=(255, 255, 255, 255), font=font_tiny, anchor="mm")

    # 2. 左上角古风修士信息玉牌
    card_x0, card_y0, card_x1, card_y1 = 22, 18, 384, 134
    draw.rounded_rectangle(
        (card_x0 + 3, card_y0 + 4, card_x1 + 3, card_y1 + 4),
        radius=18,
        fill=(32, 46, 36, 85),
    )
    draw.rounded_rectangle(
        (card_x0, card_y0, card_x1, card_y1),
        radius=18,
        fill=(252, 248, 236, 238),
        outline=(152, 108, 58, 255),
        width=3,
    )
    mini_logo = _load_mini_logo(68)
    if mini_logo is not None:
        overlay.paste(mini_logo, (card_x0 + 16, card_y0 + 24), mini_logo)

    info_x = card_x0 + 98
    max_info_w = card_x1 - info_x - 14
    uname = str(snapshot.get("user_name", "修士"))
    title_str = _truncate_text(draw, f"{uname}的药园", font_name, max_info_w)
    lv_name = str(snapshot.get("level_name", "炼气一层"))
    draw.text((info_x, card_y0 + 20), title_str, fill=(54, 38, 22, 255), font=font_name)

    # 境界与灵土胶囊
    soil_name = str(snapshot.get("soil_name", "凡土"))
    soil_lv = int(snapshot.get("soil_level", 1))
    draw.rounded_rectangle(
        (info_x, card_y0 + 52, info_x + 110, card_y0 + 76),
        radius=10,
        fill=(60, 150, 202, 230),
    )
    draw.text((info_x + 55, card_y0 + 64), lv_name, fill=(255, 255, 255, 255), font=font_tiny, anchor="mm")

    soil_badge_c = SOIL_THEMES.get(soil_lv, SOIL_THEMES[1])[0]
    draw.rounded_rectangle(
        (info_x + 118, card_y0 + 52, info_x + 258, card_y0 + 76),
        radius=10,
        fill=soil_badge_c + (235,),
    )
    draw.text(
        (info_x + 188, card_y0 + 64),
        f"{soil_name} · 地块 {snapshot.get('unlocked_plots', 2)}/{snapshot.get('max_plots', 9)}",
        fill=(255, 255, 255, 255),
        font=font_tiny,
        anchor="mm",
    )

    # 灵石与偷菜战绩（大额数字自动紧凑显示防溢出）
    gold_txt = _truncate_text(
        draw,
        f"灵石 {_compact_num(int(snapshot.get('gold', 0)))}  偷菜 {snapshot.get('steal_success_count', 0)}  浇水 {snapshot.get('water_help_count', 0)}",
        font_small,
        max_info_w,
    )
    draw.text((info_x, card_y0 + 86), gold_txt, fill=(102, 74, 42, 255), font=font_small)

    # 3. 底部居中状态与快捷指令横幅
    bar_w = 820
    bx0 = (width - bar_w) // 2
    by0 = height - 52
    draw.rounded_rectangle(
        (bx0, by0, bx0 + bar_w, height - 14),
        radius=16,
        fill=(26, 38, 46, 205),
        outline=(255, 255, 255, 90),
        width=1,
    )
    status_line = (
        f"成熟 {snapshot.get('mature_count', 0)}  |  生长 {snapshot.get('growing_count', 0)}  |  "
        f"枯萎 {snapshot.get('withered_count', 0)}  |  虫害 {snapshot.get('pest_total', 0)}     "
        f"指令：修仙种植 · 修仙收获 · 修仙除虫 · 修仙铲除 · 修仙浇水 · 修仙偷菜"
    )
    draw.text((width // 2, (by0 + height - 14) // 2), status_line, fill=(246, 250, 255, 255), font=font_badge, anchor="mm")

    out = Image.alpha_composite(img, overlay).convert("RGB")
    return out


def render_farm_image_bytes(snapshot: Dict[str, Any]) -> bytes:
    img = render_farm_image(snapshot)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()
