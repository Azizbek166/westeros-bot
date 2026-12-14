"""
Jonli Neon `system_error_logs` dan aniqlangan haqiqiy ishlab chiqarish xatolari uchun QA regressiya testlari:
1. donate_patrons -> DonationRequest.price_uzs (AttributeError: amount_uzs yo'q edi)
2. dragon_tourney_menu -> MissingGreenlet (get_or_create_daily_dragon_tourney lazy-load)
3. menu_halloffame -> Can't parse entities (unescaped nomlar/xonadonlar)
4. menu_main -> There is no text in the message to edit (video/GIF/photo) va Message is not modified
5. menu_tourney -> Message is too long (60+ ishtirokchi)
6. _safe_dragon_answer -> 200-belgi alert cheklovidan oshib Message_too_long bermaslik
"""
import os
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from telegram.error import BadRequest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import crud, models
from database.models import Base
from handlers.donate_handler import donate_patrons_callback
from handlers.dragon_duel_handler import dragon_tourney_menu_callback
from handlers.dragon_handler import _safe_dragon_answer
from handlers.season_handler import show_hall_of_fame_menu
from handlers.start_handler import _safe_menu_send_or_edit
from handlers.tourney_handler import tourney_menu_callback


class TestLiveErrorLogBugfixes(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def test_01_donate_patrons_uses_price_uzs_cleanly(self):
        async with self.SessionLocal() as session:
            u = models.User(telegram_id=610001, username="patron_lord", full_name="Lord_Patron")
            session.add(u)
            await session.flush()
            session.add(
                models.DonationRequest(
                    user_id=u.id,
                    telegram_id=u.telegram_id,
                    user_full_name=u.full_name,
                    user_username=u.username,
                    tier_id="vip_25k",
                    tier_name="25K VIP",
                    price_uzs=25000,
                    status="approved",
                )
            )
            await session.commit()

        query = SimpleNamespace(
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()),
        )
        update = SimpleNamespace(callback_query=query)
        context = SimpleNamespace()

        with patch("handlers.donate_handler.AsyncSessionLocal", self.SessionLocal):
            await donate_patrons_callback(update, context)

        query.edit_message_text.assert_awaited()
        sent_text = query.edit_message_text.call_args.args[0]
        self.assertIn("25,000 so'm", sent_text)

    async def test_02_dragon_tourney_menu_no_missing_greenlet(self):
        async with self.SessionLocal() as session:
            u = models.User(telegram_id=610002, username="dragon_lord", full_name="Dragon Lord")
            session.add(u)
            await session.commit()

        query = SimpleNamespace(
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(reply_text=AsyncMock()),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=610002, full_name="Dragon Lord", username="dragon_lord"),
            message=None,
        )
        context = SimpleNamespace()

        with patch("handlers.dragon_duel_handler.AsyncSessionLocal", self.SessionLocal):
            await dragon_tourney_menu_callback(update, context)

        query.edit_message_text.assert_awaited()
        self.assertIn("KUNLIK AVTOMATIK AJDARLAR TURNIRI", query.edit_message_text.call_args.args[0])

    async def test_03_hall_of_fame_escapes_special_markdown_chars(self):
        async with self.SessionLocal() as session:
            session.add(
                models.HallOfFame(
                    season_number=1,
                    king_name="Lord_Dark_[Test]*",
                    winner_house_name="House_Stark",
                    top_warrior_name="Botir_Warrior",
                    top_warrior_prestige=999,
                    concluded_at=datetime.utcnow(),
                )
            )
            await session.commit()

        target = SimpleNamespace(edit_message_text=AsyncMock())
        with patch("handlers.season_handler.AsyncSessionLocal", self.SessionLocal):
            await show_hall_of_fame_menu(target, 610003)

        target.edit_message_text.assert_awaited()
        rendered = target.edit_message_text.call_args.args[0]
        self.assertIn(r"Lord\_Dark\_\[Test\]\*", rendered)
        self.assertIn(r"House\_Stark", rendered)
        self.assertIn(r"Botir\_Warrior", rendered)

    async def test_04_menu_main_handles_video_animation_and_not_modified(self):
        # Video/GIF xabarida edit_message_text o'rniga delete + send_message ishlatilishi shart
        chat_mock = SimpleNamespace(send_message=AsyncMock())
        msg_video = SimpleNamespace(
            text=None,
            photo=None,
            video=SimpleNamespace(file_id="vid123"),
            animation=None,
            document=None,
            audio=None,
            sticker=None,
            delete=AsyncMock(),
            chat=chat_mock,
        )
        query_v = SimpleNamespace(message=msg_video, edit_message_text=AsyncMock())
        await _safe_menu_send_or_edit(query_v, "Menu text", None)
        msg_video.delete.assert_awaited()
        chat_mock.send_message.assert_awaited()
        query_v.edit_message_text.assert_not_called()

        # Message is not modified xatosi jimgina yutilishi shart
        msg_txt = SimpleNamespace(
            text="Old",
            photo=None,
            video=None,
            animation=None,
            document=None,
            audio=None,
            sticker=None,
        )
        query_same = SimpleNamespace(
            message=msg_txt,
            edit_message_text=AsyncMock(side_effect=BadRequest("Message is not modified")),
        )
        await _safe_menu_send_or_edit(query_same, "Old", None)

    async def test_05_tourney_menu_caps_long_participant_list_and_dragon_alert_cap(self):
        async with self.SessionLocal() as session:
            u = models.User(telegram_id=610005, username="tourney_u", full_name="Tourney U", gold=5000)
            session.add(u)
            await session.flush()
            tr = models.Tournament(name="Great Tourney", status="active", prize_pool=10000)
            session.add(tr)
            await session.flush()
            for i in range(65):
                session.add(
                    models.TournamentParticipant(
                        tournament_id=tr.id,
                        user_id=u.id + i,
                        fighter_name=f"SuperLongKnightNameNumber_{i:02d}_HouseTester",
                        fighter_power=100 + i,
                    )
                )
            await session.commit()

        query = SimpleNamespace(
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
            message=SimpleNamespace(text="old", photo=None, video=None, animation=None, reply_text=AsyncMock()),
        )
        update = SimpleNamespace(
            callback_query=query,
            effective_user=SimpleNamespace(id=610005),
            effective_message=None,
        )
        with patch("handlers.tourney_handler.AsyncSessionLocal", self.SessionLocal):
            await tourney_menu_callback(update, SimpleNamespace())

        query.edit_message_text.assert_awaited()
        sent = query.edit_message_text.call_args.args[0]
        self.assertLessEqual(len(sent), 3950)
        self.assertIn("va yana 40 nafar ritsar", sent)

        # _safe_dragon_answer 200 belgidan uzun xabarda alertni qisqartirib chatga yuborishi shart
        long_msg = "❌ Shartlar:\n" + ("• Qal'a 5-daraja, Temir koni 5-daraja, Don tegirmoni 5-daraja kerak!\n" * 5)
        q_drg = SimpleNamespace(answer=AsyncMock(), message=SimpleNamespace(reply_text=AsyncMock()))
        await _safe_dragon_answer(q_drg, long_msg, show_alert=True)
        q_drg.answer.assert_awaited()
        self.assertLessEqual(len(q_drg.answer.call_args.args[0]), 195)
        q_drg.message.reply_text.assert_awaited()


if __name__ == "__main__":
    unittest.main()
