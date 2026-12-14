import logging
import random
from typing import Optional

logger = logging.getLogger(__name__)


async def _safe_dragon_answer(query, msg: str, show_alert: bool = True):
    """Telegram answerCallbackQuery 200-belgi cheklovidan oshib ketmasligi uchun xavfsiz ogohlantirish."""
    if not query:
        return
    clean_msg = (msg or "").replace("**", "").replace("*", "").replace("`", "").strip()
    if len(clean_msg) <= 195:
        try:
            await query.answer(clean_msg, show_alert=show_alert)
        except Exception:
            pass
        return
    # 200 belgidan uzun xabarlarda avval qisqa ogohlantirish, so'ng to'liq matnni chatga chiqaramiz
    first_line = clean_msg.splitlines()[0][:190]
    try:
        await query.answer(first_line, show_alert=False)
    except Exception:
        pass
    if getattr(query, "message", None):
        try:
            await query.message.reply_text(msg[:3900], parse_mode="Markdown")
        except Exception:
            try:
                await query.message.reply_text(clean_msg[:3900])
            except Exception:
                pass
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import CommandHandler, CallbackQueryHandler, ContextTypes
from database import AsyncSessionLocal, crud, models
from keyboards.menus import back_to_main_keyboard
from config import escape_md, DRAGON_SPECIES_CONFIG, DRAGON_BALANCE_CONFIG


DRAGON_PRESETS = [
    (sp["name"], sp["grade"], sp["title"])
    for sp in DRAGON_SPECIES_CONFIG.values()
]


async def dragon_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/dragons buyrug'i"""
    user_id = update.effective_user.id
    await show_dragon_hub(update, user_id, is_message=True)


