"""
👑 KING'S TOURNAMENT — Alohida O'yinchi va Tashkilotchi Paneli.
40 ishtirokchi • 7 kun (Dushanba -> Yakshanba) • 1 Chempion.
"""
import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import (
    COMMUNITY_CHANNEL_ID,
    COMMUNITY_GROUP_ID,
    escape_md,
    is_admin,
)
from data.kings_tournament_data import (
    CHARACTER_HUNT_POOL,
    GRAND_FINAL_LOGIC_TRIALS,
    GRAND_FINAL_MYSTERY_CHARACTERS,
    KINGS_LAST_QUESTION,
    KT_FINAL_TITLES,
    KT_SCHEDULE,
    RIDDLE_CHAIN_POOL,
    WHO_AM_I_PRESET_QUESTIONS,
)
from database import AsyncSessionLocal, crud, models
from services import kings_tournament_service as kt_svc

logger = logging.getLogger(__name__)


async def _safe_answer(query, text: Optional[str] = None, show_alert: bool = False):
    """CallbackQuery.answer ni xavfsiz chaqirish (NetworkError / eskirgan tugma xatolarida jarayonni to'xtatmaydi)."""
    if not query:
        return
    try:
        if text is not None:
            await _safe_answer(query, text, show_alert=show_alert)
        else:
            await _safe_answer(query)
    except Exception:
        pass


async def _safe_send_or_edit(target, text: str, reply_markup=None, parse_mode: str = "Markdown"):
    clean_text = text.replace("**", "").replace("*", "").replace("`", "")
    if hasattr(target, "edit_message_text"):
        for attempt in range(2):
            try:
                await target.edit_message_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
                return
            except Exception as err:
                if "message is not modified" in str(err).lower():
                    return
                if attempt == 0 and any(k in str(err).lower() for k in ("connect", "timeout", "network")):
                    await asyncio.sleep(0.35)
                    continue
                try:
                    await target.edit_message_text(clean_text, reply_markup=reply_markup)
                    return
                except Exception as err2:
                    if "message is not modified" in str(err2).lower():
                        return
                    if getattr(target, "message", None):
                        try:
                            await target.message.reply_text(clean_text, reply_markup=reply_markup)
                        except Exception:
                            pass
                    return
        return
    msg_obj = getattr(target, "effective_message", None) or target
    for attempt in range(2):
        try:
            await msg_obj.reply_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
            return
        except Exception as err:
            if attempt == 0 and any(k in str(err).lower() for k in ("connect", "timeout", "network")):
                await asyncio.sleep(0.35)
                continue
            try:
                await msg_obj.reply_text(clean_text, reply_markup=reply_markup)
            except Exception:
                pass
            return


def _find_pool_item(pool: List[Dict[str, Any]], item_id: str) -> Optional[Dict[str, Any]]:
    for item in pool:
        if item.get("id") == item_id:
            return item
    return None


def _status_badge_uz(status: str) -> str:
    return {
        "registration": "🟢 Ro'yxatdan o'tish ochiq",
        "active": "🔥 Chempionat davom etmoqda",
        "completed": "🏁 Yakunlangan",
    }.get(status, status)


def _part_status_uz(part: Optional[models.KingsTournamentParticipant]) -> str:
    if not part:
        return "⚪ Ro'yxatdan o'tmagan"
    return {
        "active": "✅ Faol ishtirokchi",
        "finalist": "👑 Grand Final ishtirokchisi",
        "champion": "🏆 KING'S CHAMPION",
        "eliminated": f"❌ {part.eliminated_day or '?'}-kunda saralashdan chiqdi",
    }.get(part.status, part.status)


# ============================================================
# ASOSIY PANEL (PLAYER HUB)
# ============================================================

async def _render_kt_hub(target, tg_user, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("kt_awaiting_input", None)
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, tg_user.id)
        if not user:
            await _safe_send_or_edit(target, "❌ Avval /start bosib ro'yxatdan o'ting.")
            return

        t = await kt_svc.get_current_tournament(session)
        if not t:
            lines = [
                "👑 **KING'S TOURNAMENT**",
                "━━━━━━━━━━━━━━━━━━━━━━",
                "📜 _40 ishtirokchi • 7 kun (Dushanba–Yakshanba) • 1 Chempion_\n",
                "🕊️ Hozircha faol King's Tournament e'lon qilinmagan.",
                "Tashkilotchi yangi 1 haftalik chempionatni ochganida barcha lordlarga xabar yuboriladi!",
            ]
            buttons = [
                [InlineKeyboardButton("📅 7 Kunlik Jadval & Qoidalar", callback_data="kt_rules")],
                [InlineKeyboardButton("🏆 Unvonlar & Ball Tizimi", callback_data="kt_titles_info")],
            ]
            if is_admin(tg_user.id):
                buttons.append([InlineKeyboardButton("⚙️ Tashkilotchi Admin Paneli", callback_data="kt_admin_menu")])
            buttons.append([InlineKeyboardButton("🔙 Asosiy Menyu", callback_data="menu_main")])
            await _safe_send_or_edit(target, "\n".join(lines), InlineKeyboardMarkup(buttons))
            return

        counts = await kt_svc.get_participant_counts(session, t.id)
        part = await kt_svc.get_participant(session, t.id, user.id)

        cur_day = t.current_day or 0
        if cur_day >= 1 and cur_day in KT_SCHEDULE:
            cfg = KT_SCHEDULE[cur_day]
            st_flag = "🟢 OCHIQ" if t.current_stage_status == "open" else "🔒 Yopilgan"
            stage_line = f"⚔️ **Joriy bosqich:** {cur_day}-kun ({cfg['weekday']}) — {cfg['emoji']} {cfg['name']} [{st_flag}]"
        else:
            stage_line = "⏳ **Joriy bosqich:** Ro'yxatdan o'tish (1-kun Dushanba kutilmoqda)"

        lines = [
            f"👑 **{escape_md(t.title)}**",
            "━━━━━━━━━━━━━━━━━━━━━━",
            f"📊 **Holat:** {_status_badge_uz(t.status)}",
            f"📅 **Muddat:** `{t.start_date}` — `{t.final_date}` (7 kun)",
            f"🛡️ **Tashkilotchi:** {escape_md(t.organizer_name)}",
            f"👥 **Ishtirokchilar:** **{counts['total']} / {t.max_participants}** nafar (Faol: {counts['active'] + counts['finalist']})",
            stage_line,
            "",
            f"👤 **Sizning holatingiz:** {_part_status_uz(part)}",
        ]
        if part:
            lines.append(f"⭐ **Umumiy reyting ballingiz:** **{part.total_rating_points:,}** ball")
            if cur_day >= 1 and t.current_stage_status == "open":
                prog = (
                    await session.execute(
                        select(models.KingsTournamentDayProgress).where(
                            models.KingsTournamentDayProgress.tournament_id == t.id,
                            models.KingsTournamentDayProgress.participant_id == part.id,
                            models.KingsTournamentDayProgress.day_number == cur_day,
                        )
                    )
                ).scalar_one_or_none()
                if prog:
                    lines.append(
                        f"📝 **{cur_day}-kun natijangiz:** {prog.raw_score} ball "
                        f"({'✅ Yakunlandi' if prog.completed else '⏳ Davom etmoqda'})"
                    )

        buttons = []
        can_join = (
            part is None
            and t.status in ("registration", "active")
            and (cur_day == 0 or (cur_day == 1 and t.current_stage_status != "closed"))
            and counts["total"] < (t.max_participants or 40)
        )
        if can_join:
            buttons.append([InlineKeyboardButton("✅ Turnirga Ro'yxatdan O'tish", callback_data=f"kt_join:{t.id}")])
        elif part and t.status == "registration":
            buttons.append([InlineKeyboardButton("🚪 Ro'yxatdan Chiqish", callback_data=f"kt_leave:{t.id}")])

        # Bugungi sinovga kirish tugmasi
        if part and t.status == "active" and t.current_stage_status == "open" and cur_day >= 1:
            eligible = (cur_day == 7 and part.status in ("active", "finalist")) or (cur_day < 7 and part.status == "active")
            if eligible:
                cfg = KT_SCHEDULE[cur_day]
                buttons.append([
                    InlineKeyboardButton(
                        f"⚔️ {cur_day}-Kun: {cfg['name']} — Kirish",
                        callback_data=f"kt_play:{t.id}:{cur_day}",
                    )
                ])
            if t.tiebreaker_active and eligible:
                buttons.append([
                    InlineKeyboardButton("⚖️ Hal Qiluvchi Savolga Javob", callback_data=f"kt_tb_view:{t.id}")
                ])

        buttons.append([
            InlineKeyboardButton("📊 Reyting & Natijalar", callback_data=f"kt_leaderboard:{t.id}"),
            InlineKeyboardButton(f"👥 Ishtirokchilar ({counts['total']})", callback_data=f"kt_participants:{t.id}:0"),
        ])
        buttons.append([
            InlineKeyboardButton("📅 7 Kunlik Jadval", callback_data="kt_rules"),
            InlineKeyboardButton("🏆 Unvonlar & Ball", callback_data="kt_titles_info"),
        ])
        if is_admin(tg_user.id):
            buttons.append([InlineKeyboardButton("⚙️ Tashkilotchi Admin Paneli", callback_data="kt_admin_menu")])
        buttons.append([InlineKeyboardButton("🔙 Asosiy Menyu", callback_data="menu_main")])

        await _safe_send_or_edit(target, "\n".join(lines), InlineKeyboardMarkup(buttons))


