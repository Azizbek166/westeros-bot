"""
Regression tests for:
1. P2P trade loophole fix (crud.create_house_trade enforces validate_market_trade_offer)
2. Atomic troop deduction in crud.create_battle_march & dispatch_march_service
3. process_hourly_tick income/upkeep/starvation & concurrency safety
"""
import asyncio
import os
import sys
import unittest
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.models import Base
from database import models, crud
from core.economy_engine import calculate_hourly_income, process_hourly_tick
from services.battle_service import dispatch_march_service


class TestTroopDuplicationAndTradeFixes(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_01_create_house_trade_blocks_unfair_transfers(self):
        async with self.SessionLocal() as session:
            h1 = models.House(id=1, code="h1", name="House One", emoji="🐺", region="North")
            u1 = models.User(id=1, telegram_id=1001, full_name="Lord One", house_id=1, gold=1000, food=5000, iron=1000)
            session.add_all([h1, u1])
            await session.commit()

            # Exploit: 1 food -> 5,000,000 gold must be blocked
            ok_bad, msg_bad, trade_bad = await crud.create_house_trade(session, 1, "food", 1, "gold", 5_000_000)
            self.assertFalse(ok_bad)
            self.assertIsNone(trade_bad)
            self.assertIn("nisbati nomutanosib", msg_bad)

            u1_after = await session.get(models.User, 1)
            self.assertEqual(u1_after.food, 5000)

            # Fair trade preset: 500 food -> 250 gold must pass
            ok_good, _, trade_good = await crud.create_house_trade(session, 1, "food", 500, "gold", 250)
            self.assertTrue(ok_good)
            self.assertIsNotNone(trade_good)

            u1_after2 = await session.get(models.User, 1)
            self.assertEqual(u1_after2.food, 4500)

    async def test_02_create_battle_march_prevents_double_spend(self):
        async with self.SessionLocal() as session:
            h1 = models.House(id=1, code="h1", name="House One", emoji="🐺", region="North")
            h2 = models.House(id=2, code="h2", name="House Two", emoji="🦁", region="West")
            u1 = models.User(id=1, telegram_id=1001, full_name="Attacker", house_id=1)
            army = models.Army(user_id=1, infantry=500, archers=200, cavalry=100, spearmen=100, special_troops=10)
            t1 = models.Territory(id=1, code="t1", name="Castle One", region="North", castle_name="C1", owner_house_id=1)
            t2 = models.Territory(id=2, code="t2", name="Castle Two", region="West", castle_name="C2", owner_house_id=2)
            ev = models.EventState(event_name="war_mode", is_active=True, data_json="{}")
            session.add_all([h1, h2, u1, army, t1, t2, ev])
            await session.commit()

            # First 100% march succeeds
            march1 = await crud.create_battle_march(
                session=session,
                attacker_user_id=1,
                source_territory_id=2,
                target_territory_id=2,
                infantry=500,
                archers=200,
                cavalry=100,
                spearmen=100,
                special_troops=10,
                character_id=None,
                duration_minutes=5,
            )
            self.assertIsNotNone(march1.id)

            # Second march attempting to send same troops must raise ValueError
            with self.assertRaises(ValueError):
                await crud.create_battle_march(
                    session=session,
                    attacker_user_id=1,
                    source_territory_id=2,
                    target_territory_id=2,
                    infantry=500,
                    archers=200,
                    cavalry=100,
                    spearmen=100,
                    special_troops=10,
                    character_id=None,
                    duration_minutes=5,
                )

            # dispatch_march_service handles insufficient troops cleanly
            ok, msg, data, _ = await dispatch_march_service(session, 1, 2, percent=100)
            self.assertFalse(ok)
            self.assertIsNone(data)

    async def test_03_process_hourly_tick_matches_income_and_starvation(self):
        async with self.SessionLocal() as session:
            h1 = models.House(id=1, code="h1", name="House One", emoji="🐺", region="North")
            u1 = models.User(id=1, telegram_id=1001, full_name="Rich", house_id=1, gold=100, food=1000, iron=50)
            u2 = models.User(id=2, telegram_id=1002, full_name="Starving", house_id=None, gold=0, food=0, iron=0)
            a1 = models.Army(user_id=1, infantry=10, archers=0, cavalry=0, spearmen=0, special_troops=0)
            a2 = models.Army(user_id=2, infantry=1000, archers=400, cavalry=200, spearmen=200, special_troops=100)
            t1 = models.Territory(id=1, code="t1", name="Winterfell", region="North", castle_name="WF", owner_house_id=1, gold_income=80, food_income=120, iron_income=40)
            session.add_all([h1, u1, u2, a1, a2, t1])
            await session.commit()

            expected_inc = await calculate_hourly_income(session, u1)
            await process_hourly_tick(session)

            u1_after = await session.get(models.User, 1)
            u2_after = await session.get(models.User, 2)
            a2_after = (await session.execute(select(models.Army).where(models.Army.user_id == 2))).scalar_one()

            self.assertEqual(u1_after.gold, 100 + expected_inc["gold"])
            self.assertEqual(u1_after.iron, 50 + expected_inc["iron"])
            self.assertEqual(u2_after.food, 0)
            self.assertEqual(a2_after.infantry, 950)
            self.assertEqual(a2_after.archers, 380)
            self.assertEqual(a2_after.cavalry, 190)
            self.assertEqual(a2_after.spearmen, 190)
            self.assertEqual(a2_after.special_troops, 95)

    async def test_04_reinforce_and_withdraw_conserves_troops(self):
        async with self.SessionLocal() as session:
            h1 = models.House(id=1, code="h1", name="House One", emoji="🐺", region="North", lord_user_id=1001)
            u1 = models.User(id=1, telegram_id=1001, full_name="Lord One", house_id=1, rank="king")
            a1 = models.Army(user_id=1, infantry=1000, archers=500, cavalry=200, spearmen=300, special_troops=50)
            t1 = models.Territory(id=1, code="t1", name="Winterfell", region="North", castle_name="WF", owner_house_id=1, garrison_infantry=0, garrison_archers=0, garrison_cavalry=0, garrison_spearmen=0)
            session.add_all([h1, u1, a1, t1])
            await session.commit()

            ok1, _, _ = await crud.send_castle_reinforcements_proportional(session, 1, 1, send_all=True)
            self.assertTrue(ok1)

            a1_mid = (await session.execute(select(models.Army).where(models.Army.user_id == 1))).scalar_one()
            t1_mid = await session.get(models.Territory, 1)
            self.assertEqual(a1_mid.infantry + a1_mid.archers + a1_mid.cavalry + a1_mid.spearmen, 0)
            self.assertEqual(a1_mid.special_troops, 50)
            self.assertEqual(t1_mid.garrison_infantry, 1000)

            ok2, _, _ = await crud.withdraw_castle_reinforcements(session, 1, 1, withdraw_all=True)
            self.assertTrue(ok2)

            a1_end = (await session.execute(select(models.Army).where(models.Army.user_id == 1))).scalar_one()
            t1_end = await session.get(models.Territory, 1)
            self.assertEqual(a1_end.infantry, 1000)
            self.assertEqual(a1_end.archers, 500)
            self.assertEqual(a1_end.cavalry, 200)
            self.assertEqual(a1_end.spearmen, 300)
            self.assertEqual(t1_end.garrison_infantry + t1_end.garrison_archers + t1_end.garrison_cavalry + t1_end.garrison_spearmen, 0)


if __name__ == "__main__":
    unittest.main()