async def dragon_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """menu_dragons callback"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    await show_dragon_hub(query, user_id, is_message=False)


async def show_dragon_hub(target, user_id: int, is_message: bool):
    """Ajdarlar markazi (config.DRAGON_SPECIES_CONFIG va DRAGON_BALANCE_CONFIG bilan)"""
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            msg = "Iltimos, avval /start ni bosing."
            if is_message:
                await target.message.reply_text(msg)
            else:
                await target.edit_message_text(msg)
            return

        dragons = await crud.get_user_dragons(session, user.id)
        try:
            from services.section_media_service import send_section_media_if_any
            await send_section_media_if_any(target.message, session, user, "dragon")
        except Exception:
            pass
        max_castle_lvl = await crud.get_user_max_castle_level(session, user)

        if not dragons:
            buttons = []
            catalog_lines = []
            for sp in DRAGON_SPECIES_CONFIG.values():
                p_str = f"{sp['price_gold']:,}🪙 {sp['price_iron']:,}⛓️ {sp['price_food']:,}🌾"
                buttons.append([
                    InlineKeyboardButton(
                        f"🥚 {sp['name']} ({sp['grade']} — {p_str})",
                        callback_data=f"dragon_claim:{sp['name']}:{sp['grade']}",
                    )
                ])
                catalog_lines.append(
                    f"**{sp['title']} ({sp['grade']} Toifa)**\n"
                    f"• 💰 Narx: {sp['price_gold']:,}🪙 | {sp['price_iron']:,}⛓️ | {sp['price_food']:,}🌾\n"
                    f"• ⚔️ Hujum: {sp['attack']:,} | 🛡️ Himoya: {sp['defense']:,} | ❤️ Jon: {sp['hp']:,}\n"
                    f"• 📋 Shart: Lord {sp['req_player_level']}-daraja, Qal'a {sp['req_castle_level']}-daraja, Kon {sp['req_iron_mine_level']}-daraja"
                )
            buttons.append([InlineKeyboardButton("🔙 Asosiy Menyu", callback_data="menu_main")])

            text = (
                f"🐉 **VALYRIA MEROSI — AFSONAVIY AJDARLAR**\n\n"
                f"Ajdarlar — Vesterosning eng qudratli va eng qimmat yengilmas maxluqlaridir!\n\n"
                f"🎒 **Sizning holatingiz:**\n"
                f"• Zaxira: **{user.gold:,}**🪙 | **{user.iron:,}**⛓️ | **{user.food:,}**🌾\n"
                f"• Darajangiz: **{user.level}** | Qal'a (Uya): **{max_castle_lvl}** | Kon: **{user.iron_mine_level or 1}** | Tegirmon: **{user.grain_mill_level or 1}**\n\n"
                + "\n\n".join(catalog_lines)
            )
            try:
                if is_message:
                    await target.message.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
                else:
                    await target.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
            except Exception:
                if hasattr(target, "message") and target.message:
                    await target.message.reply_text(text.replace("*", ""), reply_markup=InlineKeyboardMarkup(buttons))
            return

        stage_names = {
            "egg": "🥚 Ajdar Tuxumi (Ochirilmagan)",
            "baby": "🐉 Yosh Ajdar (Olov purkay oladi)",
            "adult": "🦅 Bahaybat Jangovar Ajdar (Qal'alarni yondiruvchi)",
        }

        max_buy = DRAGON_BALANCE_CONFIG.get("max_dragons_per_player", 2)
        count_str = f"({len(dragons)}/{max_buy})"
        text = f"🐉 **SIZNING AFSONAVIY AJDARLARINGIZ {count_str}**\n\n"

        buttons = []
        for idx, dragon in enumerate(dragons, 1):
            hunger_bar = "█" * ((dragon.hunger or 0) // 10) + "░" * (10 - ((dragon.hunger or 0) // 10))
            st_name = stage_names.get(dragon.stage, dragon.stage)
            stats = crud.get_dragon_combat_stats(dragon)
            spec = crud.get_dragon_species_config(dragon.name, dragon.grade)

            egg_info = ""
            if dragon.stage == "adult" and dragon.level >= 10:
                if dragon.has_laid_egg:
                    egg_info = "🐣 Nasl: Tuxum qo'ygan\n"
                elif len(dragons) < 3:
                    egg_info = "✨ **Tuxum qo'yishga tayyor!** (Nasl qoldirish mumkin)\n"

            deploy_st = await crud.get_dragon_deployment_status(session, dragon.id)
            if deploy_st["type"] == "stationed":
                loc_str = f"🏰 **{deploy_st.get('territory_name', 'Qal\'a')}** mudofaasida"
            elif deploy_st["type"] == "marching":
                loc_str = f"⚔️ **{deploy_st.get('target_name', 'Qal\'a')}**ga harbiy yurishda"
            else:
                loc_str = "🏠 Uyada (hujum va mudofaaga tayyor)"

            text += (
                f"**{idx}-Ajdar: {spec['title']} ({stats['grade']} Toifa)**\n"
                f"🏷️ Holati: **{st_name}** | {stats['recovery_status']}\n"
                f"📍 Joylashuvi: {loc_str}\n"
                f"⭐ Daraja: **{dragon.level} / 20** | ⚡ Quvvat: **{dragon.power:,}**\n"
                f"⚔️ Hujum: **{stats['attack']:,}** | 🛡️ Himoya: **{stats['defense']:,}** | ❤️ Jon: **{stats['hp']:,}/{stats['max_hp']:,}**\n"
                f"🍗 To'qlik: `[{hunger_bar}]` **{dragon.hunger}%**\n"
            )

            if dragon.artifact_code:
                from data.artifacts_data import ARTIFACTS_DATA
                art_item = ARTIFACTS_DATA.get(dragon.artifact_code, {})
                text += f"🏺 Taqilgan Artefakt: **{art_item.get('name', dragon.artifact_code)}** (+{int(art_item.get('dragon_bonus', 0)*100)}% quvvat)\n"

            text += f"{egg_info}"

            if deploy_st["type"] == "stationed":
                buttons.append([InlineKeyboardButton(f"↩️ {dragon.name}ni Qal'adan Uyaga Qaytarish", callback_data=f"dragon_recall_home:{deploy_st['territory_id']}:{dragon.id}")])

            if dragon.stage == "egg":
                h_gold = spec.get("hatch_cost_gold", 3000)
                h_iron = spec.get("hatch_cost_iron", 2500)
                h_food = spec.get("hatch_cost_food", 5000)
                buttons.append([InlineKeyboardButton(f"✨ {dragon.name} Tuxumini Ochirish ({h_gold:,}🪙 {h_iron:,}⛓️ {h_food:,}🌾)", callback_data=f"dragon_hatch_{dragon.id}")])
            else:
                costs = crud.get_dragon_upgrade_cost(dragon)
                feed_cost = crud.get_dragon_feed_cost(dragon)
                if dragon.level < 20:
                    text += f"📈 **Keyingi {dragon.level+1}-daraja uchun:** 🪙{costs['gold']:,} | ⛓️{costs['iron']:,} | 🌾{costs['food']:,}\n\n"
                else:
                    text += f"⭐ **Ajdar maksimal cho'qqisiga yetgan!**\n\n"

                row1 = [
                    InlineKeyboardButton(f"🍗 Boqish (-{feed_cost:,}🌾)", callback_data=f"dragon_feed_{dragon.id}"),
                ]
                if dragon.level < 20:
                    row1.append(InlineKeyboardButton(f"🔥 Mashq ({dragon.level}->{dragon.level+1})", callback_data=f"dragon_train_{dragon.id}"))
                else:
                    row1.append(InlineKeyboardButton("⭐ MAX", callback_data=f"dragon_max_{dragon.id}"))
                buttons.append(row1)

                buttons.append([InlineKeyboardButton(f"🏺 {dragon.name} Artefaktlari", callback_data=f"dragon_art_shop_{dragon.id}")])

                if dragon.stage == "adult" and dragon.level >= 10 and len(dragons) < 3 and not dragon.has_laid_egg:
                    buttons.append([InlineKeyboardButton(f"🥚 {dragon.name}: Yangi Tuxum Qo'yish (Nasl)", callback_data=f"dragon_lay_egg_{dragon.id}")])

            buttons.append([InlineKeyboardButton(f"🗑️ {dragon.name}ni Tashlash (Ozod Qilish)", callback_data=f"dragon_release_ask_{dragon.id}")])

        if len(dragons) < max_buy:
            buttons.append([InlineKeyboardButton(f"🥚 Yangi Ajdar Xarid Qilish ({len(dragons)}/{max_buy})", callback_data="dragon_buy_more")])

        buttons.append([InlineKeyboardButton("🔥 Ajdarlar Dueli va Turniri", callback_data="dragon_duel_menu")])
        buttons.append([InlineKeyboardButton("🔙 Asosiy Menyu", callback_data="menu_main")])

        safe_text = text[:3950] if len(text) > 3950 else text
        try:
            if is_message:
                await target.message.reply_text(safe_text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
            else:
                await target.edit_message_text(safe_text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
        except Exception as err:
            if "message is not modified" in str(err).lower():
                return
            if hasattr(target, "message") and target.message:
                try:
                    await target.message.reply_text(safe_text.replace("*", ""), reply_markup=InlineKeyboardMarkup(buttons))
                except Exception:
                    pass


async def dragon_claim_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdar tuxumini tanlash va sotib olish"""
    query = update.callback_query

    parts = query.data.split(":")
    name = parts[1]
    grade = parts[2]
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return
        ok, msg, dragon = await crud.claim_dragon_egg(session, user.id, name, grade)

    await _safe_dragon_answer(query, msg, show_alert=True)
    if ok:
        await show_dragon_hub(query, user_id, is_message=False)