async def kt_menu_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/kt, /kingstournament, /qirol_turniri buyruqlari"""
    chat = update.effective_chat
    if chat and chat.type in ("group", "supergroup"):
        bot_username = context.bot.username or "ironthrone_rpgbot"
        await update.effective_message.reply_text(
            "👑 **KING'S TOURNAMENT (7 KUNLIK CHEMPIONAT)**\n\n"
            "Qoidaga ko'ra, javoblar faqat botning shaxsiy panelida yuboriladi.\n"
            "👇 Turnir paneliga kirish uchun tugmani bosing:",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("👑 Shaxsiy Panelda Ochish", url=f"https://t.me/{bot_username}?start=kt")]
            ]),
        )
        return
    await _render_kt_hub(update.effective_message, update.effective_user, context)


async def kt_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        try:
            await _safe_answer(query)
        except Exception:
            pass
    await _render_kt_hub(query, update.effective_user, context)


async def kt_rules_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await _safe_answer(query)
    lines = [
        "📅 **KING'S TOURNAMENT — 7 KUNLIK JADVAL VA QOIDALAR**\n",
        "40 nafar ishtirokchi • Dushanbadan Yakshanbagacha • 1 Chempion\n",
    ]
    for d in range(1, 8):
        c = KT_SCHEDULE[d]
        adv = "1 Chempion" if d == 7 else f"{c['advance_count']} nafar"
        lines.append(f"{c['emoji']} **{d}-kun ({c['weekday']}) — {c['name']}** (`{c['start_count']} → {adv}`)")
        lines.append(f"   _{c['description'].splitlines()[0]}_")
    lines.extend([
        "\n📜 **Asosiy qoidalar:**",
        "• Javoblar faqat botning shaxsiy panelida yuboriladi (guruhda tarqatish taqiqlanadi).",
        "• Har bir javobning to'g'riligi va yuborilgan vaqti (soniyagacha) qayd etiladi.",
        "• Ballar teng bo'lsa: vaqt ustunligi va hal qiluvchi qo'shimcha savol qo'llanadi.",
    ])
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Turnir Paneliga Qaytish", callback_data="menu_kt")]])
    await _safe_send_or_edit(query, "\n".join(lines), kb)


async def kt_titles_info_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await _safe_answer(query)
    lines = [
        "🏆 **BALL TIZIMI VA CHEMPIONAT UNVONLARI**\n",
        "📊 **Kunlik reyting ballari:**",
        "• 🥇 1-o'rin: **100 ball**",
        "• 🥈 2-o'rin: **80 ball**",
        "• 🥉 3-o'rin: **65 ball**",
        "• 🏅 4–10-o'rinlar: **50 ball**",
        "• ⚔️ Qolgan ishtirokchilar: natijaga qarab **10–40 ball**\n",
        "🎁 **Har bir bosqichga o'tish bonuslari (1–6-kunlar):**",
    ]
    for d in range(1, 7):
        c = KT_SCHEDULE[d]
        lines.append(
            f"• {c['emoji']} {d}-kun ({c['start_count']} → {c['advance_count']}): "
            f"**+{c['advance_bonus_gold']:,}🪙, +{c['advance_bonus_prestige']:,} Prestige**"
        )
    lines.extend([
        "",
        "👑 **Grand Final (Yakshanba) unvonlari va mukofotlari:**",
    ])
    for r in (1, 2, 3, 4):
        ti = KT_FINAL_TITLES[r]
        lines.append(
            f"• {ti['icon']} **{r}-o'rin — {ti['name']}** "
            f"(+{ti['gold_reward']:,}🪙, +{ti['prestige_reward']:,} Prestige)"
        )
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Turnir Paneliga Qaytish", callback_data="menu_kt")]])
    await _safe_send_or_edit(query, "\n".join(lines), kb)


async def kt_join_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        if not user:
            await _safe_answer(query, "❌ Avval /start bosing.", show_alert=True)
            return
        ok, msg, _ = await kt_svc.register_participant(session, t_id, user)
    await _safe_answer(query, msg.replace("**", "")[:190], show_alert=True)
    await _render_kt_hub(query, update.effective_user, context)


async def kt_leave_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        if not user:
            await _safe_answer(query, "❌ Avval /start bosing.", show_alert=True)
            return
        ok, msg = await kt_svc.unregister_participant(session, t_id, user.id)
    await _safe_answer(query, msg[:190], show_alert=True)
    await _render_kt_hub(query, update.effective_user, context)


async def kt_participants_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_answer(query)
    parts = query.data.split(":")
    t_id = int(parts[1])
    page = int(parts[2]) if len(parts) > 2 else 0
    per_page = 20

    async with AsyncSessionLocal() as session:
        t = await session.get(models.KingsTournament, t_id)
        rows = (
            await session.execute(
                select(models.KingsTournamentParticipant)
                .where(models.KingsTournamentParticipant.tournament_id == t_id)
                .order_by(
                    desc(models.KingsTournamentParticipant.total_rating_points),
                    models.KingsTournamentParticipant.id,
                )
            )
        ).scalars().all()

    total = len(rows)
    chunk = rows[page * per_page : (page + 1) * per_page]
    lines = [f"👥 **ISHTIROKCHILAR RO'YXATI ({total}/{t.max_participants if t else 40})**\n"]
    if not chunk:
        lines.append("Hozircha ro'yxat bo'sh.")
    for idx, p in enumerate(chunk, start=page * per_page + 1):
        icon = {"active": "✅", "finalist": "👑", "champion": "🏆", "eliminated": "❌"}.get(p.status, "•")
        uname = f" (@{escape_md(p.username)})" if p.username else ""
        lines.append(f"{idx}. {icon} **{escape_md(p.display_name)}**{uname} — {p.total_rating_points} ball")

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Oldingi", callback_data=f"kt_participants:{t_id}:{page - 1}"))
    if (page + 1) * per_page < total:
        nav.append(InlineKeyboardButton("Keyingi ➡️", callback_data=f"kt_participants:{t_id}:{page + 1}"))
    buttons = [nav] if nav else []
    buttons.append([InlineKeyboardButton("🔙 Turnir Paneliga Qaytish", callback_data="menu_kt")])
    await _safe_send_or_edit(query, "\n".join(lines), InlineKeyboardMarkup(buttons))


async def kt_leaderboard_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_answer(query)
    parts = query.data.split(":")
    t_id = int(parts[1])
    day_filter = int(parts[2]) if len(parts) > 2 else 0

    async with AsyncSessionLocal() as session:
        t = await session.get(models.KingsTournament, t_id)
        if not t:
            await _safe_send_or_edit(query, "❌ Turnir topilmadi.")
            return
        if day_filter == 0 and (t.current_day or 0) >= 1:
            day_filter = t.current_day

        if day_filter >= 1:
            ranked = await kt_svc.get_day_leaderboard(session, t.id, day_filter)
            cfg = KT_SCHEDULE[day_filter]
            lines = [f"📊 **{day_filter}-KUN REYTINGI: {cfg['name']}**\n"]
            for idx, (p, pr) in enumerate(ranked[:20], start=1):
                medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(idx, f"{idx}.")
                sc = pr.raw_score if pr else 0
                tm = pr.time_spent_seconds if pr else 0.0
                rp = pr.rating_points if pr else 0
                lines.append(f"{medal} **{escape_md(p.display_name)}** — {sc} ball ({tm:.1f}s) | +{rp} r.")
            if not ranked:
                lines.append("Hali natijalar yo'q.")
        else:
            all_p = (
                await session.execute(
                    select(models.KingsTournamentParticipant)
                    .where(models.KingsTournamentParticipant.tournament_id == t.id)
                    .order_by(desc(models.KingsTournamentParticipant.total_rating_points), models.KingsTournamentParticipant.total_time_seconds)
                    .limit(20)
                )
            ).scalars().all()
            lines = ["🏆 **UMUMIY CHEMPIONAT REYTINGI**\n"]
            for idx, p in enumerate(all_p, start=1):
                lines.append(f"{idx}. **{escape_md(p.display_name)}** — {p.total_rating_points} reyting ball")

    day_row = [
        InlineKeyboardButton(f"{d}-k", callback_data=f"kt_leaderboard:{t_id}:{d}")
        for d in range(1, 8)
    ]
    kb = InlineKeyboardMarkup([
        day_row[:4],
        day_row[4:],
        [InlineKeyboardButton("🔙 Turnir Paneliga Qaytish", callback_data="menu_kt")],
    ])
    await _safe_send_or_edit(query, "\n".join(lines), kb)


# ============================================================
# KUNLIK SINOVLARNI O'YNASH (1..7 KUN)
# ============================================================

async def _render_active_trial(
    target,
    context: ContextTypes.DEFAULT_TYPE,
    t: models.KingsTournament,
    part: models.KingsTournamentParticipant,
    prog: models.KingsTournamentDayProgress,
    banner_msg: str = "",
):
    day_num = t.current_day
    cfg = KT_SCHEDULE[day_num]
    state = json.loads(prog.state_json or "{}")
    prefix = f"{banner_msg}\n━━━━━━━━━━━━━━━━━━━━━━\n" if banner_msg else ""

    if prog.completed:
        context.user_data.pop("kt_awaiting_input", None)
        text = (
            f"{prefix}🏁 **{day_num}-KUN ({cfg['name']}) SIZ UCHUN YAKUNLANDI!**\n\n"
            f"⭐ To'plagan ballingiz: **{prog.raw_score}** ball\n"
            f"✅ To'g'ri javoblar: **{prog.correct_count}** | ❌ Xato: **{prog.wrong_count}**\n"
            f"⏱️ Sarflangan vaqt: **{prog.time_spent_seconds:.1f} soniya**\n\n"
            f"Saralash natijalari kun yakunida e'lon qilinadi!"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("📊 Jonli Reyting", callback_data=f"kt_leaderboard:{t.id}:{day_num}")],
            [InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")],
        ])
        await _safe_send_or_edit(target, text, kb)
        return

    # 1, 3, 6-kunlar: Test formatidagi bosqichlar
    if day_num in (1, 3, 6):
        context.user_data.pop("kt_awaiting_input", None)
        qs = state.get("questions", [])
        idx = int(state.get("idx", 0))
        if idx >= len(qs):
            await _safe_send_or_edit(
                target,
                "🏁 Ushbu bosqich savollari tugagan.",
                InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")]]),
            )
            return
        q_obj = qs[idx]
        extra_hdr = ""
        if day_num == 1:
            rem_min = max(0, int((float(state.get("deadline_ts", 0)) - kt_svc._utc_now().timestamp()) // 60))
            extra_hdr = f"⏱️ Qolgan vaqt: ~{rem_min} daqiqa"
        elif day_num == 3:
            extra_hdr = "⚡ **TEZKOR SAVOL: 15 soniya ichida javob bering!**"
        elif day_num == 6:
            lives = int(state.get("lives", 3))
            extra_hdr = f"❤️ Jon: {'❤️' * lives} | Ball: **{prog.raw_score}** (-15 xato uchun)"

        text = (
            f"{prefix}{cfg['emoji']} **{cfg['name']} — Savol {idx + 1}/{len(qs)}**\n"
            f"{extra_hdr}\n\n"
            f"❓ {q_obj['q']}"
        )
        btns = [
            [InlineKeyboardButton(opt, callback_data=f"kt_ans:{t.id}:{day_num}:{idx}:{i}")]
            for i, opt in enumerate(q_obj["opts"])
        ]
        btns.append([InlineKeyboardButton("🔙 Turnir Paneli (Pauza)", callback_data="menu_kt")])
        await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
        return

    # 2-kun: CHARACTER HUNT
    if day_num == 2:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        clue_idx = int(state.get("clue_idx", 0))
        char_obj = _find_pool_item(CHARACTER_HUNT_POOL, items[idx])
        clues_text = "\n".join(char_obj["clues"][: clue_idx + 1])
        context.user_data["kt_awaiting_input"] = {
            "mode": "text_answer",
            "tournament_id": t.id,
            "day": 2,
        }
        text = (
            f"{prefix}🕵️ **CHARACTER HUNT — Personaj {idx + 1}/{len(items)}**\n"
            f"⭐ Joriy ball: **{prog.raw_score}** | Ochilgan ishora: **{clue_idx + 1}/5**\n\n"
            f"{clues_text}\n\n"
            f"✍️ *Personaj nomini yozib yuboring (masalan: `Jon Snow`):*"
        )
        btns = []
        if clue_idx + 1 < len(char_obj["clues"]):
            btns.append([InlineKeyboardButton("💡 Keyingi ma'lumot (-20 ball)", callback_data=f"kt_clue:{t.id}:2")])
        btns.append([InlineKeyboardButton("🔙 Bekor qilish", callback_data="menu_kt")])
        await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
        return

    # 4-kun: RIDDLE CHAIN
    if day_num == 4:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        rid_obj = _find_pool_item(RIDDLE_CHAIN_POOL, items[idx])
        context.user_data["kt_awaiting_input"] = {
            "mode": "text_answer",
            "tournament_id": t.id,
            "day": 4,
        }
        hint_block = f"\n💡 *Maslahat:* {rid_obj['hint']}" if state.get("hint_used") else ""
        text = (
            f"{prefix}🧩 **RIDDLE CHAIN — Jumboq {idx + 1}/{len(items)}**\n"
            f"⭐ Joriy ball: **{prog.raw_score}**\n\n"
            f"{rid_obj['riddle']}{hint_block}\n\n"
            f"✍️ *Javobingizni bitta xabarda yozing (to'g'ri javob keyingisini ochadi):*"
        )
        btns = []
        if not state.get("hint_used"):
            btns.append([InlineKeyboardButton("💡 Maslahat (-25 ball)", callback_data=f"kt_hint:{t.id}")])
        btns.append([InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")])
        await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
        return

    # 5-kun: WHO AM I?
    if day_num == 5:
        items = state.get("items", [])
        idx = int(state.get("idx", 0))
        asked = state.get("asked", [])
        g_left = int(state.get("guesses_left", 3))
        hist_lines = "\n".join(f"• {a['q']} → **{a['ans']}**" for a in asked[-8:]) or "_Hali savol berilmagan._"

        await_mode = context.user_data.get("kt_awaiting_input", {}).get("mode", "text_answer")
        if await_mode not in ("wai_ask", "text_answer"):
            await_mode = "text_answer"
        context.user_data["kt_awaiting_input"] = {
            "mode": await_mode,
            "tournament_id": t.id,
            "day": 5,
        }

        mode_hint = (
            "❓ *Savolingizni yozib yuboring (masalan: `Starkmi?`)*"
            if await_mode == "wai_ask"
            else "🎯 *Personaj nomini taxmin qilib yozing (yoki pastdagi Ha/Yo'q tugmalaridan foydalaning)*"
        )
        text = (
            f"{prefix}🎭 **WHO AM I? — Maxfiy Personaj {idx + 1}/{len(items)}**\n"
            f"⭐ Ball: **{prog.raw_score}** | ❓ Berilgan savollar: **{len(asked)}** | 🎯 Qolgan taxmin: **{g_left}**\n\n"
            f"📋 **Savol-javoblar tarixi:**\n{hist_lines}\n\n"
            f"{mode_hint}"
        )
        btns = []
        for i in range(0, 8, 2):
            k1, l1 = WHO_AM_I_PRESET_QUESTIONS[i]
            k2, l2 = WHO_AM_I_PRESET_QUESTIONS[i + 1]
            btns.append([
                InlineKeyboardButton(f"❓ {l1}", callback_data=f"kt_wai_q:{t.id}:{k1}"),
                InlineKeyboardButton(f"❓ {l2}", callback_data=f"kt_wai_q:{t.id}:{k2}"),
            ])
        btns.append([
            InlineKeyboardButton("✍️ Erkin Ha/Yo'q Savol", callback_data=f"kt_wai_mode:{t.id}:ask"),
            InlineKeyboardButton("🎯 Personajni Taxmin Qilish", callback_data=f"kt_wai_mode:{t.id}:guess"),
        ])
        btns.append([InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")])
        await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
        return

    # 7-kun: GRAND FINAL (4 raund)
    if day_num == 7:
        rnd = int(state.get("round", 1))
        if rnd == 1:
            context.user_data.pop("kt_awaiting_input", None)
            qs = state.get("r1_questions", [])
            idx = int(state.get("r1_idx", 0))
            q_obj = qs[idx]
            text = (
                f"{prefix}👑 **GRAND FINAL — 1-RAUND: KING'S QUIZ ({idx + 1}/{len(qs)})**\n"
                f"⭐ Umumiy Final balli: **{prog.raw_score}**\n\n"
                f"❓ {q_obj['q']}"
            )
            btns = [
                [InlineKeyboardButton(opt, callback_data=f"kt_ans:{t.id}:7:{idx}:{i}")]
                for i, opt in enumerate(q_obj["opts"])
            ]
            btns.append([InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")])
            await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
            return

        if rnd == 2:
            items = state.get("r2_items", [])
            idx = int(state.get("r2_idx", 0))
            clue_idx = int(state.get("r2_clue_idx", 0))
            char_obj = _find_pool_item(GRAND_FINAL_MYSTERY_CHARACTERS, items[idx])
            clues_text = "\n".join(char_obj["clues"][: clue_idx + 1])
            context.user_data["kt_awaiting_input"] = {"mode": "text_answer", "tournament_id": t.id, "day": 7}
            text = (
                f"{prefix}👑 **GRAND FINAL — 2-RAUND: MYSTERY CHARACTER ({idx + 1}/{len(items)})**\n"
                f"⭐ Final balli: **{prog.raw_score}** | Ishora: **{clue_idx + 1}/{len(char_obj['clues'])}**\n\n"
                f"{clues_text}\n\n"
                f"✍️ *Sirli personaj nomini yozing:*"
            )
            btns = []
            if clue_idx + 1 < len(char_obj["clues"]):
                btns.append([InlineKeyboardButton("💡 Keyingi ishora (-25 ball)", callback_data=f"kt_clue:{t.id}:7")])
            btns.append([InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")])
            await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))
            return

        if rnd == 3:
            items = state.get("r3_items", [])
            idx = int(state.get("r3_idx", 0))
            lt_obj = _find_pool_item(GRAND_FINAL_LOGIC_TRIALS, items[idx])
            context.user_data["kt_awaiting_input"] = {"mode": "text_answer", "tournament_id": t.id, "day": 7}
            text = (
                f"{prefix}👑 **GRAND FINAL — 3-RAUND: LOGIC TRIAL ({idx + 1}/{len(items)})**\n"
                f"⭐ Final balli: **{prog.raw_score}**\n\n"
                f"{lt_obj['question']}\n\n"
                f"✍️ *Javobingizni yozib yuboring:*"
            )
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")]])
            await _safe_send_or_edit(target, text, kb)
            return

        if rnd == 4:
            context.user_data["kt_awaiting_input"] = {"mode": "text_answer", "tournament_id": t.id, "day": 7}
            text = (
                f"{prefix}👑 **GRAND FINAL — HAL QILUVCHI 4-RAUND**\n"
                f"⭐ Final balli: **{prog.raw_score}**\n\n"
                f"{KINGS_LAST_QUESTION['question']}\n\n"
                f"✍️ *Javobingizni yozing:*"
            )
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")]])
            await _safe_send_or_edit(target, text, kb)
            return


async def kt_play_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_answer(query)
    parts = query.data.split(":")
    t_id = int(parts[1])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            await _safe_send_or_edit(query, "❌ Ma'lumot topilmadi.")
            return
        part = await kt_svc.get_participant(session, t.id, user.id)
        if not part:
            await _safe_send_or_edit(query, "❌ Siz ushbu turnir ishtirokchisi emassiz.")
            return
        ok, msg, prog = await kt_svc.get_or_start_day_progress(session, t, part)
        if not ok or not prog:
            await _safe_send_or_edit(query, msg, InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Orqaga", callback_data="menu_kt")]]))
            return
    await _render_active_trial(query, context, t, part, prog)


async def kt_ans_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split(":")
    t_id, day_num, q_idx, choice_idx = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            await _safe_answer(query, "❌ Xatolik.", show_alert=True)
            return
        ok, msg, prog = await kt_svc.submit_quiz_choice(session, t_id, user.id, day_num, q_idx, choice_idx)
        part = await kt_svc.get_participant(session, t_id, user.id)
    try:
        await _safe_answer(query, msg.replace("**", "").replace("*", "")[:180])
    except Exception:
        pass
    if ok and prog and part:
        await _render_active_trial(query, context, t, part, prog, banner_msg=msg)


async def kt_clue_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split(":")
    t_id, day_num = int(parts[1]), int(parts[2])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            return
        ok, msg, prog = await kt_svc.reveal_next_clue(session, t_id, user.id, day_num)
        part = await kt_svc.get_participant(session, t_id, user.id)
    await _safe_answer(query, msg[:180], show_alert=not ok)
    if prog and part:
        await _render_active_trial(query, context, t, part, prog, banner_msg=msg if ok else "")


async def kt_hint_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            return
        ok, msg, prog = await kt_svc.use_riddle_hint(session, t_id, user.id)
        part = await kt_svc.get_participant(session, t_id, user.id)
    await _safe_answer(query, msg[:180])
    if prog and part:
        await _render_active_trial(query, context, t, part, prog, banner_msg=msg)


async def kt_wai_question_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split(":")
    t_id, trait_key = int(parts[1]), parts[2]
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            return
        ok, msg, prog = await kt_svc.ask_who_am_i_question(session, t_id, user.id, trait_key)
        part = await kt_svc.get_participant(session, t_id, user.id)
    await _safe_answer(query, msg.replace("**", "").replace("*", "")[:180])
    if prog and part:
        await _render_active_trial(query, context, t, part, prog, banner_msg=msg)


async def kt_wai_mode_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split(":")
    t_id, mode = int(parts[1]), parts[2]
    context.user_data["kt_awaiting_input"] = {
        "mode": "wai_ask" if mode == "ask" else "text_answer",
        "tournament_id": t_id,
        "day": 5,
    }
    await _safe_answer(query, "✍️ Endi xabar yozib yuboring!")
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        part = await kt_svc.get_participant(session, t_id, user.id)
        prog = (
            await session.execute(
                select(models.KingsTournamentDayProgress).where(
                    models.KingsTournamentDayProgress.tournament_id == t_id,
                    models.KingsTournamentDayProgress.participant_id == part.id,
                    models.KingsTournamentDayProgress.day_number == 5,
                )
            )
        ).scalar_one_or_none()
    if t and part and prog:
        await _render_active_trial(query, context, t, part, prog)


async def kt_tb_view_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_answer(query)
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        t = await session.get(models.KingsTournament, t_id)
        if not t or not t.tiebreaker_active:
            await _safe_send_or_edit(query, "⏳ Hozircha hal qiluvchi savol faol emas.", InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Orqaga", callback_data="menu_kt")]]))
            return
        tb = json.loads(t.tiebreaker_question_json or "{}")
    text = f"⚖️ **HAL QILUVCHI QO'SHIMCHA SAVOL**\n\n❓ {tb.get('q', '')}"
    btns = [
        [InlineKeyboardButton(opt, callback_data=f"kt_tb_ans:{t_id}:{i}")]
        for i, opt in enumerate(tb.get("opts", []))
    ]
    btns.append([InlineKeyboardButton("🔙 Orqaga", callback_data="menu_kt")])
    await _safe_send_or_edit(query, text, InlineKeyboardMarkup(btns))


async def kt_tb_ans_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    parts = query.data.split(":")
    t_id, choice_idx = int(parts[1]), int(parts[2])
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        if not user:
            return
        ok, msg = await kt_svc.submit_tiebreaker_choice(session, t_id, user.id, choice_idx)
    await _safe_answer(query, msg[:190], show_alert=True)
    await _render_kt_hub(query, update.effective_user, context)


# ============================================================
# TASHKILOTCHI / ADMIN PANELI
# ============================================================

async def _render_kt_admin_menu(target, tg_user, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(tg_user.id):
        await _safe_send_or_edit(target, "❌ Faqat Administratorlar uchun!")
        return
    context.user_data.pop("kt_awaiting_input", None)
    async with AsyncSessionLocal() as session:
        t = await kt_svc.get_current_tournament(session)
        if not t or t.status == "completed":
            mon, sun = kt_svc.get_default_week_dates()
            last_note = f"\n🏁 Oxirgi turnir: **{escape_md(t.title)}** ({t.start_date} — {t.final_date})" if t else ""
            text = (
                "⚙️ **KING'S TOURNAMENT — TASHKILOTCHI PANELI**\n"
                "━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Hozir faol turnir yo'q.{last_note}\n\n"
                f"Joriy hafta uchun tayyor sana: `{mon}` (Dushanba) — `{sun}` (Yakshanba), 40 ishtirokchi."
            )
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(f"🚀 Haftalik Turnirni Yaratish ({mon})", callback_data="kt_adm_create_week")],
                [InlineKeyboardButton("📅 Boshqa Boshlanish Sanasi Kiritish", callback_data="kt_adm_create_custom")],
                [InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")],
            ])
            await _safe_send_or_edit(target, text, kb)
            return

        counts = await kt_svc.get_participant_counts(session, t.id)
        cur_day = t.current_day or 0
        auto_str = f"🟢 Yoqilgan ({t.daily_open_hour_uzt}:00–{t.daily_close_hour_uzt}:00 UTC+5)" if t.auto_schedule else "🔴 O'chirilgan (Qo'lda)"
        day_label = f"{cur_day}-kun ({KT_SCHEDULE[cur_day]['name']}, {t.current_stage_status})" if cur_day >= 1 else "Ro'yxatdan o'tish (0-kun)"

        text = (
            f"⚙️ **KING'S TOURNAMENT ADMIN ({escape_md(t.title)})**\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📅 Muddat: `{t.start_date}` — `{t.final_date}`\n"
            f"📊 Holat: **{day_label}**\n"
            f"👥 Ishtirokchilar: **{counts['total']}/{t.max_participants}** (Faol: {counts['active']}, Finalchi: {counts['finalist']})\n"
            f"🤖 Avto-jadval: {auto_str}\n"
        )

        btns = []
        if t.current_stage_status == "open" and cur_day >= 1:
            btns.append([
                InlineKeyboardButton(f"🏁 {cur_day}-Kunni Yakunlash & Saralash", callback_data=f"kt_adm_close_day:{t.id}:{cur_day}")
            ])
            btns.append([
                InlineKeyboardButton("⚖️ Hal Qiluvchi Savol Yuborish", callback_data=f"kt_adm_tiebreak:{t.id}"),
                InlineKeyboardButton("📜 Jonli Audit (Vaqt/Ball)", callback_data=f"kt_adm_audit:{t.id}:{cur_day}"),
            ])
        else:
            next_day = min(7, cur_day + 1)
            cfg = KT_SCHEDULE[next_day]
            btns.append([
                InlineKeyboardButton(
                    f"▶️ {next_day}-Kunni Boshlash: {cfg['weekday']} ({cfg['name']})",
                    callback_data=f"kt_adm_start_day:{t.id}:{next_day}",
                )
            ])

        btns.extend([
            [
                InlineKeyboardButton("➕ Ishtirokchi Qo'shish", callback_data=f"kt_adm_add_player:{t.id}"),
                InlineKeyboardButton("➖ Ishtirokchi Chiqarish", callback_data=f"kt_adm_rem_player:{t.id}"),
            ],
            [
                InlineKeyboardButton("📢 Kanal & Guruhga E'lon", callback_data=f"kt_adm_announce:{t.id}"),
                InlineKeyboardButton("🤖 Avto-Jadval", callback_data=f"kt_adm_toggle_auto:{t.id}"),
            ],
            [
                InlineKeyboardButton("📊 Reyting", callback_data=f"kt_leaderboard:{t.id}:{max(1, cur_day)}"),
            ],
            [InlineKeyboardButton("🔙 Turnir Paneli", callback_data="menu_kt")],
        ])
        await _safe_send_or_edit(target, text, InlineKeyboardMarkup(btns))


async def kt_admin_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await _safe_answer(query)
    await _render_kt_admin_menu(query or update.effective_message, update.effective_user, context)


async def kt_adm_create_week_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        await _safe_answer(query, "❌ Ruxsat yo'q!", show_alert=True)
        return
    async with AsyncSessionLocal() as session:
        ok, msg, _ = await kt_svc.create_kings_tournament(
            session,
            organizer_tg_id=update.effective_user.id,
            organizer_name=update.effective_user.full_name or "Admin",
        )
    await _safe_answer(query, msg.replace("**", "")[:190], show_alert=True)
    await _render_kt_admin_menu(query, update.effective_user, context)


async def kt_adm_create_custom_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    await _safe_answer(query)
    context.user_data["kt_awaiting_input"] = {"mode": "admin_create_date"}
    await _safe_send_or_edit(
        query,
        "📅 **YANGI HAFTALIK TURNIR SANASI**\n\n"
        "Dushanba boshlanish sanasini `YYYY-MM-DD` formatida yuboring (masalan: `2026-12-14`):",
        InlineKeyboardMarkup([[InlineKeyboardButton("❌ Bekor qilish", callback_data="kt_admin_menu")]]),
    )


async def kt_adm_add_player_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    await _safe_answer(query)
    t_id = int(query.data.split(":")[1])
    context.user_data["kt_awaiting_input"] = {"mode": "admin_add_player", "tournament_id": t_id}
    await _safe_send_or_edit(
        query,
        "➕ **ISHTIROKCHI QO'SHISH**\n\n"
        "O'yinchining `@username` yoki Telegram ID raqamini yozing.\n"
        "_Bir nechta kishini birga qo'shish uchun har birini yangi qatordan yoki bo'sh joy bilan yuboring._",
        InlineKeyboardMarkup([[InlineKeyboardButton("❌ Bekor qilish", callback_data="kt_admin_menu")]]),
    )


async def kt_adm_rem_player_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    await _safe_answer(query)
    t_id = int(query.data.split(":")[1])
    context.user_data["kt_awaiting_input"] = {"mode": "admin_rem_player", "tournament_id": t_id}
    await _safe_send_or_edit(
        query,
        "➖ **ISHTIROKCHINI CHIQARISH**\n\n"
        "Turnirdan chiqariladigan o'yinchining `@username` yoki Telegram ID raqamini yozing.\n"
        "_Bir nechta kishini birdaniga chiqarish uchun har birini yangi qatordan yoki bo'sh joy bilan yuboring._",
        InlineKeyboardMarkup([[InlineKeyboardButton("❌ Bekor qilish", callback_data="kt_admin_menu")]]),
    )


async def kt_adm_start_day_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        await _safe_answer(query, "❌ Ruxsat yo'q!", show_alert=True)
        return
    parts = query.data.split(":")
    t_id, day_num = int(parts[1]), int(parts[2])

    async with AsyncSessionLocal() as session:
        ok, msg, t = await kt_svc.start_tournament_day(session, t_id, day_number=day_num)
        if ok and t:
            eligible_statuses = ["active", "finalist"] if day_num == 7 else ["active"]
            tg_ids = (
                await session.execute(
                    select(models.KingsTournamentParticipant.telegram_id).where(
                        models.KingsTournamentParticipant.tournament_id == t.id,
                        models.KingsTournamentParticipant.status.in_(eligible_statuses),
                    )
                )
            ).scalars().all()
        else:
            tg_ids = []

    await _safe_answer(query, msg.replace("**", "")[:190], show_alert=True)
    if ok and tg_ids and context.application:
        cfg = KT_SCHEDULE[day_num]
        dm_text = (
            f"👑 **{t.title} — {day_num}-KUN BOSHLANDI!**\n\n"
            f"📅 **{cfg['weekday']} — {cfg['emoji']} {cfg['name']}**\n"
            f"{cfg['description']}\n\n"
            f"👇 Shaxsiy panelga kirib sinovni boshlang:"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚔️ {day_num}-Kun Sinoviga Kirish", callback_data=f"kt_play:{t.id}:{day_num}")]
        ])
        asyncio.create_task(_notify_participants_dm(context.bot, list(tg_ids), dm_text, kb))
    await _render_kt_admin_menu(query, update.effective_user, context)


async def _notify_participants_dm(bot, tg_ids: List[int], text: str, reply_markup=None):
    for tid in tg_ids:
        try:
            await bot.send_message(chat_id=tid, text=text, parse_mode="Markdown", reply_markup=reply_markup)
        except Exception:
            try:
                await bot.send_message(
                    chat_id=tid,
                    text=text.replace("**", "").replace("*", "").replace("`", ""),
                    reply_markup=reply_markup,
                )
            except Exception:
                pass
        await asyncio.sleep(0.04)


async def kt_adm_close_day_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        await _safe_answer(query, "❌ Ruxsat yo'q!", show_alert=True)
        return
    parts = query.data.split(":")
    t_id, day_num = int(parts[1]), int(parts[2])

    async with AsyncSessionLocal() as session:
        ok, msg, res = await kt_svc.close_and_rank_day(session, t_id, day_number=day_num)

    await _safe_answer(query, "✅ Yakunlandi!" if ok else msg[:180], show_alert=not ok)
    if ok and context.bot:
        chunks = res.get("chunks", [msg]) if isinstance(res, dict) else [msg]
        await kt_svc.send_chunks_to_community(context.application or context.bot, chunks)
        asyncio.create_task(
            kt_svc.notify_day_closed_dm(
                context.application or context.bot,
                res.get("tournament_title", "👑 KING'S TOURNAMENT") if isinstance(res, dict) else "👑 KING'S TOURNAMENT",
                day_num,
                res.get("summary", []) if isinstance(res, dict) else [],
            )
        )
    await _render_kt_admin_menu(query, update.effective_user, context)


async def kt_adm_tiebreak_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        ok, msg, _ = await kt_svc.launch_tiebreaker_question(session, t_id)
    await _safe_answer(query, msg[:190], show_alert=True)
    await _render_kt_admin_menu(query, update.effective_user, context)


async def kt_adm_toggle_auto_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        t = await session.get(models.KingsTournament, t_id)
        if t:
            t.auto_schedule = not bool(t.auto_schedule)
            await session.commit()
            status_txt = "Yoqildi" if t.auto_schedule else "O'chirildi"
        else:
            status_txt = "Topilmadi"
    await _safe_answer(query, f"🤖 Avto-jadval: {status_txt}", show_alert=True)
    await _render_kt_admin_menu(query, update.effective_user, context)


async def kt_adm_audit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    await _safe_answer(query)
    parts = query.data.split(":")
    t_id, day_num = int(parts[1]), int(parts[2])
    async with AsyncSessionLocal() as session:
        subs = (
            await session.execute(
                select(models.KingsTournamentSubmission, models.KingsTournamentParticipant.display_name)
                .join(
                    models.KingsTournamentParticipant,
                    models.KingsTournamentParticipant.id == models.KingsTournamentSubmission.participant_id,
                )
                .where(
                    models.KingsTournamentSubmission.tournament_id == t_id,
                    models.KingsTournamentSubmission.day_number == day_num,
                )
                .order_by(desc(models.KingsTournamentSubmission.id))
                .limit(20)
            )
        ).all()
    lines = [f"📜 **JONLI AUDIT — {day_num}-KUN OXIRGI 20 JAVOB**\n"]
    for sub, dname in subs:
        mark = "✅" if sub.is_correct else "❌"
        tm = sub.submitted_at.strftime("%H:%M:%S") if sub.submitted_at else ""
        lines.append(
            f"{mark} **{escape_md(dname)}** | R{sub.round_number} S{sub.question_index + 1} | "
            f"`{escape_md(sub.answer_text[:28])}` | +{sub.points_earned}b ({sub.response_time_seconds:.1f}s) `{tm}`"
        )
    if not subs:
        lines.append("Hali javoblar yuborilmagan.")
    await _safe_send_or_edit(
        query,
        "\n".join(lines),
        InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Admin Panel", callback_data="kt_admin_menu")]]),
    )


async def kt_adm_announce_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not is_admin(update.effective_user.id):
        return
    t_id = int(query.data.split(":")[1])
    async with AsyncSessionLocal() as session:
        t = await session.get(models.KingsTournament, t_id)
        counts = await kt_svc.get_participant_counts(session, t_id)
    if not t:
        await _safe_answer(query, "❌ Turnir topilmadi.", show_alert=True)
        return
    bot_username = context.bot.username or "ironthrone_rpgbot"
    ann = (
        f"👑 **{escape_md(t.title)}**\n"
        f"40 ISHTIROKCHI • 7 KUN • 1 CHEMPION\n\n"
        f"📅 Muddat: {t.start_date} (Dushanba) — {t.final_date} (Yakshanba)\n"
        f"👥 Ro'yxatda: {counts['total']}/{t.max_participants} nafar\n\n"
        f"👉 Ishtirok etish uchun botga kirib `/kt` buyrug'ini bosing!\n"
        f"🔗 https://t.me/{bot_username}?start=kt"
    )
    sent = 0
    for chat_id in (COMMUNITY_CHANNEL_ID, COMMUNITY_GROUP_ID):
        if chat_id:
            try:
                await context.bot.send_message(chat_id=chat_id, text=ann, parse_mode="Markdown")
                sent += 1
            except Exception:
                try:
                    await context.bot.send_message(chat_id=chat_id, text=ann.replace("*", "").replace("`", ""))
                    sent += 1
                except Exception:
                    pass
    await _safe_answer(query, f"📢 {sent} ta kanal/guruhga e'lon yuborildi!", show_alert=True)


# ============================================================
# MATNLI JAVOBLAR HANDLERI (group=5)
# ============================================================

async def kt_text_input_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """King's Tournament matnli javoblarini qabul qilish (group=5)."""
    if not update.effective_chat or update.effective_chat.type != "private":
        return
    if not update.effective_message or not update.effective_message.text:
        return
    state_ctx = context.user_data.get("kt_awaiting_input")
    if not state_ctx:
        return

    text = update.effective_message.text.strip()
    if text.startswith("/cancel"):
        context.user_data.pop("kt_awaiting_input", None)
        context.user_data["_handled_update_id"] = update.update_id
        await update.effective_message.reply_text("❌ Bekor qilindi. `/kt` orqali qaytishingiz mumkin.", parse_mode="Markdown")
        return
    if text.startswith("/"):
        return

    context.user_data["_handled_update_id"] = update.update_id
    mode = state_ctx.get("mode")

    # Admin sana kiritishi
    if mode == "admin_create_date" and is_admin(update.effective_user.id):
        context.user_data.pop("kt_awaiting_input", None)
        async with AsyncSessionLocal() as session:
            ok, msg, _ = await kt_svc.create_kings_tournament(
                session,
                organizer_tg_id=update.effective_user.id,
                organizer_name=update.effective_user.full_name or "Admin",
                start_date_str=text,
            )
        await update.effective_message.reply_text(
            msg,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Admin Panel", callback_data="kt_admin_menu")]]),
        )
        return

    # Admin o'yinchi qo'shishi (1 ta yoki bir nechta @username/ID)
    if mode == "admin_add_player" and is_admin(update.effective_user.id):
        context.user_data.pop("kt_awaiting_input", None)
        t_id = int(state_ctx["tournament_id"])
        tokens = [tok.lstrip("@").strip() for tok in re.split(r"[\s,;]+", text) if tok.strip()]
        results_lines = []
        async with AsyncSessionLocal() as session:
            for clean in tokens[:40]:
                target_user = None
                if clean.isdigit():
                    target_user = await crud.get_user_any(session, int(clean))
                else:
                    target_user = (
                        await session.execute(select(models.User).where(models.User.username.ilike(clean)))
                    ).scalar_one_or_none()
                if not target_user:
                    results_lines.append(f"❌ O'yinchi botda topilmadi: `@{escape_md(clean)}`")
                    continue
                _, msg, _ = await kt_svc.register_participant(session, t_id, target_user, by_admin=True)
                results_lines.append(msg)
        await update.effective_message.reply_text(
            "\n".join(results_lines) or "❌ Hech narsa kiritilmadi.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Admin Panel", callback_data="kt_admin_menu")]]),
        )
        return

    # Admin o'yinchini chiqarishi (1 ta yoki bir nechta @username/ID)
    if mode == "admin_rem_player" and is_admin(update.effective_user.id):
        context.user_data.pop("kt_awaiting_input", None)
        t_id = int(state_ctx["tournament_id"])
        tokens = [tok.strip() for tok in re.split(r"[\s,;]+", text) if tok.strip()]
        results_lines = []
        async with AsyncSessionLocal() as session:
            for tok in tokens[:40]:
                _, msg = await kt_svc.admin_remove_participant(session, t_id, tok)
                results_lines.append(msg)
            counts = await kt_svc.get_participant_counts(session, t_id)
            t = await session.get(models.KingsTournament, t_id)
        if t:
            results_lines.append(f"\n👥 Hozirgi ishtirokchilar: **{counts['total']}/{t.max_participants}**")
        await update.effective_message.reply_text(
            "\n".join(results_lines) or "❌ Hech narsa kiritilmadi.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⚙️ Admin Panel", callback_data="kt_admin_menu")]]),
        )
        return

    # O'yinchi sinov javoblari
    t_id = int(state_ctx.get("tournament_id", 0))
    day_num = int(state_ctx.get("day", 0))
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_by_telegram_id(session, update.effective_user.id)
        t = await session.get(models.KingsTournament, t_id)
        if not user or not t:
            context.user_data.pop("kt_awaiting_input", None)
            return
        if mode == "wai_ask":
            ok, msg, prog = await kt_svc.ask_who_am_i_question(session, t_id, user.id, text)
        else:
            ok, msg, prog = await kt_svc.submit_text_answer(session, t_id, user.id, day_num, text)
        part = await kt_svc.get_participant(session, t_id, user.id)

    if prog and part:
        await _render_active_trial(update.effective_message, context, t, part, prog, banner_msg=msg)
    else:
        await _safe_send_or_edit(update.effective_message, msg)


