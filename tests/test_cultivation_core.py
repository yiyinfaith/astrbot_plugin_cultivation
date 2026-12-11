"""核心修仙玩法、统一历练系统与独立随身灵田（QQ农场偷菜）回归测试。"""

from __future__ import annotations

import asyncio
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from astrbot_stub import FakeEvent, load_plugin, run_cmd


class CultivationCoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.plugin, self.ctx = await load_plugin(
            self.tmp_dir,
            config={
                "cultivation": {"initial_gold": 5000, "base_exp_per_minute": 100},
                "adventure": {"duration_scale": 0.01, "cooldown_minutes": 0},
                "farm": {
                    "growth_speed_multiplier": 1.0,
                    "daily_water_limit": 5,
                    "daily_steal_limit": 5,
                    "steal_fail_rate": 0.0,
                },
            },
        )

    async def asyncTearDown(self):
        await self.plugin.terminate()
        self._tmp.cleanup()

    async def test_register_checkin_cultivation_and_breakthrough_consumes_pill(self):
        ev1 = FakeEvent("u1", "修仙注册 灵修", "青云子")
        res = await run_cmd(self.plugin.cmd_register(ev1))
        self.assertIn("踏入仙途", res[0])

        p = await self.plugin.db.get_player("u1")
        self.assertIsNotNone(p)
        self.assertEqual(p.gold, 5000)
        # 修复验证：初始灵气不能大于上限
        self.assertLessEqual(p.spiritual_qi, p.max_spiritual_qi)
        # 入道赠送青灵草种与 2 块免费地块
        self.assertEqual(p.get_storage_ring_items().get("青灵草种"), 2)
        profile = await self.plugin.db.get_or_create_farm_profile("u1")
        self.assertEqual(profile.unlocked_plots, 2)

        # 签到
        res_in = await run_cmd(self.plugin.cmd_check_in(FakeEvent("u1", "修仙签到")))
        self.assertIn("签到成功", res_in[0])
        res_dup = await run_cmd(self.plugin.cmd_check_in(FakeEvent("u1", "修仙签到")))
        self.assertIn("已经签到", res_dup[0])

        # 闭关与出关
        await run_cmd(self.plugin.cmd_start_cultivation(FakeEvent("u1", "修仙闭关")))
        p = await self.plugin.db.get_player("u1")
        p.cultivation_start_time = int(time.time()) - 600
        await self.plugin.db.update_player(p)
        with patch("random.random", return_value=0.99):
            out = await run_cmd(self.plugin.cmd_end_cultivation(FakeEvent("u1", "修仙出关")))
        self.assertIn("出关圆满", out[0])

        # 破境丹防白嫖回归测试：没有丹药时使用指定破境丹必须被拒绝
        p = await self.plugin.db.get_player("u1")
        p.experience = 999999
        await self.plugin.db.update_player(p)
        # 找到适用于 0->1 的破境丹或通用破境丹
        bt_pill = next(
            (x for x in self.plugin.config_manager.pills_config if x.get("target_level_index") == 1),
            self.plugin.config_manager.pills_config[0],
        )
        if bt_pill.get("target_level_index") is not None:
            p.level_index = max(0, int(bt_pill["target_level_index"]) - 1)
            await self.plugin.db.update_player(p)
        res_no_pill = await run_cmd(
            self.plugin.cmd_breakthrough(FakeEvent("u1", f"修仙突破 {bt_pill['name']}"))
        )
        self.assertIn("没有", res_no_pill[0])

        # 发放一枚破境丹后再突破：必须真正消耗掉这枚丹药
        p = await self.plugin.db.get_player("u1")
        self.plugin.pill_mgr.add_pill(p, bt_pill["name"], 1)
        await self.plugin.db.update_player(p)
        with patch("random.random", return_value=0.01):
            res_bt = await run_cmd(
                self.plugin.cmd_breakthrough(FakeEvent("u1", f"修仙突破 {bt_pill['name']}"))
            )
        self.assertIn("破境成功", res_bt[0])
        p_after = await self.plugin.db.get_player("u1")
        self.assertEqual(p_after.get_pills_inventory().get(bt_pill["name"], 0), 0)

    async def test_shop_buy_equipment_and_alchemy_no_duplication_or_loss(self):
        await run_cmd(self.plugin.cmd_register(FakeEvent("u2", "修仙注册", "丹鼎子")))
        p = await self.plugin.db.get_player("u2")
        p.gold = 10**10  # 货架随机，高阶兵器可达数百万灵石
        p.level_index = 15
        await self.plugin.db.update_player(p)

        # 商店买兵器：验证不会像旧版那样被覆盖丢失
        _, weapons = await self.plugin.shop_mgr.get_or_refresh_pavilion("weapon_pavilion")
        cm = self.plugin.config_manager
        wname = min(
            weapons,
            key=lambda w: int((cm.get_item_by_name(w["name"]) or {}).get("required_level_index", 0)),
        )["name"]
        ok, msg = await self.plugin.shop_mgr.buy_item("u2", wname, 1)
        self.assertTrue(ok, msg)
        p = await self.plugin.db.get_player("u2")
        self.assertEqual(p.get_storage_ring_items().get(wname), 1)

        # 装备兵器：验证背包数量归零（无复制漏洞）
        res_eq = await run_cmd(self.plugin.cmd_use(FakeEvent("u2", f"修仙使用 {wname}")))
        self.assertIn("已装备", res_eq[0])
        p = await self.plugin.db.get_player("u2")
        self.assertEqual(p.weapon, wname)
        self.assertEqual(p.get_storage_ring_items().get(wname, 0), 0)

        # 卸下回到背包
        res_un = await run_cmd(self.plugin.cmd_unequip(FakeEvent("u2", "修仙卸下 武器")))
        self.assertIn("已卸下", res_un[0])
        p = await self.plugin.db.get_player("u2")
        self.assertEqual(p.weapon, "")
        self.assertEqual(p.get_storage_ring_items().get(wname), 1)

        # 炼丹消耗灵田青灵草：验证真正扣除（无白嫖漏洞）
        self.plugin.ring_mgr.add_item(p, "青灵草", 4)
        await self.plugin.db.update_player(p)
        with patch("random.randint", return_value=1):
            ok, craft_msg = await self.plugin.alchemy_mgr.craft("u2", "炼气丹", 1)
        self.assertTrue(ok, craft_msg)
        p = await self.plugin.db.get_player("u2")
        self.assertEqual(p.get_storage_ring_items().get("青灵草"), 2)
        self.assertEqual(p.get_pills_inventory().get("炼气丹"), 2)

    async def test_unified_adventure_risk_scaling_and_outcomes(self):
        await run_cmd(self.plugin.cmd_register(FakeEvent("u3", "修仙注册", "行者")))
        mgr = self.plugin.adventure_mgr
        m1, m5 = mgr.maps[0], mgr.maps[-1]
        e1s, d1s, _ = mgr.calc_probabilities(m1, mgr.durations["short"])
        e1l, d1l, _ = mgr.calc_probabilities(m1, mgr.durations["long"])
        e5l, d5l, _ = mgr.calc_probabilities(m5, mgr.durations["long"])
        # 时间越长、地图越险，奇遇和遇险概率严格递增
        self.assertGreater(e1l, e1s)
        self.assertGreater(d1l, d1s)
        self.assertGreater(e5l, e1l)
        self.assertGreater(d5l, d1l)

        # 启程短途历练 -> 奇遇结算
        ok, msg = await mgr.start_adventure("u3", "青云山麓", "长途")
        self.assertTrue(ok, msg)
        # 强制到点
        cd = await self.plugin.db.get_user_cd("u3")
        await self.plugin.db.set_user_cd("u3", cd.type, int(time.time()) - 5, cd.extra_data)
        with patch("random.random", return_value=0.01):
            ok_fin, fin_msg = await mgr.finish_adventure("u3")
        self.assertTrue(ok_fin)
        self.assertIn("奇遇大爆", fin_msg)
        self.assertIn("极品", fin_msg)

        # 再次启程 -> 触发遇险（收益减半）
        ok2, _ = await mgr.start_adventure("u3", "青云山麓", "长途")
        self.assertTrue(ok2)
        cd2 = await self.plugin.db.get_user_cd("u3")
        await self.plugin.db.set_user_cd("u3", cd2.type, int(time.time()) - 5, cd2.extra_data)
        enc, _, _ = mgr.calc_probabilities(m1, mgr.durations["long"])
        with patch("random.random", return_value=enc + 0.01):
            ok_fin2, fin_msg2 = await mgr.finish_adventure("u3")
        self.assertTrue(ok_fin2)
        self.assertIn("收益减半", fin_msg2)
        self.assertIn("负伤损耗", fin_msg2)
        self.assertIn("疗伤破财", fin_msg2)

    async def test_spirit_farm_qq_farm_loop_water_steal_and_consume(self):
        await run_cmd(self.plugin.cmd_register(FakeEvent("f1", "修仙注册", "药农甲")))
        await run_cmd(self.plugin.cmd_register(FakeEvent("f2", "修仙注册", "妙手乙")))
        fm = self.plugin.farm_mgr

        # 1. 开垦第3块地 + 改良至灵土
        ok, msg = await fm.unlock_plot("f1")
        self.assertTrue(ok, msg)
        ok, msg = await fm.upgrade_soil("f1")
        self.assertTrue(ok, msg)
        prof = await self.plugin.db.get_or_create_farm_profile("f1")
        self.assertEqual(prof.unlocked_plots, 3)
        self.assertEqual(prof.soil_level, 2)

        # 2. 买种子并一键种满 3 块地（自带 2 颗 + 买 1 颗）
        ok, _ = await fm.buy_seed("f1", "青灵草种", 1)
        self.assertTrue(ok)
        ok, msg = await fm.plant_seed("f1", "青灵草种")
        self.assertTrue(ok, msg)
        plots = await self.plugin.db.get_farm_plots("f1")
        self.assertEqual(len(plots), 3)
        old_mature = plots[0].mature_time

        # 3. 群友 f2 帮 f1 浇水：减 10% 成熟时间，f2 拿答谢
        f2_before = await self.plugin.db.get_player("f2")
        ok, wmsg = await fm.water_friend("f2", "f1")
        self.assertTrue(ok, wmsg)
        plots_after = await self.plugin.db.get_farm_plots("f1")
        self.assertLess(plots_after[0].mature_time, old_mature)
        f2_after = await self.plugin.db.get_player("f2")
        self.assertGreater(f2_after.experience, f2_before.experience)
        self.assertGreater(f2_after.gold, f2_before.gold)

        # 4. 催熟所有地块，群友 f2 偷菜（成功 + 保底留存保护 + 同一人不能重复偷同一块）
        now = int(time.time())
        for pl in plots_after:
            pl.mature_time = now - 10
            await self.plugin.db.save_farm_plot(pl)

        ok, smsg = await fm.steal_from_friend("f2", "f1")
        self.assertTrue(ok, smsg)
        self.assertIn("顺手牵羊成功", smsg)
        f2_now = await self.plugin.db.get_player("f2")
        self.assertEqual(f2_now.get_storage_ring_items().get("青灵草"), 1)

        # 5. 测试偷菜失败吃瓜播报
        self.plugin.settings.farm_steal_fail_rate = 1.0
        ok_fail, fail_msg = await fm.steal_from_friend("f2", "f1")
        self.assertTrue(ok_fail)
        self.assertIn("药园吃瓜", fail_msg)

        # 6. f1 一键收获（触发变异且地块进入枯萎）-> 铲除枯萎 -> 锁草防误卖 -> 直接服用与一键出售
        with patch("random.random", return_value=0.0):
            ok_h, hmsg = await fm.harvest_all("f1")
        self.assertTrue(ok_h, hmsg)
        self.assertIn("变异", hmsg)

        plots_withered = await self.plugin.db.get_farm_plots("f1")
        self.assertTrue(all(pl.is_withered for pl in plots_withered))

        # 铲除枯萎恢复空闲并获修为
        f1_pre_shov = await self.plugin.db.get_player("f1")
        ok_shov, shov_msg = await fm.shovel_withered("f1")
        self.assertTrue(ok_shov, shov_msg)
        self.assertEqual(len(await self.plugin.db.get_farm_plots("f1")), 0)
        f1_post_shov = await self.plugin.db.get_player("f1")
        self.assertGreater(f1_post_shov.experience, f1_pre_shov.experience)

        # 通用锁防误卖测试：锁定青灵草后，一键出售会跳过青灵草
        r_lk = await run_cmd(self.plugin.cmd_lock_item(FakeEvent("f1", "修仙锁定 青灵草")))
        self.assertIn("已锁定", r_lk[0])

        ok_eat, emsg = await fm.eat_herb("f1", "千年青灵草", 1)
        self.assertTrue(ok_eat, emsg)
        f1_after_eat = await self.plugin.db.get_player("f1")
        self.assertGreater(f1_after_eat.level_up_rate, 0)

        await run_cmd(self.plugin.cmd_sell_item(FakeEvent("f1", "修仙出售 全部灵草")))
        # 千年青灵草可能还有剩余或全部被锁；无论如何青灵草必须仍保留在背包中
        f1_check = await self.plugin.db.get_player("f1")
        self.assertGreater(f1_check.get_storage_ring_items().get("青灵草", 0), 0)

        # 解锁后可全部卖出
        r_ulk = await run_cmd(self.plugin.cmd_unlock_item(FakeEvent("f1", "修仙解锁 青灵草")))
        self.assertIn("已解锁", r_ulk[0])
        gold_before_sell = f1_check.gold
        sell_msg = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("f1", "修仙出售 全部灵草")))
        self.assertIn("坊市回收", sell_msg[0])
        f1_after_sell = await self.plugin.db.get_player("f1")
        self.assertGreater(f1_after_sell.gold, gold_before_sell)

        # 验证灵田指令返回 2.5D 土地图片（JPEG）
        farm_out = []
        async for item in self.plugin.cmd_farm_view(FakeEvent("f1", "修仙灵田")):
            farm_out.append(item)
        self.assertEqual(len(farm_out), 1)
        self.assertIsInstance(farm_out[0], list)
        self.assertTrue(farm_out[0][-1].data.startswith(b"\xff\xd8\xff"))

        # 验证赠送直接到账（需炼气三层防小号，达到后直接入账对方背包）
        f1_now = await self.plugin.db.get_player("f1")
        self.plugin.pill_mgr.add_pill(f1_now, "炼气丹", 2)
        await self.plugin.db.update_player(f1_now)
        # 0级拦截防小号
        gift_block = await run_cmd(
            self.plugin.cmd_gift(FakeEvent("f1", "修仙赠送 炼气丹 1", at_ids=["f2"]))
        )
        self.assertIn("防小号", gift_block[0])
        # 升至炼气三层后直接送达
        f1_now = await self.plugin.db.get_player("f1")
        f1_now.level_index = 2
        await self.plugin.db.update_player(f1_now)
        gift_res = await run_cmd(
            self.plugin.cmd_gift(FakeEvent("f1", "修仙赠送 炼气丹 1", at_ids=["f2"]))
        )
        self.assertIn("直接送达", gift_res[0])
        self.assertEqual((await self.plugin.db.get_player("f1")).get_pills_inventory().get("炼气丹"), 1)
        self.assertEqual((await self.plugin.db.get_player("f2")).get_pills_inventory().get("炼气丹"), 1)

        # 验证灵草仓库速览 & 淘汰装备 5 折回收
        self.plugin.ring_mgr.add_item(f1_now, "青铜剑", 1)
        self.plugin.ring_mgr.add_item(f1_now, "青灵草", 3)
        await self.plugin.db.update_player(f1_now)
        herb_view = await run_cmd(self.plugin.cmd_storage_ring(FakeEvent("f1", "修仙背包 灵草")))
        self.assertIn("修仙出售 全部灵草", herb_view[0])
        gold_before_rec = (await self.plugin.db.get_player("f1")).gold
        sell_eq = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("f1", "修仙出售 青铜剑 1")))
        self.assertIn("坊市回收", sell_eq[0])
        self.assertGreater((await self.plugin.db.get_player("f1")).gold, gold_before_rec)

    async def test_balance_and_bugfix_invariants(self):
        cm = self.plugin.config_manager
        # 1. 所有历练地图的常规与极品掉落必须 100% 存在于真实图鉴中
        for m in self.plugin.adventure_mgr.maps:
            for pool_key in ("normal_drops", "rare_drops"):
                for drop in m[pool_key]:
                    name = drop["item"]
                    self.assertIsNotNone(
                        cm.get_item_by_name(name),
                        f"历练地图 {m['name']} 掉落了图鉴不存在的幽灵物品: {name}",
                    )

        # 2. 所有修为丹炼丹配方期望收益必须高于直接生吃原料（禁止倒挂）
        for r in cm.alchemy_recipes:
            pill = cm.get_pill_by_name(r["name"])
            self.assertIsNotNone(pill, f"丹方成品不在图鉴中: {r['name']}")
            if pill.get("subtype") == "exp":
                raw_eat = sum(
                    int(cm.get_herb_info(k)["eat_exp"]) * int(v)
                    for k, v in r["materials"].items()
                    if cm.get_herb_info(k)
                )
                ev_exp = int(pill["exp_gain"]) * int(r.get("output_count", 1)) * (int(r["success_rate"]) / 100.0)
                self.assertGreater(
                    ev_exp,
                    raw_eat * 1.25,
                    f"炼丹配方 {r['name']} 收益倒挂: 期望 {ev_exp} <= 原料生吃 {raw_eat}",
                )

        # 3. 突破属性增量精准读取真实字段 + 失败积累悟道保底
        await run_cmd(self.plugin.cmd_register(FakeEvent("b1", "修仙注册", "验算修士")))
        p = await self.plugin.db.get_player("b1")
        p.level_index = 9
        p.experience = 999999
        old_sq = p.max_spiritual_qi
        old_md = p.magic_damage
        # 先测失败保底
        with patch("random.random", return_value=0.99):
            ok_f, msg_f, _ = self.plugin.breakthrough_mgr.attempt_breakthrough(p)
        self.assertTrue(ok_f)
        self.assertGreaterEqual(p.level_up_rate, 5)
        # 再测成功精准读取 level_config[10] 字段（breakthrough_spiritual_qi_gain=180, magic_damage_gain=27）
        p.experience = 999999
        with patch("random.random", return_value=0.01):
            ok_s, msg_s, _ = self.plugin.breakthrough_mgr.attempt_breakthrough(p)
        self.assertTrue(ok_s)
        self.assertEqual(p.level_index, 10)
        self.assertEqual(p.max_spiritual_qi - old_sq, 180)
        self.assertEqual(p.magic_damage - old_md, 27)

        # 4. 旧法器 equip_effects 解析正确（戮仙剑阵 attack/defense 映射为双攻双防）
        lx = self.plugin.equipment_mgr.resolve_item("戮仙剑阵")
        self.assertIsNotNone(lx)
        raw_fx = cm.get_item_by_name("戮仙剑阵")["equip_effects"]
        self.assertEqual(lx.magic_damage, raw_fx["attack"])
        self.assertEqual(lx.physical_damage, raw_fx["attack"])
        self.assertEqual(lx.magic_defense, raw_fx["defense"])
        # 防具 max_hp 同时加灵气与气血上限，不再错映射为神识
        armor = self.plugin.equipment_mgr.resolve_item("玄铁甲")
        hp_fx = cm.get_item_by_name("玄铁甲")["equip_effects"]["max_hp"]
        self.assertEqual((armor.spiritual_qi, armor.blood_qi, armor.mental_power), (hp_fx, hp_fx, 0))

        # 5. utility_pills.json 全子类生效：定魂丹护盾免疫霉运丹，无盾时霉运丹真实扣破境率
        p.level_index = 20
        self.plugin.pill_mgr.add_pill(p, "定魂丹", 1)
        self.plugin.pill_mgr.add_pill(p, "霉运丹", 2)
        ok1, m1 = self.plugin.pill_mgr.use_pill(p, "定魂丹", 1)
        self.assertTrue(ok1, m1)
        self.assertTrue(p.has_debuff_shield)
        # 毒丹不能自服，只能施放给他人
        ok_self, m_self = self.plugin.pill_mgr.use_pill(p, "霉运丹", 1)
        self.assertFalse(ok_self)
        self.assertIn("修仙施毒", m_self)
        bad = cm.get_pill_by_name("霉运丹")
        ok2, m2 = self.plugin.pill_mgr.apply_debuff(p, bad)
        self.assertFalse(ok2)
        self.assertIn("定魂护盾", m2)
        self.assertFalse(p.has_debuff_shield)
        ok3, m3 = self.plugin.pill_mgr.apply_debuff(p, bad)
        self.assertTrue(ok3)
        self.assertIn("霉运缠身", m3)
        self.assertLess(self.plugin.pill_mgr.get_active_multipliers(p)["breakthrough_bonus"], 0.0)

        # 6. 境界平滑曲线校验：从炼气1到混元大罗金仙基准闭关总时长应落在 25~90 天健康区间
        total_hours = sum(
            self.plugin.cultivation_mgr._target_hours_for_level(i)
            for i in range(len(cm.level_config) - 1)
        )
        self.assertGreater(total_hours / 24.0, 25.0)
        self.assertLess(total_hours / 24.0, 90.0)

    async def test_audit_regression_fixes(self):
        await run_cmd(self.plugin.cmd_register(FakeEvent("r1", "修仙注册", "审计道友")))
        p = await self.plugin.db.get_player("r1")
        p.level_index = 20
        await self.plugin.db.update_player(p)

        # 1. 协程级并发事务隔离：并发协程不可绕锁，回滚不污染其他协程
        async def tx_rollback():
            try:
                async with self.plugin.db.transaction():
                    pl = await self.plugin.db.get_player("r1")
                    pl.gold = 1
                    await self.plugin.db.update_player(pl)
                    await asyncio.sleep(0.02)
                    raise RuntimeError("boom")
            except RuntimeError:
                pass

        async def tx_commit():
            await asyncio.sleep(0.005)
            async with self.plugin.db.transaction():
                pl = await self.plugin.db.get_player("r1")
                pl.gold += 777
                await self.plugin.db.update_player(pl)

        before_gold = (await self.plugin.db.get_player("r1")).gold
        await asyncio.gather(tx_rollback(), tx_commit())
        self.assertEqual((await self.plugin.db.get_player("r1")).gold, before_gold + 777)
        self.assertEqual(self.plugin.db._get_tx_depth(), 0)

        # 2. 修炼加速丹 0.5 增量 -> 1.5x（而非 0.5x），狂暴丹只改物伤物防不乱改法伤，容量丹生效，count=0 拒绝
        p = await self.plugin.db.get_player("r1")
        self.plugin.pill_mgr.add_pill(p, "修炼加速丹", 1)
        self.plugin.pill_mgr.add_pill(p, "狂暴丹", 1)
        self.plugin.pill_mgr.add_pill(p, "灵气容量丹", 1)
        ok_zero, _ = self.plugin.pill_mgr.use_pill(p, "修炼加速丹", 0)
        self.assertFalse(ok_zero)

        ok_spd, _ = self.plugin.pill_mgr.use_pill(p, "修炼加速丹", 1)
        self.assertTrue(ok_spd)
        self.assertAlmostEqual(self.plugin.pill_mgr.get_active_multipliers(p)["exp"], 1.5)

        ok_kb, _ = self.plugin.pill_mgr.use_pill(p, "狂暴丹", 1)
        self.assertTrue(ok_kb)
        m_kb = self.plugin.pill_mgr.get_active_multipliers(p)
        self.assertAlmostEqual(m_kb["physical_damage"], 1.5)
        self.assertAlmostEqual(m_kb["physical_defense"], 0.7)
        self.assertAlmostEqual(m_kb["magic_damage"], 1.0)

        old_max_sq = p.max_spiritual_qi
        ok_cap, _ = self.plugin.pill_mgr.use_pill(p, "灵气容量丹", 1)
        self.assertTrue(ok_cap)
        self.assertGreater(p.max_spiritual_qi, old_max_sq)

        # 3. 吃稀有灵草绝不倒扣已积累到 40% 的破境保底
        p.level_up_rate = 40
        self.plugin.ring_mgr.add_item(p, "千年青灵草", 1)
        await self.plugin.db.update_player(p)
        ok_eat, _ = await self.plugin.farm_mgr.eat_herb("r1", "千年青灵草", 1)
        self.assertTrue(ok_eat)
        self.assertEqual((await self.plugin.db.get_player("r1")).level_up_rate, 42)

        # 4. 严格数量校验：出售 0 / 出售 -1 必须拒绝且不扣物品
        p = await self.plugin.db.get_player("r1")
        self.plugin.ring_mgr.add_item(p, "青铜剑", 1)
        await self.plugin.db.update_player(p)
        r_zero = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("r1", "修仙出售 青铜剑 0")))
        self.assertIn("正整数", r_zero[0])
        r_neg = await run_cmd(self.plugin.cmd_sell_item(FakeEvent("r1", "修仙出售 青铜剑 -1")))
        self.assertIn("正整数", r_neg[0])
        self.assertEqual((await self.plugin.db.get_player("r1")).get_storage_ring_items().get("青铜剑"), 1)

        # 5. 枯萎地不计入 get_all_farm_summaries 的 planted_count / mature_count
        await self.plugin.farm_mgr.plant_seed("r1", "青灵草种", 1)
        plots = await self.plugin.db.get_farm_plots("r1")
        plots[0].mature_time = int(time.time()) - 10
        await self.plugin.db.save_farm_plot(plots[0])
        await self.plugin.farm_mgr.harvest_all("r1")
        summaries = {s["user_id"]: s for s in await self.plugin.db.get_all_farm_summaries()}
        self.assertEqual(summaries["r1"]["planted_count"], 0)
        self.assertEqual(summaries["r1"]["mature_count"], 0)

    async def test_dual_cultivation_and_pvp_with_at_component(self):
        await run_cmd(self.plugin.cmd_register(FakeEvent("c1", "修仙注册", "剑修甲")))
        await run_cmd(self.plugin.cmd_register(FakeEvent("c2", "修仙注册", "剑修乙")))

        # 使用 AstrBot At 组件发起双修与接受
        r1 = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("c1", "修仙双修", at_ids=["c2"])))
        self.assertIn("发出双修邀请", r1[0])
        r2 = await run_cmd(self.plugin.cmd_dual_request(FakeEvent("c2", "修仙双修 接受")))
        self.assertIn("双修圆满", r2[0])

        # 决斗
        rd = await run_cmd(self.plugin.cmd_duel(FakeEvent("c1", "修仙决斗", at_ids=["c2"])))
        self.assertIn("生死擂台", rd[0])

    async def test_help_command_returns_valid_png_image(self):
        out = []
        async for item in self.plugin.cmd_help(FakeEvent("h1", "修仙帮助")):
            out.append(item)
        self.assertEqual(len(out), 1)
        self.assertIsInstance(out[0], list)
        img_comp = out[0][0]
        self.assertTrue(img_comp.data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(img_comp.data), 20_000)
