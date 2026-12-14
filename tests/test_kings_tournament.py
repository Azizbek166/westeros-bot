"""
QA testlari — 👑 KING'S TOURNAMENT (7 kunlik intellektual chempionat):
- 40 ishtirokchi limiti va saralash zanjiri (40 -> 32 -> 24 -> 20 -> 12 -> 8 -> 4 -> 1)
- Barcha 7 kunlik bosqich mexanikalari (Grand Quiz, Character Hunt, Quick Questions 15s,
  Riddle Chain ketma-ket qulf, Who Am I? Ha/Yo'q, Survival Challenge 3 jon / -15 jarima,
  Grand Final 4 raund + Tie-breaker)
- Reyting ballari (100/80/65/50/10-40), idempotent yakunlash, Top 4 unvonlari
- Avto-jadval (1 hafta Dushanba->Yakshanba) va support_handler bilan to'qnashmaslik
"""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.kings_tournament_data import (
    CHARACTER_HUNT_POOL,
    GRAND_FINAL_LOGIC_TRIALS,
    GRAND_FINAL_MYSTERY_CHARACTERS,
    KINGS_LAST_QUESTION,
    KT_FINAL_TITLES,
    RIDDLE_CHAIN_POOL,
    WHO_AM_I_CHARACTERS,
)
from database import models
from database.models import Base
from handlers.kings_tournament_handler import kt_text_input_handler
from handlers.support_handler import INTERACTIVE_KEYS, player_text_message_handler
from services import kings_tournament_service as kt_svc
from services.title_service import seed_default_titles


def _find_by_id(pool, item_id):
    for x in pool:
        if x["id"] == item_id:
            return x
    return None


