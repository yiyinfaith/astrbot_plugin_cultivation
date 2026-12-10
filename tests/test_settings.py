"""配置项回归测试：schema 与 SETTINGS_SPEC 一致、配置真实生效、数据库清理。"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from astrbot_stub import FakeEvent, load_plugin, run_cmd

PLUGIN_ROOT = Path(__file__).resolve().parents[1]


class SchemaSpecTests(unittest.TestCase):
    def test_every_setting_is_in_schema_with_same_default(self):
        from astrbot_plugin_cultivation.core.game_settings import SETTINGS_SPEC, GameSettings

        schema = json.loads((PLUGIN_ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        types = {"int": "int", "float": "float", "bool": "bool", "string": "string"}
        for p in SETTINGS_SPEC:
            item = schema[p.group]["items"][p.key]
            self.assertEqual(item["type"], types[p.kind], p.key)
            self.assertEqual(item["default"], p.default, p.key)
        gs = GameSettings()
        for p in SETTINGS_SPEC:
            self.assertEqual(getattr(gs, p.attr), p.default, p.attr)

    def test_out_of_range_values_are_clamped_and_pairs_fixed(self):
        from astrbot_plugin_cultivation.core.game_settings import GameSettings

        gs = GameSettings.from_config(
            {
                "shop": {"sell_ratio": 3, "discount_min": 1.5, "discount_max": 0.9},
                "social": {"dual_daily_limit": -5},
                "pill": {"dose_decay": "abc"},
            }
        )
        self.assertLessEqual(gs.shop_sell_ratio, 0.5)
        self.assertLessEqual(gs.shop_discount_min, gs.shop_discount_max)
        self.assertEqual(gs.dual_daily_limit, 0)
        self.assertEqual(gs.dose_decay_values, (1.0, 0.8, 0.6, 0.4, 0.2))


class ConfigEffectTests(unittest.IsolatedAsyncioTestCase):
    async def _load(self, config):
        self._tmp = tempfile.TemporaryDirectory()
        self.plugin, _ = await load_plugin(Path(self._tmp.name), config=config)

    async def asyncTearDown(self):
        await self.plugin.terminate()
        self._tmp.cleanup()

    async def _new(self, uid, name):
        await run_cmd(self.plugin.cmd_register(FakeEvent(uid, "修仙注册", name)))
        return await self.plugin.db.get_player(uid)

    async def test_dual_limit_zero_disables_and_custom_limit(self):
        await self._load({"social": {"dual_daily_limit": 0}})
        await self._new("a1", "甲")
        await self._new("a2", "乙")
        r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("a1", "修仙双修", at_ids=["a2"])))
        self.assertIn("未开放", r[0])

    async def test_dual_three_per_day_without_cooldown(self):
        await self._load({"social": {"dual_daily_limit": 3, "dual_reward_minutes": 60}})
        await self._new("b1", "甲")
        await self._new("b2", "乙")
        for i in range(3):
            r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("b1", "修仙双修", at_ids=["b2"])))
            self.assertIn("发出双修邀请", r[0])
            r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("b2", "修仙双修 接受")))
            self.assertIn("双修圆满", r[0])
            self.assertIn(f"{i + 1}/3", r[0])
        r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("b1", "修仙双修", at_ids=["b2"])))
        self.assertIn("今日已双修 3 次", r[0])

    async def test_qi_deviation_loss_is_configurable(self):
        await self._load({"cultivation": {"qi_deviation_chance": 1.0, "qi_deviation_loss": 0.25}})
        await self._new("c1", "甲")
        await run_cmd(self.plugin.cmd_start_cultivation(FakeEvent("c1", "修仙闭关")))
        p = await self.plugin.db.get_player("c1")
        p.cultivation_start_time = int(time.time()) - 3600
        await self.plugin.db.update_player(p)
        before = p.experience
        with patch("random.random", return_value=0.0):
            r = await run_cmd(self.plugin.cmd_end_cultivation(FakeEvent("c1", "修仙出关")))
        self.assertIn("走火入魔", r[0])
        self.assertIn("25%", r[0])
        gained = (await self.plugin.db.get_player("c1")).experience - before
        self.assertGreater(gained, 0)

    async def test_sell_price_never_exceeds_cheapest_shop_price(self):
        await self._load({"shop": {"sell_ratio": 0.5, "sell_min_price": 100000, "discount_min": 0.6}})
        cm = self.plugin.config_manager
        st = self.plugin.settings
        for name, info in list(cm._items_by_name.items()) + list(cm._weapons_by_name.items()):
            ref = int(info.get("price", 0) or 0)
            if ref <= 0 or info.get("type") in ("灵草", "种子"):  # 灵草全价回收且商店不卖，种子另算
                continue
            price = self.plugin.inventory_h._sell_unit_price(name)
            self.assertLess(price, max(10, int(ref * st.shop_discount_min)), name)

    async def test_max_techniques_and_craft_batch(self):
        await self._load({"cultivation": {"max_techniques": 1}, "pill": {"craft_max_batch": 3}})
        await self._new("d1", "甲")
        r = await run_cmd(self.plugin.cmd_status(FakeEvent("d1", "修仙状态")))
        self.assertIn("辅修功法（0/1）", r[0])
        r = await run_cmd(self.plugin.cmd_craft(FakeEvent("d1", "修仙炼丹 聚气丹 4")))
        self.assertIn("1~3", r[0])

    async def test_prune_old_daily_records(self):
        await self._load({})
        db = self.plugin.db
        await self._new("e1", "甲")
        await db.increment_daily_counter("e1", "gift_send", "2000-01-01")
        await db._write("UPDATE system_config SET updated_at = 0 WHERE key LIKE 'daily:%'")
        await db.increment_farm_daily("e1", "2000-01-01", water_delta=1)
        await db.increment_daily_counter("e1", "gift_send", "today-key")
        await db.prune_old_records(force=True)
        self.assertEqual(await db.get_daily_counter("e1", "gift_send", "2000-01-01"), 0)
        self.assertEqual(await db.get_daily_counter("e1", "gift_send", "today-key"), 1)
        self.assertEqual(await db.get_farm_daily("e1", "2000-01-01"), (0, 0))


if __name__ == "__main__":
    unittest.main()
