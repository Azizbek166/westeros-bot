"""
KING'S TOURNAMENT — 7 kunlik (Dushanba -> Yakshanba) intellektual chempionat dvigateli.
40 ishtirokchi -> 32 -> 24 -> 20 -> 12 -> 8 -> 4 -> 1 Chempion.
"""
import asyncio
import json
import random
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import escape_md

from data.kings_tournament_data import (
    CHARACTER_HUNT_POOL,
    GRAND_FINAL_LOGIC_TRIALS,
    GRAND_FINAL_MYSTERY_CHARACTERS,
    GRAND_FINAL_QUIZ_POOL,
    GRAND_QUIZ_EXTRA_QUESTIONS,
    KINGS_LAST_QUESTION,
    KT_FINAL_TITLES,
    KT_RATING_BY_RANK,
    KT_SCHEDULE,
    QUICK_QUESTIONS_POOL,
    RIDDLE_CHAIN_POOL,
    SURVIVAL_CHALLENGE_POOL,
    TIEBREAKER_QUESTIONS,
    WHO_AM_I_CHARACTERS,
    evaluate_who_am_i_question,
    matches_aliases,
)
from database import models
from quiz_questions import QUIZ_QUESTIONS
from services.title_service import grant_title_to_user

UZT_TZ = timezone(timedelta(hours=5))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _uzt_now() -> datetime:
    return datetime.now(UZT_TZ).replace(tzinfo=None)


def _parse_json(raw: Optional[str], default: Any) -> Any:
    if not raw:
        return default
    try:
        val = json.loads(raw)
        return val
    except Exception:
        return default


def get_default_week_dates() -> Tuple[str, str]:
    """Joriy haftaning Dushanba va Yakshanba sanalarini (Toshkent vaqti) qaytaradi."""
    today = _uzt_now().date()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday.strftime("%Y-%m-%d"), sunday.strftime("%Y-%m-%d")


async def get_current_tournament(session: AsyncSession) -> Optional[models.KingsTournament]:
    """Faol yoki ro'yxatdan o'tish ochiq bo'lgan turnirni, bo'lmasa oxirgi yakunlanganini qaytaradi."""
    res = await session.execute(
        select(models.KingsTournament)
        .where(models.KingsTournament.status.in_(["registration", "active"]))
        .order_by(models.KingsTournament.id.desc())
        .limit(1)
    )
    t = res.scalar_one_or_none()
    if t:
        return t

    res_done = await session.execute(
        select(models.KingsTournament)
        .order_by(models.KingsTournament.id.desc())
        .limit(1)
    )
    return res_done.scalar_one_or_none()