async def dragon_hatch_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tuxumni ochirish"""
    query = update.callback_query
    user_id = query.from_user.id
    
    dragon_id = None
    if "_" in query.data and query.data.split("_")[-1].isdigit():
        dragon_id = int(query.data.split("_")[-1])

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return
        ok, msg = await crud.hatch_dragon(session, user.id, dragon_id)
        if ok:
            try:
                from services.achievement_service import unlock_achievement
                await unlock_achievement(session, user.id, "dragon_hatch", bot_app=context.application)
            except Exception:
                pass

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_hub(query, user_id, is_message=False)


async def dragon_feed_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdarni boqish"""
    query = update.callback_query
    user_id = query.from_user.id

    dragon_id = None
    if "_" in query.data and query.data.split("_")[-1].isdigit():
        dragon_id = int(query.data.split("_")[-1])

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return
        ok, msg = await crud.feed_dragon(session, user.id, dragon_id)
        if ok:
            try:
                from services.mission_service import track_event
                await track_event(user.id, "dragon_feed", 1, session=session)
                await session.commit()
            except Exception as m_err:
                logger.warning(f"Mission track_event (dragon_feed) xatosi: {m_err}")

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_hub(query, user_id, is_message=False)


async def dragon_train_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdarni mashq qildirish"""
    query = update.callback_query
    user_id = query.from_user.id

    dragon_id = None
    if "_" in query.data and query.data.split("_")[-1].isdigit():
        dragon_id = int(query.data.split("_")[-1])

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return
        ok, msg = await crud.train_dragon(session, user.id, dragon_id)
        if ok:
            try:
                from services.mission_service import track_event
                await track_event(user.id, "dragon_train", 1, session=session)
                await session.commit()
            except Exception as m_err:
                logger.warning(f"Mission track_event (dragon_train) xatosi: {m_err}")

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_hub(query, user_id, is_message=False)


async def dragon_lay_egg_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdarning yangi tuxum qo'yishi"""
    query = update.callback_query
    user_id = query.from_user.id
    dragon_id = int(query.data.split("_")[-1])

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return
        ok, msg = await crud.dragon_lay_egg(session, user.id, dragon_id)

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_hub(query, user_id, is_message=False)


