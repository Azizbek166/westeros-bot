"""
QA testlari (Render loglaridan aniqlangan xatoliklar uchun):
1. Immutable CallbackQuery (query.data = ... olib tashlangani) — def_send_rf_callback & send_rf_callback
2. Dragon release paytida DragonDuel FK (challenger_dragon_id / defender_dragon_id) xatosiz tozalanishi
3. Ranking hubda 5000+ belgilik hisobot Message_too_long bermasligi
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.models import Base
from database import models, crud
from handlers.battle_handler import def_send_rf_callback
from handlers.diplomacy_handler import send_rf_callback
from handlers.ranking_handler import _fit_telegram_limit, show_ranking_hub


class FrozenQuery:
    """python-telegram-bot v20+ CallbackQuery immutability simulyatsiyasi."""

    def __init__(self, data: str, user_id: int):
        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "from_user", SimpleNamespace(id=user_id, full_name="Lord Test"))
        object.__setattr__(self, "answer", AsyncMock())
        object.__setattr__(self, "edit_message_text", AsyncMock())
        object.__setattr__(self, "message", SimpleNamespace(reply_text=AsyncMock()))

    @property
    def data(self):
        return self._data

    @data.setter
    def data(self, _value):
        raise AttributeError("Attribute 'data' of class 'CallbackQuery' can't be set!")


class TestProductionLogBugfixes(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_01_def_send_rf_and_send_rf_with_immutable_callback_query(self):
        async with self.SessionLocal() as session:
            house = models.House(id=1, code="stark", name="Stark", emoji="🐺", region="The North")
            user = models.User(id=10, telegram_id=700001, username="stark_lord", full_name="Eddard", house_id=1)
            army = models.Army(user_id=10, infantry=500, archers=200, cavalry=100, spearmen=100, special_troops=10)
            terr = models.Territory(id=1, code="winterfell", name="Winterfell", region="North", castle_name="Winterfell", owner_house_id=1)
            session.add_all([house, user, army, terr])
            await session.commit()

        q1 = FrozenQuery("def_send_rf:1:100", 700001)
        upd1 = SimpleNamespace(callback_query=q1, effective_user=q1.from_user)
        ctx1 = SimpleNamespace(bot=None)

        with patch("handlers.battle_handler.AsyncSessionLocal", self.SessionLocal):
            await def_send_rf_callback(upd1, ctx1)

        q1.edit_message_text.assert_awaited()
        async with self.SessionLocal() as session:
            t_after = await session.get(models.Territory, 1)
            a_after = (await session.execute(models.Army.__table__.select().where(models.Army.user_id == 10))).first()
            # Garnizonga 100 ta qo'shilgan bo'lishi kerak (default 200+100+50+50 = 400 -> 500)
            tot_g = (t_after.garrison_infantry or 0) + (t_after.garrison_archers or 0) + (t_after.garrison_cavalry or 0) + (t_after.garrison_spearmen or 0)
            self.assertGreater(tot_g, 0)
            self.assertEqual(a_after.infantry + a_after.archers + a_after.cavalry + a_after.spearmen, 800)

        q2 = FrozenQuery("send_rf:1", 700001)
        upd2 = SimpleNamespace(callback_query=q2, effective_user=q2.from_user)
        with patch("handlers.battle_handler.AsyncSessionLocal", self.SessionLocal):
            await send_rf_callback(upd2, ctx1)
        q2.edit_message_text.assert_awaited()

    async def test_02_release_dragon_with_dragon_duel_fk(self):
        async with self.SessionLocal() as session:
            u1 = models.User(id=1, telegram_id=800001, username="u1", full_name="U1")
            u2 = models.User(id=2, telegram_id=800002, username="u2", full_name="U2")
            session.add_all([u1, u2])
            await session.flush()

            d1 = models.Dragon(id=11, user_id=1, name="Caraxes", grade="A", stage="adult", level=10, power=8000)
            d2 = models.Dragon(id=12, user_id=2, name="Syrax", grade="B", stage="adult", level=8, power=5000)
            session.add_all([d1, d2])
            await session.flush()

            duel_as_challenger = models.DragonDuel(
                challenger_user_id=1, challenger_dragon_id=11,
                defender_user_id=2, defender_dragon_id=12,
                status="completed", winner_dragon_id=11, winner_user_id=1,
            )
            duel_as_defender = models.DragonDuel(
                challenger_user_id=2, challenger_dragon_id=12,
                defender_user_id=1, defender_dragon_id=11,
                status="completed", winner_dragon_id=12, winner_user_id=2,
            )
            session.add_all([duel_as_challenger, duel_as_defender])
            await session.commit()

            ok, msg = await crud.release_user_dragon(session, 800001, 11)
            self.assertTrue(ok, msg)
            self.assertIsNone(await session.get(models.Dragon, 11))

    async def test_03_ranking_hub_long_text_fits_telegram_limit(self):
        long_board = "\n".join([f"{i}. Lord_{i} — **{i * 100:,}** 🏆" for i in range(1, 200)])
        self.assertGreater(len(long_board), 5000)
        fitted = _fit_telegram_limit(long_board)
        self.assertLessEqual(len(fitted), 3950)

        async with self.SessionLocal() as session:
            session.add(models.EventState(event_name="last_weekly_leaderboard", data_json=long_board, is_active=True))
            await session.commit()

        q = FrozenQuery("rank_cat:last_week:all", 900001)
        with patch("handlers.ranking_handler.AsyncSessionLocal", self.SessionLocal):
            await show_ranking_hub(q, 900001, category="last_week", period="all", is_message=False, is_group=False)

        q.edit_message_text.assert_awaited_once()
        sent_text = q.edit_message_text.call_args.args[0]
        self.assertLessEqual(len(sent_text), 4096)


if __name__ == "__main__":
    unittest.main()