def register_kings_tournament_handlers(app: Application):
    app.add_handler(CommandHandler(["kt", "kingstournament", "qirol_turniri"], kt_menu_command))
    app.add_handler(CommandHandler("admin_kt", kt_admin_menu_callback))

    app.add_handler(CallbackQueryHandler(kt_menu_callback, pattern="^menu_kt$"))
    app.add_handler(CallbackQueryHandler(kt_rules_callback, pattern="^kt_rules$"))
    app.add_handler(CallbackQueryHandler(kt_titles_info_callback, pattern="^kt_titles_info$"))
    app.add_handler(CallbackQueryHandler(kt_join_callback, pattern="^kt_join:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_leave_callback, pattern="^kt_leave:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_participants_callback, pattern="^kt_participants:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_leaderboard_callback, pattern="^kt_leaderboard:[0-9]+(:[0-9]+)?$"))

    app.add_handler(CallbackQueryHandler(kt_play_callback, pattern="^kt_play:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_ans_callback, pattern="^kt_ans:[0-9]+:[0-9]+:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_clue_callback, pattern="^kt_clue:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_hint_callback, pattern="^kt_hint:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_wai_question_callback, pattern="^kt_wai_q:[0-9]+:[a-z_]+$"))
    app.add_handler(CallbackQueryHandler(kt_wai_mode_callback, pattern="^kt_wai_mode:[0-9]+:(ask|guess)$"))
    app.add_handler(CallbackQueryHandler(kt_tb_view_callback, pattern="^kt_tb_view:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_tb_ans_callback, pattern="^kt_tb_ans:[0-9]+:[0-9]+$"))

    # Admin callbacks
    app.add_handler(CallbackQueryHandler(kt_admin_menu_callback, pattern="^kt_admin_menu$"))
    app.add_handler(CallbackQueryHandler(kt_adm_create_week_callback, pattern="^kt_adm_create_week$"))
    app.add_handler(CallbackQueryHandler(kt_adm_create_custom_callback, pattern="^kt_adm_create_custom$"))
    app.add_handler(CallbackQueryHandler(kt_adm_add_player_callback, pattern="^kt_adm_add_player:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_rem_player_callback, pattern="^kt_adm_rem_player:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_start_day_callback, pattern="^kt_adm_start_day:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_close_day_callback, pattern="^kt_adm_close_day:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_tiebreak_callback, pattern="^kt_adm_tiebreak:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_toggle_auto_callback, pattern="^kt_adm_toggle_auto:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_audit_callback, pattern="^kt_adm_audit:[0-9]+:[0-9]+$"))
    app.add_handler(CallbackQueryHandler(kt_adm_announce_callback, pattern="^kt_adm_announce:[0-9]+$"))

    # Matnli kirishlar (group=5, support_handler group=10 dan oldin!)
    app.add_handler(
        MessageHandler(
            ((filters.TEXT & ~filters.COMMAND) | filters.Regex(r"^/cancel(@\w+)?$")) & filters.ChatType.PRIVATE,
            kt_text_input_handler,
        ),
        group=5,
    )