async def create_kings_tournament(
    session: AsyncSession,
    organizer_tg_id: Optional[int] = None,
    organizer_name: str = "Tashkilotchi",
    start_date_str: Optional[str] = None,
    title: str = "👑 KING'S TOURNAMENT",
    max_participants: int = 40,
    auto_schedule: bool = True,
    daily_open_hour_uzt: int = 19,
    daily_close_hour_uzt: int = 23,
) -> Tuple[bool, str, Optional[models.KingsTournament]]:
    """Yangi 1 haftalik (40 ishtirokchili) King's Tournament yaratadi."""
    existing = (
        await session.execute(
            select(models.KingsTournament)
            .where(models.KingsTournament.status.in_(["registration", "active"]))
            .limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        return False, "⚠️ Hozirda faol yoki ro'yxatdan o'tish ochiq bo'lgan King's Tournament mavjud!", existing

    def_mon, def_sun = get_default_week_dates()
    if start_date_str:
        try:
            sd = datetime.strptime(start_date_str.strip(), "%Y-%m-%d").date()
            start_s = sd.strftime("%Y-%m-%d")
            final_s = (sd + timedelta(days=6)).strftime("%Y-%m-%d")
        except ValueError:
            return False, "❌ Sana formati noto'g'ri! `YYYY-MM-DD` (masalan `2026-12-14`) ko'rinishida yozing.", None
    else:
        start_s, final_s = def_mon, def_sun

    t = models.KingsTournament(
        title=(title or "👑 KING'S TOURNAMENT")[:150],
        status="registration",
        start_date=start_s,
        final_date=final_s,
        organizer_user_id=organizer_tg_id,
        organizer_name=(organizer_name or "Tashkilotchi")[:120],
        max_participants=max(4, min(100, int(max_participants))),
        current_day=0,
        current_stage_status="pending",
        auto_schedule=bool(auto_schedule),
        daily_open_hour_uzt=int(daily_open_hour_uzt),
        daily_close_hour_uzt=int(daily_close_hour_uzt),
        created_at=_utc_now(),
    )
    session.add(t)
    await session.commit()
    await session.refresh(t)
    return True, f"✅ **{t.title}** yaratildi!\n📅 {t.start_date} — {t.final_date} | Limit: {t.max_participants} nafar", t


async def get_participant_counts(session: AsyncSession, tournament_id: int) -> Dict[str, int]:
    rows = (
        await session.execute(
            select(models.KingsTournamentParticipant.status, func.count(models.KingsTournamentParticipant.id))
            .where(models.KingsTournamentParticipant.tournament_id == tournament_id)
            .group_by(models.KingsTournamentParticipant.status)
        )
    ).all()
    counts = {"total": 0, "active": 0, "eliminated": 0, "finalist": 0, "champion": 0}
    for st, cnt in rows:
        counts[st] = cnt
        counts["total"] += cnt
    return counts


async def get_participant(
    session: AsyncSession, tournament_id: int, user_id: int
) -> Optional[models.KingsTournamentParticipant]:
    return (
        await session.execute(
            select(models.KingsTournamentParticipant).where(
                models.KingsTournamentParticipant.tournament_id == tournament_id,
                models.KingsTournamentParticipant.user_id == user_id,
            )
        )
    ).scalar_one_or_none()


async def register_participant(
    session: AsyncSession, tournament_id: int, user: models.User, by_admin: bool = False
) -> Tuple[bool, str, Optional[models.KingsTournamentParticipant]]:
    """Ishtirokchini 40 kishilik King's Tournament ro'yxatiga qo'shadi (qator blokirovkasi bilan)."""
    t = (
        await session.execute(
            select(models.KingsTournament).where(models.KingsTournament.id == tournament_id).with_for_update()
        )
    ).scalar_one_or_none()
    if not t:
        return False, "❌ Turnir topilmadi.", None

    if t.status == "completed":
        return False, "🏁 Bu turnir allaqachon yakunlangan.", None

    # Ro'yxatdan o'tish faqat registration bosqichida yoki 1-kun (Dushanba) yopilmasidan oldin ochiq
    if not by_admin and t.status == "active" and (t.current_day > 1 or (t.current_day == 1 and t.current_stage_status == "closed")):
        return False, "🔒 Saralash bosqichi allaqachon boshlanib ketgan, yangi ishtirokchi qo'shib bo'lmaydi.", None

    existing = await get_participant(session, t.id, user.id)
    if existing:
        return False, "✅ Siz allaqachon ishtirokchilar ro'yxatidasiz!", existing

    tot_cnt = (
        await session.execute(
            select(func.count(models.KingsTournamentParticipant.id)).where(
                models.KingsTournamentParticipant.tournament_id == t.id
            )
        )
    ).scalar() or 0
    if tot_cnt >= (t.max_participants or 40):
        return False, f"❌ Barcha **{t.max_participants}** ta o'rin to'lib bo'ldi!", None

    p = models.KingsTournamentParticipant(
        tournament_id=t.id,
        user_id=user.id,
        telegram_id=user.telegram_id,
        display_name=(user.full_name or user.username or f"Lord #{user.id}")[:150],
        username=user.username,
        status="active",
        joined_at=_utc_now(),
    )
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return True, f"👑 Tabriklaymiz! Siz **{t.title}** ishtirokchisi bo'ldingiz ({tot_cnt + 1}/{t.max_participants})!", p


async def unregister_participant(
    session: AsyncSession, tournament_id: int, user_id: int
) -> Tuple[bool, str]:
    t = await session.get(models.KingsTournament, tournament_id)
    if not t:
        return False, "❌ Turnir topilmadi."
    if t.status != "registration":
        return False, "❌ Turnir boshlanganidan keyin ro'yxatdan chiqib bo'lmaydi."
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Siz ro'yxatda emassiz."
    await session.delete(p)
    await session.commit()
    return True, "✅ Siz turnir ro'yxatidan chiqdingiz."


async def admin_remove_participant(
    session: AsyncSession, tournament_id: int, identifier: str
) -> Tuple[bool, str]:
    """Tashkilotchi tomonidan ishtirokchini (@username yoki Telegram ID bo'yicha) turnirdan chiqaradi."""
    t = await session.get(models.KingsTournament, tournament_id)
    if not t:
        return False, "❌ Turnir topilmadi."
    if t.status == "completed":
        return False, "🏁 Yakunlangan turnirdan ishtirokchi chiqarib bo'lmaydi."

    clean = (identifier or "").strip().lstrip("@").strip()
    if not clean:
        return False, "❌ Username yoki ID kiriting."

    part: Optional[models.KingsTournamentParticipant] = None
    if clean.isdigit():
        num_val = int(clean)
        part = (
            await session.execute(
                select(models.KingsTournamentParticipant).where(
                    models.KingsTournamentParticipant.tournament_id == tournament_id,
                    or_(
                        models.KingsTournamentParticipant.telegram_id == num_val,
                        models.KingsTournamentParticipant.user_id == num_val,
                    ),
                )
            )
        ).scalar_one_or_none()
    else:
        part = (
            await session.execute(
                select(models.KingsTournamentParticipant).where(
                    models.KingsTournamentParticipant.tournament_id == tournament_id,
                    models.KingsTournamentParticipant.username.ilike(clean),
                )
            )
        ).scalar_one_or_none()
        if not part:
            # Foydalanuvchi Telegram username'ini keyinroq o'zgartirgan bo'lsa Users jadvalidan tekshirish
            u_obj = (
                await session.execute(select(models.User).where(models.User.username.ilike(clean)))
            ).scalar_one_or_none()
            if u_obj:
                part = await get_participant(session, tournament_id, u_obj.id)

    if not part:
        return False, f"❌ Ishtirokchi turnirda topilmadi: `@{escape_md(clean)}`"

    disp = escape_md(part.display_name)
    uname = f" (@{escape_md(part.username)})" if part.username else ""

    await session.execute(
        delete(models.KingsTournamentSubmission).where(
            models.KingsTournamentSubmission.participant_id == part.id
        )
    )
    await session.execute(
        delete(models.KingsTournamentDayProgress).where(
            models.KingsTournamentDayProgress.participant_id == part.id
        )
    )
    await session.delete(part)
    await session.commit()
    return True, f"✅ **{disp}**{uname} turnirdan chiqarildi!"


async def start_tournament_day(
    session: AsyncSession,
    tournament_id: int,
    day_number: Optional[int] = None,
    duration_minutes: int = 240,
) -> Tuple[bool, str, Optional[models.KingsTournament]]:
    """Turnirning navbatdagi yoki tanlangan kunini (1..7) boshlaydi."""
    t = (
        await session.execute(
            select(models.KingsTournament).where(models.KingsTournament.id == tournament_id).with_for_update()
        )
    ).scalar_one_or_none()
    if not t:
        return False, "❌ Turnir topilmadi.", None
    if t.status == "completed":
        return False, "🏁 Turnir allaqachon yakunlangan.", t

    if t.current_stage_status == "open" and t.current_day > 0:
        return False, f"⚠️ Hozir {t.current_day}-kun ({KT_SCHEDULE[t.current_day]['name']}) hali ochiq! Avval uni yakunlang.", t

    target_day = day_number if day_number is not None else (t.current_day + 1)
    if target_day < 1 or target_day > 7:
        return False, "❌ Kun raqami 1 dan 7 gacha bo'lishi kerak.", t

    eligible_statuses = ["active", "finalist"] if target_day == 7 else ["active"]
    eligible_cnt = (
        await session.execute(
            select(func.count(models.KingsTournamentParticipant.id)).where(
                models.KingsTournamentParticipant.tournament_id == t.id,
                models.KingsTournamentParticipant.status.in_(eligible_statuses),
            )
        )
    ).scalar() or 0
    if eligible_cnt == 0:
        return False, "❌ Ushbu bosqichda qatnasha oladigan faol ishtirokchilar yo'q!", t

    now = _utc_now()
    t.status = "active"
    t.current_day = target_day
    t.current_stage_status = "open"
    t.stage_started_at = now
    t.stage_ends_at = now + timedelta(minutes=max(15, int(duration_minutes)))
    t.tiebreaker_active = False
    t.tiebreaker_question_json = "{}"
    await session.commit()
    await session.refresh(t)

    cfg = KT_SCHEDULE[target_day]
    return (
        True,
        f"⚔️ **{target_day}-KUN BOSHLANDI: {cfg['weekday'].upper()} — {cfg['name']}!**\n"
        f"👥 Ishtirokchilar: **{eligible_cnt}** nafar | Keyingi bosqichga: **{cfg['advance_count']}** nafar",
        t,
    )


def _build_day_initial_state(day_number: int) -> Dict[str, Any]:
    """Har bir kun uchun shaxsiy topshiriqlar to'plamini tuzadi."""
    now_ts = _utc_now().timestamp()
    if day_number == 1:
        # 20 ta aralash qiyinlikdagi GoT savollari
        extra = [
            {"q": q, "opts": opts, "ans": ans, "diff": diff}
            for (q, opts, ans, diff) in GRAND_QUIZ_EXTRA_QUESTIONS
        ]
        citadel = [
            {"q": q, "opts": opts, "ans": ans, "diff": "medium"}
            for (q, opts, ans) in random.sample(QUIZ_QUESTIONS, min(12, len(QUIZ_QUESTIONS)))
        ]
        pool = random.sample(extra, min(12, len(extra))) + citadel
        random.shuffle(pool)
        questions = pool[:20]
        return {
            "mode": "grand_quiz",
            "questions": questions,
            "idx": 0,
            "started_ts": now_ts,
            "q_sent_ts": now_ts,
            "deadline_ts": now_ts + (15 * 60),
        }

    if day_number == 2:
        chars = random.sample(CHARACTER_HUNT_POOL, min(5, len(CHARACTER_HUNT_POOL)))
        return {
            "mode": "character_hunt",
            "items": [c["id"] for c in chars],
            "idx": 0,
            "clue_idx": 0,
            "wrong_on_current": 0,
            "started_ts": now_ts,
            "item_started_ts": now_ts,
        }

    if day_number == 3:
        pool = [
            {"q": q, "opts": opts, "ans": ans}
            for (q, opts, ans) in random.sample(QUICK_QUESTIONS_POOL, min(20, len(QUICK_QUESTIONS_POOL)))
        ]
        return {
            "mode": "quick_questions",
            "questions": pool,
            "idx": 0,
            "started_ts": now_ts,
            "q_sent_ts": now_ts,
        }

    if day_number == 4:
        riddles = RIDDLE_CHAIN_POOL[:7]
        return {
            "mode": "riddle_chain",
            "items": [r["id"] for r in riddles],
            "idx": 0,
            "wrong_on_current": 0,
            "hint_used": False,
            "started_ts": now_ts,
            "item_started_ts": now_ts,
        }

    if day_number == 5:
        chars = random.sample(WHO_AM_I_CHARACTERS, min(3, len(WHO_AM_I_CHARACTERS)))
        return {
            "mode": "who_am_i",
            "items": [c["id"] for c in chars],
            "idx": 0,
            "asked": [],  # list of {"q": ..., "ans": "HA"/"YO'Q"}
            "guesses_left": 3,
            "started_ts": now_ts,
            "item_started_ts": now_ts,
        }

    if day_number == 6:
        qs = [
            {"q": q, "opts": opts, "ans": ans}
            for (q, opts, ans) in random.sample(SURVIVAL_CHALLENGE_POOL, min(12, len(SURVIVAL_CHALLENGE_POOL)))
        ]
        return {
            "mode": "survival_challenge",
            "questions": qs,
            "idx": 0,
            "lives": 3,
            "eliminated_in_round": False,
            "started_ts": now_ts,
            "q_sent_ts": now_ts,
        }

    # Day 7 — Grand Final (4 rounds)
    r1_qs = [
        {"q": q, "opts": opts, "ans": ans}
        for (q, opts, ans) in random.sample(GRAND_FINAL_QUIZ_POOL, min(10, len(GRAND_FINAL_QUIZ_POOL)))
    ]
    return {
        "mode": "grand_final",
        "round": 1,  # 1=King's Quiz, 2=Mystery Character, 3=Logic Trial, 4=King's Last Question
        "r1_questions": r1_qs,
        "r1_idx": 0,
        "r2_items": [c["id"] for c in GRAND_FINAL_MYSTERY_CHARACTERS],
        "r2_idx": 0,
        "r2_clue_idx": 0,
        "r2_wrong": 0,
        "r3_items": [lt["id"] for lt in GRAND_FINAL_LOGIC_TRIALS],
        "r3_idx": 0,
        "r3_wrong": 0,
        "r4_wrong": 0,
        "started_ts": now_ts,
        "q_sent_ts": now_ts,
    }


def _find_by_id(pool: List[Dict[str, Any]], item_id: str) -> Optional[Dict[str, Any]]:
    for item in pool:
        if item.get("id") == item_id:
            return item
    return None


async def get_or_start_day_progress(
    session: AsyncSession,
    tournament: models.KingsTournament,
    participant: models.KingsTournamentParticipant,
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """Ishtirokchi uchun joriy kun progressini oladi yoki boshlaydi."""
    day_num = tournament.current_day
    if day_num < 1 or day_num > 7 or tournament.current_stage_status != "open":
        return False, "⏳ Hozirda faol kunlik sinov ochilmagan.", None

    if day_num == 7 and participant.status not in ("active", "finalist"):
        return False, "❌ Siz Grand Final bosqichida qatnashmaysiz.", None
    if day_num < 7 and participant.status != "active":
        return False, f"❌ Siz {participant.eliminated_day or ''}-kunda saralashdan chiqib ketgansiz.", None

    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress).where(
                models.KingsTournamentDayProgress.tournament_id == tournament.id,
                models.KingsTournamentDayProgress.participant_id == participant.id,
                models.KingsTournamentDayProgress.day_number == day_num,
            )
        )
    ).scalar_one_or_none()

    if prog:
        return True, "OK", prog

    cfg = KT_SCHEDULE[day_num]
    state = _build_day_initial_state(day_number=day_num)
    prog = models.KingsTournamentDayProgress(
        tournament_id=tournament.id,
        participant_id=participant.id,
        user_id=participant.user_id,
        day_number=day_num,
        stage_code=cfg["code"],
        state_json=json.dumps(state, ensure_ascii=False),
        started_at=_utc_now(),
        updated_at=_utc_now(),
    )
    session.add(prog)
    await session.commit()
    await session.refresh(prog)
    return True, "STARTED", prog


