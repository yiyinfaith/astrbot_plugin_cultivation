"""修仙世界插件的 AstrBot v4.30 内嵌管理面板后端接口。"""

from __future__ import annotations

import dataclasses
import inspect
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, List, Optional

from astrbot.api import logger

from ..core.cultivation_manager import ROOT_SPEED_MAP
from ..core.shop_manager import PAVILIONS
from ..models import UserStatus


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def to_jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {k: to_jsonable(v) for k, v in dataclasses.asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


MAX_SAFE_INT = 10 ** 14


def _int(
    value: Any,
    label: str,
    *,
    default: Any = ...,
    minimum: Optional[int] = None,
    maximum: Optional[int] = MAX_SAFE_INT,
) -> int:
    if _blank(value):
        if default is not ...:
            return default
        raise ApiError(f"请填写{label}")
    if isinstance(value, bool):
        raise ApiError(f"{label}必须是整数")
    try:
        num = Decimal(str(value))
        if not num.is_finite() or num != num.to_integral_value():
            raise ValueError
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ApiError(f"{label}必须是整数") from exc
    iv = int(num)
    if minimum is not None and iv < minimum:
        raise ApiError(f"{label}不能小于 {minimum}")
    if maximum is not None and iv > maximum:
        raise ApiError(f"{label}不能大于 {maximum}")
    if iv < -MAX_SAFE_INT or iv > MAX_SAFE_INT:
        raise ApiError(f"{label}超出安全整数范围")
    return iv


def _bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes")
    return bool(value)


def _text(value: Any, label: str = "", *, required: bool = False, max_len: int = 200) -> str:
    txt = "" if value is None else str(value).strip()
    if not txt and required:
        raise ApiError(f"请填写{label}")
    if len(txt) > max_len:
        raise ApiError(f"{label}不能超过 {max_len} 个字符")
    return txt


@asynccontextmanager
async def _noop_async_ctx():
    yield


class CultivationAdminAPI:
    def __init__(self, plugin: Any):
        self.plugin = plugin

    @property
    def p(self):
        return self.plugin

    def routes(self) -> List[tuple]:
        return [
            ("meta", "GET", self.meta, "面板元数据"),
            ("overview", "GET", self.overview, "系统总览"),
            ("players", "GET", self.players_list, "修士列表"),
            ("players/detail", "GET", self.player_detail, "修士详情"),
            ("players/create", "POST", self.player_create, "新建修士"),
            ("players/update", "POST", self.player_update, "编辑修士"),
            ("players/adjust", "POST", self.player_adjust, "调整灵石与修为"),
            ("players/delete", "POST", self.player_delete, "删除修士"),
            ("players/inventory", "GET", self.player_inventory, "修士背包与丹药"),
            ("players/inventory/add", "POST", self.player_inventory_add, "发放物品或丹药"),
            ("players/inventory/remove", "POST", self.player_inventory_remove, "移除物品或丹药"),
            ("shop", "GET", self.shop_list, "三阁商店状态"),
            ("shop/refresh", "POST", self.shop_refresh, "强制刷新商店"),
            ("shop/item/update", "POST", self.shop_item_update, "编辑货架商品"),
            ("farm", "GET", self.farm_overview, "灵田总览与配置"),
            ("farm/detail", "GET", self.farm_detail, "修士药园地块明细"),
            ("farm/update", "POST", self.farm_update, "调整修士药园"),
            ("adventure", "GET", self.adventure_overview, "历练地图与在途修士"),
            ("adventure/cancel", "POST", self.adventure_cancel, "强制解除历练状态"),
            ("catalog", "GET", self.catalog, "静态图鉴库"),
            ("rankings", "GET", self.rankings, "榜单查询"),
            ("broadcast/currency", "POST", self.broadcast_currency, "全服发放或扣除资源"),
            ("broadcast/item", "POST", self.broadcast_item, "全服发放物品或丹药"),
            ("maintenance/cleanup", "POST", self.maintenance_cleanup, "清理过期请求"),
        ]

    def register(self, context: Any, plugin_name: str) -> None:
        for endpoint, method, fn, desc in self.routes():
            context.register_web_api(
                f"/{plugin_name}/{endpoint}",
                self._wrap(fn, method),
                [method],
                f"修仙管理：{desc}",
            )

    def _wrap(self, fn: Callable, method: str) -> Callable:
        async def handler(**_path_params):
            from astrbot.api.web import error_response, json_response, request

            query = {key: value for key, value in request.query.items()}
            body = await request.json(default={}) if method == "POST" else {}
            if not isinstance(body, dict):
                return error_response("请求体必须是 JSON 对象")
            try:
                if self.p.db.conn is None:
                    await self.p.db.connect()
                ctx = self.p.db.transaction() if method == "POST" else _noop_async_ctx()
                async with ctx:
                    result = await self.call(fn, query, body)
            except ApiError as exc:
                return error_response(str(exc), status_code=exc.status)
            except Exception as exc:  # pragma: no cover
                logger.error(f"[修仙管理] 接口 {fn.__name__} 异常: {exc}", exc_info=True)
                return error_response(f"服务器内部错误：{exc}", status_code=500)
            return json_response(result)

        handler.__name__ = f"cultivation_admin_{fn.__name__}"
        return handler

    async def call(
        self, fn: Callable, query: Optional[dict] = None, body: Optional[dict] = None
    ) -> Any:
        result = fn(query or {}, body or {})
        if inspect.isawaitable(result):
            result = await result
        return to_jsonable(result)

    # ==================== Meta & Overview ====================

    async def meta(self, _query: dict, _body: dict) -> dict:
        cm = self.p.config_manager
        return {
            "plugin_id": self.p.plugin_id,
            "version": self.p.version,
            "cultivation_types": ["灵修", "体修"],
            "spirit_roots": list(ROOT_SPEED_MAP.keys()),
            "levels_spirit": [
                {"index": i, "name": lv["level_name"], "exp_needed": lv.get("exp_needed", 0)}
                for i, lv in enumerate(cm.level_config)
            ],
            "levels_body": [
                {"index": i, "name": lv["level_name"], "exp_needed": lv.get("exp_needed", 0)}
                for i, lv in enumerate(cm.body_level_config)
            ],
            "pavilions": PAVILIONS,
            "soil_levels": cm.farm_config.get("soil_levels", []),
            "max_plots": self.p.farm_mgr.max_plots,
            "settings": self.p.settings.to_summary_dict(),
        }

    async def overview(self, _query: dict, _body: dict) -> dict:
        players = await self.p.db.get_all_players()
        farms = await self.p.db.get_all_farm_summaries()
        active_advs = await self.p.db.list_active_adventures()

        cultivating = sum(1 for p in players if p.state == "闭关中")
        adventuring = len(active_advs)
        total_gold = sum(p.gold for p in players)
        total_plots = sum(int(f["unlocked_plots"]) for f in farms)
        planted_plots = sum(int(f["planted_count"]) for f in farms)
        mature_plots = sum(int(f["mature_count"]) for f in farms)
        total_steals = sum(int(f["steal_success_count"]) for f in farms)

        now = int(time.time())
        refresh_interval = self.p.settings.shop_refresh_hours * 3600
        shops = []
        async with self.p.db.transaction():
            for sid, label in PAVILIONS.items():
                ts, items = await self.p.shop_mgr.get_or_refresh_pavilion(sid)
                shops.append(
                    {
                        "shop_id": sid,
                        "name": label,
                        "item_count": len(items),
                        "total_stock": sum(int(x.get("stock", 0)) for x in items),
                        "next_refresh_in": max(0, ts + refresh_interval - now),
                    }
                )

        top_level = await self.p.ranking_mgr.get_ranking("境界", 5)
        top_steal = await self.p.ranking_mgr.get_ranking("偷菜", 5)

        return {
            "metrics": {
                "player_count": len(players),
                "cultivating_count": cultivating,
                "adventuring_count": adventuring,
                "total_gold": total_gold,
                "total_plots": total_plots,
                "planted_plots": planted_plots,
                "mature_plots": mature_plots,
                "total_steals": total_steals,
            },
            "shops": shops,
            "top_level": top_level,
            "top_steal": top_steal,
            "active_adventures": active_advs[:6],
        }

    # ==================== Players ====================

    async def players_list(self, query: dict, _body: dict) -> dict:
        page = _int(query.get("page"), "页码", default=1, minimum=1)
        page_size = _int(query.get("page_size"), "每页条数", default=15, minimum=1, maximum=100)
        search = _text(query.get("search"))
        ctype = _text(query.get("cultivation_type"))
        sort_by = _text(query.get("sort_by")) or "level"

        players, total = await self.p.db.list_players_paginated(
            page=page, page_size=page_size, search=search, cultivation_type=ctype, sort_by=sort_by
        )
        rows = []
        for pl in players:
            eq = self.p.equipment_mgr.get_equipped_items(pl)
            mults = self.p.pill_mgr.get_active_multipliers(pl)
            rows.append(
                {
                    "user_id": pl.user_id,
                    "user_name": pl.user_name,
                    "cultivation_type": pl.cultivation_type,
                    "level_index": pl.level_index,
                    "level_name": pl.get_level(self.p.config_manager),
                    "spiritual_root": pl.spiritual_root,
                    "experience": pl.experience,
                    "gold": pl.gold,
                    "state": pl.state,
                    "power": pl.get_combat_power(eq, mults),
                    "storage_ring": pl.storage_ring,
                    "lifespan": pl.lifespan,
                    "ascension": int(pl.ascension or 0),
                }
            )
        return {"items": rows, "total": total, "page": page, "page_size": page_size}

    async def player_detail(self, query: dict, _body: dict) -> dict:
        uid = _text(query.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        cd = await self.p.db.get_user_cd(uid)
        async with self.p.db.transaction():
            profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
        eq = self.p.equipment_mgr.get_equipped_items(pl)
        mults = self.p.pill_mgr.get_active_multipliers(pl)
        return {
            "player": dataclasses.asdict(pl),
            "level_name": pl.get_level(self.p.config_manager),
            "power": pl.get_combat_power(eq, mults),
            "total_attributes": pl.get_total_attributes(eq, mults),
            "cd": dataclasses.asdict(cd),
            "farm_profile": dataclasses.asdict(profile),
        }

    async def player_create(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True, max_len=64)
        if await self.p.db.get_player(uid):
            raise ApiError(f"用户 ID「{uid}」已存在")
        name = _text(body.get("user_name"), "道号", required=True, max_len=32)
        if await self.p.db.get_player_by_name(name):
            raise ApiError(f"道号「{name}」已被占用")
        ctype = _text(body.get("cultivation_type")) or "灵修"
        if ctype not in ("灵修", "体修"):
            raise ApiError("修炼路线仅支持 灵修 或 体修")

        pl = self.p.cultivation_mgr.create_new_player(uid, name, ctype)
        if not _blank(body.get("gold")):
            pl.gold = _int(body.get("gold"), "灵石", minimum=0)
        if not _blank(body.get("experience")):
            pl.experience = _int(body.get("experience"), "修为", minimum=0)
        if not _blank(body.get("level_index")):
            max_lv = len(self.p.config_manager.get_level_data(ctype)) - 1
            pl.level_index = _int(body.get("level_index"), "境界等级", minimum=0, maximum=max_lv)
        if not _blank(body.get("spiritual_root")):
            pl.spiritual_root = _text(body.get("spiritual_root"), "灵根", max_len=32)

        await self.p.db.create_player(pl, initial_plots=self.p.farm_mgr.initial_plots)
        return {"message": f"已创建修士【{pl.user_name}】", "user_id": pl.user_id}

    async def player_update(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)

        if "user_name" in body and not _blank(body["user_name"]):
            new_name = _text(body["user_name"], "道号", required=True, max_len=32)
            dup = await self.p.db.get_player_by_name(new_name)
            if dup and dup.user_id != uid:
                raise ApiError(f"道号「{new_name}」已被其他修士占用")
            pl.user_name = new_name
        if "cultivation_type" in body and body["cultivation_type"] in ("灵修", "体修"):
            pl.cultivation_type = body["cultivation_type"]
        if "spiritual_root" in body and not _blank(body["spiritual_root"]):
            pl.spiritual_root = _text(body["spiritual_root"], "灵根", max_len=32)
        if "level_index" in body:
            max_lv = len(self.p.config_manager.get_level_data(pl.cultivation_type)) - 1
            pl.level_index = _int(body["level_index"], "境界等级", minimum=0, maximum=max_lv)
        if "experience" in body:
            pl.experience = _int(body["experience"], "修为", minimum=0)
        if "gold" in body:
            pl.gold = _int(body["gold"], "灵石", minimum=0)
        if "lifespan" in body:
            pl.lifespan = _int(body["lifespan"], "寿元", minimum=0, maximum=999999)
        if "ascension" in body:
            pl.ascension = _int(body["ascension"], "飞升转数", minimum=0, maximum=99)
        if "level_up_rate" in body:
            pl.level_up_rate = _int(body["level_up_rate"], "破境保底", minimum=0, maximum=45)
        if "has_resurrection_pill" in body:
            pl.has_resurrection_pill = _bool(body["has_resurrection_pill"])
        if _bool(body.get("reset_state")):
            pl.state = "空闲"
            pl.cultivation_start_time = 0
            await self.p.db.clear_user_cd(uid)

        await self.p.db.update_player(pl)
        return {"message": f"已保存修士【{pl.user_name}】的数据"}

    async def player_adjust(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        gold_delta = _int(body.get("gold_delta"), "灵石变动", default=0)
        exp_delta = _int(body.get("exp_delta"), "修为变动", default=0)
        if gold_delta == 0 and exp_delta == 0:
            raise ApiError("灵石变动与修为变动不能同时为 0")
        pl.gold = max(0, pl.gold + gold_delta)
        pl.experience = max(0, pl.experience + exp_delta)
        await self.p.db.update_player(pl)
        return {
            "message": f"已调整【{pl.user_name}】资源：灵石 {pl.gold:,}、修为 {pl.experience:,}",
            "gold": pl.gold,
            "experience": pl.experience,
        }

    async def player_delete(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        deleted = await self.p.db.delete_player_cascade(uid)
        if not deleted:
            raise ApiError(f"修士 {uid} 不存在", 404)
        return {"message": f"已删除修士 {uid} 及关联药园、状态记录"}

    async def player_inventory(self, query: dict, _body: dict) -> dict:
        uid = _text(query.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        ring_items = [
            {
                "name": name,
                "count": cnt,
                "category": self.p.ring_mgr.classify_item(name),
            }
            for name, cnt in sorted(pl.get_storage_ring_items().items())
        ]
        pills = [
            {
                "name": name,
                "count": cnt,
                "rank": (self.p.config_manager.get_pill_by_name(name) or {}).get("rank", "凡品"),
            }
            for name, cnt in sorted(pl.get_pills_inventory().items())
        ]
        return {
            "user_id": pl.user_id,
            "user_name": pl.user_name,
            "storage_ring": pl.storage_ring,
            "capacity": self.p.ring_mgr.get_capacity(pl),
            "equipment": {
                "weapon": pl.weapon,
                "armor": pl.armor,
                "main_technique": pl.main_technique,
                "techniques": pl.get_techniques_list(),
            },
            "ring_items": ring_items,
            "pills": pills,
        }

    async def player_inventory_add(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        item_name = _text(body.get("item_name"), "物品名称", required=True, max_len=64)
        count = _int(body.get("count"), "数量", default=1, minimum=1, maximum=99999)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)

        if self.p.config_manager.is_pill(item_name):
            self.p.pill_mgr.add_pill(pl, item_name, count)
            dest = "丹药背包"
        else:
            self.p.ring_mgr.add_item(pl, item_name, count, force=True)
            dest = "储物戒"
        await self.p.db.update_player(pl)
        return {"message": f"已向【{pl.user_name}】的{dest}发放 {item_name} x{count}"}

    async def player_inventory_remove(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        item_name = _text(body.get("item_name"), "物品名称", required=True, max_len=64)
        count = _int(body.get("count"), "数量", default=1, minimum=1, maximum=99999)
        bucket = _text(body.get("bucket")) or ("pill" if self.p.config_manager.is_pill(item_name) else "ring")

        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        if bucket == "pill":
            ok, msg = self.p.pill_mgr.remove_pill(pl, item_name, count)
        else:
            ok, msg = self.p.ring_mgr.remove_item(pl, item_name, count)
        if not ok:
            raise ApiError(msg)
        await self.p.db.update_player(pl)
        return {"message": f"已移除【{pl.user_name}】的 {item_name} x{count}"}

    # ==================== Shop ====================

    async def shop_list(self, _query: dict, _body: dict) -> dict:
        now = int(time.time())
        interval = self.p.settings.shop_refresh_hours * 3600
        result = []
        async with self.p.db.transaction():
            for sid, label in PAVILIONS.items():
                ts, items = await self.p.shop_mgr.get_or_refresh_pavilion(sid)
                result.append(
                    {
                        "shop_id": sid,
                        "name": label,
                        "last_refresh_time": ts,
                        "next_refresh_in": max(0, ts + interval - now),
                        "items": items,
                    }
                )
        return {"pavilions": result}

    async def shop_refresh(self, _query: dict, body: dict) -> dict:
        shop_id = _text(body.get("shop_id"))
        if shop_id and shop_id != "all":
            if shop_id not in PAVILIONS:
                raise ApiError(f"未知商店：{shop_id}")
            _, items = await self.p.shop_mgr.get_or_refresh_pavilion(shop_id, force_refresh=True)
            return {"message": f"已立即刷新【{PAVILIONS[shop_id]}】（上架 {len(items)} 件商品）"}
        counts = await self.p.shop_mgr.refresh_all()
        total = sum(counts.values())
        return {"message": f"已立即刷新全部三阁，共上架 {total} 件商品", "counts": counts}

    async def shop_item_update(self, _query: dict, body: dict) -> dict:
        shop_id = _text(body.get("shop_id"), "商店 ID", required=True)
        if shop_id not in PAVILIONS:
            raise ApiError(f"未知商店：{shop_id}")
        item_name = _text(body.get("name"), "商品名称", required=True)
        action = _text(body.get("action")) or "update"

        ts, items = await self.p.shop_mgr.get_or_refresh_pavilion(shop_id)
        if action == "delete":
            new_items = [x for x in items if x.get("name") != item_name]
            if len(new_items) == len(items):
                raise ApiError(f"货架上未找到「{item_name}」", 404)
            await self.p.db.save_shop_data(shop_id, ts, new_items)
            return {"message": f"已从【{PAVILIONS[shop_id]}】下架「{item_name}」"}

        price = _int(body.get("price"), "售价", minimum=1)
        stock = _int(body.get("stock"), "库存", minimum=0, maximum=9999)
        updated = False
        for it in items:
            if it.get("name") == item_name:
                it["price"] = price
                it["stock"] = stock
                updated = True
                break
        if not updated:
            info = self.p.config_manager.get_item_by_name(item_name)
            if not info:
                raise ApiError(f"图鉴中不存在「{item_name}」，无法上架未定义的物品")
            items.append(
                {
                    "name": item_name,
                    "rank": info.get("rank", "凡品"),
                    "category": "丹药" if self.p.config_manager.is_pill(item_name) else info.get("type", "珍宝"),
                    "base_price": price,
                    "price": price,
                    "discount": 1.0,
                    "stock": stock,
                    "description": info.get("description", ""),
                }
            )
        await self.p.db.save_shop_data(shop_id, ts, items)
        return {"message": f"已更新【{PAVILIONS[shop_id]}】商品「{item_name}」（{price:,} 灵石 / 库存 {stock}）"}

    # ==================== Farm ====================

    async def farm_overview(self, _query: dict, _body: dict) -> dict:
        farms = await self.p.db.get_all_farm_summaries()
        soils = self.p.config_manager.farm_config.get("soil_levels", [])
        soil_map = {int(s["level"]): s["name"] for s in soils}
        for f in farms:
            f["soil_name"] = soil_map.get(int(f["soil_level"]), "凡土")
        return {
            "farms": farms,
            "seeds": self.p.config_manager.farm_config.get("seeds", []),
            "soil_levels": soils,
            "plot_unlocks": self.p.config_manager.farm_config.get("plot_unlocks", []),
        }

    async def farm_detail(self, query: dict, _body: dict) -> dict:
        uid = _text(query.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        async with self.p.db.transaction():
            profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
        plots = await self.p.db.get_farm_plots(uid)
        now = int(time.time())
        plot_rows = []
        for p in plots:
            seed = self.p.config_manager.get_seed_by_id(p.seed_id)
            plot_rows.append(
                {
                    "plot_index": p.plot_index,
                    "seed_id": p.seed_id,
                    "herb_name": seed["herb_name"] if seed else p.seed_id,
                    "plant_time": p.plant_time,
                    "mature_time": p.mature_time,
                    "remaining_seconds": max(0, p.mature_time - now),
                    "is_mature": bool(p.seed_id and not p.is_withered and now >= p.mature_time),
                    "is_withered": bool(p.is_withered),
                    "pests": self.p.farm_mgr.compute_pest_count(p, now),
                    "base_yield": p.base_yield,
                    "stolen_count": p.stolen_count,
                    "water_count": p.water_count,
                }
            )
        return {
            "user_id": pl.user_id,
            "user_name": pl.user_name,
            "profile": dataclasses.asdict(profile),
            "plots": plot_rows,
        }

    async def farm_update(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        pl = await self.p.db.get_player(uid)
        if not pl:
            raise ApiError(f"修士 {uid} 不存在", 404)
        profile = await self.p.db.get_or_create_farm_profile(uid, self.p.farm_mgr.initial_plots)
        if "unlocked_plots" in body:
            profile.unlocked_plots = _int(
                body["unlocked_plots"], "已开垦地块数", minimum=1, maximum=self.p.farm_mgr.max_plots
            )
            await self.p.db.delete_farm_plots_above(uid, profile.unlocked_plots)
        if "soil_level" in body:
            profile.soil_level = _int(body["soil_level"], "灵土等级", minimum=1, maximum=4)
        await self.p.db.update_farm_profile(profile)

        ripened = 0
        if _bool(body.get("mature_now")):
            now = int(time.time())
            plots = await self.p.db.get_farm_plots(uid)
            for plot in plots:
                if (
                    plot.plot_index <= profile.unlocked_plots
                    and plot.seed_id
                    and not plot.is_withered
                    and plot.mature_time > now
                ):
                    plot.mature_time = now - 1
                    await self.p.db.save_farm_plot(plot)
                    ripened += 1

        extra = f"，并催熟了 {ripened} 块灵草" if ripened else ""
        return {"message": f"已更新【{pl.user_name}】的随身药园{extra}"}

    # ==================== Adventure ====================

    async def adventure_overview(self, _query: dict, _body: dict) -> dict:
        mgr = self.p.adventure_mgr
        durations = mgr.durations
        maps_info = []
        for m in mgr.maps:
            matrix = {}
            for dk in ("short", "medium", "long"):
                d = durations[dk]
                enc, dan, nor = mgr.calc_probabilities(m, d)
                matrix[dk] = {
                    "minutes": max(1, int(round(d["minutes"] * self.p.settings.adventure_duration_scale))),
                    "encounter_rate": enc,
                    "danger_rate": dan,
                    "normal_rate": nor,
                }
            maps_info.append(
                {
                    "id": m["id"],
                    "key": m["key"],
                    "name": m["name"],
                    "danger_label": m["danger_label"],
                    "required_level": m["required_level"],
                    "required_level_name": self.p.config_manager.get_level_name(m["required_level"]),
                    "base_exp_per_min": m["base_exp_per_min"],
                    "base_gold_per_min": m["base_gold_per_min"],
                    "description": m["description"],
                    "probabilities": matrix,
                }
            )
        active = await self.p.db.list_active_adventures()
        now = int(time.time())
        for a in active:
            a["remaining_seconds"] = max(0, int(a["scheduled_time"]) - now)
        return {"maps": maps_info, "durations": durations, "active_adventures": active}

    async def adventure_cancel(self, _query: dict, body: dict) -> dict:
        uid = _text(body.get("user_id"), "用户 ID", required=True)
        ok, msg = await self.p.adventure_mgr.cancel_adventure(uid)
        if not ok:
            raise ApiError(msg)
        return {"message": msg}

    # ==================== Catalog & Rankings ====================

    async def catalog(self, query: dict, _body: dict) -> dict:
        tab = _text(query.get("tab")) or "pills"
        search = _text(query.get("search")).lower()
        cm = self.p.config_manager

        if tab == "pills":
            items = [
                {
                    "name": p["name"],
                    "rank": p.get("rank", "凡品"),
                    "subtype": p.get("subtype", p.get("pill_category", "")),
                    "price": int(p.get("price", 0)),
                    "description": p.get("description", ""),
                }
                for p in cm.get_all_pills()
            ]
        elif tab == "weapons":
            items = [
                {
                    "name": w["name"],
                    "rank": w.get("rank", "凡品"),
                    "category": w.get("category", ""),
                    "magic_damage": int(w.get("magic_damage", 0)),
                    "physical_damage": int(w.get("physical_damage", 0)),
                    "price": int(w.get("price", 0)),
                    "description": w.get("description", ""),
                }
                for w in cm.weapons_config
            ]
        elif tab == "herbs":
            items = []
            for s in cm.farm_config.get("seeds", []):
                items.append(
                    {
                        "name": s["herb_name"],
                        "seed_name": s["seed_name"],
                        "rare_herb_name": s.get("rare_herb_name", ""),
                        "rank": s.get("rank", "凡品"),
                        "seed_price": s["seed_price"],
                        "sell_price": s["sell_price"],
                        "eat_exp": s["eat_exp"],
                        "grow_minutes": s["grow_minutes"],
                    }
                )
        elif tab == "recipes":
            items = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "level_name": cm.get_level_name(int(r.get("level_required", 0))),
                    "success_rate": r["success_rate"],
                    "materials": " + ".join(f"{k}×{v}" for k, v in r.get("materials", {}).items()),
                }
                for r in cm.alchemy_recipes
            ]
        else:
            items = [
                {
                    "name": it["name"],
                    "type": it.get("type", "道具"),
                    "rank": it.get("rank", "凡品"),
                    "price": int(it.get("price", 0)),
                    "description": it.get("description", ""),
                }
                for it in cm.items_config.values()
                if it.get("type") != "丹药"
            ]

        if search:
            items = [
                x
                for x in items
                if any(search in str(v).lower() for v in x.values())
            ]
        return {"tab": tab, "total": len(items), "items": items[:200]}

    async def rankings(self, query: dict, _body: dict) -> dict:
        kind = _text(query.get("kind")) or "境界"
        limit = _int(query.get("limit"), "条数", default=20, minimum=1, maximum=100)
        rows = await self.p.ranking_mgr.get_ranking(kind, limit)
        return {"kind": kind, "items": rows}

    # ==================== Broadcast & Maintenance ====================

    async def broadcast_currency(self, _query: dict, body: dict) -> dict:
        gold_delta = _int(body.get("gold_delta"), "灵石变动", default=0)
        exp_delta = _int(body.get("exp_delta"), "修为变动", default=0)
        if gold_delta == 0 and exp_delta == 0:
            raise ApiError("请填写非零的灵石或修为变动值")
        players = await self.p.db.get_all_players()
        for pl in players:
            pl.gold = max(0, pl.gold + gold_delta)
            pl.experience = max(0, pl.experience + exp_delta)
            await self.p.db.update_player(pl)
        return {
            "affected": len(players),
            "message": f"已为全服 {len(players)} 名修士结算资源变动（灵石 {gold_delta:+,} / 修为 {exp_delta:+,}）",
        }

    async def broadcast_item(self, _query: dict, body: dict) -> dict:
        item_name = _text(body.get("item_name"), "物品名称", required=True, max_len=64)
        count = _int(body.get("count"), "数量", default=1, minimum=1, maximum=9999)
        players = await self.p.db.get_all_players()
        is_pill = self.p.config_manager.is_pill(item_name)
        for pl in players:
            if is_pill:
                self.p.pill_mgr.add_pill(pl, item_name, count)
            else:
                self.p.ring_mgr.add_item(pl, item_name, count, force=True)
            await self.p.db.update_player(pl)
        return {
            "affected": len(players),
            "message": f"已向全服 {len(players)} 名修士发放【{item_name}】x{count}",
        }

    async def maintenance_cleanup(self, _query: dict, _body: dict) -> dict:
        g_cnt, d_cnt = await self.p.db.cleanup_expired_requests()
        return {
            "gifts_cleaned": g_cnt,
            "dual_cleaned": d_cnt,
            "message": f"维护完成：已清理 {d_cnt} 条过期双修邀请",
        }