class TestKingsTournamentFullLifecycle(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.SessionLocal = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        async with self.SessionLocal() as session:
            await seed_default_titles(session)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def _seed_players(self, session: AsyncSession, count: int = 42):
        users = []
        for idx in range(1, count + 1):
            u = models.User(
                telegram_id=910000 + idx,
                username=f"lord_{idx}",
                full_name=f"Lord Tester {idx}",
                level=10,
                gold=1000,
            )
            session.add(u)
            users.append(u)
        await session.commit()
        return users

    async def test_01_full_7_day_tournament_40_players_and_titles(self):
        async with self.SessionLocal() as session:
            users = await self._seed_players(session, 42)
            ok, msg, t = await kt_svc.create_kings_tournament(
                session,
                organizer_tg_id=1,
                organizer_name="Qirol Boshlovchi",
                start_date_str="2026-12-14",
                title="👑 KING'S TOURNAMENT #1",
            )
            self.assertTrue(ok, msg)
            self.assertEqual(t.final_date, "2026-12-20")  # 7 kun (Dushanba -> Yakshanba)

            # 40 ta joy limiti tekshiruvi
            for i in range(40):
                j_ok, j_msg, _ = await kt_svc.register_participant(session, t.id, users[i])
                self.assertTrue(j_ok, j_msg)

            over_ok, over_msg, _ = await kt_svc.register_participant(session, t.id, users[40])
            self.assertFalse(over_ok)
            self.assertIn("40", over_msg)

            # 1 kishi chiqib, 41-o'yinchi kirib ko'radi
            l_ok, _ = await kt_svc.unregister_participant(session, t.id, users[39].id)
            self.assertTrue(l_ok)
            re_ok, _, _ = await kt_svc.register_participant(session, t.id, users[40])
            self.assertTrue(re_ok)
            active_users = users[:39] + [users[40]]

            # ---------------- DAY 1: GRAND QUIZ (40 -> 32) ----------------
            s_ok, s_msg, t = await kt_svc.start_tournament_day(session, t.id, 1, duration_minutes=180)
            self.assertTrue(s_ok, s_msg)

            for rank_i, u in enumerate(active_users):
                part = await kt_svc.get_participant(session, t.id, u.id)
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                qs = state["questions"]
                self.assertEqual(len(qs), 20)
                correct_target = max(0, 20 - (rank_i // 2)) if rank_i < 35 else 0
                for q_i, q in enumerate(qs):
                    choice = int(q["ans"]) if q_i < correct_target else (int(q["ans"]) + 1) % len(q["opts"])
                    await kt_svc.submit_quiz_choice(session, t.id, u.id, 1, q_i, choice)

            c_ok, msg1, res1 = await kt_svc.close_and_rank_day(session, t.id, 1)
            self.assertTrue(c_ok)
            self.assertEqual(sum(1 for r in res1["summary"] if r["advanced"]), 32)
            # Kanal xabarida 32 nafar o'tgan ishtirokchining BARCHASI (15 ta bilan kesilmasdan!) bo'lishi shart
            joined_chunks = "\n".join(res1["chunks"])
            self.assertIn("O'TGANLAR (32 nafar)", joined_chunks)
            for idx_adv in range(32):
                adv_row = res1["summary"][idx_adv]
                self.assertIn(adv_row["name"], joined_chunks)
            for ch_part in res1["chunks"]:
                self.assertLessEqual(len(ch_part), 3900)
            # Reyting ballari: 1-o'rin 100, 2-o'rin 80, 3-o'rin 65, 4-10 o'rin 50
            self.assertEqual(res1["summary"][0]["rating_points"], 100)
            self.assertEqual(res1["summary"][1]["rating_points"], 80)
            self.assertEqual(res1["summary"][2]["rating_points"], 65)
            self.assertEqual(res1["summary"][3]["rating_points"], 50)

            # Idempotency: 1-kunni qayta yopish reytingni ikki marta qo'shmaydi
            again_ok, _, _ = await kt_svc.close_and_rank_day(session, t.id, 1)
            self.assertFalse(again_ok)

            # Day 1 yopilgandan keyin yangi o'yinchi kira olmaydi
            late_ok, _, _ = await kt_svc.register_participant(session, t.id, users[41])
            self.assertFalse(late_ok)

            # ---------------- DAY 2: CHARACTER HUNT (32 -> 24) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 2)
            lb1 = await kt_svc.get_day_leaderboard(session, t.id, 1)
            day2_parts = [p for p, _ in lb1 if p.status == "active"]
            self.assertEqual(len(day2_parts), 32)

            for idx_u, part in enumerate(day2_parts):
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                solve_cnt = 5 if idx_u < 26 else 1
                if idx_u == 1:
                    await kt_svc.reveal_next_clue(session, t.id, part.user_id, 2)
                    await kt_svc.reveal_next_clue(session, t.id, part.user_id, 2)
                for char_id in state["items"][:solve_cnt]:
                    char_obj = _find_by_id(CHARACTER_HUNT_POOL, char_id)
                    await kt_svc.submit_text_answer(session, t.id, part.user_id, 2, char_obj["aliases"][0])

            _, _, res2 = await kt_svc.close_and_rank_day(session, t.id, 2)
            self.assertEqual(sum(1 for r in res2["summary"] if r["advanced"]), 24)

            # ---------------- DAY 3: QUICK QUESTIONS 15s TIMEOUT (24 -> 20) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 3)
            lb2 = await kt_svc.get_day_leaderboard(session, t.id, 2)
            day3_parts = [p for p, _ in lb2 if p.status == "active"]
            self.assertEqual(len(day3_parts), 24)

            for idx_u, part in enumerate(day3_parts):
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                qs = state["questions"]
                self.assertEqual(len(qs), 20)
                if idx_u == 23:
                    # 15 soniyadan kechikkan javob tekshiruvi (hatto to'g'ri variant bosilsa ham 0 ball!)
                    state["q_sent_ts"] = (datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=20)).timestamp()
                    prog.state_json = json.dumps(state, ensure_ascii=False)
                    await session.commit()
                    t_ok, t_msg, prog_after = await kt_svc.submit_quiz_choice(
                        session, t.id, part.user_id, 3, 0, int(qs[0]["ans"])
                    )
                    self.assertTrue(t_ok)
                    self.assertIn("vaqt tugadi", t_msg.lower())
                    self.assertEqual(prog_after.raw_score, 0)
                    continue

                correct_cnt = 20 - min(18, idx_u)
                for q_i, q in enumerate(qs):
                    choice = int(q["ans"]) if q_i < correct_cnt else (int(q["ans"]) + 1) % len(q["opts"])
                    await kt_svc.submit_quiz_choice(session, t.id, part.user_id, 3, q_i, choice)

            _, _, res3 = await kt_svc.close_and_rank_day(session, t.id, 3)
            self.assertEqual(sum(1 for r in res3["summary"] if r["advanced"]), 20)

            # ---------------- DAY 4: RIDDLE CHAIN (20 -> 12) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 4)
            lb3 = await kt_svc.get_day_leaderboard(session, t.id, 3)
            day4_parts = [p for p, _ in lb3 if p.status == "active"]
            self.assertEqual(len(day4_parts), 20)

            for idx_u, part in enumerate(day4_parts):
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                riddles = state["items"]
                self.assertEqual(len(riddles), 7)

                # Ketma-ket qulf: noto'g'ri javob berilsa idx oshmaydi!
                if idx_u == 0:
                    w_ok, w_msg, prog_w = await kt_svc.submit_text_answer(session, t.id, part.user_id, 4, "mutlaqo xato")
                    self.assertTrue(w_ok)
                    self.assertIn("keyingi jumboq faqat shu jumboq", w_msg.lower())
                    self.assertEqual(json.loads(prog_w.state_json)["idx"], 0)
                    await kt_svc.use_riddle_hint(session, t.id, part.user_id)

                solve_riddles = 7 if idx_u < 14 else 2
                for rid_id in riddles[:solve_riddles]:
                    rid = _find_by_id(RIDDLE_CHAIN_POOL, rid_id)
                    await kt_svc.submit_text_answer(session, t.id, part.user_id, 4, rid["aliases"][0])

            _, _, res4 = await kt_svc.close_and_rank_day(session, t.id, 4)
            self.assertEqual(sum(1 for r in res4["summary"] if r["advanced"]), 12)

            # ---------------- DAY 5: WHO AM I? (12 -> 8) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 5)
            lb4 = await kt_svc.get_day_leaderboard(session, t.id, 4)
            day5_parts = [p for p, _ in lb4 if p.status == "active"]
            self.assertEqual(len(day5_parts), 12)

            for idx_u, part in enumerate(day5_parts):
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                items = state["items"]
                if idx_u == 0:
                    q1_ok, q1_msg, _ = await kt_svc.ask_who_am_i_question(session, t.id, part.user_id, "alive_end")
                    self.assertTrue(q1_ok, q1_msg)
                    q2_ok, q2_msg, _ = await kt_svc.ask_who_am_i_question(session, t.id, part.user_id, "U Stark oilasidanmi?")
                    self.assertTrue(q2_ok, q2_msg)

                solve_wai = len(items) if idx_u < 9 else 1
                for ch_id in items[:solve_wai]:
                    ch = _find_by_id(WHO_AM_I_CHARACTERS, ch_id)
                    await kt_svc.submit_text_answer(session, t.id, part.user_id, 5, ch["aliases"][0])

            _, _, res5 = await kt_svc.close_and_rank_day(session, t.id, 5)
            self.assertEqual(sum(1 for r in res5["summary"] if r["advanced"]), 8)

            # ---------------- DAY 6: SURVIVAL CHALLENGE (8 -> 4) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 6)
            lb5 = await kt_svc.get_day_leaderboard(session, t.id, 5)
            day6_parts = [p for p, _ in lb5 if p.status == "active"]
            self.assertEqual(len(day6_parts), 8)

            for idx_u, part in enumerate(day6_parts):
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part)
                state = json.loads(prog.state_json)
                qs = state["questions"]
                self.assertEqual(len(qs), 12)

                if idx_u >= 5:
                    # 3 ta xato qilgach jon tugaydi va o'yinchi sinovdan to'xtaydi
                    for q_i in range(3):
                        wrong_opt = (int(qs[q_i]["ans"]) + 1) % len(qs[q_i]["opts"])
                        await kt_svc.submit_quiz_choice(session, t.id, part.user_id, 6, q_i, wrong_opt)
                    _, _, p_check = await kt_svc.get_or_start_day_progress(session, t, part)
                    self.assertTrue(p_check.completed)
                    self.assertEqual(json.loads(p_check.state_json)["lives"], 0)
                else:
                    for q_i, q in enumerate(qs):
                        opt = int(q["ans"]) if q_i < (12 - idx_u) else (int(q["ans"]) + 1) % len(q["opts"])
                        ok_sub, _, p_cur = await kt_svc.submit_quiz_choice(session, t.id, part.user_id, 6, q_i, opt)
                        if not ok_sub or (p_cur and p_cur.completed):
                            break

            _, _, res6 = await kt_svc.close_and_rank_day(session, t.id, 6)
            self.assertEqual(sum(1 for r in res6["summary"] if r["advanced"]), 4)

            # ---------------- DAY 7: GRAND FINAL (4 -> 1 CHAMPION + TITLES) ----------------
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 7)
            lb6 = await kt_svc.get_day_leaderboard(session, t.id, 6)
            finalists = [p for p, _ in lb6 if p.status == "finalist"]
            self.assertEqual(len(finalists), 4)

            for idx_f, part_f in enumerate(finalists):
                uid = part_f.user_id
                _, _, prog = await kt_svc.get_or_start_day_progress(session, t, part_f)
                state = json.loads(prog.state_json)

                # Round 1: King's Quiz savollari
                for q_i, q in enumerate(state["r1_questions"]):
                    opt = int(q["ans"]) if (idx_f < 3 or q_i < 3) else (int(q["ans"]) + 1) % len(q["opts"])
                    await kt_svc.submit_quiz_choice(session, t.id, uid, 7, q_i, opt)

                # Round 2: Mystery Character
                for mid in state["r2_items"]:
                    m_obj = _find_by_id(GRAND_FINAL_MYSTERY_CHARACTERS, mid)
                    if idx_f <= 2:
                        await kt_svc.submit_text_answer(session, t.id, uid, 7, m_obj["aliases"][0])
                    else:
                        for _ in range(3):
                            await kt_svc.submit_text_answer(session, t.id, uid, 7, "xato taxmin")

                # Round 3: Logic Trial
                for lid in state["r3_items"]:
                    lt_obj = _find_by_id(GRAND_FINAL_LOGIC_TRIALS, lid)
                    if idx_f <= 1:
                        await kt_svc.submit_text_answer(session, t.id, uid, 7, lt_obj["aliases"][0])
                    else:
                        for _ in range(2):
                            await kt_svc.submit_text_answer(session, t.id, uid, 7, "xato mantiq")

                # Round 4: King's Last Question (faqat #0 to'g'ri topadi)
                if idx_f == 0:
                    await kt_svc.submit_text_answer(session, t.id, uid, 7, KINGS_LAST_QUESTION["aliases"][0])
                else:
                    await kt_svc.submit_text_answer(session, t.id, uid, 7, "noto'g'ri 1")
                    await kt_svc.submit_text_answer(session, t.id, uid, 7, "noto'g'ri 2")

            # Tie-breaker launch + choice sinovi
            tb_ok, _, tb_q = await kt_svc.launch_tiebreaker_question(session, t.id)
            self.assertTrue(tb_ok)
            c_tb_ok, _ = await kt_svc.submit_tiebreaker_choice(session, t.id, finalists[0].user_id, int(tb_q["ans"]))
            self.assertTrue(c_tb_ok)

            # Grand Finalni yopish
            f_ok, f_msg, res7 = await kt_svc.close_and_rank_day(session, t.id, 7)
            self.assertTrue(f_ok, f_msg)
            self.assertEqual(len(res7["summary"]), 4)
            self.assertEqual(res7["summary"][0]["rank"], 1)
            self.assertEqual(res7["summary"][0]["user_id"], finalists[0].user_id)
            self.assertEqual(res7["summary"][0]["title_name"], "KING'S CHAMPION")

            # Barcha Top 4 unvonlari va jami mukofotlari (1-6-kun bosqich bonuslari 2,450,000🪙 / 2,450 Prestige + Grand Final) tekshiruvi
            expected_stage_gold = 100_000 + 200_000 + 300_000 + 450_000 + 600_000 + 800_000
            expected_stage_prestige = 100 + 200 + 300 + 450 + 600 + 800
            for expected_rank in (1, 2, 3, 4):
                uid = res7["summary"][expected_rank - 1]["user_id"]
                t_info = KT_FINAL_TITLES[expected_rank]
                t_code = t_info["code"]
                u_row = await session.get(models.User, uid)
                self.assertEqual(u_row.gold, 1000 + expected_stage_gold + t_info["gold_reward"])
                self.assertEqual(u_row.prestige, 10 + expected_stage_prestige + t_info["prestige_reward"])
                ut_rows = (
                    await session.execute(
                        select(models.UserTitle, models.Title)
                        .join(models.Title, models.Title.id == models.UserTitle.title_id)
                        .where(models.UserTitle.user_id == uid, models.Title.code == t_code)
                    )
                ).all()
                self.assertEqual(len(ut_rows), 1, f"Missing title {t_code} for rank {expected_rank}")

            # Audit yozuvlari (KingsTournamentSubmission) bazada borligini tekshirish
            sub_cnt = (
                await session.execute(select(models.KingsTournamentSubmission))
            ).scalars().all()
            self.assertGreater(len(sub_cnt), 500)

    async def test_02_weekly_scheduler_and_support_handler_isolation(self):
        self.assertIn("kt_awaiting_input", INTERACTIVE_KEYS)

        async with self.SessionLocal() as session:
            u = models.User(telegram_id=880011, username="sched_lord", full_name="Sched Lord")
            session.add(u)
            await session.commit()

            _, _, t = await kt_svc.create_kings_tournament(
                session,
                organizer_tg_id=1,
                organizer_name="Auto Organizer",
                start_date_str="2026-12-14",
                auto_schedule=True,
                daily_open_hour_uzt=19,
                daily_close_hour_uzt=23,
            )
            await kt_svc.register_participant(session, t.id, u)

            # Dushanba 19:15 UZT -> 1-kun avtomatik ochiladi
            with patch.object(kt_svc, "_uzt_now", return_value=datetime(2026, 12, 14, 19, 15, 0)):
                act1 = await kt_svc.process_kings_tournament_schedule(session, bot_app=None)
            self.assertEqual(act1, "opened_day_1")

            # O'yinchi 1-kunda kamida 1 ta savolga javob beradi (aks holda saralashdan chiqib qoladi)
            await session.refresh(t)
            part_u = await kt_svc.get_participant(session, t.id, u.id)
            _, _, prog_u = await kt_svc.get_or_start_day_progress(session, t, part_u)
            q0 = json.loads(prog_u.state_json)["questions"][0]
            await kt_svc.submit_quiz_choice(session, t.id, u.id, 1, 0, int(q0["ans"]))

            # Dushanba 23:05 UZT -> 1-kun avtomatik yopiladi (u 2-kunga o'tadi!)
            with patch.object(kt_svc, "_uzt_now", return_value=datetime(2026, 12, 14, 23, 5, 0)):
                act2 = await kt_svc.process_kings_tournament_schedule(session, bot_app=None)
            self.assertEqual(act2, "closed_day_1")

            # Chorshanba 19:05 UZT -> 3-kun avtomatik ochiladi
            with patch.object(kt_svc, "_uzt_now", return_value=datetime(2026, 12, 16, 19, 5, 0)):
                act3 = await kt_svc.process_kings_tournament_schedule(session, bot_app=None)
            self.assertEqual(act3, "opened_day_3")

            t.status = "completed"
            await session.commit()

        # Support handler to'qnashuvsiz izolyatsiya testi:
        async with self.SessionLocal() as session:
            u2 = models.User(telegram_id=880022, username="iso_lord", full_name="Iso Lord")
            session.add(u2)
            await session.flush()
            _, _, t2 = await kt_svc.create_kings_tournament(
                session, organizer_tg_id=1, organizer_name="Org", start_date_str="2026-12-14"
            )
            _, _, part2 = await kt_svc.register_participant(session, t2.id, u2)
            _, _, t2 = await kt_svc.start_tournament_day(session, t2.id, 2)
            await kt_svc.get_or_start_day_progress(session, t2, part2)
            t2_id = t2.id

        msg_mock = SimpleNamespace(text="Jon Snow", reply_text=AsyncMock())
        update = SimpleNamespace(
            update_id=445566,
            effective_user=SimpleNamespace(id=880022, full_name="Iso Lord", username="iso_lord"),
            effective_chat=SimpleNamespace(id=880022, type="private"),
            effective_message=msg_mock,
            message=msg_mock,
        )
        context = SimpleNamespace(
            user_data={
                "kt_awaiting_input": {
                    "mode": "text_answer",
                    "tournament_id": t2_id,
                    "day": 2,
                }
            },
            bot=SimpleNamespace(send_message=AsyncMock()),
        )

        with patch("handlers.kings_tournament_handler.AsyncSessionLocal", self.SessionLocal):
            await kt_text_input_handler(update, context)

        self.assertEqual(context.user_data.get("_handled_update_id"), 445566)
        msg_mock.reply_text.assert_awaited()

        # Endi group=10 support_handler chaqirilsa, hech qanday support ticket yaratilmasligi shart!
        context.bot.send_message.reset_mock()
        msg_mock.reply_text.reset_mock()
        await player_text_message_handler(update, context)
        context.bot.send_message.assert_not_called()
        msg_mock.reply_text.assert_not_called()

    async def test_03_admin_batch_remove_and_add_participants(self):
        async with self.SessionLocal() as session:
            u1 = models.User(telegram_id=770001, username="navruzbeko421", full_name="Navruzbek")
            u2 = models.User(telegram_id=770002, username="Irodaxondav", full_name="Irodaxon")
            u3 = models.User(telegram_id=770003, username="munojatxonansor", full_name="Munojatxon")
            u4 = models.User(telegram_id=770004, username="new_challenger", full_name="New Challenger")
            session.add_all([u1, u2, u3, u4])
            await session.flush()

            _, _, t = await kt_svc.create_kings_tournament(
                session, organizer_tg_id=1, organizer_name="Org", start_date_str="2026-12-14", max_participants=4
            )
            for u in (u1, u2, u3):
                ok_r, _, _ = await kt_svc.register_participant(session, t.id, u)
                self.assertTrue(ok_r)

            # 1-kun boshlangandan keyin ham admin chiqarib o'rniga qo'sha olishi shart
            _, _, t = await kt_svc.start_tournament_day(session, t.id, 1)
            part1 = await kt_svc.get_participant(session, t.id, u1.id)
            _, _, prog1 = await kt_svc.get_or_start_day_progress(session, t, part1)
            q0 = json.loads(prog1.state_json)["questions"][0]
            await kt_svc.submit_quiz_choice(session, t.id, u1.id, 1, 0, int(q0["ans"]))

            for ident in ("@navruzbeko421", "@irodaxondav", "munojatxonansor"):
                rm_ok, rm_msg = await kt_svc.admin_remove_participant(session, t.id, ident)
                self.assertTrue(rm_ok, rm_msg)

            counts = await kt_svc.get_participant_counts(session, t.id)
            self.assertEqual(counts["total"], 0)

            add_ok, add_msg, _ = await kt_svc.register_participant(session, t.id, u4, by_admin=True)
            self.assertTrue(add_ok, add_msg)


if __name__ == "__main__":
    unittest.main()