async def show_dragon_art_shop(query, user_id: int, dragon_id: int):
    """Ajdar artefaktlari menyusini ko'rsatish"""
    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        dragon = await session.get(models.Dragon, dragon_id)
        if not user or not dragon:
            return

        from data.artifacts_data import ARTIFACTS_DATA, DRAGON_ARTIFACTS

        curr_art_str = "Mavjud emas"
        if dragon.artifact_code:
            curr_art_str = ARTIFACTS_DATA.get(dragon.artifact_code, {}).get("name", dragon.artifact_code)

        text = (
            f"🏺 **{dragon.name.upper()} UCHUN VALYRIA ARTEFAKTLARI**\n\n"
            f"Hozirgi quvvat: **{dragon.power:,}** | Daraja: **{dragon.level}**\n"
            f"Taqilgan artefakt: **{curr_art_str}**\n\n"
            f"🎒 Hamyoningiz: **{user.gold:,}**🪙 oltin, **{user.iron:,}**⛓️ temir\n\n"
            f"Ajdar uchun afsonaviy relikni tanlang va jihozlang:"
        )

        buttons = []
        for code in DRAGON_ARTIFACTS:
            item = ARTIFACTS_DATA.get(code, {})
            is_equipped = (dragon.artifact_code == code)
            btn_txt = f"{'✅ ' if is_equipped else '⚡ '}{item.get('name')} ({item.get('price_gold', 0):,}🪙, {item.get('price_iron', 0):,}⛓️)"
            if is_equipped:
                btn_txt += " [Taqilgan]"
                buttons.append([InlineKeyboardButton(btn_txt, callback_data="dragon_art_already_equipped")])
            else:
                buttons.append([InlineKeyboardButton(btn_txt, callback_data=f"dragon_buy_art:{dragon.id}:{code}")])

        if dragon.artifact_code:
            buttons.append([InlineKeyboardButton("🔓 Artefaktni Yechish", callback_data=f"dragon_unequip_art:{dragon.id}")])
        buttons.append([InlineKeyboardButton("🔙 Ajdarlarga Qaytish", callback_data="menu_dragons")])
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))


