"""指令表面规范、前后端静态绑定一致性与 WebUI 管理接口全量回归测试。"""

from __future__ import annotations

import ast
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from astrbot_stub import install_astrbot_stub, load_plugin

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN_ROOT.parent))
install_astrbot_stub(Path(tempfile.gettempdir()) / "astrbot_cultivation_static_test")
from astrbot_plugin_cultivation.core.game_settings import GameSettings


class CommandAndPanelStaticTests(unittest.TestCase):
    def test_commands_all_have_description(self):
        """全局帮助图的小字取自指令函数的 docstring，缺失就只剩指令名。"""
        src = (PLUGIN_ROOT / "main.py").read_text(encoding="utf-8")
        names = re.findall(r'@filter\.command\("([^"]+)"', src)
        documented = re.findall(
            r'@filter\.command\("([^"]+)"[^\n]*\n    async def [^\n]*\n        """[^"\n]+"""', src
        )
        self.assertEqual(names, documented)

    def test_commands_all_prefixed_and_clean(self):
        src = (PLUGIN_ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*@register\b", src, re.M), "禁止使用已废弃的 @register 装饰器")
        self.assertNotIn("filter.regex", src, "禁止使用 filter.regex")
        self.assertNotIn("PermissionType", src, "管理功能应收口到 WebUI，不设聊天管理员指令")

        cmd_names = re.findall(r'@filter\.command\("([^"]+)"', src)
        self.assertGreaterEqual(len(cmd_names), 30)
        self.assertEqual(len(cmd_names), len(set(cmd_names)), "存在重复注册的主指令")
        for name in cmd_names:
            self.assertTrue(name.startswith("修仙"), f"指令 {name} 必须以「修仙」开头")

        self.assertIn('alias={"修仙菜单", "修仙指令"}', src)
        # 确认赠礼接收/拒绝指令已删除，新增灵田指令存在
        self.assertNotIn("修仙接收", cmd_names)
        self.assertNotIn("修仙拒绝", cmd_names)
        for must_have in (
            "修仙除虫",
            "修仙锁定",
            "修仙解锁",
            "修仙商店",
            "修仙背包",
            "修仙使用",
            "修仙赠送",
            "修仙出售",
        ):
            self.assertIn(must_have, cmd_names)
        for removed in ("修仙重开", "修仙丹阁", "修仙器阁", "修仙百宝阁", "修仙储物戒", "修仙搜物",
                        "修仙丹药信息", "修仙锁草", "修仙解草", "修仙切磋", "修仙丹药", "修仙服丹",
                        "修仙装备", "修仙装备栏", "修仙换戒", "修仙服用灵草", "修仙买种子", "修仙出售灵草",
                        "修仙历练状态", "修仙历练结算", "修仙取消历练", "修仙赠予", "修仙接受双修", "修仙拒绝双修",
                        "修仙铲除", "修仙丢弃", "修仙开垦灵田", "修仙改良灵土", "修仙种子", "修仙突破信息", "修仙灵草"):
            self.assertNotIn(removed, cmd_names)
        # 确认已删子系统未残留指令
        forbidden = ["宗门", "世界Boss", "Boss", "传承", "悬赏", "银行", "贷款", "灵眼", "洞天", "探索秘境"]
        for word in forbidden:
            for name in cmd_names:
                self.assertNotIn(word, name, f"待删系统关键词 {word} 不应出现在指令 {name} 中")

    def test_frontend_endpoints_and_i18n_match_backend(self):
        app_js = (PLUGIN_ROOT / "views" / "dashboard" / "app.js").read_text(encoding="utf-8")
        self.assertIn("AstrBotPluginView", app_js)
        self.assertNotIn("fetch(", app_js, "前端禁止直接调用 fetch，必须走 AstrBotPluginView bridge")

        # 验证每个前端调用的 get/post 端点都在后端 routes() 中声明
        api_src = (PLUGIN_ROOT / "webui" / "admin_api.py").read_text(encoding="utf-8")
        backend_routes = set(re.findall(r'\("([a-z0-9/_-]+)",\s*"(?:GET|POST)"', api_src))
        frontend_calls = set(re.findall(r"(?<!\.)\b(?:get|post)\('([a-z0-9/_-]+)'", app_js))
        self.assertTrue(frontend_calls, "未在 app.js 中检测到接口调用")
        missing = frontend_calls - backend_routes
        self.assertFalse(missing, f"前端调用了后端未注册的接口: {missing}")

        # 验证 i18n 与 metadata.yaml 声明一致
        zh_i18n = json.loads(
            (PLUGIN_ROOT / ".astrbot-plugin" / "i18n" / "zh-CN.json").read_text(encoding="utf-8")
        )
        self.assertIn("views", zh_i18n)
        self.assertIn("dashboard", zh_i18n["views"])

        meta_text = (PLUGIN_ROOT / "metadata.yaml").read_text(encoding="utf-8")
        self.assertIn("name: dashboard", meta_text)
        self.assertIn("target: plugin_page", meta_text)
        self.assertIn("category: game", meta_text)
        self.assertIn("display_name: 修仙世界", meta_text)

    def test_conf_schema_matches_game_settings(self):
        schema = json.loads((PLUGIN_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("access", schema, "访问控制板块应已移除")
        defaults = {
            sec: {k: v["default"] for k, v in obj["items"].items()}
            for sec, obj in schema.items()
        }
        gs = GameSettings.from_config(defaults)
        self.assertEqual(gs.initial_gold, defaults["cultivation"]["initial_gold"])
        self.assertEqual(gs.shop_refresh_hours, defaults["shop"]["refresh_hours"])
        self.assertEqual(gs.farm_daily_steal_limit, defaults["farm"]["daily_steal_limit"])
        # 错值回退不崩溃
        bad = GameSettings.from_config({"cultivation": {"initial_gold": "invalid"}, "farm": {"steal_fail_rate": "bad"}})
        self.assertEqual(bad.initial_gold, 500)
        self.assertAlmostEqual(bad.farm_steal_fail_rate, 0.25)

    def test_no_yield_inside_db_transaction_and_unique_pill_names(self):
        # 静态 AST 审计：handlers 中严禁在 async with ...transaction() 块内执行 yield
        for py in (PLUGIN_ROOT / "handlers").glob("*.py"):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.AsyncWith):
                    is_tx = any(
                        isinstance(item.context_expr, ast.Call)
                        and isinstance(item.context_expr.func, ast.Attribute)
                        and item.context_expr.func.attr == "transaction"
                        for item in node.items
                    )
                    if is_tx:
                        for sub in ast.walk(node):
                            self.assertNotIsInstance(
                                sub,
                                ast.Yield,
                                f"{py.name}:{getattr(sub, 'lineno', '?')} 禁止在 db.transaction() 块内 yield",
                            )

        # 静态配置审计：utility_pills.json 中不得存在同名丹药导致索引覆盖
        upills = json.loads((PLUGIN_ROOT / "config" / "utility_pills.json").read_text(encoding="utf-8"))
        names = [p["name"] for p in upills]
        self.assertEqual(len(names), len(set(names)), "utility_pills.json 存在重名丹药")


class AdminApiIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.plugin, self.ctx = await load_plugin(Path(self._tmp.name))
        self.api = self.plugin.admin_api

    async def asyncTearDown(self):
        await self.plugin.terminate()
        self._tmp.cleanup()

    async def test_web_routes_prefix_and_reload_isolation(self):
        # 模拟其他插件已注册路由，验证热重载只清理本插件前缀
        self.ctx.registered_web_apis.append(("/other_plugin/ping", lambda: None, ["GET"], "other"))
        self.plugin._register_web_apis()
        routes = [r[0] for r in self.ctx.registered_web_apis]
        self.assertIn("/other_plugin/ping", routes)
        mine = [r for r in routes if r.startswith(f"/{self.plugin.plugin_id}/")]
        self.assertEqual(len(mine), len(self.api.routes()))
        self.assertEqual(len(mine), len(set(mine)))

    async def test_all_admin_endpoints_end_to_end(self):
        # 新建修士
        r = await self.api.call(
            self.api.player_create,
            body={"user_id": "a1", "user_name": "测试大能", "cultivation_type": "灵修", "gold": 2000},
        )
        self.assertEqual(r["user_id"], "a1")

        # 全部 GET 接口均应正常返回且可 JSON 序列化
        for fn, q in [
            (self.api.meta, {}),
            (self.api.overview, {}),
            (self.api.players_list, {"search": "大能"}),
            (self.api.player_detail, {"user_id": "a1"}),
            (self.api.player_inventory, {"user_id": "a1"}),
            (self.api.shop_list, {}),
            (self.api.farm_overview, {}),
            (self.api.farm_detail, {"user_id": "a1"}),
            (self.api.adventure_overview, {}),
            (self.api.catalog, {"tab": "pills", "search": "筑基"}),
            (self.api.catalog, {"tab": "herbs"}),
            (self.api.catalog, {"tab": "recipes"}),
            (self.api.rankings, {"kind": "境界"}),
            (self.api.rankings, {"kind": "偷菜"}),
        ]:
            payload = await self.api.call(fn, query=q)
            json.dumps(payload, ensure_ascii=False)

        # 编辑、调资源、发放与移除背包
        await self.api.call(self.api.player_update, body={"user_id": "a1", "level_index": 5})
        adj = await self.api.call(self.api.player_adjust, body={"user_id": "a1", "gold_delta": 888, "exp_delta": 500})
        self.assertEqual(adj["gold"], 2888)
        await self.api.call(self.api.player_inventory_add, body={"user_id": "a1", "item_name": "筑基丹", "count": 2})
        await self.api.call(self.api.player_inventory_remove, body={"user_id": "a1", "item_name": "筑基丹", "bucket": "pill", "count": 1})

        # 商店刷新与改价
        await self.api.call(self.api.shop_refresh, body={"shop_id": "pill_pavilion"})
        await self.api.call(
            self.api.shop_item_update,
            body={"shop_id": "pill_pavilion", "name": "炼气丹", "price": 66, "stock": 9},
        )

        # 随身药园调整与催熟
        await self.plugin.farm_mgr.plant_seed("a1", "青灵草种", 1)
        await self.api.call(
            self.api.farm_update,
            body={"user_id": "a1", "unlocked_plots": 6, "soil_level": 3, "mature_now": True},
        )
        fd = await self.api.call(self.api.farm_detail, query={"user_id": "a1"})
        self.assertEqual(fd["profile"]["unlocked_plots"], 6)
        self.assertTrue(fd["plots"][0]["is_mature"])

        # 全服操作与维护
        bc = await self.api.call(self.api.broadcast_currency, body={"gold_delta": 100})
        self.assertEqual(bc["affected"], 1)
        bi = await self.api.call(self.api.broadcast_item, body={"item_name": "青灵草种", "count": 3})
        self.assertEqual(bi["affected"], 1)
        await self.api.call(self.api.maintenance_cleanup)

        # 校验管理接口防大整数溢出、字符串布尔解析、重名拦截与假商品拦截
        from astrbot_plugin_cultivation.webui import ApiError

        with self.assertRaises(ApiError):
            await self.api.call(self.api.player_create, body={"user_id": "a2", "user_name": "测试大能"})
        with self.assertRaises(ApiError):
            await self.api.call(self.api.player_adjust, body={"user_id": "a1", "gold_delta": 10**20})
        with self.assertRaises(ApiError):
            await self.api.call(
                self.api.shop_item_update,
                body={"shop_id": "pill_pavilion", "name": "不存在的假道具", "price": 100, "stock": 1},
            )
        await self.api.call(
            self.api.player_update,
            body={"user_id": "a1", "has_resurrection_pill": "false"},
        )
        self.assertFalse((await self.plugin.db.get_player("a1")).has_resurrection_pill)

        # 级联删除修士
        await self.api.call(self.api.player_delete, body={"user_id": "a1"})
        self.assertIsNone(await self.plugin.db.get_player("a1"))
