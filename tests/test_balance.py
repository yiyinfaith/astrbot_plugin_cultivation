"""数值与机制回归测试：跌境扣属性、破境丹封顶、增益不叠加、服用上限、飞升、限购与社交保护。"""

from __future__ import annotations

import re
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from astrbot_stub import FakeEvent, load_plugin, run_cmd


class BalanceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.plugin, self.ctx = await load_plugin(
            Path(self._tmp.name),
            config={
                "cultivation": {"initial_gold": 5000, "base_exp_per_minute": 100},
                "adventure": {"duration_scale": 0.01, "cooldown_minutes": 0},
                "farm": {"daily_pest_reward_limit": 1, "steal_fail_rate": 0.0},
            },
        )
        self.cm = self.plugin.config_manager

    async def asyncTearDown(self):
        await self.plugin.terminate()
        self._tmp.cleanup()

    async def _new(self, uid: str, name: str = "测试修士", ctype: str = "灵修"):
        await run_cmd(self.plugin.cmd_register(FakeEvent(uid, f"修仙注册 {ctype}", name)))
        return await self.plugin.db.get_player(uid)

    async def test_fall_back_reverts_breakthrough_attributes(self):
        from astrbot_plugin_cultivation.core.breakthrough_manager import level_gains

        p = await self._new("f1")
        p.level_index = 10
        p.experience = 10**9
        p.max_spiritual_qi = p.spiritual_qi = 5000
        p.max_blood_qi = p.blood_qi = 3000
        before = {k: getattr(p, k) for k in ("magic_damage", "physical_damage", "mental_power", "max_spiritual_qi")}
        lost = level_gains(self.cm.get_level_data("灵修")[10], "灵修")
        # 第一次 random() 判定突破失败，第二次判定触发跌境
        with patch("random.random", side_effect=[0.999, 0.0]), patch("random.uniform", return_value=0.5):
            ok, msg, fell = self.plugin.breakthrough_mgr.attempt_breakthrough(p)
        self.assertTrue(ok)
        self.assertTrue(fell, msg)
        self.assertEqual(p.level_index, 9)
        self.assertEqual(p.magic_damage, max(1, before["magic_damage"] - lost["magic_damage"]))
        self.assertEqual(p.mental_power, max(1, before["mental_power"] - lost["mental_power"]))
        self.assertEqual(p.max_spiritual_qi, before["max_spiritual_qi"] - lost["max_spiritual_qi"])
        self.assertIn("道基受损", msg)

    async def test_breakthrough_pill_never_lowers_rate(self):
        p = await self._new("b1")
        levels = self.cm.get_level_data("灵修")
        # 取一颗封顶较低的破境丹，并用临时增益把不服丹成功率推到封顶之上
        target = min(self.cm.pills_config, key=lambda x: float(x.get("max_success_rate", 1.0)))
        tlv = int(target["target_level_index"])
        p.level_index = tlv - 1
        p.experience = int(levels[tlv]["exp_needed"]) + 1
        p.level_up_rate = 45
        self.plugin.pill_mgr._add_temp_effect(p, "测试气运", "breakthrough_bonus", 0.6, 60)
        info = self.plugin.breakthrough_mgr.get_breakthrough_info(p)
        self.assertGreater(info["total_rate"], float(target["max_success_rate"]))
        self.plugin.pill_mgr.add_pill(p, target["name"], 1)
        with patch("random.random", return_value=0.0):
            ok, msg, _ = self.plugin.breakthrough_mgr.attempt_breakthrough(p, target["name"])
        self.assertTrue(ok, msg)
        rate = float(re.search(r"本次成功率：([\d.]+)%", msg).group(1)) / 100
        self.assertGreaterEqual(rate + 1e-9, round(info["total_rate"], 3))

    async def test_pity_cap_shrinks_after_huashen(self):
        from astrbot_plugin_cultivation.core.breakthrough_manager import pity_cap

        self.assertEqual(pity_cap(10), 45)
        self.assertEqual(pity_cap(19), 45)
        self.assertLess(pity_cap(30), 45)
        self.assertGreaterEqual(pity_cap(35), 25)

    async def test_temp_buffs_refresh_and_take_strongest(self):
        p = await self._new("s1")
        p.level_index = 20
        pm = self.plugin.pill_mgr
        for name in ("修炼加速丹", "修炼加速丹", "灵气加速丹", "混元加速丹"):
            pm.add_pill(p, name, 1)
        pm.use_pill(p, "修炼加速丹", 1)
        pm.use_pill(p, "修炼加速丹", 1)
        self.assertEqual(len([e for e in p.get_active_pill_effects() if e["name"] == "修炼加速丹"]), 1)
        self.assertAlmostEqual(pm.get_active_multipliers(p)["exp"], 1.5)
        pm.use_pill(p, "灵气加速丹", 1)
        self.assertAlmostEqual(pm.get_active_multipliers(p)["exp"], 1.5)
        pm.use_pill(p, "混元加速丹", 1)
        self.assertAlmostEqual(pm.get_active_multipliers(p)["exp"], 2.0)
        # 所有修炼加速效果都必须限时
        for pill in self.cm.utility_pills_config:
            if pill.get("subtype") == "cultivation_boost":
                self.assertGreater(int(pill.get("duration_minutes", 0)), 0, pill["name"])
        # 闭关重叠倍率按分段取最强，不连乘
        now = int(time.time())
        mult = pm.get_cultivation_overlap_multiplier(p, now, now + 3600)
        self.assertLessEqual(mult, 2.0 + 1e-6)

    async def test_permanent_pill_dose_limit_decay_and_reset(self):
        p = await self._new("d1")
        p.level_index = 12
        pm = self.plugin.pill_mgr
        pm.add_pill(p, "小力量丹", 6)
        start = p.physical_damage
        gains = []
        for _ in range(5):
            before = p.physical_damage
            ok, msg = pm.use_pill(p, "小力量丹", 1)
            self.assertTrue(ok, msg)
            gains.append(p.physical_damage - before)
        self.assertEqual(gains, sorted(gains, reverse=True))
        self.assertGreater(gains[0], gains[-1])
        ok6, msg6 = pm.use_pill(p, "小力量丹", 1)
        self.assertFalse(ok6)
        self.assertIn("换血丹", msg6)
        pm.add_pill(p, "换血丹", 1)
        ok_r, _ = pm.use_pill(p, "换血丹", 1)
        self.assertTrue(ok_r)
        self.assertEqual(p.physical_damage, start)
        ok7, _ = pm.use_pill(p, "小力量丹", 1)
        self.assertTrue(ok7)

    async def test_special_and_legacy_pills_take_effect(self):
        p = await self._new("l1")
        p.level_index = 35
        pm = self.plugin.pill_mgr
        pm.add_pill(p, "洗髓丹", 2)
        pm.add_pill(p, "破劫丹", 1)
        attrs_before = p.get_total_attributes([])
        self.assertTrue(pm.use_pill(p, "洗髓丹", 1)[0])
        attrs_after = p.get_total_attributes([])
        self.assertGreater(attrs_after["magic_damage"], attrs_before["magic_damage"])
        self.assertTrue(pm.use_pill(p, "破劫丹", 1)[0])
        self.assertAlmostEqual(p.get_permanent_pill_gains()["_death_protect"], 0.5)
        # 旧丹药：修为、主修上限真实生效
        exp0 = p.experience
        pm.add_pill(p, "一品培元丹", 1)
        self.assertTrue(pm.use_pill(p, "一品培元丹", 1)[0])
        self.assertGreater(p.experience, exp0)
        max0 = p.max_spiritual_qi
        pm.add_pill(p, "三品回元丹", 1)
        self.assertTrue(pm.use_pill(p, "三品回元丹", 1)[0])
        self.assertGreater(p.max_spiritual_qi, max0)

    async def test_ascension_resets_and_keeps_items(self):
        p = await self._new("a1")
        levels = self.cm.get_level_data("灵修")
        p.level_index = len(levels) - 1
        p.experience = self.plugin.cultivation_mgr.ascension_exp_required("灵修")
        p.weapon = "青锋剑"
        gold = p.gold
        await self.plugin.db.update_player(p)
        r0 = await run_cmd(self.plugin.cmd_ascend(FakeEvent("a1", "修仙飞升")))
        self.assertIn("飞升须知", r0[0])
        r1 = await run_cmd(self.plugin.cmd_ascend(FakeEvent("a1", "修仙飞升 确认")))
        self.assertIn("白日飞升", r1[0])
        q = await self.plugin.db.get_player("a1")
        self.assertEqual((q.ascension, q.level_index, q.experience, q.weapon), (1, 0, 0, ""))
        self.assertEqual(q.gold, gold)
        self.assertEqual(q.get_storage_ring_items().get("青锋剑"), 1)
        self.assertGreater(q.ascension_multiplier(), 1.0)
        rank = await self.plugin.ranking_mgr.format_ranking_text("境界")
        self.assertIn("1转", rank)

    async def test_shop_personal_limit(self):
        p = await self._new("shop1")
        p.gold = 10**9
        await self.plugin.db.update_player(p)
        _, items = await self.plugin.shop_mgr.get_or_refresh_pavilion("pill_pavilion", force_refresh=True)
        it = items[0]
        it["stock"] = 99
        it["price"] = 1
        await self.plugin.db.save_shop_data("pill_pavilion", int(time.time()), items)
        ok1, msg1 = await self.plugin.shop_mgr.buy_item("shop1", it["name"], 3)
        self.assertTrue(ok1, msg1)
        ok2, msg2 = await self.plugin.shop_mgr.buy_item("shop1", it["name"], 1)
        self.assertFalse(ok2)
        self.assertIn("限购", msg2)

    async def test_pest_help_reward_daily_limit(self):
        await self._new("ph1")
        await self._new("ph2")
        await self.plugin.farm_mgr.plant_seed("ph2", "青灵草种", 1)
        with patch.object(self.plugin.farm_mgr, "compute_pest_count", return_value=2):
            ok1, msg1 = await self.plugin.farm_mgr.clear_pests("ph1", "ph2")
            p_after1 = await self.plugin.db.get_player("ph1")
            ok2, msg2 = await self.plugin.farm_mgr.clear_pests("ph1", "ph2")
            p_after2 = await self.plugin.db.get_player("ph1")
        self.assertTrue(ok1 and ok2)
        self.assertIn("答谢", msg1)
        self.assertIn("上限", msg2)
        self.assertEqual(p_after1.experience, p_after2.experience)

    async def test_duel_protection_and_poison(self):
        p1 = await self._new("x1", "甲")
        p2 = await self._new("x2", "乙")
        p1.level_index = 12
        await self.plugin.db.update_player(p1)
        r = await run_cmd(self.plugin.cmd_duel(FakeEvent("x1", "修仙决斗", at_ids=["x2"])))
        self.assertIn("以大欺小", r[0])
        p1.level_index = 3
        await self.plugin.db.update_player(p1)
        from astrbot_plugin_cultivation.utils.common import today_str

        await self.plugin.db.increment_daily_counter("x2", "duel_defend_loss", today_str(), 3)
        r2 = await run_cmd(self.plugin.cmd_duel(FakeEvent("x1", "修仙决斗", at_ids=["x2"])))
        self.assertIn("免战", r2[0])

        self.plugin.pill_mgr.add_pill(p1, "虚弱丹", 1)
        await self.plugin.db.update_player(p1)
        r3 = await run_cmd(self.plugin.cmd_poison(FakeEvent("x1", "修仙施毒 虚弱丹", at_ids=["x2"])))
        self.assertIn("经脉滞涩", r3[0])
        target = await self.plugin.db.get_player("x2")
        self.assertLess(self.plugin.pill_mgr.get_active_multipliers(target)["magic_damage"], 1.0)
        self.assertFalse(self.plugin.pill_mgr.has_pill(await self.plugin.db.get_player("x1"), "虚弱丹"))

    async def test_universal_lock_sell_gift(self):
        await self._new("lk1")
        await self._new("lk2")
        p = await self.plugin.db.get_player("lk1")
        p.level_index = 5
        self.plugin.pill_mgr.add_pill(p, "炼气丹", 3)
        await self.plugin.db.update_player(p)
        price = int(self.plugin.config_manager.get_pill_by_name("炼气丹")["price"])

        r = await run_cmd(self.plugin.cmd_lock_item(FakeEvent("lk1", "修仙锁定 炼气丹")))
        self.assertIn("已锁定", r[0])
        r = await run_cmd(self.plugin.cmd_lock_item(FakeEvent("lk1", "修仙锁定")))
        self.assertIn("炼气丹", r[0])
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("lk1", "修仙出售 炼气丹")))
        self.assertIn("已锁定", r[0])
        r = await run_cmd(self.plugin.cmd_gift(FakeEvent("lk1", "修仙赠送 炼气丹", at_ids=["lk2"])))
        self.assertIn("已锁定", r[0])
        self.assertEqual((await self.plugin.db.get_player("lk1")).get_pills_inventory()["炼气丹"], 3)

        r = await run_cmd(self.plugin.cmd_unlock_item(FakeEvent("lk1", "修仙解锁 炼气丹")))
        self.assertIn("已解锁", r[0])
        gold0 = (await self.plugin.db.get_player("lk1")).gold
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("lk1", "修仙出售 炼气丹 1")))
        self.assertIn("已售出", r[0])
        after = await self.plugin.db.get_player("lk1")
        self.assertEqual(after.gold - gold0, max(20, price // 2))
        r = await run_cmd(self.plugin.cmd_gift(FakeEvent("lk1", "修仙赠送 炼气丹 1", at_ids=["lk2"])))
        self.assertIn("赠礼已直接送达", r[0])
        self.assertEqual((await self.plugin.db.get_player("lk2")).get_pills_inventory().get("炼气丹"), 1)

    async def test_sell_all_by_category(self):
        await self._new("sa1")
        p = await self.plugin.db.get_player("sa1")
        self.plugin.pill_mgr.add_pill(p, "炼气丹", 3)
        self.plugin.ring_mgr.add_item(p, "青灵草", 4)
        self.plugin.ring_mgr.add_item(p, "千年青灵草", 1)
        self.plugin.ring_mgr.add_item(p, "青铜剑", 1)
        await self.plugin.db.update_player(p)
        gold0 = p.gold

        # 只写「全部」不卖任何东西，只提示分类
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部")))
        self.assertIn("全部灵草", r[0])
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部宝贝")))
        self.assertIn("可选", r[0])
        self.assertEqual((await self.plugin.db.get_player("sa1")).gold, gold0)

        # 锁定的灵草被跳过，其他灵草全价卖出，别的分类不受影响
        await run_cmd(self.plugin.cmd_lock_item(FakeEvent("sa1", "修仙锁定 千年青灵草")))
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部灵草")))
        self.assertIn("已跳过锁定：千年青灵草", r[0])
        after = await self.plugin.db.get_player("sa1")
        herb_price = int(self.plugin.config_manager.get_herb_info("青灵草")["sell_price"])
        self.assertEqual(after.gold - gold0, herb_price * 4)
        items = after.get_storage_ring_items()
        self.assertNotIn("青灵草", items)
        self.assertEqual(items.get("千年青灵草"), 1)
        self.assertEqual(items.get("青铜剑"), 1)
        self.assertEqual(after.get_pills_inventory().get("炼气丹"), 3)

        # 「全部」与种类之间加空格不卖，只提示正确写法
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部 丹药")))
        self.assertIn("不要加空格", r[0])
        self.assertEqual((await self.plugin.db.get_player("sa1")).get_pills_inventory().get("炼气丹"), 3)
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部丹药")))
        self.assertIn("炼气丹 ×3", r[0])
        self.assertNotIn("炼气丹", (await self.plugin.db.get_player("sa1")).get_pills_inventory())
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 全部丹药")))
        self.assertIn("没有可出售的丹药", r[0])

        # 单卖灵草不写数量只卖 1 个
        p = await self.plugin.db.get_player("sa1")
        self.plugin.ring_mgr.add_item(p, "青灵草", 3)
        await self.plugin.db.update_player(p)
        r = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("sa1", "修仙出售 青灵草")))
        self.assertIn("x1", r[0])
        self.assertEqual((await self.plugin.db.get_player("sa1")).get_storage_ring_items().get("青灵草"), 2)

        # 背包分类页给出估值与一键卖命令
        r = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("sa1", "修仙背包 兵器")))
        self.assertIn("修仙出售 全部兵器", r[0])

    async def test_review_fixes_pill_overlap_seed_level_and_name(self):
        # 1. 闭关期间过期的修炼加速效果，即使中途服了别的丹被清理，出关仍按重叠时长计入
        p = await self._new("rv1")
        now = int(time.time())
        p.cultivation_start_time = now - 3 * 3600
        p.set_active_pill_effects([{
            "name": "测试聚气丹", "type": "exp_mult", "value": 1.5,
            "started_at": now - 3 * 3600, "expires_at": now - 2 * 3600,
        }])
        pm = self.plugin.pill_mgr
        pm._add_temp_effect(p, "测试战丹", "physical_damage", 1.2, 60)
        self.assertEqual(pm.get_active_multipliers(p)["exp"], 1.0)  # 已过期，不算当前增益
        mult = pm.get_cultivation_overlap_multiplier(p, now - 3 * 3600, now)
        self.assertAlmostEqual(mult, 1.0 + 0.5 / 3, places=2)
        # 不在闭关时，过期效果照常清理
        p.cultivation_start_time = 0
        pm.prune_expired_effects(p, now)
        self.assertFalse(any(e["type"] == "exp_mult" for e in p.get_active_pill_effects()))

        # 2. 种子的种植境界要求在播种时也生效（例如别人赠送的高阶种子）
        seed = next(s for s in self.cm.farm_config["seeds"] if int(s.get("required_level", 0)) > 0)
        p = await self.plugin.db.get_player("rv1")
        self.plugin.ring_mgr.add_item(p, seed["seed_name"], 1)
        await self.plugin.db.update_player(p)
        ok, msg = await self.plugin.farm_mgr.plant_seed("rv1", seed["seed_name"], 1)
        self.assertFalse(ok)
        self.assertIn("需要达到", msg)

        # 3. 注册时过长的昵称截断到 12 字，与改名规则一致
        await run_cmd(self.plugin.cmd_register(FakeEvent("rv2", "修仙注册", "一二三四五六七八九十甲乙丙丁")))
        self.assertEqual((await self.plugin.db.get_player("rv2")).user_name, "一二三四五六七八九十甲乙")

    async def test_friendly_hints_for_wrong_input(self):
        await self._new("h1")
        await self._new("h2")

        async def say(cmd, text, **kw):
            return (await run_cmd(cmd(FakeEvent("h1", text, **kw))))[0]

        pl = self.plugin
        self.assertIn("青灵草", await say(pl.cmd_use, "修仙使用 青灵"))
        self.assertIn("炼气丹", await say(pl.cmd_item_info, "修仙物品信息 炼器丹"))
        self.assertIn("青铜剑", await say(pl.cmd_buy, "修仙购买 青铜"))
        from astrbot_plugin_cultivation.core.shop_manager import PAVILIONS

        on_shelf = set()
        async with pl.db.transaction():
            for sid in PAVILIONS:
                on_shelf |= {e["name"] for e in (await pl.shop_mgr.get_or_refresh_pavilion(sid))[1]}
        cm = pl.config_manager
        missing = next(
            n for n in cm.all_item_names()
            if n not in on_shelf and not cm.get_herb_info(n) and not cm.get_seed_by_name(n)
        )
        self.assertIn("不在货架上", await say(pl.cmd_buy, f"修仙购买 {missing}"))
        self.assertIn("全部灵草", await say(pl.cmd_sell_item, "修仙出售 灵草"))
        self.assertIn("不要加空格", await say(pl.cmd_sell_item, "修仙出售 全部 灵草"))
        self.assertIn("可选", await say(pl.cmd_sell_item, "修仙出售 全部宝贝"))
        self.assertIn("青灵草", await say(pl.cmd_sell_item, "修仙出售 青灵"))
        self.assertIn("没有锁定任何物品", await say(pl.cmd_unlock_item, "修仙解锁 青灵草"))
        self.assertIn("可炼", await say(pl.cmd_recipes, "修仙丹方 乱写"))
        self.assertIn("共 1 张", await say(pl.cmd_recipes, "修仙丹方 炼气丹"))
        self.assertIn("炼气丹", await say(pl.cmd_craft, "修仙炼丹 炼气"))
        self.assertIn("1~", await say(pl.cmd_craft, "修仙炼丹 999"))
        self.assertIn("丹药 / 兵器", await say(pl.cmd_shop, "修仙商店 乱写"))
        self.assertIn("境界 / 战力", await say(pl.cmd_ranking, "修仙排行 乱写"))
        self.assertIn("开垦", await say(pl.cmd_farm_view, "修仙灵田 乱写"))
        self.assertIn("@道友", await say(pl.cmd_clear_pests, "修仙除虫 乱写"))
        self.assertIn("青灵草种", await say(pl.cmd_plant, "修仙种植 青灵"))
        self.assertIn("编号", await say(pl.cmd_adventure, "修仙历练 乱写"))
        self.assertIn("虚弱丹", await say(pl.cmd_poison, "修仙施毒 炼气丹", at_ids=["h2"]))
        p = await pl.db.get_player("h1")
        p.experience = 10**9
        await pl.db.update_player(p)
        self.assertIn("破境丹", await say(pl.cmd_breakthrough, "修仙突破 乱写丹"))
        # 乱写的词不应被硬凑出不相干的候选
        self.assertNotIn("你要找的是不是", await say(pl.cmd_item_info, "修仙物品信息 乱写"))

    async def test_unified_use_buy_backpack_and_status(self):
        await self._new("us1")
        p = await self.plugin.db.get_player("us1")
        p.level_index = 6
        p.gold = 10**8
        self.plugin.pill_mgr.add_pill(p, "炼气丹", 2)
        self.plugin.ring_mgr.add_item(p, "灵玉背包", 1)
        self.plugin.ring_mgr.add_item(p, "青灵草", 3)
        await self.plugin.db.update_player(p)

        # 购买种子统一走「修仙购买」
        r = await run_cmd(self.plugin.cmd_buy(FakeEvent("us1", "修仙购买 青灵草种 3")))
        self.assertIn("青灵草种", r[0])
        self.assertEqual((await self.plugin.db.get_player("us1")).get_storage_ring_items()["青灵草种"], 5)
        r = await run_cmd(self.plugin.cmd_buy(FakeEvent("us1", "修仙购买 青灵草")))
        self.assertIn("不能直接购买", r[0])

        # 「修仙使用」：服丹、换背包、吃灵草
        exp0 = (await self.plugin.db.get_player("us1")).experience
        r = await run_cmd(self.plugin.cmd_use(FakeEvent("us1", "修仙使用 炼气丹 2")))
        self.assertIn("修为", r[0])
        p = await self.plugin.db.get_player("us1")
        self.assertGreater(p.experience, exp0)
        self.assertNotIn("炼气丹", p.get_pills_inventory())
        r = await run_cmd(self.plugin.cmd_use(FakeEvent("us1", "修仙使用 灵玉背包")))
        self.assertIn("30 格", r[0])
        self.assertEqual((await self.plugin.db.get_player("us1")).storage_ring, "灵玉背包")
        r = await run_cmd(self.plugin.cmd_use(FakeEvent("us1", "修仙使用 青灵草 1")))
        self.assertIn("修为", r[0])
        self.assertEqual((await self.plugin.db.get_player("us1")).get_storage_ring_items()["青灵草"], 2)

        # 背包能看见丹药与身上装备
        p = await self.plugin.db.get_player("us1")
        self.plugin.pill_mgr.add_pill(p, "定魂丹", 1)
        await self.plugin.db.update_player(p)
        r = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("us1", "修仙背包")))
        for word in ("灵玉背包", "【丹药】", "定魂丹", "【穿戴中】", "青灵草种"):
            self.assertIn(word, r[0])
        self.assertNotIn("储物戒", r[0])

        # 状态一页看全
        r = await run_cmd(self.plugin.cmd_status(FakeEvent("us1", "修仙状态")))
        for word in ("全服第", "灵石", "当前", "【装备】", "背包：灵玉背包", "【今日】", "【冷却】", "【灵田】"):
            self.assertIn(word, r[0])

    async def test_merged_adventure_dual_farm_and_status(self):
        await self._new("mx1")
        adv = self.plugin.adventure_mgr
        r = await run_cmd(self.plugin.cmd_adventure(FakeEvent("mx1", "修仙历练 青云山麓 短途")))
        r = await run_cmd(self.plugin.cmd_adventure(FakeEvent("mx1", "修仙历练")))
        self.assertIn("到点后再发", r[0])
        r = await run_cmd(self.plugin.cmd_adventure(FakeEvent("mx1", "修仙历练 取消")))
        self.assertTrue(any(w in r[0] for w in ("撤", "取消")))
        await run_cmd(self.plugin.cmd_adventure(FakeEvent("mx1", "修仙历练 青云山麓 短途")))
        cd = await self.plugin.db.get_user_cd("mx1")
        await self.plugin.db.set_user_cd("mx1", cd.type, int(time.time()) - 5, cd.extra_data)
        with patch("random.random", return_value=0.99):
            r = await run_cmd(self.plugin.cmd_adventure(FakeEvent("mx1", "修仙历练")))
        self.assertIn("修为 +", r[0])
        self.assertEqual((await self.plugin.db.get_user_cd("mx1")).type, 0)
        self.assertIsNotNone(adv)

        # 灵田开垦 / 改良
        p = await self.plugin.db.get_player("mx1")
        p.gold = 10**9
        p.level_index = 30
        await self.plugin.db.update_player(p)
        r = await run_cmd(self.plugin.cmd_farm_view(FakeEvent("mx1", "修仙灵田 开垦")))
        self.assertTrue((await self.plugin.db.get_or_create_farm_profile("mx1", 2)).unlocked_plots >= 3, r)
        await run_cmd(self.plugin.cmd_farm_view(FakeEvent("mx1", "修仙灵田 改良")))
        self.assertGreaterEqual((await self.plugin.db.get_or_create_farm_profile("mx1", 2)).soil_level, 2)

        # 一键收获：收成熟 + 自动翻土
        await self.plugin.farm_mgr.plant_seed("mx1", "青灵草种", 1)
        for pl in await self.plugin.db.get_farm_plots("mx1"):
            pl.mature_time = int(time.time()) - 1
            await self.plugin.db.save_farm_plot(pl)
        await run_cmd(self.plugin.cmd_harvest(FakeEvent("mx1", "修仙收获")))
        self.assertEqual(len(await self.plugin.db.get_farm_plots("mx1")), 0)

        # 状态含突破信息
        p = await self.plugin.db.get_player("mx1")
        p.level_index = 3
        await self.plugin.db.update_player(p)
        r = await run_cmd(self.plugin.cmd_status(FakeEvent("mx1", "修仙状态")))
        self.assertIn("突破：", r[0])
        self.assertIn("成功率", r[0])

    async def test_ring_names_migrate_to_backpack(self):
        await self._new("mg1")
        conn = self.plugin.db._require_conn()
        await conn.execute(
            "UPDATE players SET storage_ring = '灵玉储物戒', storage_ring_items = '{\"玄铁储物戒\": 1}' WHERE user_id = 'mg1'"
        )
        await conn.commit()
        await self.plugin.db._init_schema()
        p = await self.plugin.db.get_player("mg1")
        self.assertEqual(p.storage_ring, "灵玉背包")
        self.assertEqual(p.get_storage_ring_items(), {"玄铁背包": 1})

    async def test_pill_sell_never_beats_alchemy_cost(self):
        cm = self.plugin.config_manager
        ih = self.plugin.inventory_h
        for r in cm.alchemy_recipes:
            cost = 0
            for k, v in r["materials"].items():
                cost += v if k == "灵石" else ih._sell_unit_price(k) * v
            out_value = ih._sell_unit_price(r["name"]) * int(r.get("output_count", 1))
            self.assertLess(out_value, cost, f"{r['name']} 炼丹后出售不应稳赚")

    async def test_item_info_shop_and_renamed_commands(self):
        await self._new("ii1")
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 炼气丹")))
        self.assertIn("效果", r[0])
        self.assertIn("你持有", r[0])
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 青灵草种")))
        self.assertIn("种子", r[0])
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 青灵草")))
        self.assertIn("灵草", r[0])
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 灵草")))
        self.assertIn("是不是", r[0])
        r = await run_cmd(self.plugin.cmd_shop(FakeEvent("ii1", "修仙商店")))
        for sec in ("丹药区", "兵器区", "百宝区"):
            self.assertIn(sec, r[0])
        r = await run_cmd(self.plugin.cmd_shop(FakeEvent("ii1", "修仙商店 兵器")))
        self.assertIn("兵器区", r[0])
        self.assertNotIn("丹药区", r[0])
        r = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("ii1", "修仙背包")))
        self.assertIn("的背包", r[0])
        r = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("ii1", "修仙背包 青灵")))
        self.assertIn("青灵草种", r[0])
        r = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("ii1", "修仙背包 种子")))
        self.assertIn("青灵草种", r[0])
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 炼气丹")))
        self.assertIn("丹方：青灵草×2", r[0])
        r = await run_cmd(self.plugin.cmd_item_info(FakeEvent("ii1", "修仙物品信息 青灵草")))
        self.assertIn("可炼制", r[0])
        r = await run_cmd(self.plugin.cmd_shop(FakeEvent("ii1", "修仙商店")))
        self.assertIn("〔种子区〕", r[0])
        r = await run_cmd(self.plugin.cmd_shop(FakeEvent("ii1", "修仙商店 种子")))
        self.assertIn("青灵草种", r[0])
        self.assertNotIn("〔丹药区〕", r[0])
        for gone in ("cmd_rebirth", "cmd_pill_info", "cmd_pill_pavilion", "cmd_lock_herb"):
            self.assertFalse(hasattr(self.plugin, gone))

    async def test_rewards_scale_with_realm(self):
        cm = self.plugin.cultivation_mgr
        low = cm.exp_for_minutes(0, 60)
        high = cm.exp_for_minutes(20, 60)
        self.assertGreater(high, low * 10)
        await self._new("ck1")
        p = await self.plugin.db.get_player("ck1")
        p.level_index = 20
        await self.plugin.db.update_player(p)
        await run_cmd(self.plugin.cmd_check_in(FakeEvent("ck1", "修仙签到")))
        q = await self.plugin.db.get_player("ck1")
        self.assertGreaterEqual(q.experience - p.experience, cm.exp_for_minutes(20, 60) - 1)


    async def test_qi_deviation_on_exit_and_shield_blocks(self):
        p = await self._new("qd1")
        await run_cmd(self.plugin.cmd_start_cultivation(FakeEvent("qd1", "修仙闭关")))
        p = await self.plugin.db.get_player("qd1")
        p.experience = 100000
        p.cultivation_start_time = int(time.time()) - 3600
        await self.plugin.db.update_player(p)
        with patch("random.random", return_value=0.0):
            out = await run_cmd(self.plugin.cmd_end_cultivation(FakeEvent("qd1", "修仙出关")))
        self.assertIn("走火入魔", out[0])
        self.assertIn("溃散 50%", out[0])
        got = (await self.plugin.db.get_player("qd1")).experience
        # 只损失本次所得的一半，不倒扣原有修为
        self.assertGreater(got, 100000)
        full = int(re.search(r"本次 ([\d,]+) 修为", out[0]).group(1).replace(",", ""))
        self.assertEqual(got - 100000, full - int(full * 0.5))
        # 定魂护盾抵挡一次
        await run_cmd(self.plugin.cmd_start_cultivation(FakeEvent("qd1", "修仙闭关")))
        q = await self.plugin.db.get_player("qd1")
        q.has_debuff_shield = True
        q.cultivation_start_time = int(time.time()) - 3600
        before = q.experience
        await self.plugin.db.update_player(q)
        with patch("random.random", return_value=0.0):
            out2 = await run_cmd(self.plugin.cmd_end_cultivation(FakeEvent("qd1", "修仙出关")))
        self.assertIn("定魂护盾", out2[0])
        r = await self.plugin.db.get_player("qd1")
        self.assertFalse(r.has_debuff_shield)
        self.assertGreater(r.experience, before)

    async def test_duel_loser_loses_exp_and_winner_gains_half(self):
        a = await self._new("dl1", "强者")
        b = await self._new("dl2", "弱者")
        a.magic_damage = 99999
        b.experience = 50000
        await self.plugin.db.update_player(a)
        await self.plugin.db.update_player(b)
        r = await run_cmd(self.plugin.cmd_duel(FakeEvent("dl1", "修仙决斗", at_ids=["dl2"])))
        self.assertIn("道心受挫", r[0])
        loss = self.plugin.cultivation_mgr.exp_for_minutes(0, 30)
        self.assertEqual((await self.plugin.db.get_player("dl2")).experience, 50000 - loss)
        gain = self.plugin.cultivation_mgr.exp_for_minutes(0, 15) + loss // 2
        self.assertEqual((await self.plugin.db.get_player("dl1")).experience, a.experience + gain)

    async def test_single_route_and_no_spar(self):
        p = await self._new("one1", ctype="体修")
        self.assertEqual(p.cultivation_type, "灵修")
        self.assertFalse(hasattr(self.plugin, "cmd_spar"))


    async def test_all_breakthrough_pills_have_obtainable_recipes(self):
        cm = self.plugin.config_manager
        alch = self.plugin.alchemy_mgr
        drops = set()
        for m in cm.adventure_config["maps"]:
            drops |= {d["item"] for d in m["normal_drops"]} | {d["item"] for d in m["rare_drops"]}
        herbs = set()
        for seed in cm.farm_config.get("seeds", []):
            herbs |= {seed.get("herb_name"), seed.get("rare_herb_name")}
        bt = [x for x in cm.get_all_pills() if x.get("subtype") == "breakthrough"]
        self.assertGreaterEqual(len(bt), 26)
        for pill in bt:
            r = alch.recipe_for(pill["name"])
            self.assertIsNotNone(r, f"{pill['name']} 缺少丹方")
            self.assertLess(int(r["level_required"]), int(pill["target_level_index"]))
            for mat in r["materials"]:
                if mat == "灵石":
                    continue
                ok = mat in drops or mat in herbs or cm.get_herb_info(mat) is not None
                self.assertTrue(ok, f"{pill['name']} 的材料 {mat} 无处获得")
        out = await run_cmd(self.plugin.cmd_recipes(FakeEvent("x", "修仙丹方")))
        self.assertIn("请先", out[0])
        await self._new("rc1")
        out = await run_cmd(self.plugin.cmd_recipes(FakeEvent("rc1", "修仙丹方")))
        self.assertIn("混元丹", out[0])
        self.assertNotIn("页", out[0])
        out = await run_cmd(self.plugin.cmd_recipes(FakeEvent("rc1", "修仙丹方 破境")))
        self.assertIn("固基丹·后", out[0])
        self.assertNotIn("炼气丹", out[0])
        out = await run_cmd(self.plugin.cmd_recipes(FakeEvent("rc1", "修仙丹方 可炼")))
        self.assertIn("炼气丹", out[0])
        self.assertNotIn("混元丹", out[0])

    async def test_combat_power_reduces_adventure_danger(self):
        adv = self.plugin.adventure_mgr
        m = adv.maps[3]
        dur = adv.durations["long"]
        rec = adv.recommended_power(m)
        self.assertGreater(rec, adv.recommended_power(adv.maps[2]))
        self.assertEqual(adv.danger_reduction(rec, m), 0.0)
        self.assertEqual(adv.danger_reduction(rec * 3, m), 0.5)
        self.assertAlmostEqual(adv.danger_reduction(int(rec * 1.5), m), 0.25, places=2)
        _, base_d, _ = adv.calc_probabilities(m, dur)
        _, half_d, _ = adv.calc_probabilities(m, dur, 0.5)
        self.assertAlmostEqual(half_d, base_d * 0.5, places=3)

        p = await self._new("cp1")
        p.level_index = 10
        p.magic_damage = 99999
        await self.plugin.db.update_player(p)
        r = await run_cmd(self.plugin.cmd_adventure(FakeEvent("cp1", "修仙历练 玄冰地宫 长途")))
        self.assertIn("遇险率降低 50%", r[0])
        cd = await self.plugin.db.get_user_cd("cp1")
        self.assertEqual(cd.extra_data.get("danger_reduction"), 0.5)
        ov = adv.format_overview(await self.plugin.db.get_player("cp1"))
        self.assertIn("推荐战力", ov)

    async def test_dual_cultivation_daily_limit(self):
        await self._new("du1", "甲")
        await self._new("du2", "乙")
        for _ in range(2):
            r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("du1", "修仙双修", at_ids=["du2"])))
            self.assertIn("发出双修邀请", r[0])
            r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("du2", "修仙双修 接受")))
            self.assertIn("双修圆满", r[0])  # 无冷却：连续两次都能成功
        r = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("du1", "修仙双修", at_ids=["du2"])))
        self.assertIn("今日已双修 2 次", r[0])
        r = await run_cmd(self.plugin.cmd_status(FakeEvent("du2", "修仙状态")))
        self.assertIn("双修 2/2", r[0])

    async def test_long_output_becomes_forward_message(self):
        from astrbot_stub import FakeNodes, FakePlain

        class _Result:
            def __init__(self, chain):
                self.chain = chain

        class QQEvent(FakeEvent):
            def get_platform_name(self):
                return "aiocqhttp"

            def plain_result(self, text):
                return _Result([FakePlain(text)])

            def chain_result(self, chain):
                return _Result(chain)

        await self._new("fw1")
        out = []
        async for item in self.plugin.cmd_recipes(QQEvent("fw1", "修仙丹方")):
            out.append(item)
        self.assertEqual(len(out), 1)
        nodes = out[0].chain[0]
        self.assertIsInstance(nodes, FakeNodes)
        self.assertGreater(len(nodes.nodes), 1)
        joined = "\n".join(n.content[0].text for n in nodes.nodes)
        self.assertIn("炼气丹", joined)
        self.assertIn("混元丹", joined)
        # 短消息照常直发
        out = []
        async for item in self.plugin.cmd_check_in(QQEvent("fw1", "修仙签到")):
            out.append(item)
        self.assertIsInstance(out[0].chain[0], FakePlain)
        # 非 QQ 平台不转
        r = await run_cmd(self.plugin.cmd_recipes(FakeEvent("fw1", "修仙丹方")))
        self.assertIn("混元丹", r[0])

if __name__ == "__main__":
    unittest.main()