async def dragon_art_shop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdar artefaktlari do'koni va jihozlash menyusi"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    dragon_id = int(query.data.split("_")[-1])
    await show_dragon_art_shop(query, user_id, dragon_id)


async def dragon_buy_art_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdar artefaktini sotib olish va taqish"""
    query = update.callback_query
    parts = query.data.split(":")
    dragon_id = int(parts[1])
    art_code = parts[2]
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            await query.answer("Foydalanuvchi topilmadi.", show_alert=True)
            return
        ok, msg = await crud.equip_dragon_artifact(session, user.id, dragon_id, art_code)

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_art_shop(query, user_id, dragon_id)


async def dragon_art_already_equipped_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_dragon_answer(query, "✅ Ushbu artefakt allaqachon bu ajdarga taqilgan!", show_alert=True)


async def dragon_unequip_art_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdardan taqilgan artefaktni yechish"""
    query = update.callback_query
    parts = query.data.split(":")
    dragon_id = int(parts[1])
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            await _safe_dragon_answer(query, "Foydalanuvchi topilmadi.", show_alert=True)
            return
        ok, msg = await crud.unequip_dragon_artifact(session, user.id, dragon_id)

    await _safe_dragon_answer(query, msg, show_alert=True)
    await show_dragon_art_shop(query, user_id, dragon_id)


async def dragon_max_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("⭐ Ushbu ajdar maksimal 20-darajaga yetgan! U o'zining eng qudratli cho'qqisida.", show_alert=True)


async def dragon_release_ask_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdardan voz kechish (tashlash) tasdig'ini so'rash"""
    query = update.callback_query
    try:
        await query.answer()
    except Exception:
        pass

    user_id = query.from_user.id
    try:
        dragon_id = int(query.data.split("_")[-1])
    except Exception:
        dragon_id = 0

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_any(session, user_id)
        dragon = await session.get(models.Dragon, dragon_id) if (dragon_id and dragon_id <= 2147483647) else None
        if (not dragon or (user and dragon.user_id != user.id)) and user:
            u_dragons = await crud.get_user_dragons(session, user.id)
            if u_dragons:
                dragon = u_dragons[0]

        if not dragon:
            try:
                await query.answer("❌ Ajdar topilmadi yoki u allaqachon tashlangan.", show_alert=True)
            except Exception:
                pass
            await show_dragon_hub(query, user_id, is_message=False)
            return

        buttons = [
            [InlineKeyboardButton("🗑️ Ha, Ajdarni Tashlash", callback_data=f"dragon_release_confirm_{dragon.id}")],
            [InlineKeyboardButton("❌ Bekor Qilish", callback_data="menu_dragons")],
        ]
        dr_name = dragon.name.replace("*", "").replace("_", "")
        text = (
            f"⚠️ **DIQQAT: AJDARNI TASHLASH!**\n\n"
            f"Haqiqatan ham **{dr_name}** ({dragon.grade} Toifa, {dragon.level}-daraja) ajdaringizdan voz kechib, uni tashlamoqchimisiz?\n\n"
            f"❗️ *Ushbu amalni ortga qaytarib bo'lmaydi!* "
            f"Ajdar tashlangach, bo'shagan o'ringa yangi ajdar xarid qilishingiz mumkin bo'ladi."
        )
        try:
            await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
        except Exception:
            try:
                await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(buttons))
            except Exception:
                if query.message:
                    await query.message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons))


async def dragon_release_confirm_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdarni bazadan o'chirish (tashlash)"""
    query = update.callback_query
    try:
        dragon_id = int(query.data.split("_")[-1])
    except Exception:
        dragon_id = 0
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        ok, msg = await crud.release_user_dragon(session, user_id, dragon_id)

    try:
        clean_msg = msg.replace("**", "").replace("*", "").replace("_", "")
        await query.answer(clean_msg, show_alert=True)
    except Exception:
        pass
    await show_dragon_hub(query, user_id, is_message=False)


