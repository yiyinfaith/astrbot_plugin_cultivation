"""统一异步 SQLite 数据访问层（带可重入事务上下文、全局写锁与全新精简表结构）。"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import aiosqlite
from astrbot.api import logger

from ..models import Player, SpiritFarmPlot, SpiritFarmProfile, UserCd, UserStatus

SCHEMA_VERSION = 3

# 协程隔离的事务重入深度映射（按 DataBase 实例 id 隔离），彻底杜绝跨协程绕锁
_TX_DEPTH_VAR: contextvars.ContextVar[Dict[int, int]] = contextvars.ContextVar(
    "cultivation_tx_depth", default={}
)


class DataBase:
    """修仙插件统一数据库管理器，基于 ContextVar 实现协程级可重入原子事务。"""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.conn: Optional[aiosqlite.Connection] = None
        self._write_lock = asyncio.Lock()

    def _get_tx_depth(self) -> int:
        return _TX_DEPTH_VAR.get().get(id(self), 0)

    def _set_tx_depth(self, depth: int) -> contextvars.Token:
        mapping = dict(_TX_DEPTH_VAR.get())
        if depth <= 0:
            mapping.pop(id(self), None)
        else:
            mapping[id(self)] = depth
        return _TX_DEPTH_VAR.set(mapping)

    async def connect(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(str(self.db_path), timeout=30.0)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.execute("PRAGMA busy_timeout=10000")
        await self._init_schema()

    async def close(self) -> None:
        if self.conn is not None:
            await self.conn.close()
            self.conn = None

    def _require_conn(self) -> aiosqlite.Connection:
        if self.conn is None:
            raise RuntimeError("Database connection is not initialized")
        return self.conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """协程隔离的可重入异步原子事务上下文：最外层负责加锁、BEGIN IMMEDIATE、COMMIT/ROLLBACK。"""
        conn = self._require_conn()
        depth = self._get_tx_depth()
        if depth > 0:
            tok = self._set_tx_depth(depth + 1)
            try:
                yield conn
            finally:
                _TX_DEPTH_VAR.reset(tok)
            return

        async with self._write_lock:
            await conn.execute("BEGIN IMMEDIATE")
            tok = self._set_tx_depth(1)
            try:
                yield conn
                await conn.commit()
            except Exception:
                try:
                    await conn.rollback()
                except Exception:
                    pass
                raise
            finally:
                _TX_DEPTH_VAR.reset(tok)

    async def _maybe_commit(self) -> None:
        if self._get_tx_depth() == 0:
            await self._require_conn().commit()

    async def _init_schema(self) -> None:
        conn = self._require_conn()
        await conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS db_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS players (
                user_id TEXT PRIMARY KEY,
                user_name TEXT NOT NULL DEFAULT '',
                level_index INTEGER NOT NULL DEFAULT 0,
                cultivation_type TEXT NOT NULL DEFAULT '灵修',
                spiritual_root TEXT NOT NULL DEFAULT '木灵根',
                lifespan INTEGER NOT NULL DEFAULT 100,
                experience INTEGER NOT NULL DEFAULT 0,
                gold INTEGER NOT NULL DEFAULT 500,
                state TEXT NOT NULL DEFAULT '空闲',
                cultivation_start_time INTEGER NOT NULL DEFAULT 0,
                last_check_in_date TEXT NOT NULL DEFAULT '',
                level_up_rate INTEGER NOT NULL DEFAULT 0,
                weapon TEXT NOT NULL DEFAULT '',
                armor TEXT NOT NULL DEFAULT '',
                main_technique TEXT NOT NULL DEFAULT '',
                techniques TEXT NOT NULL DEFAULT '[]',
                spiritual_qi INTEGER NOT NULL DEFAULT 300,
                max_spiritual_qi INTEGER NOT NULL DEFAULT 300,
                blood_qi INTEGER NOT NULL DEFAULT 300,
                max_blood_qi INTEGER NOT NULL DEFAULT 300,
                magic_damage INTEGER NOT NULL DEFAULT 20,
                physical_damage INTEGER NOT NULL DEFAULT 20,
                magic_defense INTEGER NOT NULL DEFAULT 10,
                physical_defense INTEGER NOT NULL DEFAULT 10,
                mental_power INTEGER NOT NULL DEFAULT 100,
                active_pill_effects TEXT NOT NULL DEFAULT '[]',
                permanent_pill_gains TEXT NOT NULL DEFAULT '{}',
                has_resurrection_pill INTEGER NOT NULL DEFAULT 0,
                has_debuff_shield INTEGER NOT NULL DEFAULT 0,
                pills_inventory TEXT NOT NULL DEFAULT '{}',
                storage_ring TEXT NOT NULL DEFAULT '基础背包',
                storage_ring_items TEXT NOT NULL DEFAULT '{}',
                ascension INTEGER NOT NULL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_players_level ON players(level_index DESC, experience DESC);
            CREATE INDEX IF NOT EXISTS idx_players_gold ON players(gold DESC);

            CREATE TABLE IF NOT EXISTS shop (
                shop_id TEXT PRIMARY KEY,
                last_refresh_time INTEGER NOT NULL DEFAULT 0,
                current_items TEXT NOT NULL DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS user_cd (
                user_id TEXT PRIMARY KEY,
                type INTEGER NOT NULL DEFAULT 0,
                create_time INTEGER NOT NULL DEFAULT 0,
                scheduled_time INTEGER NOT NULL DEFAULT 0,
                extra_data TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS adventure_cooldowns (
                user_id TEXT PRIMARY KEY,
                cooldown_until INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS pending_gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                receiver_id TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                sender_name TEXT NOT NULL DEFAULT '',
                item_name TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_pending_gifts_receiver ON pending_gifts(receiver_id);

            CREATE TABLE IF NOT EXISTS combat_cooldowns (
                user_id TEXT PRIMARY KEY,
                last_duel_time INTEGER NOT NULL DEFAULT 0,
                last_spar_time INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS dual_cultivation (
                user_id TEXT PRIMARY KEY,
                last_dual_time INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS dual_cultivation_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_id TEXT NOT NULL,
                from_name TEXT NOT NULL DEFAULT '',
                target_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_dual_req_target ON dual_cultivation_requests(target_id);

            CREATE TABLE IF NOT EXISTS spirit_farm_profiles (
                user_id TEXT PRIMARY KEY,
                unlocked_plots INTEGER NOT NULL DEFAULT 2,
                soil_level INTEGER NOT NULL DEFAULT 1,
                steal_success_count INTEGER NOT NULL DEFAULT 0,
                steal_fail_count INTEGER NOT NULL DEFAULT 0,
                water_help_count INTEGER NOT NULL DEFAULT 0,
                locked_herbs TEXT NOT NULL DEFAULT '[]',
                FOREIGN KEY (user_id) REFERENCES players(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS spirit_farm_plots (
                user_id TEXT NOT NULL,
                plot_index INTEGER NOT NULL,
                seed_id TEXT NOT NULL DEFAULT '',
                plant_time INTEGER NOT NULL DEFAULT 0,
                mature_time INTEGER NOT NULL DEFAULT 0,
                base_yield INTEGER NOT NULL DEFAULT 0,
                stolen_count INTEGER NOT NULL DEFAULT 0,
                stolen_by TEXT NOT NULL DEFAULT '[]',
                watered_by TEXT NOT NULL DEFAULT '[]',
                water_count INTEGER NOT NULL DEFAULT 0,
                is_withered INTEGER NOT NULL DEFAULT 0,
                pests_cleared_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, plot_index),
                FOREIGN KEY (user_id) REFERENCES players(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS spirit_farm_daily (
                user_id TEXT NOT NULL,
                day_key TEXT NOT NULL,
                water_count INTEGER NOT NULL DEFAULT 0,
                steal_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, day_key),
                FOREIGN KEY (user_id) REFERENCES players(user_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS system_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        await self._ensure_column("players", "ascension", "INTEGER NOT NULL DEFAULT 0")
        await self._ensure_column("spirit_farm_profiles", "locked_herbs", "TEXT NOT NULL DEFAULT '[]'")
        await self._ensure_column("spirit_farm_plots", "is_withered", "INTEGER NOT NULL DEFAULT 0")
        await self._ensure_column("spirit_farm_plots", "pests_cleared_at", "INTEGER NOT NULL DEFAULT 0")
        # 「储物戒」更名为「背包」：迁移玩家佩戴、背包物品、锁定列表与商店货架中的旧名称（幂等）
        for table, column in (
            ("players", "storage_ring"),
            ("players", "storage_ring_items"),
            ("spirit_farm_profiles", "locked_herbs"),
            ("shop", "current_items"),
        ):
            await conn.execute(
                f"UPDATE {table} SET {column} = REPLACE({column}, '储物戒', '背包') WHERE {column} LIKE '%储物戒%'"
            )
        await conn.execute(
            "INSERT OR REPLACE INTO db_meta (key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        await conn.execute(
            "INSERT OR IGNORE INTO db_meta (key, value) VALUES ('plugin', 'astrbot_plugin_cultivation')"
        )
        await conn.commit()

    async def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        conn = self._require_conn()
        async with conn.execute(f"PRAGMA table_info({table})") as cur:
            cols = {row["name"] for row in await cur.fetchall()}
        if column not in cols:
            await conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ==================== Player CRUD ====================

    @staticmethod
    def _row_to_player(row: aiosqlite.Row) -> Player:
        keys = set(row.keys())
        player = Player(
            user_id=row["user_id"],
            user_name=row["user_name"],
            level_index=row["level_index"],
            cultivation_type=row["cultivation_type"],
            spiritual_root=row["spiritual_root"],
            lifespan=row["lifespan"],
            experience=row["experience"],
            gold=row["gold"],
            state=row["state"],
            cultivation_start_time=row["cultivation_start_time"],
            last_check_in_date=row["last_check_in_date"],
            level_up_rate=row["level_up_rate"],
            weapon=row["weapon"],
            armor=row["armor"],
            main_technique=row["main_technique"],
            techniques=row["techniques"],
            spiritual_qi=row["spiritual_qi"],
            max_spiritual_qi=row["max_spiritual_qi"],
            blood_qi=row["blood_qi"],
            max_blood_qi=row["max_blood_qi"],
            magic_damage=row["magic_damage"],
            physical_damage=row["physical_damage"],
            magic_defense=row["magic_defense"],
            physical_defense=row["physical_defense"],
            mental_power=row["mental_power"],
            active_pill_effects=row["active_pill_effects"],
            permanent_pill_gains=row["permanent_pill_gains"],
            has_resurrection_pill=bool(row["has_resurrection_pill"]),
            has_debuff_shield=bool(row["has_debuff_shield"]),
            pills_inventory=row["pills_inventory"],
            storage_ring=row["storage_ring"],
            storage_ring_items=row["storage_ring_items"],
            ascension=int(row["ascension"]) if "ascension" in keys else 0,
        )
        return player

    async def get_player(self, user_id: str) -> Optional[Player]:
        conn = self._require_conn()
        async with conn.execute("SELECT * FROM players WHERE user_id = ?", (str(user_id),)) as cur:
            row = await cur.fetchone()
            return self._row_to_player(row) if row else None

    async def get_player_by_name(self, user_name: str) -> Optional[Player]:
        conn = self._require_conn()
        async with conn.execute("SELECT * FROM players WHERE user_name = ?", (user_name,)) as cur:
            row = await cur.fetchone()
            return self._row_to_player(row) if row else None

    async def get_all_players(self) -> List[Player]:
        conn = self._require_conn()
        async with conn.execute("SELECT * FROM players ORDER BY level_index DESC, experience DESC") as cur:
            rows = await cur.fetchall()
            return [self._row_to_player(r) for r in rows]

    async def get_realm_rank(self, level_index: int, experience: int, ascension: int = 0) -> Tuple[int, int]:
        """全服境界排名（飞升转数 > 境界 > 修为），返回 (名次, 总人数)。"""
        conn = self._require_conn()
        async with conn.execute(
            """
            SELECT
                SUM(CASE WHEN ascension > ? OR (ascension = ? AND (level_index > ? OR (level_index = ? AND experience > ?)))
                    THEN 1 ELSE 0 END) AS ahead,
                COUNT(*) AS total
            FROM players
            """,
            (int(ascension), int(ascension), int(level_index), int(level_index), int(experience)),
        ) as cur:
            row = await cur.fetchone()
        return int(row["ahead"] or 0) + 1, int(row["total"] or 0)

    async def count_players(self, search: str = "", cultivation_type: str = "") -> int:
        conn = self._require_conn()
        where, params = self._build_player_filter(search, cultivation_type)
        async with conn.execute(f"SELECT COUNT(*) AS cnt FROM players {where}", params) as cur:
            row = await cur.fetchone()
            return int(row["cnt"]) if row else 0

    async def list_players_paginated(
        self,
        page: int = 1,
        page_size: int = 20,
        search: str = "",
        cultivation_type: str = "",
        sort_by: str = "level",
    ) -> Tuple[List[Player], int]:
        conn = self._require_conn()
        where, params = self._build_player_filter(search, cultivation_type)
        order_map = {
            "level": "level_index DESC, experience DESC",
            "gold": "gold DESC, level_index DESC",
            "exp": "experience DESC, level_index DESC",
            "name": "user_name ASC",
        }
        order_sql = order_map.get(sort_by, order_map["level"])
        offset = max(0, (page - 1) * page_size)
        async with conn.execute(f"SELECT COUNT(*) AS cnt FROM players {where}", params) as cur:
            row = await cur.fetchone()
            total = int(row["cnt"]) if row else 0
        async with conn.execute(
            f"SELECT * FROM players {where} ORDER BY {order_sql} LIMIT ? OFFSET ?",
            [*params, page_size, offset],
        ) as cur:
            rows = await cur.fetchall()
            return [self._row_to_player(r) for r in rows], total

    @staticmethod
    def _build_player_filter(search: str, cultivation_type: str) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if search.strip():
            kw = f"%{search.strip()}%"
            clauses.append("(user_id LIKE ? OR user_name LIKE ? OR spiritual_root LIKE ?)")
            params.extend([kw, kw, kw])
        if cultivation_type == "灵修":
            clauses.append("cultivation_type = ?")
            params.append(cultivation_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    async def create_player(self, player: Player, initial_plots: int = 2) -> None:
        """创建修士，并原子初始化 user_cd 与随身药园概况（自带免费地块）。"""
        async with self.transaction() as conn:
            await conn.execute(
                """
                INSERT INTO players (
                    user_id, user_name, level_index, cultivation_type, spiritual_root,
                    lifespan, experience, gold, state, cultivation_start_time,
                    last_check_in_date, level_up_rate, weapon, armor, main_technique,
                    techniques, spiritual_qi, max_spiritual_qi, blood_qi, max_blood_qi,
                    magic_damage, physical_damage, magic_defense, physical_defense,
                    mental_power, active_pill_effects, permanent_pill_gains,
                    has_resurrection_pill, has_debuff_shield, pills_inventory,
                    storage_ring, storage_ring_items, ascension
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    player.user_id,
                    player.user_name,
                    player.level_index,
                    player.cultivation_type,
                    player.spiritual_root,
                    player.lifespan,
                    player.experience,
                    player.gold,
                    player.state,
                    player.cultivation_start_time,
                    player.last_check_in_date,
                    player.level_up_rate,
                    player.weapon,
                    player.armor,
                    player.main_technique,
                    player.techniques,
                    player.spiritual_qi,
                    player.max_spiritual_qi,
                    player.blood_qi,
                    player.max_blood_qi,
                    player.magic_damage,
                    player.physical_damage,
                    player.magic_defense,
                    player.physical_defense,
                    player.mental_power,
                    player.active_pill_effects,
                    player.permanent_pill_gains,
                    1 if player.has_resurrection_pill else 0,
                    1 if player.has_debuff_shield else 0,
                    player.pills_inventory,
                    player.storage_ring,
                    player.storage_ring_items,
                    int(player.ascension),
                ),
            )
            await conn.execute(
                "INSERT OR REPLACE INTO user_cd (user_id, type, create_time, scheduled_time, extra_data) VALUES (?, 0, 0, 0, '{}')",
                (player.user_id,),
            )
            await conn.execute(
                """
                INSERT OR IGNORE INTO spirit_farm_profiles (user_id, unlocked_plots, soil_level)
                VALUES (?, ?, 1)
                """,
                (player.user_id, initial_plots),
            )

    async def update_player(self, player: Player) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            UPDATE players SET
                user_name = ?, level_index = ?, cultivation_type = ?, spiritual_root = ?,
                lifespan = ?, experience = ?, gold = ?, state = ?, cultivation_start_time = ?,
                last_check_in_date = ?, level_up_rate = ?, weapon = ?, armor = ?,
                main_technique = ?, techniques = ?, spiritual_qi = ?, max_spiritual_qi = ?,
                blood_qi = ?, max_blood_qi = ?, magic_damage = ?, physical_damage = ?,
                magic_defense = ?, physical_defense = ?, mental_power = ?,
                active_pill_effects = ?, permanent_pill_gains = ?,
                has_resurrection_pill = ?, has_debuff_shield = ?,
                pills_inventory = ?, storage_ring = ?, storage_ring_items = ?,
                ascension = ?
            WHERE user_id = ?
            """,
            (
                player.user_name,
                player.level_index,
                player.cultivation_type,
                player.spiritual_root,
                player.lifespan,
                player.experience,
                player.gold,
                player.state,
                player.cultivation_start_time,
                player.last_check_in_date,
                player.level_up_rate,
                player.weapon,
                player.armor,
                player.main_technique,
                player.techniques,
                player.spiritual_qi,
                player.max_spiritual_qi,
                player.blood_qi,
                player.max_blood_qi,
                player.magic_damage,
                player.physical_damage,
                player.magic_defense,
                player.physical_defense,
                player.mental_power,
                player.active_pill_effects,
                player.permanent_pill_gains,
                1 if player.has_resurrection_pill else 0,
                1 if player.has_debuff_shield else 0,
                player.pills_inventory,
                player.storage_ring,
                player.storage_ring_items,
                int(player.ascension),
                player.user_id,
            ),
        )
        await self._maybe_commit()

    async def delete_player_cascade(self, user_id: str) -> bool:
        async with self.transaction() as conn:
            cur = await conn.execute("DELETE FROM players WHERE user_id = ?", (str(user_id),))
            deleted = cur.rowcount > 0
            await conn.execute("DELETE FROM user_cd WHERE user_id = ?", (str(user_id),))
            await conn.execute("DELETE FROM adventure_cooldowns WHERE user_id = ?", (str(user_id),))
            await conn.execute(
                "DELETE FROM pending_gifts WHERE receiver_id = ? OR sender_id = ?",
                (str(user_id), str(user_id)),
            )
            await conn.execute("DELETE FROM combat_cooldowns WHERE user_id = ?", (str(user_id),))
            await conn.execute("DELETE FROM dual_cultivation WHERE user_id = ?", (str(user_id),))
            await conn.execute(
                "DELETE FROM dual_cultivation_requests WHERE from_id = ? OR target_id = ?",
                (str(user_id), str(user_id)),
            )
            await conn.execute("DELETE FROM spirit_farm_plots WHERE user_id = ?", (str(user_id),))
            await conn.execute("DELETE FROM spirit_farm_daily WHERE user_id = ?", (str(user_id),))
            await conn.execute("DELETE FROM spirit_farm_profiles WHERE user_id = ?", (str(user_id),))
            return deleted

    # ==================== UserCd (状态机) ====================

    async def get_user_cd(self, user_id: str) -> UserCd:
        conn = self._require_conn()
        async with conn.execute("SELECT * FROM user_cd WHERE user_id = ?", (str(user_id),)) as cur:
            row = await cur.fetchone()
            if not row:
                return UserCd(user_id=str(user_id))
            try:
                extra = json.loads(row["extra_data"] or "{}")
                if not isinstance(extra, dict):
                    extra = {}
            except json.JSONDecodeError:
                extra = {}
            return UserCd(
                user_id=row["user_id"],
                type=int(row["type"]),
                create_time=int(row["create_time"]),
                scheduled_time=int(row["scheduled_time"]),
                extra_data=extra,
            )

    async def set_user_cd(
        self,
        user_id: str,
        status_type: int,
        scheduled_time: int = 0,
        extra_data: Optional[Dict[str, Any]] = None,
    ) -> None:
        conn = self._require_conn()
        now = int(time.time())
        extra_json = json.dumps(extra_data or {}, ensure_ascii=False)
        await conn.execute(
            """
            INSERT INTO user_cd (user_id, type, create_time, scheduled_time, extra_data)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                type = excluded.type,
                create_time = excluded.create_time,
                scheduled_time = excluded.scheduled_time,
                extra_data = excluded.extra_data
            """,
            (str(user_id), int(status_type), now, int(scheduled_time), extra_json),
        )
        await self._maybe_commit()

    async def clear_user_cd(self, user_id: str) -> None:
        await self.set_user_cd(user_id, UserStatus.IDLE, 0, {})

    async def list_active_adventures(self) -> List[Dict[str, Any]]:
        conn = self._require_conn()
        async with conn.execute(
            """
            SELECT u.user_id, u.create_time, u.scheduled_time, u.extra_data,
                   p.user_name, p.level_index, p.cultivation_type
            FROM user_cd u
            LEFT JOIN players p ON p.user_id = u.user_id
            WHERE u.type = ?
            ORDER BY u.scheduled_time ASC
            """,
            (int(UserStatus.ADVENTURING),),
        ) as cur:
            rows = await cur.fetchall()
            result = []
            for r in rows:
                try:
                    extra = json.loads(r["extra_data"] or "{}")
                except json.JSONDecodeError:
                    extra = {}
                result.append(
                    {
                        "user_id": r["user_id"],
                        "user_name": r["user_name"] or r["user_id"],
                        "level_index": int(r["level_index"] or 0),
                        "cultivation_type": r["cultivation_type"] or "灵修",
                        "create_time": int(r["create_time"]),
                        "scheduled_time": int(r["scheduled_time"]),
                        "extra_data": extra,
                    }
                )
            return result

    # ==================== 历练冷却 ====================

    async def get_adventure_cooldown(self, user_id: str) -> int:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT cooldown_until FROM adventure_cooldowns WHERE user_id = ?",
            (str(user_id),),
        ) as cur:
            row = await cur.fetchone()
            return int(row["cooldown_until"]) if row else 0

    async def set_adventure_cooldown(self, user_id: str, cooldown_until: int) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO adventure_cooldowns (user_id, cooldown_until)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET cooldown_until = excluded.cooldown_until
            """,
            (str(user_id), int(cooldown_until)),
        )
        await self._maybe_commit()

    # ==================== 商店货架 ====================

    async def get_shop_data(self, shop_id: str) -> Tuple[int, List[Dict[str, Any]]]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT last_refresh_time, current_items FROM shop WHERE shop_id = ?",
            (shop_id,),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return 0, []
            try:
                items = json.loads(row["current_items"] or "[]")
                if not isinstance(items, list):
                    items = []
            except json.JSONDecodeError:
                items = []
            return int(row["last_refresh_time"]), items

    async def save_shop_data(
        self, shop_id: str, last_refresh_time: int, items: List[Dict[str, Any]]
    ) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO shop (shop_id, last_refresh_time, current_items)
            VALUES (?, ?, ?)
            ON CONFLICT(shop_id) DO UPDATE SET
                last_refresh_time = excluded.last_refresh_time,
                current_items = excluded.current_items
            """,
            (shop_id, int(last_refresh_time), json.dumps(items, ensure_ascii=False)),
        )
        await self._maybe_commit()

    # ==================== 随身灵田（独立解耦表） ====================

    async def get_or_create_farm_profile(
        self, user_id: str, initial_plots: int = 2
    ) -> SpiritFarmProfile:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT * FROM spirit_farm_profiles WHERE user_id = ?", (str(user_id),)
        ) as cur:
            row = await cur.fetchone()
        if not row:
            await conn.execute(
                """
                INSERT OR IGNORE INTO spirit_farm_profiles (user_id, unlocked_plots, soil_level)
                VALUES (?, ?, 1)
                """,
                (str(user_id), int(initial_plots)),
            )
            await self._maybe_commit()
            return SpiritFarmProfile(user_id=str(user_id), unlocked_plots=initial_plots, soil_level=1)
        try:
            locked = json.loads(row["locked_herbs"] or "[]")
        except (KeyError, json.JSONDecodeError):
            locked = []
        return SpiritFarmProfile(
            user_id=row["user_id"],
            unlocked_plots=int(row["unlocked_plots"]),
            soil_level=int(row["soil_level"]),
            steal_success_count=int(row["steal_success_count"]),
            steal_fail_count=int(row["steal_fail_count"]),
            water_help_count=int(row["water_help_count"]),
            locked_items=[str(n) for n in locked] if isinstance(locked, list) else [],
        )

    async def update_farm_profile(self, profile: SpiritFarmProfile) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO spirit_farm_profiles (
                user_id, unlocked_plots, soil_level,
                steal_success_count, steal_fail_count, water_help_count, locked_herbs
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                unlocked_plots = excluded.unlocked_plots,
                soil_level = excluded.soil_level,
                steal_success_count = excluded.steal_success_count,
                steal_fail_count = excluded.steal_fail_count,
                water_help_count = excluded.water_help_count,
                locked_herbs = excluded.locked_herbs
            """,
            (
                profile.user_id,
                profile.unlocked_plots,
                profile.soil_level,
                profile.steal_success_count,
                profile.steal_fail_count,
                profile.water_help_count,
                json.dumps(profile.locked_items, ensure_ascii=False),
            ),
        )
        await self._maybe_commit()

    async def get_farm_plots(self, user_id: str) -> List[SpiritFarmPlot]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT * FROM spirit_farm_plots WHERE user_id = ? ORDER BY plot_index ASC",
            (str(user_id),),
        ) as cur:
            rows = await cur.fetchall()
            result: List[SpiritFarmPlot] = []
            for r in rows:
                try:
                    stolen_by = json.loads(r["stolen_by"] or "[]")
                except json.JSONDecodeError:
                    stolen_by = []
                try:
                    watered_by = json.loads(r["watered_by"] or "[]")
                except json.JSONDecodeError:
                    watered_by = []
                result.append(
                    SpiritFarmPlot(
                        user_id=r["user_id"],
                        plot_index=int(r["plot_index"]),
                        seed_id=r["seed_id"],
                        plant_time=int(r["plant_time"]),
                        mature_time=int(r["mature_time"]),
                        base_yield=int(r["base_yield"]),
                        stolen_count=int(r["stolen_count"]),
                        stolen_by=stolen_by if isinstance(stolen_by, list) else [],
                        watered_by=watered_by if isinstance(watered_by, list) else [],
                        water_count=int(r["water_count"]),
                        is_withered=bool(r["is_withered"]),
                        pests_cleared_at=int(r["pests_cleared_at"]),
                    )
                )
            return result

    async def save_farm_plot(self, plot: SpiritFarmPlot) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO spirit_farm_plots (
                user_id, plot_index, seed_id, plant_time, mature_time,
                base_yield, stolen_count, stolen_by, watered_by, water_count,
                is_withered, pests_cleared_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, plot_index) DO UPDATE SET
                seed_id = excluded.seed_id,
                plant_time = excluded.plant_time,
                mature_time = excluded.mature_time,
                base_yield = excluded.base_yield,
                stolen_count = excluded.stolen_count,
                stolen_by = excluded.stolen_by,
                watered_by = excluded.watered_by,
                water_count = excluded.water_count,
                is_withered = excluded.is_withered,
                pests_cleared_at = excluded.pests_cleared_at
            """,
            (
                plot.user_id,
                plot.plot_index,
                plot.seed_id,
                plot.plant_time,
                plot.mature_time,
                plot.base_yield,
                plot.stolen_count,
                json.dumps(plot.stolen_by, ensure_ascii=False),
                json.dumps(plot.watered_by, ensure_ascii=False),
                plot.water_count,
                1 if plot.is_withered else 0,
                int(plot.pests_cleared_at),
            ),
        )
        await self._maybe_commit()

    async def delete_farm_plots_above(self, user_id: str, max_plot_index: int) -> None:
        conn = self._require_conn()
        await conn.execute(
            "DELETE FROM spirit_farm_plots WHERE user_id = ? AND plot_index > ?",
            (str(user_id), int(max_plot_index)),
        )
        await self._maybe_commit()

    async def delete_farm_plot(self, user_id: str, plot_index: int) -> None:
        conn = self._require_conn()
        await conn.execute(
            "DELETE FROM spirit_farm_plots WHERE user_id = ? AND plot_index = ?",
            (str(user_id), int(plot_index)),
        )
        await self._maybe_commit()

    async def get_farm_daily(self, user_id: str, day_key: str) -> Tuple[int, int]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT water_count, steal_count FROM spirit_farm_daily WHERE user_id = ? AND day_key = ?",
            (str(user_id), day_key),
        ) as cur:
            row = await cur.fetchone()
            return (int(row["water_count"]), int(row["steal_count"])) if row else (0, 0)

    async def increment_farm_daily(
        self, user_id: str, day_key: str, *, water_delta: int = 0, steal_delta: int = 0
    ) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO spirit_farm_daily (user_id, day_key, water_count, steal_count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, day_key) DO UPDATE SET
                water_count = water_count + excluded.water_count,
                steal_count = steal_count + excluded.steal_count
            """,
            (str(user_id), day_key, int(water_delta), int(steal_delta)),
        )
        await self._maybe_commit()

    async def get_all_farm_summaries(self) -> List[Dict[str, Any]]:
        conn = self._require_conn()
        now = int(time.time())
        async with conn.execute(
            """
            SELECT p.user_id, p.user_name, p.level_index,
                   COALESCE(fp.unlocked_plots, 2) AS unlocked_plots,
                   COALESCE(fp.soil_level, 1) AS soil_level,
                   COALESCE(fp.steal_success_count, 0) AS steal_success_count,
                   COALESCE(fp.steal_fail_count, 0) AS steal_fail_count,
                   COALESCE(fp.water_help_count, 0) AS water_help_count,
                   (SELECT COUNT(*) FROM spirit_farm_plots pl WHERE pl.user_id = p.user_id AND pl.seed_id != '' AND pl.is_withered = 0 AND pl.plot_index <= COALESCE(fp.unlocked_plots, 2)) AS planted_count,
                   (SELECT COUNT(*) FROM spirit_farm_plots pl WHERE pl.user_id = p.user_id AND pl.seed_id != '' AND pl.is_withered = 0 AND pl.plot_index <= COALESCE(fp.unlocked_plots, 2) AND pl.mature_time <= ?) AS mature_count
            FROM players p
            LEFT JOIN spirit_farm_profiles fp ON fp.user_id = p.user_id
            ORDER BY fp.soil_level DESC, fp.unlocked_plots DESC, p.level_index DESC
            """,
            (now,),
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    # ==================== 赠予 / 战斗冷却 / 双修 / 系统键值 ====================

    async def create_pending_gift(
        self,
        receiver_id: str,
        sender_id: str,
        sender_name: str,
        item_name: str,
        count: int,
        ttl_seconds: int = 86400,
    ) -> int:
        conn = self._require_conn()
        now = int(time.time())
        cur = await conn.execute(
            """
            INSERT INTO pending_gifts (receiver_id, sender_id, sender_name, item_name, count, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (str(receiver_id), str(sender_id), sender_name, item_name, int(count), now, now + ttl_seconds),
        )
        await self._maybe_commit()
        return int(cur.lastrowid or 0)

    async def get_pending_gifts(self, receiver_id: str) -> List[Dict[str, Any]]:
        conn = self._require_conn()
        now = int(time.time())
        async with conn.execute(
            """
            SELECT * FROM pending_gifts
            WHERE receiver_id = ? AND expires_at > ?
            ORDER BY id ASC
            """,
            (str(receiver_id), now),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_pending_gift_by_id(self, gift_id: int) -> Optional[Dict[str, Any]]:
        conn = self._require_conn()
        async with conn.execute("SELECT * FROM pending_gifts WHERE id = ?", (int(gift_id),)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def delete_pending_gift(self, gift_id: int) -> None:
        conn = self._require_conn()
        await conn.execute("DELETE FROM pending_gifts WHERE id = ?", (int(gift_id),))
        await self._maybe_commit()

    async def cleanup_expired_requests(self) -> Tuple[int, int]:
        """清理过期赠予和双修请求，返回 (清理赠予数, 清理双修请求数)。"""
        now = int(time.time())
        async with self.transaction() as conn:
            c1 = await conn.execute("DELETE FROM pending_gifts WHERE expires_at <= ?", (now,))
            c2 = await conn.execute("DELETE FROM dual_cultivation_requests WHERE expires_at <= ?", (now,))
            return int(c1.rowcount), int(c2.rowcount)

    async def get_combat_cooldown(self, user_id: str) -> Tuple[int, int]:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT last_duel_time, last_spar_time FROM combat_cooldowns WHERE user_id = ?",
            (str(user_id),),
        ) as cur:
            row = await cur.fetchone()
            return (int(row["last_duel_time"]), int(row["last_spar_time"])) if row else (0, 0)

    async def set_combat_cooldown(
        self, user_id: str, *, duel_time: Optional[int] = None, spar_time: Optional[int] = None
    ) -> None:
        old_duel, old_spar = await self.get_combat_cooldown(user_id)
        new_duel = old_duel if duel_time is None else int(duel_time)
        new_spar = old_spar if spar_time is None else int(spar_time)
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO combat_cooldowns (user_id, last_duel_time, last_spar_time)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                last_duel_time = excluded.last_duel_time,
                last_spar_time = excluded.last_spar_time
            """,
            (str(user_id), new_duel, new_spar),
        )
        await self._maybe_commit()

    async def get_last_dual_time(self, user_id: str) -> int:
        conn = self._require_conn()
        async with conn.execute(
            "SELECT last_dual_time FROM dual_cultivation WHERE user_id = ?",
            (str(user_id),),
        ) as cur:
            row = await cur.fetchone()
            return int(row["last_dual_time"]) if row else 0

    async def set_last_dual_time(self, user_id: str, ts: int) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO dual_cultivation (user_id, last_dual_time)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET last_dual_time = excluded.last_dual_time
            """,
            (str(user_id), int(ts)),
        )
        await self._maybe_commit()

    async def create_dual_request(
        self, from_id: str, from_name: str, target_id: str, ttl_seconds: int = 300
    ) -> int:
        conn = self._require_conn()
        now = int(time.time())
        await conn.execute(
            "DELETE FROM dual_cultivation_requests WHERE from_id = ? AND target_id = ?",
            (str(from_id), str(target_id)),
        )
        cur = await conn.execute(
            """
            INSERT INTO dual_cultivation_requests (from_id, from_name, target_id, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(from_id), from_name, str(target_id), now, now + ttl_seconds),
        )
        await self._maybe_commit()
        return int(cur.lastrowid or 0)

    async def get_latest_dual_request(self, target_id: str) -> Optional[Dict[str, Any]]:
        conn = self._require_conn()
        now = int(time.time())
        async with conn.execute(
            """
            SELECT * FROM dual_cultivation_requests
            WHERE target_id = ? AND expires_at > ?
            ORDER BY id DESC LIMIT 1
            """,
            (str(target_id), now),
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def delete_dual_request(self, req_id: int) -> None:
        conn = self._require_conn()
        await conn.execute("DELETE FROM dual_cultivation_requests WHERE id = ?", (int(req_id),))
        await self._maybe_commit()

    async def get_system_config(self, key: str) -> Optional[str]:
        conn = self._require_conn()
        async with conn.execute("SELECT value FROM system_config WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
            return str(row["value"]) if row else None

    async def set_system_config(self, key: str, value: str) -> None:
        conn = self._require_conn()
        await conn.execute(
            """
            INSERT INTO system_config (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, str(value), int(time.time())),
        )
        await self._maybe_commit()

    async def get_daily_counter(self, user_id: str, action: str, day_key: str) -> int:
        val = await self.get_system_config(f"daily:{action}:{user_id}:{day_key}")
        try:
            return int(val) if val is not None else 0
        except ValueError:
            return 0

    async def increment_daily_counter(self, user_id: str, action: str, day_key: str, delta: int = 1) -> int:
        cur = await self.get_daily_counter(user_id, action, day_key)
        nxt = cur + int(delta)
        await self.set_system_config(f"daily:{action}:{user_id}:{day_key}", str(nxt))
        return nxt