def _record_submission(
    session: AsyncSession,
    tournament_id: int,
    participant: models.KingsTournamentParticipant,
    day_number: int,
    round_number: int,
    question_index: int,
    answer_text: str,
    is_correct: bool,
    points_earned: int,
    response_time: float,
):
    session.add(
        models.KingsTournamentSubmission(
            tournament_id=tournament_id,
            participant_id=participant.id,
            user_id=participant.user_id,
            day_number=day_number,
            round_number=round_number,
            question_index=question_index,
            answer_text=(answer_text or "")[:500],
            is_correct=bool(is_correct),
            points_earned=int(points_earned),
            response_time_seconds=round(max(0.0, float(response_time)), 2),
            submitted_at=_utc_now(),
        )
    )


def _complete_day_progress(prog: models.KingsTournamentDayProgress, state: Dict[str, Any]):
    now_dt = _utc_now()
    prog.completed = True
    prog.completed_at = now_dt
    prog.updated_at = now_dt
    started_ts = state.get("started_ts")
    if started_ts:
        prog.time_spent_seconds = round(max(0.1, now_dt.timestamp() - float(started_ts)), 2)
    prog.state_json = json.dumps(state, ensure_ascii=False)


async def submit_quiz_choice(
    session: AsyncSession,
    tournament_id: int,
    user_id: int,
    day_number: int,
    question_idx: int,
    choice_idx: int,
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """
    Day 1 (Grand Quiz), Day 3 (Quick Questions - 15s limit), Day 6 (Survival - 3 lives),
    va Day 7 Round 1 (King's Quiz) uchun inline variant javobini qayta ishlaydi.
    """
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or t.current_day != day_number or t.current_stage_status != "open":
        return False, "⏳ Ushbu kunlik bosqich yopilgan.", None

    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Siz turnir ishtirokchisi emassiz.", None

    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == day_number,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog or prog.completed:
        return False, "✅ Siz bu sinovni allaqachon yakunlagansiz.", prog

    state = _parse_json(prog.state_json, {})
    now_ts = _utc_now().timestamp()

    # Day 7 Round 1 routing
    if day_number == 7:
        if state.get("round") != 1:
            return False, "⚠️ Siz hozir 1-raundda emassiz.", prog
        cur_idx = int(state.get("r1_idx", 0))
        qs = state.get("r1_questions", [])
        if question_idx != cur_idx or cur_idx >= len(qs):
            return False, "⚠️ Bu savol allaqachon yakunlangan.", prog

        q_obj = qs[cur_idx]
        elapsed = max(0.1, now_ts - float(state.get("q_sent_ts", now_ts)))
        is_ok = (choice_idx == int(q_obj["ans"]))
        pts = 20 if is_ok else 0

        prog.questions_answered = (prog.questions_answered or 0) + 1
        if is_ok:
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            feedback = f"✅ To'g'ri! **+{pts} ball**"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            correct_opt = q_obj["opts"][int(q_obj["ans"])]
            feedback = f"❌ Noto'g'ri! To'g'ri javob: *{correct_opt}*"

        _record_submission(
            session, tournament_id, p, 7, 1, cur_idx,
            q_obj["opts"][choice_idx] if 0 <= choice_idx < len(q_obj["opts"]) else str(choice_idx),
            is_ok, pts, elapsed,
        )
        state["r1_idx"] = cur_idx + 1
        state["q_sent_ts"] = now_ts
        if state["r1_idx"] >= len(qs):
            state["round"] = 2
            state["item_started_ts"] = now_ts
            feedback += "\n\n🎉 **1-raund (King's Quiz) yakunlandi! 2-raund — Mystery Character ochildi!**"
        prog.state_json = json.dumps(state, ensure_ascii=False)
        prog.updated_at = _utc_now()
        await session.commit()
        return True, feedback, prog

    # Day 1, 3, 6
    cur_idx = int(state.get("idx", 0))
    qs = state.get("questions", [])
    if question_idx != cur_idx or cur_idx >= len(qs):
        return False, "⚠️ Bu savol allaqachon o'tib ketgan.", prog

    # Day 1 — 15 daqiqa umumiy limit tekshiruvi
    if day_number == 1 and now_ts > float(state.get("deadline_ts", now_ts + 900)):
        _complete_day_progress(prog, state)
        await session.commit()
        return True, "⏰ **15 daqiqa vaqt limiti tugadi!** Sizning to'plagan natijangiz saqlandi.", prog

    q_obj = qs[cur_idx]
    elapsed = max(0.1, now_ts - float(state.get("q_sent_ts", now_ts)))
    is_ok = (choice_idx == int(q_obj["ans"]))
    pts = 0
    feedback = ""

    if day_number == 1:
        diff_pts = {"easy": 10, "medium": 15, "hard": 20}.get(q_obj.get("diff", "medium"), 15)
        if is_ok:
            pts = diff_pts
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            feedback = f"✅ To'g'ri! **+{pts} ball**"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            feedback = f"❌ Noto'g'ri! To'g'ri javob: *{q_obj['opts'][int(q_obj['ans'])]}*"

    elif day_number == 3:
        # 15 soniya limiti (+1s tarmoq toleransi)
        if elapsed > 16.0:
            is_ok = False
            pts = 0
            prog.wrong_count = (prog.wrong_count or 0) + 1
            feedback = f"⏰ **15 soniya vaqt tugadi! (0 ball)**\nTo'g'ri javob: *{q_obj['opts'][int(q_obj['ans'])]}*"
        elif is_ok:
            speed_bonus = max(0, int(15 - elapsed))
            pts = 10 + speed_bonus
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            feedback = f"⚡ To'g'ri ({elapsed:.1f}s)! **+{pts} ball**"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            feedback = f"❌ Noto'g'ri ({elapsed:.1f}s)! To'g'ri javob: *{q_obj['opts'][int(q_obj['ans'])]}*"

    elif day_number == 6:
        penalty = int(KT_SCHEDULE[6].get("wrong_penalty", 15))
        if is_ok:
            pts = 25
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            feedback = f"🔥 To'g'ri! **+{pts} ball** (Jon: {'❤️' * int(state.get('lives', 3))})"
        else:
            pts = -penalty
            prog.wrong_count = (prog.wrong_count or 0) + 1
            prog.raw_score = max(0, (prog.raw_score or 0) - penalty)
            new_lives = max(0, int(state.get("lives", 3)) - 1)
            state["lives"] = new_lives
            feedback = (
                f"💥 Noto'g'ri! **-{penalty} ball jarima** | Qolgan jon: "
                f"{'❤️' * new_lives if new_lives > 0 else '💀 0'}\n"
                f"To'g'ri javob: *{q_obj['opts'][int(q_obj['ans'])]}*"
            )
            if new_lives <= 0:
                state["eliminated_in_round"] = True

    prog.questions_answered = (prog.questions_answered or 0) + 1
    _record_submission(
        session, tournament_id, p, day_number, 1, cur_idx,
        q_obj["opts"][choice_idx] if 0 <= choice_idx < len(q_obj["opts"]) else str(choice_idx),
        is_ok, pts, elapsed,
    )

    state["idx"] = cur_idx + 1
    state["q_sent_ts"] = now_ts
    if state.get("eliminated_in_round") or state["idx"] >= len(qs):
        _complete_day_progress(prog, state)
    else:
        prog.state_json = json.dumps(state, ensure_ascii=False)
        prog.updated_at = _utc_now()

    await session.commit()
    return True, feedback, prog


async def reveal_next_clue(
    session: AsyncSession, tournament_id: int, user_id: int, day_number: int
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """Day 2 (Character Hunt) yoki Day 7 Round 2 (Mystery Character) da keyingi ma'lumotni ochadi."""
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or t.current_day != day_number or t.current_stage_status != "open":
        return False, "⏳ Bosqich yopilgan.", None
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Ishtirokchi topilmadi.", None

    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == day_number,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog or prog.completed:
        return False, "✅ Sinov yakunlangan.", prog

    state = _parse_json(prog.state_json, {})
    if day_number == 2:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        char_obj = _find_by_id(CHARACTER_HUNT_POOL, items[idx]) if idx < len(items) else None
        if not char_obj:
            return False, "❌ Personaj topilmadi.", prog
        clue_idx = int(state.get("clue_idx", 0))
        if clue_idx + 1 >= len(char_obj["clues"]):
            return False, "ℹ️ Barcha ma'lumotlar allaqachon ochilgan! Endi javob yozing.", prog
        state["clue_idx"] = clue_idx + 1
        prog.state_json = json.dumps(state, ensure_ascii=False)
        prog.updated_at = _utc_now()
        await session.commit()
        return True, f"🔍 {clue_idx + 2}-ma'lumot ochildi!", prog

    if day_number == 7 and state.get("round") == 2:
        items = state.get("r2_items", [])
        idx = int(state.get("r2_idx", 0))
        char_obj = _find_by_id(GRAND_FINAL_MYSTERY_CHARACTERS, items[idx]) if idx < len(items) else None
        if not char_obj:
            return False, "❌ Personaj topilmadi.", prog
        clue_idx = int(state.get("r2_clue_idx", 0))
        if clue_idx + 1 >= len(char_obj["clues"]):
            return False, "ℹ️ Barcha ishoralar ochilgan! Javob yozing.", prog
        state["r2_clue_idx"] = clue_idx + 1
        prog.state_json = json.dumps(state, ensure_ascii=False)
        prog.updated_at = _utc_now()
        await session.commit()
        return True, f"🔍 {clue_idx + 2}-ishora ochildi!", prog

    return False, "⚠️ Ushbu bosqichda ishora ochish mavjud emas.", prog


async def use_riddle_hint(
    session: AsyncSession, tournament_id: int, user_id: int
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """Day 4 (Riddle Chain) da joriy jumboq uchun maslahat beradi (-25 ball)."""
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Ishtirokchi topilmadi.", None
    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == 4,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog or prog.completed:
        return False, "✅ Sinov yakunlangan.", prog
    state = _parse_json(prog.state_json, {})
    state["hint_used"] = True
    prog.state_json = json.dumps(state, ensure_ascii=False)
    prog.updated_at = _utc_now()
    await session.commit()
    return True, "💡 Maslahat ochildi (-25 ball chegirma)!", prog


async def ask_who_am_i_question(
    session: AsyncSession, tournament_id: int, user_id: int, question_key_or_text: str
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """Day 5 (Who Am I?) da maxfiy personaj haqida Ha/Yo'q savol beradi."""
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or t.current_day != 5 or t.current_stage_status != "open":
        return False, "⏳ 5-kun bosqichi ochiq emas.", None
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Ishtirokchi topilmadi.", None
    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == 5,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog or prog.completed:
        return False, "✅ Sinov yakunlangan.", prog

    state = _parse_json(prog.state_json, {})
    items = state.get("items", [])
    idx = int(state.get("idx", 0))
    char_obj = _find_by_id(WHO_AM_I_CHARACTERS, items[idx]) if idx < len(items) else None
    if not char_obj:
        return False, "❌ Personaj topilmadi.", prog

    ans_bool, msg = evaluate_who_am_i_question(char_obj, question_key_or_text)
    if ans_bool is None:
        return False, msg, prog

    # Savol matnini chiroyli saqlash
    from data.kings_tournament_data import WHO_AM_I_PRESET_QUESTIONS
    label_map = dict(WHO_AM_I_PRESET_QUESTIONS)
    q_display = label_map.get(question_key_or_text, question_key_or_text.strip()[:80])

    asked = state.get("asked", [])
    ans_tag = "HA" if ans_bool else "YO'Q"
    asked.append({"q": q_display, "ans": ans_tag})
    state["asked"] = asked
    prog.state_json = json.dumps(state, ensure_ascii=False)
    prog.updated_at = _utc_now()
    await session.commit()
    return True, f"❓ *{q_display}*\n➡️ {msg} (Berilgan savollar: **{len(asked)}** ta)", prog


async def submit_text_answer(
    session: AsyncSession,
    tournament_id: int,
    user_id: int,
    day_number: int,
    answer_text: str,
) -> Tuple[bool, str, Optional[models.KingsTournamentDayProgress]]:
    """
    Matnli javoblarni tekshiradi:
    - Day 2: Character Hunt
    - Day 4: Riddle Chain (ketma-ket qulf)
    - Day 5: Who Am I? (personaj taxmini)
    - Day 7: Grand Final Round 2, 3, 4
    """
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or t.current_day != day_number or t.current_stage_status != "open":
        return False, "⏳ Ushbu bosqich ochiq emas.", None
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Ishtirokchi topilmadi.", None

    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == day_number,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog or prog.completed:
        return False, "✅ Siz bu bosqichni yakunlagansiz.", prog

    state = _parse_json(prog.state_json, {})
    now_ts = _utc_now().timestamp()
    elapsed = max(0.1, now_ts - float(state.get("item_started_ts", state.get("started_ts", now_ts))))

    # DAY 2 — CHARACTER HUNT
    if day_number == 2:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        char_obj = _find_by_id(CHARACTER_HUNT_POOL, items[idx]) if idx < len(items) else None
        if not char_obj:
            _complete_day_progress(prog, state)
            await session.commit()
            return True, "🏁 Bosqich yakunlandi!", prog

        clue_idx = int(state.get("clue_idx", 0))
        is_ok = matches_aliases(answer_text, char_obj["aliases"])
        prog.questions_answered = (prog.questions_answered or 0) + 1

        if is_ok:
            pts = max(20, 100 - clue_idx * 20) + max(0, 10 - int(elapsed // 6))
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            _record_submission(session, tournament_id, p, 2, 1, idx, answer_text, True, pts, elapsed)
            state["idx"] = idx + 1
            state["clue_idx"] = 0
            state["wrong_on_current"] = 0
            state["item_started_ts"] = now_ts
            msg = f"🎯 **TO'G'RI!** Bu **{char_obj['name']}** edi! (**+{pts} ball**)"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            wrong_cnt = int(state.get("wrong_on_current", 0)) + 1
            state["wrong_on_current"] = wrong_cnt
            _record_submission(session, tournament_id, p, 2, 1, idx, answer_text, False, 0, elapsed)
            if wrong_cnt >= 3:
                state["idx"] = idx + 1
                state["clue_idx"] = 0
                state["wrong_on_current"] = 0
                state["item_started_ts"] = now_ts
                msg = f"❌ 3 marta xato! To'g'ri javob **{char_obj['name']}** edi (0 ball). Keyingi personajga o'tildi."
            else:
                msg = f"❌ Noto'g'ri! Yana urinib ko'ring yoki keyingi ma'lumotni oching ({wrong_cnt}/3 xato)."

        if state["idx"] >= len(items):
            _complete_day_progress(prog, state)
            msg += "\n\n🏁 **CHARACTER HUNT yakunlandi!**"
        else:
            prog.state_json = json.dumps(state, ensure_ascii=False)
            prog.updated_at = _utc_now()
        await session.commit()
        return True, msg, prog

    # DAY 4 — RIDDLE CHAIN (ketma-ket 7 jumboq)
    if day_number == 4:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        rid_obj = _find_by_id(RIDDLE_CHAIN_POOL, items[idx]) if idx < len(items) else None
        if not rid_obj:
            _complete_day_progress(prog, state)
            await session.commit()
            return True, "🏁 Barcha jumboqlar yakunlandi!", prog

        is_ok = matches_aliases(answer_text, rid_obj["aliases"])
        prog.questions_answered = (prog.questions_answered or 0) + 1
        if is_ok:
            wrong_cnt = int(state.get("wrong_on_current", 0))
            hint_pen = 25 if state.get("hint_used") else 0
            pts = max(30, 100 - wrong_cnt * 10 - hint_pen)
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            _record_submission(session, tournament_id, p, 4, 1, idx, answer_text, True, pts, elapsed)
            state["idx"] = idx + 1
            state["wrong_on_current"] = 0
            state["hint_used"] = False
            state["item_started_ts"] = now_ts
            msg = f"🧩 **TO'G'RI!** (**+{pts} ball**)\nKeyingi jumboq qulfi ochildi!"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            state["wrong_on_current"] = int(state.get("wrong_on_current", 0)) + 1
            _record_submission(session, tournament_id, p, 4, 1, idx, answer_text, False, 0, elapsed)
            msg = "❌ Noto'g'ri javob! Keyingi jumboq faqat shu jumboq to'g'ri yechilgandan keyin ochiladi."

        if state["idx"] >= len(items):
            _complete_day_progress(prog, state)
            msg = "🧩 **TABRIKLAYMIZ!** Zanjirdagi barcha 7 ta jumboqni yechdingiz!"
        else:
            prog.state_json = json.dumps(state, ensure_ascii=False)
            prog.updated_at = _utc_now()
        await session.commit()
        return True, msg, prog

    # DAY 5 — WHO AM I? (Taxmin yuborish)
    if day_number == 5:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        char_obj = _find_by_id(WHO_AM_I_CHARACTERS, items[idx]) if idx < len(items) else None
        if not char_obj:
            _complete_day_progress(prog, state)
            await session.commit()
            return True, "🏁 Bosqich yakunlandi!", prog

        asked_cnt = len(state.get("asked", []))
        is_ok = matches_aliases(answer_text, char_obj["aliases"])
        prog.questions_answered = (prog.questions_answered or 0) + 1
        if is_ok:
            pts = max(20, 120 - asked_cnt * 8)
            prog.correct_count = (prog.correct_count or 0) + 1
            prog.raw_score = (prog.raw_score or 0) + pts
            _record_submission(session, tournament_id, p, 5, 1, idx, answer_text, True, pts, elapsed)
            state["idx"] = idx + 1
            state["asked"] = []
            state["guesses_left"] = 3
            state["item_started_ts"] = now_ts
            msg = f"🎭 **TO'G'RI TOPDINGIZ!** Sirli personaj **{char_obj['name']}** edi! (**+{pts} ball**, {asked_cnt} ta savol)"
        else:
            prog.wrong_count = (prog.wrong_count or 0) + 1
            g_left = max(0, int(state.get("guesses_left", 3)) - 1)
            state["guesses_left"] = g_left
            _record_submission(session, tournament_id, p, 5, 1, idx, answer_text, False, 0, elapsed)
            if g_left <= 0:
                state["idx"] = idx + 1
                state["asked"] = []
                state["guesses_left"] = 3
                state["item_started_ts"] = now_ts
                msg = f"❌ Taxminlar tugadi! Personaj **{char_obj['name']}** edi (0 ball). Keyingi personajga o'tildi."
            else:
                msg = f"❌ Noto'g'ri taxmin! Qolgan urinishlar: **{g_left} ta**."

        if state["idx"] >= len(items):
            _complete_day_progress(prog, state)
            msg += "\n\n🏁 **WHO AM I? bosqichi yakunlandi!**"
        else:
            prog.state_json = json.dumps(state, ensure_ascii=False)
            prog.updated_at = _utc_now()
        await session.commit()
        return True, msg, prog

    # DAY 7 — GRAND FINAL (Round 2, 3, 4)
    if day_number == 7:
        rnd = int(state.get("round", 1))
        if rnd == 2:
            items = state.get("r2_items", [])
            idx = int(state.get("r2_idx", 0))
            char_obj = _find_by_id(GRAND_FINAL_MYSTERY_CHARACTERS, items[idx]) if idx < len(items) else None
            clue_idx = int(state.get("r2_clue_idx", 0))
            is_ok = bool(char_obj and matches_aliases(answer_text, char_obj["aliases"]))
            prog.questions_answered = (prog.questions_answered or 0) + 1
            if is_ok:
                pts = max(40, 100 - clue_idx * 25)
                prog.correct_count = (prog.correct_count or 0) + 1
                prog.raw_score = (prog.raw_score or 0) + pts
                _record_submission(session, tournament_id, p, 7, 2, idx, answer_text, True, pts, elapsed)
                state["r2_idx"] = idx + 1
                state["r2_clue_idx"] = 0
                state["r2_wrong"] = 0
                state["item_started_ts"] = now_ts
                msg = f"🕵️ **TO'G'RI!** Bu **{char_obj['name']}** edi (**+{pts} ball**)!"
            else:
                prog.wrong_count = (prog.wrong_count or 0) + 1
                w = int(state.get("r2_wrong", 0)) + 1
                state["r2_wrong"] = w
                _record_submission(session, tournament_id, p, 7, 2, idx, answer_text, False, 0, elapsed)
                if w >= 3:
                    state["r2_idx"] = idx + 1
                    state["r2_clue_idx"] = 0
                    state["r2_wrong"] = 0
                    state["item_started_ts"] = now_ts
                    msg = f"❌ 3 xato! To'g'ri javob **{char_obj['name']}** edi (0 ball)."
                else:
                    msg = f"❌ Noto'g'ri! ({w}/3 xato)"
            if state["r2_idx"] >= len(items):
                state["round"] = 3
                msg += "\n\n🎉 **2-raund yakunlandi! 3-raund — Logic Trial boshlandi!**"
            prog.state_json = json.dumps(state, ensure_ascii=False)
            prog.updated_at = _utc_now()
            await session.commit()
            return True, msg, prog

        if rnd == 3:
            items = state.get("r3_items", [])
            idx = int(state.get("r3_idx", 0))
            lt_obj = _find_by_id(GRAND_FINAL_LOGIC_TRIALS, items[idx]) if idx < len(items) else None
            is_ok = bool(lt_obj and matches_aliases(answer_text, lt_obj["aliases"]))
            prog.questions_answered = (prog.questions_answered or 0) + 1
            if is_ok:
                pts = max(50, 100 - int(state.get("r3_wrong", 0)) * 20)
                prog.correct_count = (prog.correct_count or 0) + 1
                prog.raw_score = (prog.raw_score or 0) + pts
                _record_submission(session, tournament_id, p, 7, 3, idx, answer_text, True, pts, elapsed)
                state["r3_idx"] = idx + 1
                state["r3_wrong"] = 0
                state["item_started_ts"] = now_ts
                msg = f"🧠 **TO'G'RI MANTIQ!** (**+{pts} ball**)"
            else:
                prog.wrong_count = (prog.wrong_count or 0) + 1
                w = int(state.get("r3_wrong", 0)) + 1
                state["r3_wrong"] = w
                _record_submission(session, tournament_id, p, 7, 3, idx, answer_text, False, 0, elapsed)
                if w >= 2:
                    state["r3_idx"] = idx + 1
                    state["r3_wrong"] = 0
                    state["item_started_ts"] = now_ts
                    msg = "❌ 2 xato! Keyingi mantiq sinoviga o'tildi (0 ball)."
                else:
                    msg = "❌ Noto'g'ri! Yana bir imkoniyat bor (1/2 xato)."
            if state["r3_idx"] >= len(items):
                state["round"] = 4
                msg += "\n\n👑 **3-raund yakunlandi! Hal qiluvchi 4-raund — King's Last Question ochildi!**"
            prog.state_json = json.dumps(state, ensure_ascii=False)
            prog.updated_at = _utc_now()
            await session.commit()
            return True, msg, prog

        if rnd == 4:
            is_ok = matches_aliases(answer_text, KINGS_LAST_QUESTION["aliases"])
            prog.questions_answered = (prog.questions_answered or 0) + 1
            if is_ok:
                pts = 200 + max(0, 30 - int(elapsed // 3))
                prog.correct_count = (prog.correct_count or 0) + 1
                prog.raw_score = (prog.raw_score or 0) + pts
                _record_submission(session, tournament_id, p, 7, 4, 0, answer_text, True, pts, elapsed)
                _complete_day_progress(prog, state)
                await session.commit()
                return True, f"👑 **KING'S LAST QUESTION TO'G'RI!** (**+{pts} ball**)\n\n🏆 Siz GRAND FINALNING barcha 4 raundini yakunladingiz!", prog
            else:
                prog.wrong_count = (prog.wrong_count or 0) + 1
                w = int(state.get("r4_wrong", 0)) + 1
                state["r4_wrong"] = w
                _record_submission(session, tournament_id, p, 7, 4, 0, answer_text, False, 0, elapsed)
                if w >= 2:
                    _complete_day_progress(prog, state)
                    await session.commit()
                    return True, "❌ 2 marta xato javob. Grand Final siz uchun yakunlandi!", prog
                prog.state_json = json.dumps(state, ensure_ascii=False)
                prog.updated_at = _utc_now()
                await session.commit()
                return True, "❌ Noto'g'ri! Hal qiluvchi savol uchun yana 1 ta urinish qoldi.", prog

    return False, "⚠️ Ushbu kun uchun matnli javob kutilmayapti.", prog


async def get_day_leaderboard(
    session: AsyncSession, tournament_id: int, day_number: int
) -> List[Tuple[models.KingsTournamentParticipant, Optional[models.KingsTournamentDayProgress]]]:
    """Kunlik sinov bo'yicha saralangan reyting ro'yxati."""
    eligible_statuses = ["active", "finalist", "champion"] if day_number == 7 else ["active", "eliminated", "finalist", "champion"]
    parts = (
        await session.execute(
            select(models.KingsTournamentParticipant).where(
                models.KingsTournamentParticipant.tournament_id == tournament_id,
                models.KingsTournamentParticipant.status.in_(eligible_statuses),
            )
        )
    ).scalars().all()

    progs = (
        await session.execute(
            select(models.KingsTournamentDayProgress).where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.day_number == day_number,
            )
        )
    ).scalars().all()
    prog_by_pid = {pr.participant_id: pr for pr in progs}

    # Faqat shu kunga yetib kelgan ishtirokchilarni ko'rsatamiz (eliminated_day < day_number bo'lmasa)
    filtered: List[Tuple[models.KingsTournamentParticipant, Optional[models.KingsTournamentDayProgress]]] = []
    for p in parts:
        if p.eliminated_day is not None and p.eliminated_day < day_number:
            continue
        filtered.append((p, prog_by_pid.get(p.id)))

    def _sort_key(pair):
        part, pr = pair
        if not pr:
            return (1, 0, 999999.0, 0, 999999.0, 0, part.id)
        return (
            0 if (pr.questions_answered or 0) > 0 else 1,
            -(pr.raw_score or 0),
            float(pr.time_spent_seconds or 999999.0),
            -(pr.tiebreaker_score or 0),
            float(pr.tiebreaker_time or 999999.0),
            -(pr.correct_count or 0),
            part.id,
        )

    filtered.sort(key=_sort_key)
    return filtered


def _compute_rating_points(rank: int, raw_score: int, max_raw_score: int, answered: int) -> int:
    if answered <= 0 and raw_score <= 0:
        return 0
    if rank in KT_RATING_BY_RANK:
        return KT_RATING_BY_RANK[rank]
    if 4 <= rank <= 10:
        return 50
    if max_raw_score <= 0:
        return 10
    scaled = 10 + int(30 * max(0, raw_score) / max_raw_score)
    return max(10, min(40, scaled))


async def launch_tiebreaker_question(
    session: AsyncSession, tournament_id: int
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Teng natijalar uchun qo'shimcha hal qiluvchi savol e'lon qiladi."""
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or t.current_stage_status != "open":
        return False, "⚠️ Hal qiluvchi savol faqat ochiq bosqichda yuboriladi.", None
    q_txt, opts, ans = random.choice(TIEBREAKER_QUESTIONS)
    payload = {"q": q_txt, "opts": opts, "ans": ans, "sent_ts": _utc_now().timestamp()}
    t.tiebreaker_active = True
    t.tiebreaker_question_json = json.dumps(payload, ensure_ascii=False)
    await session.commit()
    return True, "⚖️ Hal qiluvchi qo'shimcha savol faollashtirildi!", payload


async def submit_tiebreaker_choice(
    session: AsyncSession, tournament_id: int, user_id: int, choice_idx: int
) -> Tuple[bool, str]:
    t = await session.get(models.KingsTournament, tournament_id)
    if not t or not t.tiebreaker_active:
        return False, "⏳ Hozirda faol hal qiluvchi savol yo'q."
    p = await get_participant(session, tournament_id, user_id)
    if not p:
        return False, "❌ Ishtirokchi topilmadi."
    prog = (
        await session.execute(
            select(models.KingsTournamentDayProgress)
            .where(
                models.KingsTournamentDayProgress.tournament_id == tournament_id,
                models.KingsTournamentDayProgress.participant_id == p.id,
                models.KingsTournamentDayProgress.day_number == t.current_day,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not prog:
        return False, "❌ Siz bugungi sinovda qatnashmagansiz."
    if (prog.tiebreaker_score or 0) != 0 or (prog.tiebreaker_time or 0) > 0:
        return False, "✅ Siz hal qiluvchi savolga allaqachon javob bergansiz."

    tb = _parse_json(t.tiebreaker_question_json, {})
    elapsed = max(0.1, _utc_now().timestamp() - float(tb.get("sent_ts", _utc_now().timestamp())))
    is_ok = (choice_idx == int(tb.get("ans", 0)))
    prog.tiebreaker_score = 100 if is_ok else -1
    prog.tiebreaker_time = round(elapsed, 2)
    _record_submission(
        session, tournament_id, p, t.current_day, 99, 0,
        tb.get("opts", [""])[choice_idx] if tb.get("opts") else str(choice_idx),
        is_ok, 100 if is_ok else 0, elapsed,
    )
    await session.commit()
    return True, (f"⚖️ To'g'ri javob ({elapsed:.1f}s)!" if is_ok else f"❌ Noto'g'ri ({elapsed:.1f}s).")


async def close_and_rank_day(
    session: AsyncSession,
    tournament_id: int,
    day_number: Optional[int] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Kunlik sinovni yakunlaydi, reyting ballarini (100/80/65/50/10-40) beradi,
    saralash (40->32->24->20->12->8->4->1) ni bajaradi va 7-kunda unvonlarni taqsimlaydi.
    """
    t = (
        await session.execute(
            select(models.KingsTournament).where(models.KingsTournament.id == tournament_id).with_for_update()
        )
    ).scalar_one_or_none()
    if not t:
        return False, "❌ Turnir topilmadi.", {}
    if t.status == "completed":
        return False, "🏁 Turnir allaqachon yakunlangan.", {}

    target_day = day_number if day_number is not None else t.current_day
    if target_day < 1 or target_day > 7:
        return False, "❌ Noto'g'ri kun raqami.", {}
    if t.current_day == target_day and t.current_stage_status == "closed":
        return False, f"ℹ️ {target_day}-kun allaqachon yakunlangan va saralangan!", {}

    cfg = KT_SCHEDULE[target_day]
    ranked = await get_day_leaderboard(session, t.id, target_day)
    if not ranked:
        t.current_stage_status = "closed"
        await session.commit()
        return False, "❌ Ushbu kunda ishtirokchilar topilmadi.", {}

    # Hali tugallanmagan progresslarni yakunlash
    now_dt = _utc_now()
    max_raw = max(((pr.raw_score or 0) for _, pr in ranked if pr), default=0)
    advance_cap = int(cfg["advance_count"])
    results_summary: List[Dict[str, Any]] = []

    for rank_idx, (part, pr) in enumerate(ranked, start=1):
        if pr is None:
            pr = models.KingsTournamentDayProgress(
                tournament_id=t.id,
                participant_id=part.id,
                user_id=part.user_id,
                day_number=target_day,
                stage_code=cfg["code"],
                raw_score=0,
                questions_answered=0,
                completed=True,
                completed_at=now_dt,
            )
            session.add(pr)
            await session.flush()
        elif not pr.completed:
            state = _parse_json(pr.state_json, {})
            _complete_day_progress(pr, state)

        pts = _compute_rating_points(
            rank=rank_idx,
            raw_score=pr.raw_score or 0,
            max_raw_score=max_raw,
            answered=pr.questions_answered or 0,
        )
        pr.daily_rank = rank_idx
        pr.rating_points = pts

        part.total_rating_points = (part.total_rating_points or 0) + pts
        part.total_raw_score = (part.total_raw_score or 0) + (pr.raw_score or 0)
        part.total_time_seconds = round(float(part.total_time_seconds or 0.0) + float(pr.time_spent_seconds or 0.0), 2)

        stage_bonus_gold = 0
        stage_bonus_prestige = 0

        if target_day < 7:
            if rank_idx <= advance_cap and (pr.questions_answered or 0) > 0:
                pr.advanced = True
                part.status = "finalist" if target_day == 6 else "active"
                b_gold = int(cfg.get("advance_bonus_gold", 0) or 0)
                b_pres = int(cfg.get("advance_bonus_prestige", 0) or 0)
                if b_gold > 0 or b_pres > 0:
                    u_obj = await session.get(models.User, part.user_id)
                    if u_obj:
                        u_obj.gold = (u_obj.gold or 0) + b_gold
                        u_obj.prestige = (u_obj.prestige or 0) + b_pres
                        stage_bonus_gold = b_gold
                        stage_bonus_prestige = b_pres
                        session.add(
                            models.Transaction(
                                user_id=u_obj.id,
                                amount_gold=b_gold,
                                action_type="kings_tournament_stage_bonus",
                                details=(
                                    f"👑 {t.title} {target_day}-kun ({cfg['start_count']}→{advance_cap}) "
                                    f"saralash bonusi (+{b_gold:,}🪙, +{b_pres:,} Prestige)"
                                ),
                                created_at=now_dt,
                            )
                        )
            else:
                pr.advanced = False
                part.status = "eliminated"
                part.eliminated_day = target_day
        else:
            # 7-kun: Grand Final!
            pr.advanced = (rank_idx == 1)
            part.final_rank = rank_idx
            if rank_idx == 1:
                part.status = "champion"
            elif rank_idx <= 4:
                part.status = "finalist"
            else:
                part.status = "eliminated"
                part.eliminated_day = 7

            if rank_idx in KT_FINAL_TITLES:
                t_info = KT_FINAL_TITLES[rank_idx]
                part.awarded_title_code = t_info["code"]
                _, _, title_obj = await grant_title_to_user(
                    session,
                    part.user_id,
                    title_code=t_info["code"],
                    title_name=t_info["name"],
                    icon=t_info["icon"],
                    description=f"{t.title} ({t.start_date} — {t.final_date}) {rank_idx}-o'rin",
                    rarity="AFSONAVIY" if rank_idx <= 2 else "NOYOB",
                    commit=False,
                )
                u_obj = await session.get(models.User, part.user_id)
                if u_obj:
                    u_obj.gold = (u_obj.gold or 0) + t_info["gold_reward"]
                    u_obj.prestige = (u_obj.prestige or 0) + t_info["prestige_reward"]
                    if title_obj and not u_obj.active_title_id:
                        u_obj.active_title_id = title_obj.id
                        u_obj.title = f"{title_obj.icon} {title_obj.name}"
                    session.add(
                        models.Transaction(
                            user_id=u_obj.id,
                            amount_gold=t_info["gold_reward"],
                            action_type="kings_tournament_reward",
                            details=f"👑 {t.title} {rank_idx}-o'rin ({t_info['name']})",
                            created_at=now_dt,
                        )
                    )

        results_summary.append({
            "rank": rank_idx,
            "user_id": part.user_id,
            "telegram_id": part.telegram_id,
            "name": part.display_name,
            "username": part.username,
            "raw_score": pr.raw_score or 0,
            "time_spent": pr.time_spent_seconds or 0.0,
            "rating_points": pts,
            "advanced": pr.advanced,
            "stage_bonus_gold": stage_bonus_gold,
            "stage_bonus_prestige": stage_bonus_prestige,
            "title_name": KT_FINAL_TITLES[rank_idx]["name"] if (target_day == 7 and rank_idx in KT_FINAL_TITLES) else None,
        })

    t.current_stage_status = "closed"
    t.tiebreaker_active = False
    if target_day == 7:
        t.status = "completed"
        t.completed_at = now_dt

    await session.commit()

    # Hisobot matnini tuzish (barcha o'tganlar va chiqqanlar to'liq ko'rsatiladi)
    lines = [
        f"🏁 **{target_day}-KUN YAKUNLANDI: {cfg['weekday'].upper()} — {cfg['name']}**",
        f"📅 {escape_md(t.title)} (`{t.start_date}` — `{t.final_date}`)\n",
    ]
    if target_day < 7:
        adv_rows = [r for r in results_summary if r["advanced"]]
        elim_rows = [r for r in results_summary if not r["advanced"]]
        adv_g = int(cfg.get("advance_bonus_gold", 0) or 0)
        adv_p = int(cfg.get("advance_bonus_prestige", 0) or 0)
        next_label = "Yakshanba GRAND FINALIGA" if target_day == 6 else f"{target_day + 1}-kunga ({KT_SCHEDULE[target_day + 1]['name']})"

        lines.append(f"✅ **KEYINGI BOSQICHGA — {next_label} O'TGANLAR ({len(adv_rows)} nafar):**")
        if adv_g > 0 or adv_p > 0:
            lines.append(f"🎁 _Har bir o'tgan ishtirokchiga: +{adv_g:,}🪙 va +{adv_p:,} Prestige berildi!_")
        if not adv_rows:
            lines.append("_Hech kim saralashdan o'ta olmadi._")
        for row in adv_rows:
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(row["rank"], f"{row['rank']}.")
            uname = f" (@{escape_md(row['username'])})" if row.get("username") else ""
            lines.append(
                f"{medal} **{escape_md(row['name'])}**{uname} — {row['raw_score']} ball ({row['time_spent']:.1f}s) | "
                f"+{row['rating_points']} r."
            )

        if elim_rows:
            lines.append("")
            lines.append(f"❌ **SARALASHDAN CHIQQANLAR ({len(elim_rows)} nafar):**")
            for row in elim_rows:
                uname = f" (@{escape_md(row['username'])})" if row.get("username") else ""
                lines.append(
                    f"{row['rank']}. {escape_md(row['name'])}{uname} — {row['raw_score']} ball ({row['time_spent']:.1f}s)"
                )
    else:
        lines.append("🏆 **GRAND FINAL YAKUNIY NATIJALARI VA UNVONLAR:**\n")
        for row in results_summary:
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(row["rank"], f"{row['rank']}.")
            uname = f" (@{escape_md(row['username'])})" if row.get("username") else ""
            st = f"👑 {row['title_name']}" if row["title_name"] else "❌ Final ishtirokchisi"
            reward_note = ""
            if row["rank"] in KT_FINAL_TITLES:
                ti = KT_FINAL_TITLES[row["rank"]]
                reward_note = f" (+{ti['gold_reward']:,}🪙, +{ti['prestige_reward']:,} Prestige)"
            lines.append(
                f"{medal} **{escape_md(row['name'])}**{uname} — {row['raw_score']} ball ({row['time_spent']:.1f}s) | "
                f"+{row['rating_points']} r. | {st}{reward_note}"
            )

    report_chunks = _chunk_lines(lines, max_len=3600)
    full_text = "\n".join(lines)

    return True, full_text, {
        "day": target_day,
        "tournament_title": t.title,
        "summary": results_summary,
        "text": full_text,
        "chunks": report_chunks,
    }


def _chunk_lines(lines: List[str], max_len: int = 3600) -> List[str]:
    """Telegram 4096 belgilik limitidan oshmasligi uchun xabarni satrlar bo'yicha xavfsiz bo'ladi."""
    chunks: List[str] = []
    cur: List[str] = []
    cur_len = 0
    for line in lines:
        add_len = len(line) + (1 if cur else 0)
        if cur and cur_len + add_len > max_len:
            chunks.append("\n".join(cur))
            cur = [line]
            cur_len = len(line)
        else:
            cur.append(line)
            cur_len += add_len
    if cur:
        chunks.append("\n".join(cur))
    return chunks or [""]


async def send_chunks_to_community(bot_app, chunks: List[str]):
    """Turnir hisobotining barcha qismlarini rasmiy kanal va guruhga yuboradi."""
    if not bot_app:
        return
    from config import COMMUNITY_CHANNEL_ID, COMMUNITY_GROUP_ID

    bot = getattr(bot_app, "bot", bot_app)
    for chat_id in (COMMUNITY_CHANNEL_ID, COMMUNITY_GROUP_ID):
        if not chat_id:
            continue
        for chunk in chunks:
            if not chunk.strip():
                continue
            try:
                await bot.send_message(chat_id=chat_id, text=chunk[:3900], parse_mode="Markdown")
            except Exception:
                try:
                    await bot.send_message(chat_id=chat_id, text=chunk.replace("*", "").replace("`", "")[:3900])
                except Exception:
                    pass
            await asyncio.sleep(0.05)


async def notify_day_opened_dm(bot_app, tg_ids: List[int], tournament_title: str, day_number: int):
    """Kun ochilganda barcha faol ishtirokchilarga shaxsiy xabar yuboradi."""
    if not bot_app or not tg_ids:
        return
    bot = getattr(bot_app, "bot", bot_app)
    cfg = KT_SCHEDULE[day_number]
    text = (
        f"👑 **{escape_md(tournament_title)} — {day_number}-KUN BOSHLANDI!**\n\n"
        f"📅 **{cfg['weekday']} — {cfg['emoji']} {cfg['name']}**\n"
        f"{cfg['description']}\n\n"
        f"👉 Ishtirok etish uchun `/kt` buyrug'ini bosing!"
    )
    for tid in tg_ids:
        if not tid:
            continue
        try:
            await bot.send_message(chat_id=tid, text=text, parse_mode="Markdown")
        except Exception:
            try:
                await bot.send_message(chat_id=tid, text=text.replace("*", "").replace("`", ""))
            except Exception:
                pass
        await asyncio.sleep(0.04)


async def notify_day_closed_dm(bot_app, tournament_title: str, day_number: int, summary: List[Dict[str, Any]]):
    """Kun yakunlanganda har bir ishtirokchiga shaxsiy natija va keyingi bosqichga o'tganligi haqida xabar yuboradi."""
    if not bot_app or not summary:
        return
    bot = getattr(bot_app, "bot", bot_app)
    cfg = KT_SCHEDULE[day_number]
    for row in summary:
        tid = row.get("telegram_id")
        if not tid:
            continue
        if day_number < 7:
            if row.get("advanced"):
                next_txt = "Yakshanba GRAND FINALIGA yo'l oldingiz!" if day_number == 6 else f"{day_number + 1}-kunga o'tdingiz!"
                bonus_txt = ""
                if row.get("stage_bonus_gold") or row.get("stage_bonus_prestige"):
                    bonus_txt = f"\n🎁 Bosqich bonusi: **+{row['stage_bonus_gold']:,}🪙, +{row['stage_bonus_prestige']:,} Prestige**"
                txt = (
                    f"✅ **TABRIKLAYMIZ! {next_txt}**\n\n"
                    f"👑 {escape_md(tournament_title)} — {day_number}-kun ({cfg['name']})\n"
                    f"🏅 O'rningiz: **#{row['rank']}** | Ball: **{row['raw_score']}** ({row['time_spent']:.1f}s)\n"
                    f"⭐ Reyting: **+{row['rating_points']} ball**{bonus_txt}"
                )
            else:
                txt = (
                    f"❌ **SARALASHDAN CHIQDINGIZ**\n\n"
                    f"👑 {escape_md(tournament_title)} — {day_number}-kun ({cfg['name']})\n"
                    f"🏅 O'rningiz: **#{row['rank']}** | Ball: **{row['raw_score']}** ({row['time_spent']:.1f}s)\n"
                    f"Ishtirokingiz uchun rahmat!"
                )
        else:
            ti = KT_FINAL_TITLES.get(row["rank"])
            title_line = f"\n👑 Unvon: **{ti['name']}** (+{ti['gold_reward']:,}🪙, +{ti['prestige_reward']:,} Prestige)" if ti else ""
            txt = (
                f"🏆 **GRAND FINAL YAKUNLANDI!**\n\n"
                f"👑 {escape_md(tournament_title)}\n"
                f"🏅 Yakuniy o'rningiz: **#{row['rank']}** | Ball: **{row['raw_score']}**{title_line}"
            )
        try:
            await bot.send_message(chat_id=tid, text=txt, parse_mode="Markdown")
        except Exception:
            try:
                await bot.send_message(chat_id=tid, text=txt.replace("*", "").replace("`", ""))
            except Exception:
                pass
        await asyncio.sleep(0.04)


async def process_kings_tournament_schedule(session: AsyncSession, bot_app=None) -> Optional[str]:
    """
    1 haftalik avtomatik jadval (Dushanba->Yakshanba, Toshkent UTC+5):
    - Ochilish soati (masalan 19:00) da tegishli kun sinovini ochadi;
    - Yopilish soati (masalan 23:00) da natijalarni saralab e'lon qiladi.
    """
    t = (
        await session.execute(
            select(models.KingsTournament)
            .where(
                models.KingsTournament.status.in_(["registration", "active"]),
                models.KingsTournament.auto_schedule == True,
            )
            .order_by(models.KingsTournament.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if not t:
        return None

    try:
        start_d = datetime.strptime(t.start_date, "%Y-%m-%d").date()
    except Exception:
        return None

    now_uzt = _uzt_now()
    day_offset = (now_uzt.date() - start_d).days + 1
    if day_offset < 1:
        return None

    open_h = int(getattr(t, "daily_open_hour_uzt", 19) or 19)
    close_h = int(getattr(t, "daily_close_hour_uzt", 23) or 23)

    # 1) Agar oldingi kun hali ochiq qolib ketgan bo'lsa (yoki yopilish vaqti kelgan bo'lsa) -> yopish
    if t.current_day >= 1 and t.current_stage_status == "open":
        should_close = False
        if day_offset > t.current_day:
            should_close = True
        elif day_offset == t.current_day and now_uzt.hour >= close_h:
            should_close = True
        elif t.stage_ends_at and _utc_now() >= t.stage_ends_at:
            should_close = True
        if should_close:
            closing_day = t.current_day
            ok_c, msg_c, res_c = await close_and_rank_day(session, t.id, day_number=closing_day)
            if ok_c:
                if bot_app:
                    await send_chunks_to_community(bot_app, res_c.get("chunks", [msg_c]))
                    asyncio.create_task(
                        notify_day_closed_dm(bot_app, res_c.get("tournament_title", t.title), closing_day, res_c.get("summary", []))
                    )
                return f"closed_day_{closing_day}"

    # 2) Bugungi kunni avtomatik ochish
    if 1 <= day_offset <= 7 and t.current_day < day_offset and t.current_stage_status != "open":
        if now_uzt.hour >= open_h:
            duration_mins = max(30, (close_h - open_h) * 60) if close_h > open_h else 240
            ok_s, msg_s, t_started = await start_tournament_day(
                session, t.id, day_number=day_offset, duration_minutes=duration_mins
            )
            if ok_s and t_started:
                cfg = KT_SCHEDULE[day_offset]
                open_msg = (
                    f"👑 **{escape_md(t_started.title)} — {day_offset}-KUN BOSHLANDI!**\n\n"
                    f"📅 **{cfg['weekday']} — {cfg['emoji']} {cfg['name']}**\n"
                    f"{cfg['description']}\n\n"
                    f"👉 Ishtirok etish uchun botda `/kt` buyrug'ini bosing (javoblar faqat shaxsiy panelda qabul qilinadi!)."
                )
                if bot_app:
                    await send_chunks_to_community(bot_app, [open_msg])
                    eligible_statuses = ["active", "finalist"] if day_offset == 7 else ["active"]
                    tg_ids = (
                        await session.execute(
                            select(models.KingsTournamentParticipant.telegram_id).where(
                                models.KingsTournamentParticipant.tournament_id == t_started.id,
                                models.KingsTournamentParticipant.status.in_(eligible_statuses),
                            )
                        )
                    ).scalars().all()
                    asyncio.create_task(notify_day_opened_dm(bot_app, list(tg_ids), t_started.title, day_offset))
                return f"opened_day_{day_offset}"

    return None