async def dragon_buy_more_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Qo'shimcha ajdar tuxumi xarid qilish oynasi"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        user = await crud.get_user_with_relations(session, user_id)
        if not user:
            return

        buttons = []
        for sp in DRAGON_SPECIES_CONFIG.values():
            p_str = f"{sp['price_gold']:,}🪙 {sp['price_iron']:,}⛓️ {sp['price_food']:,}🌾"
            buttons.append([
                InlineKeyboardButton(
                    f"🥚 {sp['name']} ({sp['grade']} — {p_str})",
                    callback_data=f"dragon_claim:{sp['name']}:{sp['grade']}",
                )
            ])
        buttons.append([InlineKeyboardButton("🔙 Ajdarlar Markaziga Qaytish", callback_data="menu_dragons")])

        text = (
            f"🥚 **YANGI AJDAR TUXUMINI TANLASH**\n\n"
            f"🎒 Sizning zaxirangiz: **{user.gold:,}**🪙 oltin, **{user.iron:,}**⛓️ temir, **{user.food:,}**🌾 bug'doy\n\n"
            f"Quyidagi 6 ta afsonaviy ajdarlardan birini tanlang:"
        )
        try:
            await query.edit_message_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(buttons))
        except Exception:
            await query.edit_message_text(text.replace("*", ""), reply_markup=InlineKeyboardMarkup(buttons))


async def dragon_recall_home_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ajdarni qal'adan to'g'ridan-to'g'ri uyaga qaytarish"""
    query = update.callback_query
    parts = query.data.split(":")
    terr_id = int(parts[1])
    dragon_id = int(parts[2])
    user_id = query.from_user.id

    async with AsyncSessionLocal() as session:
        ok, msg = await crud.recall_dragon_from_castle(session, user_id, terr_id, dragon_id)

    try:
        clean_msg = msg.replace("**", "").replace("*", "").replace("_", "")
        await query.answer(clean_msg, show_alert=True)
    except Exception:
        pass
    await show_dragon_hub(query, user_id, is_message=False)


def register_dragon_handlers(app):
    app.add_handler(CommandHandler("dragons", dragon_command))
    app.add_handler(CommandHandler("dragon", dragon_command))
    app.add_handler(CallbackQueryHandler(dragon_callback, pattern="^menu_dragons$"))
    app.add_handler(CallbackQueryHandler(dragon_buy_more_callback, pattern="^dragon_buy_more$"))
    app.add_handler(CallbackQueryHandler(dragon_recall_home_callback, pattern="^dragon_recall_home:"))
    app.add_handler(CallbackQueryHandler(dragon_claim_callback, pattern="^dragon_claim:"))
    app.add_handler(CallbackQueryHandler(dragon_hatch_callback, pattern="^dragon_hatch"))
    app.add_handler(CallbackQueryHandler(dragon_feed_callback, pattern="^dragon_feed"))
    app.add_handler(CallbackQueryHandler(dragon_train_callback, pattern="^dragon_train"))
    app.add_handler(CallbackQueryHandler(dragon_lay_egg_callback, pattern="^dragon_lay_egg_"))
    app.add_handler(CallbackQueryHandler(dragon_art_shop_callback, pattern="^dragon_art_shop_"))
    app.add_handler(CallbackQueryHandler(dragon_buy_art_callback, pattern="^dragon_buy_art:"))
    app.add_handler(CallbackQueryHandler(dragon_unequip_art_callback, pattern="^dragon_unequip_art:"))
    app.add_handler(CallbackQueryHandler(dragon_art_already_equipped_callback, pattern="^dragon_art_already_equipped$"))
    app.add_handler(CallbackQueryHandler(dragon_max_callback, pattern="^dragon_max_"))
    app.add_handler(CallbackQueryHandler(dragon_release_ask_callback, pattern="^dragon_release_ask_"))
    app.add_handler(CallbackQueryHandler(dragon_release_confirm_callback, pattern="^dragon_release_confirm_"))

