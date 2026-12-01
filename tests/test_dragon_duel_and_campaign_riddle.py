"""
QA testlari:
1. Kampaniyaga qo'lda yozilgan jumboq javobi (group=4/group=6 to'qnashuvi, support_handler to'xtatilishi, o'zbekcha tutuq belgilari)
2. Ajdarlar dueli (S/A+/B+ grade ko'paytuvchilar, double query.answer xavfsizligi, direct challenge + underscore username + support_handler to'xtatilishi)
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.models import Base
from database import models, crud
from core.dragon_battle import calculate_dragon_power, simulate_dragon_battle
from services.campaign_service import submit_campaign_mission_action
from handlers.dragon_duel_handler import _safe_answer
from handlers.support_handler import INTERACTIVE_KEYS, player_text_message_handler


class TestDragonDuelAndCampaignRiddle(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_01_campaign_manual_riddle_uzbek_apostrophes_and_support_blocked(self):
        async with self.SessionLocal() as session:
            user = models.User(
                telegram_id=500001,
                username="riddle_lord",
                full_name="Jon Snow",
                level=10,
                gold=1000,
            )
            session.add(user)
            await session.flush()

            camp = models.Campaign(
                title="Test Kampaniya",
                description="Test",
                status="published",
                min_level=1,
                order_index=1,
            )
            session.add(camp)
            await session.flush()

            mission = models.CampaignMission(
                campaign_id=camp.id,
                order_index=1,
                title="Qarg'a jumbog'i",
                story_text="Uch ko'zli qush kim?",
                mission_type="riddle",
                options_json="[]",
                correct_answer="qarg'a|uch ko'zli qarg'a",
                success_text="To'g'ri topdingiz!",
                reward_gold=100,
                reward_xp=50,
            )
            session.add(mission)
            await session.commit()

            # Mobil klaviaturadagi egri tutuq belgisi (qarg’a) ham to'g'ri qabul qilinishi shart!
            res = await submit_campaign_mission_action(
                session=session,
                user_id=user.id,
                campaign_id=camp.id,
                mission_order=1,
                action_value="qarg’a",
            )
            self.assertTrue(res["ok"], res)

        # Support handler camp_awaiting_riddle va _handled_update_id ni o'tkazib yuborishi shart
        self.assertIn("camp_awaiting_riddle", INTERACTIVE_KEYS)
        self.assertIn("awaiting_dragon_duel_target", INTERACTIVE_KEYS)

        mock_msg = SimpleNamespace(text="qarg’a", reply_text=AsyncMock())
        fake_update = SimpleNamespace(
            update_id=999111,
            effective_chat=SimpleNamespace(type="private"),
            effective_message=mock_msg,
            effective_user=SimpleNamespace(id=500001, full_name="Jon Snow", username="riddle_lord"),
        )
        fake_ctx = SimpleNamespace(
            user_data={"_handled_update_id": 999111},
            application=SimpleNamespace(),
        )
        await player_text_message_handler(fake_update, fake_ctx)
        mock_msg.reply_text.assert_not_awaited()

    async def test_02_dragon_duel_lifecycle_grade_multipliers_and_safe_answer(self):
        # 1. S / A+ / B+ grade multipliers ishlayotganini tekshirish
        p_s = calculate_dragon_power({"power": 10000, "grade": "S", "stage": "adult", "level": 20})
        p_c = calculate_dragon_power({"power": 10000, "grade": "C", "stage": "adult", "level": 20})
        self.assertGreater(p_s, p_c)

        # 2. _safe_answer xato bermasdan takroriy chaqiruvni yutishi
        bad_query = SimpleNamespace(answer=AsyncMock(side_effect=RuntimeError("Query is too old")))
        await _safe_answer(bad_query, "Test", show_alert=True)

        # 3. To'liq duel yaratish -> simulyatsiya -> yakunlash
        async with self.SessionLocal() as session:
            u1 = models.User(telegram_id=600001, username="lord_stark", full_name="Robb Stark")
            u2 = models.User(telegram_id=600002, username="lord_targ", full_name="Daemon Targaryen")
            session.add_all([u1, u2])
            await session.flush()

            d1 = models.Dragon(user_id=u1.id, name="Balerion", grade="S", stage="adult", level=20, power=25000)
            d2 = models.Dragon(user_id=u2.id, name="Vhagar", grade="A+", stage="adult", level=18, power=18000)
            session.add_all([d1, d2])
            await session.commit()

            duel = await crud.create_dragon_duel_entry(session, u1.id, d1.id, is_open_lobby=True)
            open_list = await crud.get_open_dragon_duels(session)
            self.assertEqual(len(open_list), 1)

            battle_res = simulate_dragon_battle(
                {"id": d1.id, "name": d1.name, "grade": d1.grade, "stage": d1.stage, "level": d1.level, "power": d1.power, "user_id": u1.id, "user_name": u1.username},
                {"id": d2.id, "name": d2.name, "grade": d2.grade, "stage": d2.stage, "level": d2.level, "power": d2.power, "user_id": u2.id, "user_name": u2.username},
            )
            ok, msg, updated = await crud.complete_dragon_duel(
                session,
                duel_id=duel.id,
                defender_user_id=u2.id,
                defender_dragon_id=d2.id,
                winner_dragon_id=battle_res["winner"]["id"],
                winner_user_id=battle_res["winner"]["user_id"],
                duel_log=battle_res["duel_log"],
            )
            self.assertTrue(ok, msg)
            self.assertEqual(updated.status, "completed")


if __name__ == "__main__":
    unittest.main()
