import logging
import json
import random

logger = logging.getLogger(__name__)
from datetime import datetime, timedelta
from typing import Optional, List, Tuple, Dict, Any
from sqlalchemy import select, update, delete, desc, func, or_, text
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
from database import models
from config import (
    escape_md,
    STARTING_GOLD,
    STARTING_FOOD,
    STARTING_IRON,
    PEACE_SHIELD_HOURS,
    STARTING_INFANTRY,
    STARTING_ARCHERS,
    STARTING_CAVALRY,
    STARTING_SPEARMEN,
    DAILY_DUEL_LIMIT,
)


# ============================================================
# USER / PLAYER CRUD
# ============================================================

async def get_user_by_telegram_id(session: AsyncSession, telegram_id: int) -> Optional[models.User]:
    """Telegram ID orqali o'yinchini olish"""
    result = await session.execute(
        select(models.User).where(models.User.telegram_id == telegram_id)
    )
    return result.scalar_one_or_none()


async def get_user_with_relations(session: AsyncSession, identifier: int) -> Optional[models.User]:
    """O'yinchini xonadoni, armiyasi va personajlari bilan birga olish (id yoki telegram_id qabul qiladi)"""
    return await get_user_any(session, identifier, load_relations=True)


async def get_user_any(session: AsyncSession, identifier: int, load_relations: bool = True) -> Optional[models.User]:
    """Foydalanuvchini id yoki telegram_id orqali xavfsiz qidirish (PostgreSQL 32-bit int chegarasi xatolaridan himoyalangan)"""
    if not identifier:
        return None
    try:
        ident_int = int(identifier)
    except Exception:
        return None

    # Agar 32-bit int chegarasidan (2,147,483,647) katta bo'lsa, bu 100% telegram_id!
    # Uni session.get(models.User) ga berish PostgreSQL da "integer out of range" beradi.
    user = None
    if ident_int > 2147483647:
        user = await get_user_by_telegram_id(session, ident_int)
    else:
        user = await session.get(models.User, ident_int)
        if not user:
            user = await get_user_by_telegram_id(session, ident_int)

    if user and load_relations:
        try:
            await session.refresh(user, ["house", "army", "characters"])
        except Exception:
            pass

    return user


def get_game_today_str() -> str:
    """O'yin sanasi (O'zbekiston / Toshkent vaqti UTC+5 bo'yicha YYYY-MM-DD)"""
    return (datetime.utcnow() + timedelta(hours=5)).strftime("%Y-%m-%d")


def get_game_week_str() -> str:
    """O'yin haftasi (O'zbekiston / Toshkent vaqti UTC+5 bo'yicha YYYY-Www)"""
    return (datetime.utcnow() + timedelta(hours=5)).strftime("%Y-W%W")


def reset_user_daily_counters(user: models.User, today_str: Optional[str] = None) -> None:
    """Foydalanuvchining barcha kunlik limitlari va faollik hisoblagichlarini to'liq va xavfsiz nolga tushirish"""
    if today_str is None:
        today_str = get_game_today_str()
    user.daily_quiz_count = 0
    user.daily_council_count = 0
    user.daily_secret_quest_count = 0
    user.daily_donation_count = 0
    user.daily_story_quest_count = 0
    user.daily_rank_quest_count = 0
    user.daily_ww_attack_count = 0
    user.daily_bandit_count = 0
    user.daily_plague_count = 0
    user.daily_duel_count = 0
    user.daily_recruit_count = 0
    user.daily_caravan_send_count = 0
    user.daily_caravan_raid_count = 0
    user.daily_spy_scout_count = 0
    user.daily_spy_sabotage_count = 0
    user.daily_spy_gates_count = 0
    user.daily_ai_requests_count = 0
    user.daily_quests_claimed_json = "{}"
    user.daily_gold_earned = 0
    user.daily_prestige_earned = 0
    user.daily_limit_date = today_str


def reset_user_weekly_counters(user: models.User, week_str: Optional[str] = None) -> None:
    """Foydalanuvchining haftalik reyting ko'rsatkichlarini nolga tushirish"""
    if week_str is None:
        week_str = get_game_week_str()
    user.weekly_gold_earned = 0
    user.weekly_prestige_earned = 0
    user.weekly_limit_date = week_str


async def check_and_reset_daily_limits(session: AsyncSession, user: models.User) -> None:
    """Kunlik va haftalik limitlarni yangi kunda / yangi haftada 0 ga tushirish"""
    today_str = get_game_today_str()
    week_str = get_game_week_str()
    changed = False

    if getattr(user, "daily_limit_date", "") != today_str:
        reset_user_daily_counters(user, today_str)
        changed = True

    if getattr(user, "weekly_limit_date", "") != week_str:
        reset_user_weekly_counters(user, week_str)
        changed = True

    if changed:
        await session.commit()


def track_user_gold_gain(user: models.User, amount: int) -> None:
    """O'yinchi ishlab topgan oltinini kunlik va haftalik reyting ko'rsatkichlariga qo'shish"""
    if amount and amount > 0:
        today_str = get_game_today_str()
        week_str = get_game_week_str()
        if getattr(user, "daily_limit_date", "") != today_str:
            reset_user_daily_counters(user, today_str)
        if getattr(user, "weekly_limit_date", "") != week_str:
            reset_user_weekly_counters(user, week_str)
        user.daily_gold_earned = (getattr(user, "daily_gold_earned", 0) or 0) + amount
        user.weekly_gold_earned = (getattr(user, "weekly_gold_earned", 0) or 0) + amount


def track_user_prestige_gain(user: models.User, amount: int) -> None:
    """O'yinchi ishlab topgan nufuzini kunlik va haftalik reyting ko'rsatkichlariga qo'shish"""
    if amount and amount > 0:
        today_str = get_game_today_str()
        week_str = get_game_week_str()
        if getattr(user, "daily_limit_date", "") != today_str:
            reset_user_daily_counters(user, today_str)
        if getattr(user, "weekly_limit_date", "") != week_str:
            reset_user_weekly_counters(user, week_str)
        user.daily_prestige_earned = (getattr(user, "daily_prestige_earned", 0) or 0) + amount
        user.weekly_prestige_earned = (getattr(user, "weekly_prestige_earned", 0) or 0) + amount


async def get_taken_character_names(session: AsyncSession, house_id: int) -> set:
    """Xonadonda allaqachon tirik o'yinchilar tomonidan tanlangan qahramonlar"""
    res = await session.execute(
        select(models.Character.name).join(
            models.User, models.Character.user_id == models.User.id
        ).where(
            models.Character.house_id == house_id,
            models.Character.is_alive == True,
            models.User.house_id == house_id,
        )
    )
    return set(res.scalars().all())


def get_rank_for_member_index(member_count: int) -> str:
    """Xonadonga qo'shilish tartibiga ko'ra lavozim (0->king, 1->commander, 2->knight, 3->captain, 4->member)"""
    ranks = ["king", "commander", "knight", "captain", "member"]
    if 0 <= member_count < len(ranks):
        return ranks[member_count]
    return "member"


async def is_character_name_taken(session: AsyncSession, name: str, exclude_user_id: Optional[int] = None) -> bool:
    """Qahramon nomi butun o'yin bo'ylab allaqachon olinganligini tekshirish (katta-kichik harfga befarq)"""
    clean_name = name.strip()
    if not clean_name:
        return True
    stmt = select(models.Character.id).where(
        func.lower(models.Character.name) == clean_name.lower(),
        models.Character.is_alive == True,
    )
    if exclude_user_id:
        stmt = stmt.where(models.Character.user_id != exclude_user_id)
    res = await session.execute(stmt)
    return res.scalar_one_or_none() is not None


async def change_character_name(
    session: AsyncSession,
    user_id: int,
    new_name: str
) -> Tuple[bool, str]:
    """O'yinchi qahramoni ismini o'zgartirish"""
    clean_name = new_name.strip()
    if len(clean_name) < 2 or len(clean_name) > 30:
        return False, "❌ Ism uzunligi 2 dan 30 tagacha belgidan iborat bo'lishi kerak."

    if any(c in clean_name for c in ["\n", "\r", "\t", "`"]):
        return False, "❌ Ismda nojo'ya belgilar mavjud. Iltimos, oddiy harflardan iborat nom kiriting."

    if await is_character_name_taken(session, clean_name, exclude_user_id=user_id):
        return False, f"❌ '{clean_name}' nomi allaqachon boshqa lord tomonidan band qilingan!"

    char_res = await session.execute(
        select(models.Character).where(
            models.Character.user_id == user_id,
            models.Character.is_alive == True,
        )
    )
    char = char_res.scalar_one_or_none()
    if not char:
        user = await session.get(models.User, user_id)
        if not user:
            return False, "❌ Foydalanuvchi topilmadi."
        char = models.Character(
            user_id=user.id,
            house_id=user.house_id,
            name=clean_name,
            level=1,
        )
        session.add(char)
    else:
        char.name = clean_name

    await session.commit()
    return True, clean_name


async def assign_starter_castles_to_user(
    session: AsyncSession,
    user: models.User,
) -> List[models.Territory]:
    """
    O'yinchi xonadon/hudud tanlaganda boshlang'ich qal'alarni muvozanatli va idempotent tarzda biriktirish:
    - Faqat o'z xonadoniga tegishli qal'alarni START_CASTLES_PER_PLAYER soniga tenglab beradi.
    - Agar xonadonda boshlang'ich qal'a bo'lmasa (masalan Free Folk), bo'sh neytral qal'adan 1 ta ajratadi.
    - Bir o'yinchi uchun ikki marta chaqirilsa ham qo'shimcha yoki dublikat qal'a qo'shmaydi.
    """
    from config import START_CASTLES_PER_PLAYER
    from data.map_data import TERRITORIES_DATA

    if not user or not user.house_id or START_CASTLES_PER_PLAYER <= 0:
        return []

    target_cnt = int(START_CASTLES_PER_PLAYER)

    # 1. Xonadonning mavjud qal'alarini tekshirish
    res = await session.execute(
        select(models.Territory)
        .where(models.Territory.owner_house_id == user.house_id)
        .order_by(models.Territory.is_capital.desc(), models.Territory.id.asc())
    )
    house_terrs = list(res.scalars().all())

    # Dublikat/split egalikni oldini olish (boshqa o'yinchining conquered_by_user_id si qolgan bo'lsa tozalash)
    for t in house_terrs:
        if t.conquered_by_user_id and t.conquered_by_user_id != user.id:
            t.conquered_by_user_id = None

    if len(house_terrs) >= target_cnt:
        return house_terrs[:target_cnt]

    # 2. Yetishmayotgan bo'lsa: avval kanonik (TERRITORIES_DATA) xonadon qal'asidan bo'shlarini ulash
    needed = target_cnt - len(house_terrs)
    canon_codes = [
        code for code, info in TERRITORIES_DATA.items()
        if info.get("initial_owner_id") == user.house_id
    ]
    if canon_codes:
        c_res = await session.execute(
            select(models.Territory)
            .where(
                models.Territory.code.in_(canon_codes),
                models.Territory.owner_house_id.is_(None),
            )
            .order_by(models.Territory.is_capital.desc(), models.Territory.id.asc())
        )
        for t in c_res.scalars().all():
            if needed <= 0:
                break
            t.owner_house_id = user.house_id
            t.conquered_by_user_id = None
            t.castle_level = 1
            house_terrs.append(t)
            needed -= 1

    # 3. Agar xonadonning o'z kanonik qal'asi umuman bo'lmasa (masalan Free Folk id=49),
    # bo'sh neytral qal'adan (xuddi shu hududdan yoki umumiy neytraldan) ajratish
    if needed > 0:
        house = await session.get(models.House, user.house_id)
        neutral_codes = [
            code for code, info in TERRITORIES_DATA.items()
            if info.get("initial_owner_id") is None
        ]
        if neutral_codes:
            n_res = await session.execute(
                select(models.Territory)
                .where(
                    models.Territory.code.in_(neutral_codes),
                    models.Territory.owner_house_id.is_(None),
                    models.Territory.conquered_by_user_id.is_(None),
                )
                .order_by(models.Territory.id.asc())
            )
            neutrals = list(n_res.scalars().all())
            if house and house.region:
                neutrals.sort(key=lambda t: (0 if t.region == house.region else 1, t.id))
            for t in neutrals:
                if needed <= 0:
                    break
                t.owner_house_id = user.house_id
                t.conquered_by_user_id = None
                t.is_capital = True
                t.castle_level = 1
                house_terrs.append(t)
                needed -= 1

    await session.flush()
    return house_terrs[:target_cnt]


async def create_user(
    session: AsyncSession,
    telegram_id: int,
    username: Optional[str],
    full_name: str,
    house_id: int,
    character_name: str,
) -> models.User:
    """Yangi o'yinchini ro'yxatdan o'tkazish"""
    clean_name = character_name.strip()
    if await is_character_name_taken(session, clean_name):
        raise ValueError(f"'{clean_name}' nomi allaqachon band qilingan!")

    members_count = await get_house_members_count(session, house_id)
    if members_count >= 1:
        raise ValueError("Bu xonadonda allaqachon Lord bor! Har bir xonadonga faqat 1 nafar hukmdor biriktiriladi.")

    shield_expiry = datetime.utcnow() + timedelta(hours=PEACE_SHIELD_HOURS)
    today_str = get_game_today_str()

    # Har bir xonadonda 1 kishi bo'ladi va u xonadonning yagona mutlaq Lordi (King) hisoblanadi
    house = await session.get(models.House, house_id)
    user_rank = "king"

    user = models.User(
        telegram_id=telegram_id,
        username=username,
        full_name=full_name,
        house_id=house_id,
        rank=user_rank,
        level=1,
        xp=0,
        gold=STARTING_GOLD,
        food=STARTING_FOOD,
        iron=STARTING_IRON,
        prestige=10,
        peace_shield_until=shield_expiry,
        daily_quiz_count=0,
        daily_council_count=0,
        daily_secret_quest_count=0,
        daily_limit_date=today_str,
    )
    session.add(user)
    await session.flush()

    if house:
        house.lord_user_id = telegram_id
        house.lord_elected_at = datetime.utcnow()

    # Boshlang'ich armiyani biriktirish
    army = models.Army(
        user_id=user.id,
        infantry=STARTING_INFANTRY,
        archers=STARTING_ARCHERS,
        cavalry=STARTING_CAVALRY,
        spearmen=STARTING_SPEARMEN,
        special_troops=0,
    )
    session.add(army)

    # Tanlangan boshlang'ich qahramon
    hero = models.Character(
        user_id=user.id,
        house_id=house_id,
        name=clean_name,
        level=1,
        attack=50,
        defense=50,
        leadership=50,
        special_ability="Jasorat",
        loyalty=100,
        is_alive=True,
    )
    session.add(hero)

    # Xonadon a'zoligi
    member = models.HouseMember(
        house_id=house_id,
        user_id=user.id,
        rank=user_rank,
    )
    session.add(member)

    await assign_starter_castles_to_user(session, user)

    await session.commit()
    await session.refresh(user, ["house", "army", "characters"])
    return user


async def join_house(
    session: AsyncSession,
    user: models.User,
    house_id: int,
    character_name: str,
    username: Optional[str] = None,
    full_name: Optional[str] = None,
) -> models.User:
    """Mavjud o'yinchini xonadonga a'zo qilish va qasamyod qildirish"""
    if user.house_id:
        raise ValueError("Siz allaqachon xonadonga a'zosiz! Xonadonni almashtirish taqiqlangan.")

    house = await session.get(models.House, house_id)
    if not house:
        raise ValueError(f"House with id {house_id} not found")

    members_count = await get_house_members_count(session, house_id)
    if members_count >= 1:
        raise ValueError("Bu xonadonda allaqachon Lord bor! Har bir xonadonga faqat 1 nafar hukmdor biriktiriladi.")

    clean_name = character_name.strip()
    if await is_character_name_taken(session, clean_name, exclude_user_id=user.id):
        raise ValueError(f"'{clean_name}' nomi allaqachon band qilingan!")

    user_rank = "king"
    user.house_id = house_id
    user.rank = user_rank
    if username:
        user.username = username
    if full_name:
        user.full_name = full_name

    now = datetime.utcnow()
    if not user.peace_shield_until or user.peace_shield_until < now:
        user.peace_shield_until = now + timedelta(hours=PEACE_SHIELD_HOURS)

    house.lord_user_id = user.telegram_id
    house.lord_elected_at = now

    # Armiya mavjudligini tekshirish
    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id)
    )
    army = army_res.scalar_one_or_none()
    if not army:
        army = models.Army(
            user_id=user.id,
            infantry=STARTING_INFANTRY,
            archers=STARTING_ARCHERS,
            cavalry=STARTING_CAVALRY,
            spearmen=STARTING_SPEARMEN,
            special_troops=0,
        )
        session.add(army)

    # Qahramonni yangilash yoki yaratish
    char_res = await session.execute(
        select(models.Character).where(
            models.Character.user_id == user.id,
            models.Character.is_alive == True,
        )
    )
    char = char_res.scalar_one_or_none()
    if char:
        char.house_id = house_id
        char.name = clean_name
    else:
        char = models.Character(
            user_id=user.id,
            house_id=house_id,
            name=clean_name,
            level=1,
            attack=50,
            defense=50,
            leadership=50,
            special_ability="Jasorat",
            loyalty=100,
            is_alive=True,
        )
        session.add(char)

    # Xonadon a'zoligi
    hm_res = await session.execute(
        select(models.HouseMember).where(models.HouseMember.user_id == user.id)
    )
    hm = hm_res.scalar_one_or_none()
    if hm:
        hm.house_id = house_id
        hm.rank = user_rank
    else:
        hm = models.HouseMember(
            house_id=house_id,
            user_id=user.id,
            rank=user_rank,
        )
        session.add(hm)

    await assign_starter_castles_to_user(session, user)

    await session.commit()
    await session.refresh(user, ["house", "army", "characters"])
    return user


# ============================================================
# YANGI OCHILGAN VA CUSTOM QAL'ALAR UCHUN ME'YORIY STANDARTLAR
# (Yangi o'yinchilar ochgan qal'alar Winterfell va King's Landing'dan
# biroz kamroq, kuchli va serdaromad darajada ushlab turiladi:
# Winterfell: 1100 Gold, 2400 Food, 950 Iron, 1600 Def
# King's Landing: 1200 Gold, 2500 Food, 900 Iron, 1600 Def)
# ============================================================
CUSTOM_CASTLE_LEVEL_STANDARDS = {
    1: {"tier": 2, "gold": 700, "food": 1600, "iron": 550, "defense": 950},
    2: {"tier": 2, "gold": 780, "food": 1750, "iron": 620, "defense": 1080},
    3: {"tier": 2, "gold": 860, "food": 1900, "iron": 700, "defense": 1200},
    4: {"tier": 2, "gold": 940, "food": 2050, "iron": 780, "defense": 1320},
    5: {"tier": 1, "gold": 1020, "food": 2200, "iron": 880, "defense": 1450},
}


async def create_custom_house_user_and_territory(
    session: AsyncSession,
    telegram_id: int,
    username: Optional[str],
    full_name: str,
    house_name: str,
    region: str,
    emoji: str,
    castle_name: str,
    hero_name: str,
) -> Tuple[models.User, models.House, models.Territory]:
    """50 ta xonadon to'lgach yangi xonadon, hudud (qal'a) va o'yinchini ro'yxatdan o'tkazish"""
    clean_hero = hero_name.strip()
    clean_house = house_name.strip()
    clean_castle = castle_name.strip()

    # Check unique character name
    existing_user = await get_user_by_telegram_id(session, telegram_id)
    exclude_id = existing_user.id if existing_user else None
    if await is_character_name_taken(session, clean_hero, exclude_user_id=exclude_id):
        raise ValueError(f"'{clean_hero}' nomi allaqachon band qilingan!")

    # Check unique house name
    existing_h = await session.execute(
        select(models.House).where(func.lower(models.House.name) == clean_house.lower())
    )
    if existing_h.scalar_one_or_none():
        raise ValueError(f"'{clean_house}' nomli xonadon allaqachon mavjud!")

    # Determine next House.id (historical houses are 1-50, custom houses start > 50)
    max_h_id_res = await session.execute(select(func.coalesce(func.max(models.House.id), 50)))
    next_h_id = (max_h_id_res.scalar() or 50) + 1
    h_code = f"custom_{telegram_id}_{next_h_id}"

    # Create House (Mustahkam xazina)
    new_house = models.House(
        id=next_h_id,
        code=h_code,
        name=clean_house,
        emoji=emoji or "🏰",
        region=region,
        description=f"{full_name} tomonidan asos solingan shonli xonadon.",
        lord_user_id=telegram_id,
        lord_elected_at=datetime.utcnow(),
        gold=4000,
        food=8000,
        iron=1800,
        prestige=50,
        defense_bonus=1.0,
        special_troop_name=f"{clean_house} Gvardiyasi",
        is_npc=False,
    )
    session.add(new_house)
    await session.flush()

    # Determine next Territory.id (historical territories are 1-60, custom start > 60)
    max_t_id_res = await session.execute(select(func.coalesce(func.max(models.Territory.id), 60)))
    next_t_id = (max_t_id_res.scalar() or 60) + 1
    t_code = f"terr_{telegram_id}_{next_t_id}"

    # Create Territory (Yangi ochilgan qal'a: Winterfell va King's Landing'dan biroz kamroq me'yorlarida yaratiladi)
    c_std = CUSTOM_CASTLE_LEVEL_STANDARDS[1]
    new_territory = models.Territory(
        id=next_t_id,
        code=t_code,
        name=clean_castle,
        region=region,
        castle_name=clean_castle,
        owner_house_id=new_house.id,
        population=60000,
        gold_income=c_std["gold"],
        food_income=c_std["food"],
        iron_income=c_std["iron"],
        castle_tier=c_std["tier"],
        defense=c_std["defense"],
        garrison_infantry=350,
        garrison_archers=200,
        garrison_cavalry=100,
        garrison_spearmen=100,
        is_capital=True,
        castle_level=1,
        wildfire_count=0,
        last_tax_collected_at=datetime.utcnow(),
    )
    session.add(new_territory)
    await session.flush()

    shield_expiry = datetime.utcnow() + timedelta(hours=PEACE_SHIELD_HOURS)
    today_str = get_game_today_str()

    if existing_user:
        user = existing_user
        user.house_id = new_house.id
        user.rank = "king"
        if username:
            user.username = username
        if full_name:
            user.full_name = full_name
        if not user.peace_shield_until or user.peace_shield_until < datetime.utcnow():
            user.peace_shield_until = shield_expiry
    else:
        user = models.User(
            telegram_id=telegram_id,
            username=username,
            full_name=full_name,
            house_id=new_house.id,
            rank="king",
            level=1,
            xp=0,
            gold=STARTING_GOLD,
            food=STARTING_FOOD,
            iron=STARTING_IRON,
            prestige=10,
            peace_shield_until=shield_expiry,
            daily_quiz_count=0,
            daily_council_count=0,
            daily_secret_quest_count=0,
            daily_limit_date=today_str,
        )
        session.add(user)
        await session.flush()

    # Link territory conquered_by_user_id
    new_territory.conquered_by_user_id = user.id

    # Army
    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id)
    )
    army = army_res.scalar_one_or_none()
    if not army:
        army = models.Army(
            user_id=user.id,
            infantry=STARTING_INFANTRY,
            archers=STARTING_ARCHERS,
            cavalry=STARTING_CAVALRY,
            spearmen=STARTING_SPEARMEN,
            special_troops=0,
        )
        session.add(army)

    # Hero / Character
    hero_res = await session.execute(
        select(models.Character).where(models.Character.user_id == user.id)
    )
    hero = hero_res.scalar_one_or_none()
    if not hero:
        hero = models.Character(
            user_id=user.id,
            house_id=new_house.id,
            name=clean_hero,
            level=1,
            attack=50,
            defense=50,
            leadership=50,
            special_ability="Jasorat",
            loyalty=100,
            is_alive=True,
        )
        session.add(hero)
    else:
        hero.name = clean_hero
        hero.house_id = new_house.id

    # HouseMember
    hm_res = await session.execute(
        select(models.HouseMember).where(models.HouseMember.user_id == user.id)
    )
    hm = hm_res.scalar_one_or_none()
    if hm:
        hm.house_id = new_house.id
        hm.rank = "king"
    else:
        hm = models.HouseMember(
            house_id=new_house.id,
            user_id=user.id,
            rank="king",
        )
        session.add(hm)

    await assign_starter_castles_to_user(session, user)

    await session.commit()
    await session.refresh(user, ["house", "army", "characters"])
    return user, new_house, new_territory


async def get_user_characters(session: AsyncSession, user_id: int) -> List[models.Character]:
    """Foydalanuvchining barcha tirik qahramonlarini olish"""
    res = await session.execute(
        select(models.Character).where(
            models.Character.user_id == user_id,
            models.Character.is_alive == True,
        )
    )
    return list(res.scalars().all())


async def get_user_character(session: AsyncSession, user_id: int) -> Optional[models.Character]:
    """Foydalanuvchining asosiy tirik qahramonini olish"""
    chars = await get_user_characters(session, user_id)
    return chars[0] if chars else None


async def leave_house(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """O'yinchi xonadondan chiqishi (Westeros qonunlariga ko'ra qasamyod umrboddir)"""
    return False, "❌ Westeros qonunlariga ko'ra, xonadonga berilgan qasamyod umrboddir! Xonadonni tark etish yoki almashtirish taqiqlanadi."


async def is_user_banned(session: AsyncSession, telegram_id: int) -> bool:
    """Foydalanuvchi bloklanganligini tekshirish"""
    res = await session.execute(
        select(models.User.is_banned).where(models.User.telegram_id == telegram_id)
    )
    return bool(res.scalar_one_or_none())


async def admin_set_user_ban(session: AsyncSession, user_id: int, is_banned: bool = True) -> Tuple[bool, str]:
    """Admin tomonidan foydalanuvchini bloklash yoki blokdan chiqarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    user.is_banned = is_banned
    await session.commit()
    status_str = "bloklandi (ban berildi) 🚫" if is_banned else "blokdan chiqarildi (unban) ✅"
    return True, f"✅ Foydalanuvchi {user.full_name} ({user.telegram_id}) muvaffaqiyatli {status_str}!"


# ============================================================
# HOUSE CRUD
# ============================================================

async def get_all_houses(session: AsyncSession) -> List[models.House]:
    """Barcha 50 ta xonadon ro'yxatini olish"""
    result = await session.execute(select(models.House).order_by(models.House.region, models.House.name))
    return list(result.scalars().all())


async def get_house_by_id(session: AsyncSession, house_id: int) -> Optional[models.House]:
    """Xonadonni ID orqali olish"""
    return await session.get(models.House, house_id)


async def get_house_members_count(session: AsyncSession, house_id: int) -> int:
    """Xonadondagi jonli a'zolar soni"""
    result = await session.execute(
        select(func.count(models.User.id)).where(models.User.house_id == house_id)
    )
    return result.scalar() or 0


async def get_all_houses_member_counts(session: AsyncSession) -> Dict[int, int]:
    """Barcha xonadonlardagi faol a'zolar sonini qaytarish {house_id: count}"""
    result = await session.execute(
        select(models.User.house_id, func.count(models.User.id))
        .where(models.User.house_id.isnot(None))
        .group_by(models.User.house_id)
    )
    return {row[0]: row[1] for row in result.all()}


async def get_random_available_house(session: AsyncSession) -> Optional[models.House]:
    """Bo'sh (0 nafar a'zoli) o'ynaladigan (non-NPC) 50 ta tarixiy xonadondan birini tasodifiy tanlash"""
    houses_res = await session.execute(
        select(models.House).where(
            models.House.id <= 50,
            or_(models.House.is_npc.is_(False), models.House.is_npc.is_(None))
        )
    )
    all_houses = houses_res.scalars().all()
    if not all_houses:
        return None

    member_counts = await get_all_houses_member_counts(session)
    available_houses = [h for h in all_houses if member_counts.get(h.id, 0) < 1]

    if not available_houses:
        return None

    return random.choice(available_houses)


# ============================================================
# TERRITORY & MAP CRUD
# ============================================================

async def get_all_territories(session: AsyncSession) -> List[models.Territory]:
    """Barcha Westeros hududlarini olish"""
    result = await session.execute(
        select(models.Territory).order_by(models.Territory.region, models.Territory.name)
    )
    return list(result.scalars().all())


async def get_territory_by_id(session: AsyncSession, territory_id: int) -> Optional[models.Territory]:
    """Hududni ID orqali olish"""
    result = await session.execute(
        select(models.Territory).where(models.Territory.id == territory_id)
    )
    territory = result.scalar_one_or_none()
    if territory:
        if territory.owner_house_id:
            try:
                await session.refresh(territory, ["owner_house"])
            except Exception:
                pass
        else:
            territory.owner_house = None
    return territory


async def get_house_territories(session: AsyncSession, house_id: int) -> List[models.Territory]:
    """Muayyan xonadonga tegishli hududlar"""
    result = await session.execute(
        select(models.Territory).where(models.Territory.owner_house_id == house_id)
    )
    return list(result.scalars().all())


MAX_HOUSE_CASTLES = 5


async def get_house_castle_count(session: AsyncSession, house_id: int) -> int:
    """Xonadonga tegishli jami qal'alar soni"""
    if not house_id:
        return 0
    result = await session.execute(
        select(func.count(models.Territory.id)).where(models.Territory.owner_house_id == house_id)
    )
    return result.scalar() or 0


# ============================================================
# ARMY & RECRUITMENT CRUD
# ============================================================

async def log_player_activity(
    session: AsyncSession,
    user_id: int,
    action_type: str,
    details: str,
    amount_gold: int = 0,
    amount_food: int = 0,
    amount_iron: int = 0,
    bot_app=None,
    notify_admin: bool = False,
) -> models.Transaction:
    """O'yinchi harakatini bazaga (Transaction) yozish va xohishga ko'ra adminlarga bildirishnoma yuborish"""
    tx = models.Transaction(
        user_id=user_id,
        amount_gold=amount_gold,
        amount_food=amount_food,
        amount_iron=amount_iron,
        action_type=action_type,
        details=details,
        created_at=datetime.utcnow(),
    )
    session.add(tx)

    if notify_admin and bot_app:
        from core.notifier import notify_admins
        try:
            msg = (
                f"⚡ **O'YINCHI HARAKATI (ADMIN XABARNOMASI):**\n\n"
                f"{details}\n\n"
                f"🕒 `{datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC`"
            )
            await notify_admins(bot_app, msg)
        except Exception as e:
            logger.warning(f"notify_admins error in log_player_activity: {e}")

    return tx


async def recruit_troops(
    session: AsyncSession,
    user_id: int,
    unit_type: str,
    amount: int,
    gold_cost: int,
    iron_cost: int,
) -> Tuple[bool, bool]:
    """Yangi askarlarni yollash va resurslarni yechish"""
    user_res = await session.execute(
        select(models.User).where(models.User.id == user_id).with_for_update()
    )
    user = user_res.scalar_one_or_none()
    if not user:
        user = await get_user_any(session, user_id)
    if not user:
        return False, False

    if (user.gold or 0) < gold_cost or (user.iron or 0) < iron_cost:
        return False, False

    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id).with_for_update()
    )
    army = army_res.scalar_one_or_none()
    if not army:
        army = models.Army(user_id=user.id, infantry=0, archers=0, cavalry=0, spearmen=0, special_troops=0)
        session.add(army)
        await session.flush()

    # Resurslarni yechish
    user.gold -= gold_cost
    user.iron -= iron_cost

    # Armiyani ko'paytirish
    current = getattr(army, unit_type, 0) or 0
    setattr(army, unit_type, current + amount)
    army.updated_at = datetime.utcnow()

    # Kunlik yollash hisobi va vazifa tekshiruvi
    await check_and_reset_daily_limits(session, user)
    old_cnt = getattr(user, "daily_recruit_count", 0) or 0
    user.daily_recruit_count = old_cnt + amount
    try:
        await record_guild_quest_activity(session, user.id, "recruit", amount)
    except Exception:
        pass
    try:
        from services.mission_service import track_event
        await track_event(user.id, "recruit", amount, session=session)
    except Exception as m_err:
        logger.warning(f"Mission track_event (recruit) xatosi: {m_err}")
    quest_completed = False
    if old_cnt < 100 <= user.daily_recruit_count:
        user.gold += 350
        user.food += 700
        user.xp += 150
        track_user_gold_gain(user, 350)
        quest_completed = True

    # Tranzaksiyani yozish
    unit_label = UNIT_NAMES_UZ.get(unit_type, unit_type)
    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="recruit_troops",
        details=f"🛡️ Kazarmada +{amount} ta {unit_label} yolladi",
        amount_gold=-gold_cost,
        amount_iron=-iron_cost,
    )

    await session.commit()
    return True, quest_completed


# ============================================================
# MARCH & BATTLE CRUD
# ============================================================

async def create_battle_march(
    session: AsyncSession,
    attacker_user_id: int,
    source_territory_id: int,
    target_territory_id: int,
    infantry: int,
    archers: int,
    cavalry: int,
    spearmen: int,
    special_troops: int,
    character_id: Optional[int],
    duration_minutes: int,
    has_dragon: bool = False,
    dragon_tactic: str = "none",
    dragon_id: Optional[int] = None,
    catapults: int = 0,
    siege_towers: int = 0,
    champion: Optional[str] = None,
) -> models.BattleMarch:
    """Yangi harbiy yurishni ro'yxatga olish (atomik qator blokirovkasi bilan)"""
    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == attacker_user_id).with_for_update()
    )
    army = army_res.scalar_one_or_none()
    if not army:
        raise ValueError("Armiya topilmadi.")

    if (
        (army.infantry or 0) < infantry
        or (army.archers or 0) < archers
        or (army.cavalry or 0) < cavalry
        or (army.spearmen or 0) < spearmen
        or (army.special_troops or 0) < special_troops
        or (army.catapults or 0) < catapults
        or (army.siege_towers or 0) < siege_towers
    ):
        raise ValueError("Qo'shinda yetarli askar mavjud emas (ehtimol yurish allaqachon yuborilgan).")

    army.infantry = (army.infantry or 0) - infantry
    army.archers = (army.archers or 0) - archers
    army.cavalry = (army.cavalry or 0) - cavalry
    army.spearmen = (army.spearmen or 0) - spearmen
    army.special_troops = (army.special_troops or 0) - special_troops
    army.catapults = (army.catapults or 0) - catapults
    army.siege_towers = (army.siege_towers or 0) - siege_towers
    march_champ = champion or army.champion

    arrival_time = datetime.utcnow() + timedelta(minutes=duration_minutes)

    march = models.BattleMarch(
        attacker_user_id=attacker_user_id,
        source_territory_id=source_territory_id,
        target_territory_id=target_territory_id,
        infantry=infantry,
        archers=archers,
        cavalry=cavalry,
        spearmen=spearmen,
        special_troops=special_troops,
        character_id=character_id,
        has_dragon=has_dragon,
        dragon_id=dragon_id,
        dragon_tactic=dragon_tactic,
        catapults=catapults,
        siege_towers=siege_towers,
        champion=march_champ,
        departure_time=datetime.utcnow(),
        arrival_time=arrival_time,
        status="marching",
    )
    session.add(march)
    await session.commit()
    return march


async def get_due_marches(session: AsyncSession) -> List[models.BattleMarch]:
    """Manziliga yetib borgan (resolved qilinishi kerak bo'lgan) yurishlar"""
    now = datetime.utcnow()
    result = await session.execute(
        select(models.BattleMarch).where(
            models.BattleMarch.status == "marching",
            models.BattleMarch.arrival_time <= now,
        )
    )
    return list(result.scalars().all())


# ============================================================
# RANKING CRUD (TOP 10 & SEASONS)
# ============================================================

async def get_top_houses(session: AsyncSession, limit: int = 10) -> List[models.House]:
    """Prestige bo'yicha eng kuchli xonadonlar"""
    result = await session.execute(
        select(models.House).order_by(desc(models.House.prestige)).limit(limit)
    )
    return list(result.scalars().all())


async def get_top_players(session: AsyncSession, limit: int = 10) -> List[models.User]:
    """Daraja va prestige bo'yicha top o'yinchilar"""
    result = await session.execute(
        select(models.User)
        .options(selectinload(models.User.house), selectinload(models.User.characters))
        .order_by(desc(models.User.level), desc(models.User.prestige))
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_top_wealthy(session: AsyncSession, limit: int = 10) -> List[models.User]:
    """Oltin boyligi bo'yicha eng boy Lordlar"""
    result = await session.execute(
        select(models.User)
        .options(selectinload(models.User.house))
        .order_by(desc(models.User.gold))
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_top_armies(session: AsyncSession, limit: int = 10) -> List[Tuple[models.User, int]]:
    """Armiya soni bo'yicha eng qudratli sarkardalar"""
    result = await session.execute(
        select(
            models.User,
            (models.Army.infantry + models.Army.archers + models.Army.cavalry + models.Army.spearmen + models.Army.special_troops).label("total_army")
        )
        .join(models.Army, models.Army.user_id == models.User.id)
        .options(selectinload(models.User.house))
        .order_by(desc("total_army"))
        .limit(limit)
    )
    return list(result.all())


async def get_top10_prestige(session: AsyncSession, period: str = "all") -> List[models.User]:
    """Prestige bo'yicha TOP 10 o'yinchilar: daily, weekly yoki all-time (faqat aktual va faol ma'lumotlar)"""
    today_str = get_game_today_str()
    week_str = get_game_week_str()

    if period == "daily":
        query = (
            select(models.User)
            .where(
                models.User.is_banned == False,
                models.User.daily_limit_date == today_str,
                models.User.daily_prestige_earned > 0
            )
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.daily_prestige_earned), desc(models.User.prestige), desc(models.User.level))
        )
    elif period == "weekly":
        query = (
            select(models.User)
            .where(
                models.User.is_banned == False,
                models.User.weekly_limit_date == week_str,
                models.User.weekly_prestige_earned > 0
            )
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.weekly_prestige_earned), desc(models.User.prestige), desc(models.User.level))
        )
    else:
        query = (
            select(models.User)
            .where(models.User.is_banned == False, models.User.prestige > 0)
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.prestige), desc(models.User.level))
        )

    result = await session.execute(query.limit(10))
    return list(result.scalars().all())


async def get_top10_xp(session: AsyncSession) -> List[models.User]:
    """Tajriba (XP va Daraja) bo'yicha TOP 10 o'yinchilar"""
    query = (
        select(models.User)
        .where(models.User.is_banned == False)
        .options(selectinload(models.User.house), selectinload(models.User.characters))
        .order_by(desc(models.User.level), desc(models.User.xp), desc(models.User.prestige))
    )
    result = await session.execute(query.limit(10))
    return list(result.scalars().all())


async def get_top10_wealth(session: AsyncSession, period: str = "all") -> List[models.User]:
    """Boylik (Oltin) bo'yicha TOP 10 o'yinchilar: daily, weekly yoki all-time (faqat aktual va faol ma'lumotlar)"""
    today_str = get_game_today_str()
    week_str = get_game_week_str()

    if period == "daily":
        query = (
            select(models.User)
            .where(
                models.User.is_banned == False,
                models.User.daily_limit_date == today_str,
                models.User.daily_gold_earned > 0
            )
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.daily_gold_earned), desc(models.User.gold))
        )
    elif period == "weekly":
        query = (
            select(models.User)
            .where(
                models.User.is_banned == False,
                models.User.weekly_limit_date == week_str,
                models.User.weekly_gold_earned > 0
            )
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.weekly_gold_earned), desc(models.User.gold))
        )
    else:
        query = (
            select(models.User)
            .where(models.User.is_banned == False, models.User.gold > 0)
            .options(selectinload(models.User.house), selectinload(models.User.characters))
            .order_by(desc(models.User.gold))
        )

    result = await session.execute(query.limit(10))
    return list(result.scalars().all())


async def get_top10_armies_detailed(session: AsyncSession) -> List[Dict[str, Any]]:
    """Armiya soni, jang quvvati va qal'a garnizonlari bo'yicha TOP 10 harbiy kuchlar (Xonadon va sarkardalar)"""
    # 1. Barcha xonadonlar va ularning hududlari/garnizonlarini olish
    houses_res = await session.execute(
        select(models.House)
        .options(selectinload(models.House.territories))
    )
    houses = houses_res.scalars().all()

    # 2. Barcha faol o'yinchilar va armiyalarni olish
    users_res = await session.execute(
        select(models.User, models.Army)
        .join(models.Army, models.Army.user_id == models.User.id)
        .where(models.User.is_banned == False)
        .options(selectinload(models.User.house), selectinload(models.User.characters))
    )
    users_armies = users_res.all()

    # O'yinchilarni xonadonlar bo'yicha guruhlash
    users_by_house = {}
    independent_users = []
    for user, army in users_armies:
        if user.house_id:
            users_by_house.setdefault(user.house_id, []).append((user, army))
        else:
            independent_users.append((user, army))

    army_list = []

    # Har bir xonadonning jami harbiy kuchini hisoblash (harakatdagi armiya + qal'a garnizonlari)
    for h in houses:
        m_list = users_by_house.get(h.id, [])

        # Xonadon a'zolarining harakatdagi qo'shinlari
        act_inf = sum(a.infantry or 0 for _, a in m_list)
        act_arc = sum(a.archers or 0 for _, a in m_list)
        act_cav = sum(a.cavalry or 0 for _, a in m_list)
        act_spm = sum(a.spearmen or 0 for _, a in m_list)
        act_spc = sum(a.special_troops or 0 for _, a in m_list)
        act_cat = sum(getattr(a, "catapults", 0) or 0 for _, a in m_list)
        act_st = sum(getattr(a, "siege_towers", 0) or 0 for _, a in m_list)
        active_troops = act_inf + act_arc + act_cav + act_spm + act_spc

        # Xonadon qal'alarining garnizon mudofaa kuchlari
        territories = h.territories or []
        gar_inf = sum(t.garrison_infantry or 0 for t in territories)
        gar_arc = sum(t.garrison_archers or 0 for t in territories)
        gar_cav = sum(t.garrison_cavalry or 0 for t in territories)
        gar_spm = sum(t.garrison_spearmen or 0 for t in territories)
        garrison_troops = gar_inf + gar_arc + gar_cav + gar_spm

        total_troops = active_troops + garrison_troops
        if total_troops <= 0:
            continue

        tot_inf = act_inf + gar_inf
        tot_arc = act_arc + gar_arc
        tot_cav = act_cav + gar_cav
        tot_spm = act_spm + gar_spm
        power = int(
            tot_inf * 1.0 +
            tot_arc * 1.2 +
            tot_cav * 2.5 +
            tot_spm * 1.5 +
            act_spc * 4.0 +
            act_cat * 25.0 +
            act_st * 20.0
        )

        # Xonadon Lordi yoki yetakchi sarkardasini aniqlash
        lord_user = None
        if h.lord_user_id:
            for u, _ in m_list:
                if u.telegram_id == h.lord_user_id:
                    lord_user = u
                    break
        if not lord_user and m_list:
            lord_user = max(m_list, key=lambda x: (x[0].prestige or 0, x[1].infantry or 0))[0]

        if not lord_user and users_armies:
            lord_user = users_armies[0][0]

        army_list.append({
            "house": h,
            "user": lord_user,
            "total_troops": total_troops,
            "active_troops": active_troops,
            "garrison_troops": garrison_troops,
            "castles_count": len(territories),
            "members_count": len(m_list),
            "power": power,
        })

    # Mustaqil sarkardalar (xonadonsiz o'yinchilar)
    for user, army in independent_users:
        inf = army.infantry or 0
        arc = army.archers or 0
        cav = army.cavalry or 0
        spm = army.spearmen or 0
        spc = army.special_troops or 0
        cat = getattr(army, "catapults", 0) or 0
        st = getattr(army, "siege_towers", 0) or 0
        tot = inf + arc + cav + spm + spc
        if tot <= 0:
            continue
        pwr = int(inf + arc * 1.2 + cav * 2.5 + spm * 1.5 + spc * 4.0 + cat * 25.0 + st * 20.0)
        army_list.append({
            "house": None,
            "user": user,
            "total_troops": tot,
            "active_troops": tot,
            "garrison_troops": 0,
            "castles_count": 0,
            "members_count": 1,
            "power": pwr,
        })

    army_list.sort(key=lambda x: (x["power"], x["total_troops"]), reverse=True)
    return army_list[:10]


async def get_top10_castles(session: AsyncSession) -> List[Dict[str, Any]]:
    """Zabt etilgan yoki boshqarilayotgan qal'alar soni, toifasi, darajasi va daromadiga asoslangan Castle Ranking (TOP 10)"""
    users_res = await session.execute(
        select(models.User)
        .where(models.User.is_banned == False)
        .options(selectinload(models.User.house), selectinload(models.User.characters))
    )
    users = users_res.scalars().all()

    terr_res = await session.execute(select(models.Territory))
    territories = terr_res.scalars().all()

    terrs_by_user = {}
    terrs_by_house = {}
    for t in territories:
        # Yagona egalik qoidasi: agar qal'a xonadonga biriktirilgan bo'lsa faqat o'sha xonadon egasiga sanaladi (dublikat yo'q)
        if t.owner_house_id:
            terrs_by_house.setdefault(t.owner_house_id, []).append(t)
        elif t.conquered_by_user_id:
            terrs_by_user.setdefault(t.conquered_by_user_id, []).append(t)

    user_castles = []

    for u in users:
        u_terrs = terrs_by_user.get(u.id, [])
        h_terrs = terrs_by_house.get(u.house_id, []) if u.house_id else []

        seen_ids = set()
        combined_terrs = []
        # Shaxsan o'zi zabt etgan qal'alar va xonadon qal'alari
        for t in (u_terrs + h_terrs):
            if t.id not in seen_ids:
                seen_ids.add(t.id)
                combined_terrs.append(t)

        if not combined_terrs:
            continue

        terr_metrics = []
        for t in combined_terrs:
            c_lvl = max(1, getattr(t, "castle_level", 1) or 1)
            c_tier = getattr(t, "castle_tier", 2) or 2
            tier_pts = {1: 1500, 2: 1000, 3: 600}.get(c_tier, 800)
            multiplier = 1.0 + (c_lvl - 1) * 0.25
            eff_gold = int((t.gold_income or 0) * multiplier)
            eff_food = int((t.food_income or 0) * multiplier)
            eff_iron = int((t.iron_income or 0) * multiplier)
            tot_income = eff_gold + eff_food + eff_iron
            c_def = getattr(t, "defense", 500) or 500

            # Umumiy Castle Ranking Score formulasi:
            # 1. Toifa (Tier): T1=1500, T2=1000, T3=600
            # 2. Qal'a darajasi (Level): level * 300
            # 3. Daromad (Income): jami soatlik daromad // 2
            # 4. Mudofaa (Defense): mudofaa // 2
            castle_score = tier_pts + (c_lvl * 300) + (tot_income // 2) + (c_def // 2)
            terr_metrics.append({
                "territory": t,
                "level": c_lvl,
                "tier": c_tier,
                "effective_gold": eff_gold,
                "total_income": tot_income,
                "defense": c_def,
                "score": castle_score,
            })

        terr_metrics.sort(key=lambda x: x["score"], reverse=True)
        top_metrics = terr_metrics[:MAX_HOUSE_CASTLES]

        total_count = len(top_metrics)
        total_levels = sum(m["level"] for m in top_metrics)
        total_gold_income = sum(m["effective_gold"] for m in top_metrics)
        total_all_income = sum(m["total_income"] for m in top_metrics)

        # Umumiy o'yinchi balli: barcha qal'alar balli + (soni * 500)
        total_score = sum(m["score"] for m in top_metrics) + (total_count * 500)
        best_m = top_metrics[0]
        best_t = best_m["territory"]

        user_castles.append({
            "user": u,
            "castles_count": total_count,
            "total_levels": total_levels,
            "total_gold_income": total_gold_income,
            "total_all_income": total_all_income,
            "score": total_score,
            "best_castle_name": best_t.name,
            "best_castle_tier": best_m["tier"],
            "best_castle_level": best_m["level"],
            "is_lord": (u.rank in ["king", "commander"]) or bool(u.house and u.house.lord_user_id == u.telegram_id),
        })

    user_castles.sort(key=lambda x: (x["score"], x["castles_count"], x["total_all_income"]), reverse=True)
    return user_castles[:10]


async def get_top10_dragons(session: AsyncSession) -> List[Dict[str, Any]]:
    """Afsonaviy Ajdarlar kuchi bo'yicha TOP 10"""
    result = await session.execute(
        select(models.Dragon, models.User)
        .join(models.User, models.Dragon.user_id == models.User.id)
        .where(models.User.is_banned == False)
        .options(selectinload(models.User.house), selectinload(models.User.characters))
        .order_by(desc(models.Dragon.power), desc(models.Dragon.level))
        .limit(10)
    )
    dragon_list = []
    for dragon, user in result.all():
        dragon_list.append({
            "dragon": dragon,
            "user": user,
            "power": dragon.power or 0,
            "level": dragon.level or 1,
            "stage": dragon.stage or "egg",
        })
    return dragon_list


async def get_season_champion_candidate(session: AsyncSession) -> Dict[str, Any]:
    """
    O'yin / Mavsum g'olibi (Temir Taxt Qiroli) nomzodini aniqlash:
    1-Qoida: King's Landing (Qirol Qarorgohi) qal'asini zabt etgan yoki egallagan Lord.
    2-Qoida: Agar King's Landing neytral/NPC bo'lsa, umumiy mavsumiy ochkosi eng yuqori bo'lgan Lord:
             Score = (prestige * 2) + (gold // 50) + (total_army // 5) + (castles * 500)
    """
    kl_res = await session.execute(
        select(models.Territory).where(models.Territory.code == "kings_landing")
    )
    kl_terr = kl_res.scalar_one_or_none()

    champion_user = None
    champion_house = None
    reason = "general_score"
    kings_landing_held = False

    if kl_terr:
        if kl_terr.conquered_by_user_id:
            c_u = await get_user_with_relations(session, kl_terr.conquered_by_user_id)
            if c_u and not c_u.is_banned:
                champion_user = c_u
                champion_house = await session.get(models.House, c_u.house_id) if c_u.house_id else None
                reason = "kings_landing_conqueror"
                kings_landing_held = True

        if not champion_user and kl_terr.owner_house_id:
            h = await session.get(models.House, kl_terr.owner_house_id)
            if h and not h.is_npc and h.lord_user_id:
                l_u = await get_user_with_relations(session, h.lord_user_id)
                if l_u and not l_u.is_banned:
                    champion_user = l_u
                    champion_house = h
                    reason = "kings_landing_house_lord"
                    kings_landing_held = True

    if not champion_user:
        users_res = await session.execute(
            select(models.User)
            .where(models.User.is_banned == False)
            .options(
                selectinload(models.User.house),
                selectinload(models.User.army),
                selectinload(models.User.characters)
            )
        )
        all_users = users_res.scalars().all()

        best_score = -1
        best_candidate = None
        for u in all_users:
            army_cnt = 0
            if u.army:
                army_cnt = (u.army.infantry or 0) + (u.army.archers or 0) + (u.army.cavalry or 0) + (u.army.spearmen or 0) + (u.army.special_troops or 0)

            t_cnt_res = await session.execute(
                select(func.count(models.Territory.id)).where(models.Territory.conquered_by_user_id == u.id)
            )
            c_cnt = t_cnt_res.scalar() or 0

            score = int((u.prestige or 0) * 2 + (u.gold or 0) // 50 + (army_cnt // 5) + (c_cnt * 500))
            if score > best_score:
                best_score = score
                best_candidate = (u, score)

        if best_candidate:
            champion_user = best_candidate[0]
            champion_house = champion_user.house
            reason = "highest_season_score"

    total_score = 0
    castles_count = 0
    total_army = 0
    if champion_user:
        if champion_user.army:
            total_army = (champion_user.army.infantry or 0) + (champion_user.army.archers or 0) + (champion_user.army.cavalry or 0) + (champion_user.army.spearmen or 0) + (champion_user.army.special_troops or 0)
        c_res = await session.execute(
            select(func.count(models.Territory.id)).where(models.Territory.conquered_by_user_id == champion_user.id)
        )
        castles_count = c_res.scalar() or 0
        total_score = int((champion_user.prestige or 0) * 2 + (champion_user.gold or 0) // 50 + (total_army // 5) + (castles_count * 500))

    return {
        "user": champion_user,
        "house": champion_house,
        "reason": reason,
        "kings_landing_held": kings_landing_held,
        "score": total_score,
        "castles_count": castles_count,
        "total_army": total_army,
    }


# ============================================================
# HOUSE GOVERNANCE & VOTING CRUD
# ============================================================

async def get_house_members_with_characters(session: AsyncSession, house_id: int) -> List[models.User]:
    """Xonadondagi barcha a'zolarni personajlari bilan olish"""
    result = await session.execute(
        select(models.User)
        .options(selectinload(models.User.characters))
        .where(models.User.house_id == house_id)
        .order_by(models.User.rank, desc(models.User.level))
    )
    return list(result.scalars().all())


async def set_user_rank(session: AsyncSession, user_id: int, new_rank: str) -> bool:
    """O'yinchining xonadondagi lavozimini o'zgartirish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False
    user.rank = new_rank
    await session.commit()
    return True


async def cast_house_vote(session: AsyncSession, house_id: int, voter_user_id: int, candidate_user_id: int) -> str:
    """Lord sayloviga ovoz berish yoki yangilash"""
    # Tekshiramiz: avval ovoz berganmi
    res = await session.execute(
        select(models.HouseVote).where(
            models.HouseVote.house_id == house_id,
            models.HouseVote.voter_user_id == voter_user_id,
        )
    )
    vote = res.scalar_one_or_none()
    if vote:
        vote.candidate_user_id = candidate_user_id
        vote.voted_at = datetime.utcnow()
    else:
        new_vote = models.HouseVote(
            house_id=house_id,
            voter_user_id=voter_user_id,
            candidate_user_id=candidate_user_id,
        )
        session.add(new_vote)
    await session.flush()

    # Ovozlar hisobi: agar kimdir 50% dan ortiq ovoz olsa, Lord bo'ladi
    total_members_res = await session.execute(
        select(func.count(models.User.id)).where(models.User.house_id == house_id)
    )
    total_members = total_members_res.scalar() or 1

    votes_for_cand_res = await session.execute(
        select(func.count(models.HouseVote.id)).where(
            models.HouseVote.house_id == house_id,
            models.HouseVote.candidate_user_id == candidate_user_id,
        )
    )
    votes_for_cand = votes_for_cand_res.scalar() or 0

    outcome = f"Ovozingiz qabul qilindi ({votes_for_cand}/{total_members} ovoz)."
    # Agar 50% dan ko'p ovoz to'plansa (yoki xonadonda 1-2 kishi bo'lsa)
    if votes_for_cand > (total_members / 2):
        house = await session.get(models.House, house_id)
        cand = await get_user_any(session, candidate_user_id)
        if house and cand:
            # Eski lordni knight darajasiga tushiramiz
            old_lord_res = await session.execute(
                select(models.User).where(models.User.house_id == house_id, models.User.rank == "king")
            )
            for old_lord in old_lord_res.scalars().all():
                old_lord.rank = "knight"

            cand.rank = "king"
            house.lord_user_id = cand.telegram_id
            house.lord_elected_at = datetime.utcnow()
            outcome = f"🎉 Tabriklaymiz! {cand.full_name} ko'pchilik ovoz bilan xonadon Lordi (King) deb e'lon qilindi!"

    await session.commit()
    return outcome


async def get_house_election_stats(session: AsyncSession, house_id: int, current_user_id: int) -> Dict[str, Any]:
    """Xonadon saylovi tafsilotlari va ovozlar statistikasi"""
    house = await session.get(models.House, house_id)
    members = await get_house_members_with_characters(session, house_id)
    total_members = len(members)
    needed_votes = (total_members // 2) + 1 if total_members > 2 else 1

    votes_res = await session.execute(
        select(models.HouseVote).where(models.HouseVote.house_id == house_id)
    )
    all_votes = votes_res.scalars().all()

    my_vote_cand_id = None
    vote_counts = {m.id: 0 for m in members}
    for v in all_votes:
        if v.voter_user_id == current_user_id:
            my_vote_cand_id = v.candidate_user_id
        if v.candidate_user_id in vote_counts:
            vote_counts[v.candidate_user_id] += 1

    candidates = []
    for m in members:
        char_name = m.characters[0].name if m.characters else m.full_name
        v_count = vote_counts.get(m.id, 0)
        pct = int((v_count / total_members) * 100) if total_members > 0 else 0
        is_lord = (house and house.lord_user_id == m.telegram_id) or m.rank == "king"
        candidates.append({
            "id": m.id,
            "telegram_id": m.telegram_id,
            "name": char_name,
            "full_name": m.full_name,
            "rank": m.rank,
            "level": m.level,
            "votes": v_count,
            "pct": pct,
            "is_lord": is_lord,
        })

    candidates.sort(key=lambda c: (c["votes"], c["level"]), reverse=True)

    current_lord = None
    if house and house.lord_user_id:
        current_lord = await get_user_by_telegram_id(session, house.lord_user_id)

    # 10 kunlik muddat hisobi
    remaining_days = 10
    if house and house.lord_user_id and house.lord_elected_at:
        elapsed = max(0, (datetime.utcnow() - house.lord_elected_at).total_seconds())
        remaining_days = max(0, int(10 - (elapsed // 86400)))
    elif not house or not house.lord_user_id:
        remaining_days = 0

    return {
        "house": house,
        "total_members": total_members,
        "needed_votes": needed_votes,
        "candidates": candidates,
        "my_vote_cand_id": my_vote_cand_id,
        "current_lord": current_lord,
        "remaining_days": remaining_days,
        "term_expired": (remaining_days == 0 and house and house.lord_user_id is not None),
    }


async def claim_vacant_house_lord(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Bo'sh xonadon Lordligini egallash"""
    user = await get_user_any(session, user_id)
    if not user or not user.house_id:
        return False, "Foydalanuvchi yoki xonadon topilmadi."

    house = await session.get(models.House, user.house_id)
    if not house:
        return False, "Xonadon topilmadi."

    if house.lord_user_id:
        existing_lord = await get_user_by_telegram_id(session, house.lord_user_id)
        if existing_lord and existing_lord.id != user.id:
            return False, f"❌ Xonadonning allaqachon Lordi mavjud: {existing_lord.full_name}. Saylovda ovoz to'plang!"

    house.lord_user_id = user.telegram_id
    house.lord_elected_at = datetime.utcnow()
    user.rank = "king"
    user.prestige += 25
    await session.commit()
    return True, f"👑 Qasamyod qabul qilindi! Siz {house.name} xonadoni Lordi (King) etib tayinlandingiz! (+25 Prestige)"


async def abdicate_house_lord(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Xonadon Lordi o'z xohishi bilan iste'foga chiqishi (voz kechishi)"""
    user = await get_user_any(session, user_id)
    if not user or not user.house_id:
        return False, "❌ Foydalanuvchi yoki xonadon topilmadi."

    house = await session.get(models.House, user.house_id)
    if not house:
        return False, "❌ Xonadon topilmadi."

    is_lord = (house.lord_user_id == user.telegram_id) or (user.rank == "king")
    if not is_lord:
        return False, "❌ Siz xonadon Lordi emassiz!"

    # 1. Lord unvonini oddiy a'zoga tushiramiz
    user.rank = "member"

    # 2. Xonadon Lordligini vakant qilamiz
    house.lord_user_id = None
    house.lord_elected_at = datetime.utcnow()

    # 3. Saylov ovozlarini tozalaymiz
    await session.execute(
        delete(models.HouseVote).where(models.HouseVote.house_id == house.id)
    )

    await session.commit()
    return True, f"👑 Siz muvaffaqiyatli {house.name} xonadoni Lordligidan voz kechdingiz. Lavozim endi vakant!"


async def transfer_troops_to_lord(
    session: AsyncSession,
    sender_user_id: int,
    lord_user_id: int,
    infantry: int = 0,
    archers: int = 0,
    cavalry: int = 0,
    spearmen: int = 0,
) -> Tuple[bool, str]:
    """A'zolarning xonadon Lordi armiyasiga safarbarlik doirasida askar jo'natishi"""
    sender = await get_user_any(session, sender_user_id)
    lord = await get_user_any(session, lord_user_id)
    if not sender or not lord:
        return False, "O'yinchi topilmadi."

    if sender.house_id != lord.house_id:
        return False, "Faqat o'z xonadoningiz Lordiga askar yuborishingiz mumkin!"

    sender_army_res = await session.execute(select(models.Army).where(models.Army.user_id == sender.id))
    sender_army = sender_army_res.scalar_one_or_none()
    lord_army_res = await session.execute(select(models.Army).where(models.Army.user_id == lord.id))
    lord_army = lord_army_res.scalar_one_or_none()

    if not sender_army or not lord_army:
        return False, "Armiya ma'lumotlari topilmadi."

    if (sender_army.infantry < infantry or sender_army.archers < archers or 
        sender_army.cavalry < cavalry or sender_army.spearmen < spearmen):
        return False, "Yetarli askar mavjud emas!"

    tot = infantry + archers + cavalry + spearmen
    if tot <= 0:
        return False, "Kamida bitta askar yuborishingiz kerak."

    sender_army.infantry -= infantry
    sender_army.archers -= archers
    sender_army.cavalry -= cavalry
    sender_army.spearmen -= spearmen

    lord_army.infantry += infantry
    lord_army.archers += archers
    lord_army.cavalry += cavalry
    lord_army.spearmen += spearmen

    prestige_gain = max(2, tot // 16)
    sender.prestige += prestige_gain
    await session.commit()
    return True, f"✅ Lord armiyasiga +{tot} askar safarbar qilindi! (+{prestige_gain} Prestige)"


async def admin_appoint_house_lord(session: AsyncSession, house_id: int, target_user_id: int) -> Tuple[bool, str]:
    """Admin tomonidan xonadonga Lord tayinlash"""
    house = await session.get(models.House, house_id)
    if not house:
        return False, "❌ Xonadon topilmadi."

    target_user = await get_user_any(session, target_user_id)
    if not target_user:
        return False, "❌ Foydalanuvchi topilmadi."

    # Agar xonadonning amaldagi boshqa Lordi bo'lsa, uni ritsarga tushiramiz
    if house.lord_user_id and house.lord_user_id != target_user.telegram_id:
        old_lord = await get_user_by_telegram_id(session, house.lord_user_id)
        if old_lord:
            if old_lord.rank == "king":
                old_lord.rank = "knight"
            old_hm_res = await session.execute(
                select(models.HouseMember).where(models.HouseMember.user_id == old_lord.id)
            )
            old_hm = old_hm_res.scalar_one_or_none()
            if old_hm:
                old_hm.rank = "knight"

    # Yangi lordni tayinlaymiz
    target_user.house_id = house.id
    target_user.rank = "king"
    target_user.prestige = (target_user.prestige or 0) + 150
    house.lord_user_id = target_user.telegram_id
    house.lord_elected_at = datetime.utcnow()

    # HouseMember va Character ni sinxron yangilash
    hm_res = await session.execute(
        select(models.HouseMember).where(models.HouseMember.user_id == target_user.id)
    )
    hm = hm_res.scalar_one_or_none()
    if hm:
        hm.house_id = house.id
        hm.rank = "king"
    else:
        hm = models.HouseMember(house_id=house.id, user_id=target_user.id, rank="king")
        session.add(hm)

    char_res = await session.execute(
        select(models.Character).where(models.Character.user_id == target_user.id)
    )
    char = char_res.scalar_one_or_none()
    if char:
        char.house_id = house.id

    await session.commit()
    name = target_user.full_name or target_user.username or f"User {target_user.id}"
    return True, f"👑 {name} muvaffaqiyatli {house.emoji} {house.name} xonadoni Lordi (King) etib tayinlandi!"


async def admin_transfer_user_house(session: AsyncSession, user_id: int, new_house_id: int) -> Tuple[bool, str]:
    """Admin tomonidan o'yinchini boshqa xonadonga ko'chirish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    new_house = await session.get(models.House, new_house_id)
    if not new_house:
        return False, "❌ Yangi xonadon topilmadi."

    curr_members = await get_house_members_count(session, new_house_id)
    if curr_members >= 1 and user.house_id != new_house_id:
        return False, f"❌ {new_house.name} xonadonida allaqachon Lord mavjud! Har bir xonadonga faqat 1 kishi biriktiriladi."

    # Agar eski xonadoni lordi bo'lsa, lordlikni bo'shatamiz
    if user.house_id:
        old_house = await session.get(models.House, user.house_id)
        if old_house and old_house.lord_user_id == user.telegram_id:
            old_house.lord_user_id = None

    user.house_id = new_house.id
    user.rank = "member"

    # HouseMember
    hm_res = await session.execute(
        select(models.HouseMember).where(models.HouseMember.user_id == user.id)
    )
    hm = hm_res.scalar_one_or_none()
    if hm:
        hm.house_id = new_house.id
        hm.rank = "member"
    else:
        hm = models.HouseMember(house_id=new_house.id, user_id=user.id, rank="member")
        session.add(hm)

    # Character
    char_res = await session.execute(
        select(models.Character).where(models.Character.user_id == user.id)
    )
    char = char_res.scalar_one_or_none()
    if char:
        char.house_id = new_house.id

    await session.commit()
    name = user.full_name or user.username or f"User {user.id}"
    return True, f"✅ {name} {new_house.emoji} {new_house.name} xonadoniga muvaffaqiyatli ko'chirildi!"


async def admin_remove_user_from_house(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Admin tomonidan o'yinchini xonadondan chiqarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    if not user.house_id:
        return False, "Foydalanuvchi allaqachon xonadonsiz."

    old_house = await session.get(models.House, user.house_id)
    if old_house and old_house.lord_user_id == user.telegram_id:
        old_house.lord_user_id = None

    user.house_id = None
    user.rank = "member"

    await session.execute(
        delete(models.HouseMember).where(models.HouseMember.user_id == user.id)
    )
    await session.commit()
    name = user.full_name or user.username or f"User {user.id}"
    return True, f"✅ {name} xonadondan chiqarildi!"


async def get_user_army(session: AsyncSession, user_id: int) -> models.Army:
    """Foydalanuvchi armiyasini olish yoki yangisini yaratish"""
    res = await session.execute(select(models.Army).where(models.Army.user_id == user_id))
    army = res.scalar_one_or_none()
    if not army:
        army = models.Army(user_id=user_id, infantry=0, archers=0, cavalry=0, spearmen=0, special_troops=0)
        session.add(army)
        await session.commit()
    return army


async def admin_set_user_army(
    session: AsyncSession,
    user_id: int,
    infantry: Optional[int] = None,
    archers: Optional[int] = None,
    cavalry: Optional[int] = None,
    spearmen: Optional[int] = None,
    special_troops: Optional[int] = None,
    add_mode: bool = False,
) -> Tuple[bool, str]:
    """Admin tomonidan o'yinchi armiyasini belgilash yoki qo'shish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    army_res = await session.execute(select(models.Army).where(models.Army.user_id == user.id))
    army = army_res.scalar_one_or_none()
    if not army:
        army = models.Army(user_id=user.id)
        session.add(army)

    if add_mode:
        if infantry is not None: army.infantry = max(0, (army.infantry or 0) + infantry)
        if archers is not None: army.archers = max(0, (army.archers or 0) + archers)
        if cavalry is not None: army.cavalry = max(0, (army.cavalry or 0) + cavalry)
        if spearmen is not None: army.spearmen = max(0, (army.spearmen or 0) + spearmen)
        if special_troops is not None: army.special_troops = max(0, (army.special_troops or 0) + special_troops)
    else:
        if infantry is not None: army.infantry = max(0, infantry)
        if archers is not None: army.archers = max(0, archers)
        if cavalry is not None: army.cavalry = max(0, cavalry)
        if spearmen is not None: army.spearmen = max(0, spearmen)
        if special_troops is not None: army.special_troops = max(0, special_troops)

    await session.commit()
    return True, f"⚔️ {user.full_name} armiyasi yangilandi: 🛡️{army.infantry} 🏹{army.archers} 🐎{army.cavalry} 🗡️{army.spearmen}"


async def admin_dismiss_house_lord(session: AsyncSession, house_id: int) -> Tuple[bool, str]:
    """Admin tomonidan xonadon Lordini lavozimidan ozod etish (Vakant qilish)"""
    house = await session.get(models.House, house_id)
    if not house:
        return False, "❌ Xonadon topilmadi."

    if not house.lord_user_id:
        return False, f"❌ {house.name} xonadonida allaqachon Lord yo'q (Vakant)."

    old_lord = await get_user_by_telegram_id(session, house.lord_user_id)
    if old_lord and old_lord.rank == "king":
        old_lord.rank = "knight"

    house.lord_user_id = None
    house.lord_elected_at = datetime.utcnow()
    await session.commit()
    return True, f"🚫 {house.emoji} {house.name} xonadonining Lord lavozimi bo'shatildi (Vakant)!"


async def admin_reset_house_election_votes(session: AsyncSession, house_id: int) -> Tuple[bool, str]:
    """Xonadon saylov ovozlarini tozalash"""
    house = await session.get(models.House, house_id)
    if not house:
        return False, "❌ Xonadon topilmadi."

    await session.execute(
        delete(models.HouseVote).where(models.HouseVote.house_id == house_id)
    )
    await session.commit()
    return True, f"🗳️ {house.emoji} {house.name} xonadoni saylov ovozlari muvaffaqiyatli tozalandi (0 ga tushirildi)!"


# ============================================================
# ALLIANCE CRUD (1 TA HARBIY VA 1 TA TO'Y ITTIFOQI)
# ============================================================

# NPC xonadonlar ID lari (barcha xonadonlar bilan ittifoq tuzishga ruxsat etiladi)
NPC_HOUSE_IDS = set()


async def get_active_alliances_for_house(session: AsyncSession, house_id: int) -> List[models.Alliance]:
    """Xonadonning barcha faol ittifoqlari"""
    res = await session.execute(
        select(models.Alliance).where(
            (models.Alliance.house_a_id == house_id) | (models.Alliance.house_b_id == house_id),
            models.Alliance.status == "active",
        )
    )
    return list(res.scalars().all())


async def get_pending_alliances_for_house(session: AsyncSession, house_id: int) -> List[models.Alliance]:
    """Xonadonga kelgan kutish holatidagi ittifoq takliflari (Kiruvchi)"""
    res = await session.execute(
        select(models.Alliance).where(
            models.Alliance.house_b_id == house_id,
            models.Alliance.status == "pending",
        ).order_by(desc(models.Alliance.created_at))
    )
    return list(res.scalars().all())


async def get_sent_pending_alliances_for_house(session: AsyncSession, house_id: int) -> List[models.Alliance]:
    """Xonadondan boshqa xonadonlarga yuborilgan kutilayotgan ittifoq takliflari (Chiquvchi)"""
    res = await session.execute(
        select(models.Alliance).where(
            models.Alliance.house_a_id == house_id,
            models.Alliance.status == "pending",
        ).order_by(desc(models.Alliance.created_at))
    )
    return list(res.scalars().all())


async def cancel_pending_alliance(session: AsyncSession, alliance_id: int, house_id: int) -> Tuple[bool, str]:
    """Yuborilgan kutilayotgan ittifoq taklifini bekor qilish"""
    alliance = await session.get(models.Alliance, alliance_id)
    if not alliance:
        return False, "Taklif topilmadi."
    if alliance.house_a_id != house_id:
        return False, "Siz faqat o'zingiz yuborgan taklifni bekor qila olasiz."
    if alliance.status != "pending":
        return False, "Ushbu taklif allaqachon qabul qilingan yoki bekor qilingan."

    alliance.status = "cancelled"
    await session.commit()
    return True, "Ittifoq taklifi muvaffaqiyatli bekor qilindi."


async def propose_alliance(
    session: AsyncSession,
    from_house_id: int,
    to_house_id: int,
    alliance_type: str = "military",
) -> Tuple[bool, str]:
    """Boshqa xonadonga ittifoq taklif qilish (1 ta Harbiy, 1 ta To'y ittifoqi)"""
    if from_house_id == to_house_id:
        return False, "O'z xonadoningizga ittifoq taklif qila olmaysiz!"

    to_house = await session.get(models.House, to_house_id)
    if not to_house:
        return False, "❌ Nishon xonadon topilmadi!"

    from_house = await session.get(models.House, from_house_id)
    if not from_house:
        return False, "Xonadon topilmadi."

    type_name_uz = "Harbiy Ittifoq" if alliance_type == "military" else "To'y Ittifoqi"

    # 1 ta harbiy va 1 ta to'y ittifoqi cheklovi (From house)
    from_existing = await session.execute(
        select(models.Alliance).where(
            ((models.Alliance.house_a_id == from_house_id) | (models.Alliance.house_b_id == from_house_id)),
            models.Alliance.type == alliance_type,
            models.Alliance.status == "active",
        )
    )
    if from_existing.scalars().first():
        return False, f"❌ Xonadoningizda allaqachon 1 ta faol {type_name_uz} mavjud! (Maksimal 1 ta ruxsat berilgan)"

    # To house uchun ham shu toifadagi faol ittifoqni tekshirish
    to_existing = await session.execute(
        select(models.Alliance).where(
            ((models.Alliance.house_a_id == to_house_id) | (models.Alliance.house_b_id == to_house_id)),
            models.Alliance.type == alliance_type,
            models.Alliance.status == "active",
        )
    )
    if to_existing.scalars().first():
        return False, f"❌ {to_house.name} xonadonida allaqachon 1 ta faol {type_name_uz} mavjud!"

    # Agar nishon xonadonda tirik lord bo'lmasa yoki NPC xonadon bo'lsa, ittifoq to'g'ridan-to'g'ri faollashadi
    is_auto_accept = bool(getattr(to_house, "is_npc", False) or not to_house.lord_user_id or to_house.id in NPC_HOUSE_IDS)

    # Ushbu ikki xonadon o'rtasidagi aynan shu toifadagi mavjud aloqani tekshirish
    res = await session.execute(
        select(models.Alliance).where(
            models.Alliance.type == alliance_type,
            (
                ((models.Alliance.house_a_id == from_house_id) & (models.Alliance.house_b_id == to_house_id)) |
                ((models.Alliance.house_a_id == to_house_id) & (models.Alliance.house_b_id == from_house_id))
            )
        ).order_by(desc(models.Alliance.created_at))
    )
    existing = res.scalars().first()
    if existing:
        if existing.status == "active":
            return False, f"Ushbu xonadon bilan allaqachon faol {type_name_uz} mavjud!"
        elif existing.status == "pending" and not is_auto_accept:
            if existing.house_a_id == from_house_id:
                return False, f"Ushbu xonadonga allaqachon {type_name_uz} taklifi yuborilgan, javob kutilmoqda."
            else:
                return False, f"{to_house.name} xonadoni allaqachon sizga {type_name_uz} taklif qilgan! Uni qabul qilishingiz mumkin."
        else:
            existing.status = "active" if is_auto_accept else "pending"
            existing.house_a_id = from_house_id
            existing.house_b_id = to_house_id
            existing.created_at = datetime.utcnow()
            await session.commit()
            if is_auto_accept:
                return True, f"🤝 {to_house.name} xonadoni bilan {type_name_uz} muvaffaqiyatli rasmiylashtirildi!"
            return True, f"🤝 {to_house.name} xonadoniga {type_name_uz} taklifi muvaffaqiyatli yuborildi!"

    new_alliance = models.Alliance(
        house_a_id=from_house_id,
        house_b_id=to_house_id,
        type=alliance_type,
        status="active" if is_auto_accept else "pending",
    )
    session.add(new_alliance)
    await session.commit()
    if is_auto_accept:
        return True, f"🤝 {to_house.name} xonadoni bilan {type_name_uz} muvaffaqiyatli rasmiylashtirildi!"
    return True, f"🤝 {to_house.name} xonadoniga {type_name_uz} taklifi muvaffaqiyatli yuborildi!"


async def respond_to_alliance(
    session: AsyncSession,
    alliance_id: int,
    accept: bool
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Ittifoq taklifini qabul qilish yoki rad etish"""
    alliance = await session.get(models.Alliance, alliance_id)
    if not alliance:
        return False, "Taklif topilmadi.", None

    sender_house = await session.get(models.House, alliance.house_a_id)
    receiver_house = await session.get(models.House, alliance.house_b_id)
    type_name_uz = "Harbiy Ittifoq" if alliance.type == "military" else "To'y Ittifoqi"

    info = {
        "sender_house_id": alliance.house_a_id,
        "sender_house_name": sender_house.name if sender_house else "Xonadon",
        "sender_house_emoji": sender_house.emoji if sender_house else "🏰",
        "sender_lord_id": sender_house.lord_user_id if sender_house else None,
        "receiver_house_id": alliance.house_b_id,
        "receiver_house_name": receiver_house.name if receiver_house else "Xonadon",
        "receiver_house_emoji": receiver_house.emoji if receiver_house else "🏰",
        "type_name": type_name_uz,
        "accepted": accept,
    }

    if not accept:
        alliance.status = "rejected"
        await session.commit()
        return True, "Ittifoq taklifi rad etildi.", info

    # Qabul qilishda ham 1 ta harbiy / 1 ta to'y limiti buzilmaganini tekshirish
    for h_id in [alliance.house_a_id, alliance.house_b_id]:
        active_check = await session.execute(
            select(models.Alliance).where(
                ((models.Alliance.house_a_id == h_id) | (models.Alliance.house_b_id == h_id)),
                models.Alliance.type == alliance.type,
                models.Alliance.status == "active",
                models.Alliance.id != alliance.id,
            )
        )
        if active_check.scalars().first():
            h_obj = await session.get(models.House, h_id)
            h_name = h_obj.name if h_obj else "Xonadon"
            return False, f"❌ {h_name} allaqachon boshqa xonadon bilan {type_name_uz} tuzgan!", None

    alliance.status = "active"
    await session.commit()
    return True, f"🎉 {type_name_uz} rasman kuchga kirdi!", info


async def get_houses_for_alliance_picker(
    session: AsyncSession,
    my_house_id: int,
    offset: int = 0,
    limit: int = 8
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Ittifoq taklif qilish uchun xonadonlar ro'yxati:
    O'yinchilari bor xonadonlar doimo yuqorida (birinchi bo'lib) chiqadi.
    """
    res = await session.execute(
        select(
            models.House,
            func.count(models.User.id).label("player_count")
        )
        .outerjoin(models.User, models.User.house_id == models.House.id)
        .where(
            models.House.id != my_house_id,
        )
        .group_by(models.House.id)
        .order_by(
            desc(func.count(models.User.id)),
            models.House.region,
            models.House.name,
        )
    )
    all_rows = res.all()
    total_count = len(all_rows)
    page_rows = all_rows[offset:offset + limit]

    pending_sent = await get_sent_pending_alliances_for_house(session, my_house_id)
    pending_sent_map = {p.house_b_id: p.type for p in pending_sent}

    active_allies = await get_active_alliances_for_house(session, my_house_id)
    active_map = {}
    for a in active_allies:
        other_id = a.house_b_id if a.house_a_id == my_house_id else a.house_a_id
        active_map.setdefault(other_id, []).append(a.type)

    result = []
    for h, p_cnt in page_rows:
        result.append({
            "id": h.id,
            "name": h.name,
            "emoji": h.emoji,
            "region": h.region,
            "player_count": p_cnt or 0,
            "has_lord": bool(h.lord_user_id),
            "pending_sent_type": pending_sent_map.get(h.id),
            "active_types": active_map.get(h.id, []),
        })

    return result, total_count


async def break_alliance(
    session: AsyncSession,
    alliance_id: int,
    broken_by_house_id: int
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Ittifoqni bir tomonlama uzish va qasamyod buzilgani uchun -10% jarima qo'llash"""
    alliance = await session.get(models.Alliance, alliance_id)
    if not alliance or alliance.status != "active":
        return False, "❌ Faol ittifoq topilmadi.", None

    if broken_by_house_id not in [alliance.house_a_id, alliance.house_b_id]:
        return False, "❌ Sizning xonadoningiz ushbu ittifoq a'zosi emas.", None

    other_house_id = alliance.house_b_id if broken_by_house_id == alliance.house_a_id else alliance.house_a_id

    breaker_house = await session.get(models.House, broken_by_house_id)
    other_house = await session.get(models.House, other_house_id)
    if not breaker_house or not other_house:
        return False, "❌ Xonadon ma'lumotlari topilmadi.", None

    # Ittifoq statusini 'broken' ga o'tkazamiz
    alliance.status = "broken"

    # 1. Xonadon nufuzi (Prestige) dan -10%
    house_old_prestige = breaker_house.prestige or 0
    house_loss = int(house_old_prestige * 0.10)
    breaker_house.prestige = max(0, house_old_prestige - house_loss)

    # 2. Xonadondagi barcha lordlarning XP va Prestige ballaridan -10%
    members_res = await session.execute(
        select(models.User).where(models.User.house_id == broken_by_house_id)
    )
    members = members_res.scalars().all()
    for m in members:
        if m.prestige:
            m.prestige = max(0, int(m.prestige * 0.90))
        if m.xp:
            m.xp = max(0, int(m.xp * 0.90))

    await session.commit()

    type_name_uz = "Harbiy Ittifoq" if alliance.type == "military" else "To'y Ittifoqi"
    info = {
        "alliance_type": alliance.type,
        "type_name": type_name_uz,
        "breaker_house": breaker_house,
        "other_house": other_house,
        "other_lord_id": other_house.lord_user_id,
        "prestige_lost": house_loss,
        "members_affected": len(members),
    }
    return True, f"💔 {other_house.name} bilan tuzilgan {type_name_uz} bekor qilindi!\nQasamyod buzilgani sababli xonadoningiz va barcha a'zolardan -10% XP hamda -10% Prestige chegirildi.", info


async def send_castle_reinforcements(
    session: AsyncSession,
    user_id: int,
    target_territory_id: int,
    infantry: int,
    archers: int,
    cavalry: int,
    spearmen: int,
) -> Tuple[bool, str]:
    """Ittifoqchi qal'aga mudofaa uchun qo'shin (garnizon) yordami yuborish"""
    user = await get_user_any(session, user_id)
    terr_res = await session.execute(
        select(models.Territory).where(models.Territory.id == target_territory_id).with_for_update()
    )
    territory = terr_res.scalar_one_or_none()
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi."

    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id).with_for_update()
    )
    army = army_res.scalar_one_or_none()
    if not army:
        return False, "Armiya topilmadi."

    if (army.infantry < infantry or army.archers < archers or 
        army.cavalry < cavalry or army.spearmen < spearmen):
        return False, "Yetarli askar mavjud emas!"

    total_sent = infantry + archers + cavalry + spearmen
    if total_sent <= 0:
        return False, "Kamida bitta askar yuborishingiz kerak."

    # Askarlarni shaxsiy armiyadan ayirish
    army.infantry -= infantry
    army.archers -= archers
    army.cavalry -= cavalry
    army.spearmen -= spearmen

    # Qal'a mudofaasini to'g'ridan-to'g'ri kuchaytirish
    territory.garrison_infantry += infantry
    territory.garrison_archers += archers
    territory.garrison_cavalry += cavalry
    territory.garrison_spearmen += spearmen

    # Garnizonga askar yuborilganda prestige berilmaydi
    await session.commit()
    return True, f"✅ Qal'a mudofaasiga +{total_sent} askar safarbar qilindi!"


async def send_castle_reinforcements_proportional(
    session: AsyncSession,
    user_id: int,
    target_territory_id: int,
    count: Optional[int] = None,
    send_all: bool = False,
) -> Tuple[bool, str, Dict[str, int]]:
    """O'yinchi armiyasidan mutanosib ravishda qal'a garnizoniga askar joylashtirish"""
    user = await get_user_any(session, user_id)
    terr_res = await session.execute(
        select(models.Territory).where(models.Territory.id == target_territory_id).with_for_update()
    )
    territory = terr_res.scalar_one_or_none()
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi.", {}

    if not user.house_id:
        return False, "❌ Qal'ani himoya qilish uchun avval biror xonadonga a'zo bo'ling!", {}

    is_own = (territory.owner_house_id == user.house_id) or (territory.owner_house_id is None)
    is_ally = False
    if not is_own and territory.owner_house_id:
        al_res = await session.execute(
            select(models.Alliance).where(
                models.Alliance.status == "active",
                ((models.Alliance.house_a_id == user.house_id) & (models.Alliance.house_b_id == territory.owner_house_id)) |
                ((models.Alliance.house_a_id == territory.owner_house_id) & (models.Alliance.house_b_id == user.house_id))
            )
        )
        is_ally = al_res.scalar_one_or_none() is not None

    if not is_own and not is_ally and territory.owner_house_id is not None:
        return False, "❌ Siz faqat o'z xonadoningiz yoki rasmiy ittifoqchingiz qal'asiga mudofaa askarlarini joylashtira olasiz!", {}

    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id).with_for_update()
    )
    army = army_res.scalar_one_or_none()
    if not army:
        return False, "Armiya topilmadi.", {}

    u_inf = army.infantry or 0
    u_arc = army.archers or 0
    u_cav = army.cavalry or 0
    u_sp = army.spearmen or 0
    total_army = u_inf + u_arc + u_cav + u_sp

    if total_army <= 0:
        return False, "❌ Sizda qal'aga joylashtirish uchun askar yo'q!", {}

    if send_all or (count is not None and count >= total_army):
        s_inf, s_arc, s_cav, s_sp = u_inf, u_arc, u_cav, u_sp
    else:
        req_count = count if (count is not None and count > 0) else 1
        req_count = min(req_count, total_army)
        ratio = req_count / float(total_army)

        s_inf = min(u_inf, int(u_inf * ratio))
        s_arc = min(u_arc, int(u_arc * ratio))
        s_cav = min(u_cav, int(u_cav * ratio))
        s_sp = min(u_sp, int(u_sp * ratio))

        rem = req_count - (s_inf + s_arc + s_cav + s_sp)
        for _ in range(rem):
            if (u_inf - s_inf) > 0:
                s_inf += 1
            elif (u_arc - s_arc) > 0:
                s_arc += 1
            elif (u_cav - s_cav) > 0:
                s_cav += 1
            elif (u_sp - s_sp) > 0:
                s_sp += 1

    tot_s = s_inf + s_arc + s_cav + s_sp
    if tot_s <= 0:
        return False, "Yuboriladigan askarlar soni 0 ga teng.", {}

    army.infantry = max(0, (army.infantry or 0) - s_inf)
    army.archers = max(0, (army.archers or 0) - s_arc)
    army.cavalry = max(0, (army.cavalry or 0) - s_cav)
    army.spearmen = max(0, (army.spearmen or 0) - s_sp)

    territory.garrison_infantry = (territory.garrison_infantry or 0) + s_inf
    territory.garrison_archers = (territory.garrison_archers or 0) + s_arc
    territory.garrison_cavalry = (territory.garrison_cavalry or 0) + s_cav
    territory.garrison_spearmen = (territory.garrison_spearmen or 0) + s_sp

    # Garnizonga askar joylashtirilganda prestige berilmaydi
    await session.commit()
    sent_dict = {
        "infantry": s_inf,
        "archers": s_arc,
        "cavalry": s_cav,
        "spearmen": s_sp,
        "total": tot_s,
    }
    return True, f"✅ Qal'a mudofaasiga +{tot_s:,} askar joylashtirildi!", sent_dict


async def withdraw_castle_reinforcements(
    session: AsyncSession,
    user_id: int,
    territory_id: int,
    count: Optional[int] = None,
    withdraw_all: bool = False,
) -> Tuple[bool, str, Dict[str, int]]:
    """Qal'a garnizonidan askarlarni mutanosib ravishda o'yinchining shaxsiy armiyasiga qaytarib olish"""
    user = await get_user_any(session, user_id)
    terr_res = await session.execute(
        select(models.Territory).where(models.Territory.id == territory_id).with_for_update()
    )
    territory = terr_res.scalar_one_or_none()
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi.", {}

    can_withdraw = False
    house = await session.get(models.House, user.house_id) if user.house_id else None
    is_lord = house and (house.lord_user_id == user.telegram_id or house.lord_user_id == user.id or user.rank == "king")
    if is_lord and territory.owner_house_id == user.house_id:
        can_withdraw = True
    elif territory.conquered_by_user_id == user.id:
        can_withdraw = True
    elif house and house.lord_user_id is None and territory.owner_house_id == user.house_id:
        # Agar xonadonda hali Lord saylanmagan bo'lsa
        can_withdraw = True

    if not can_withdraw:
        return False, "❌ Qal'a garnizonidan askarlarni qaytarib olish huquqi faqat Xonadon Lordiga yoki qal'ani shaxsan zabt etgan sarkardaga berilgan!", {}

    army_res = await session.execute(
        select(models.Army).where(models.Army.user_id == user.id).with_for_update()
    )
    army = army_res.scalar_one_or_none()
    if not army:
        army = models.Army(
            user_id=user.id,
            infantry=0,
            archers=0,
            cavalry=0,
            spearmen=0,
            special_troops=0
        )
        session.add(army)
        await session.flush()

    g_inf = territory.garrison_infantry or 0
    g_arc = territory.garrison_archers or 0
    g_cav = territory.garrison_cavalry or 0
    g_sp = territory.garrison_spearmen or 0
    tot_g = g_inf + g_arc + g_cav + g_sp

    if tot_g <= 0:
        return False, "❌ Qal'a garnizonida qaytarib olish uchun askarlar mavjud emas!", {}

    if withdraw_all or (count is not None and count >= tot_g):
        w_inf, w_arc, w_cav, w_sp = g_inf, g_arc, g_cav, g_sp
    else:
        req_count = count if (count is not None and count > 0) else 1
        req_count = min(req_count, tot_g)
        ratio = req_count / float(tot_g)

        w_inf = min(g_inf, int(g_inf * ratio))
        w_arc = min(g_arc, int(g_arc * ratio))
        w_cav = min(g_cav, int(g_cav * ratio))
        w_sp = min(g_sp, int(g_sp * ratio))

        rem = req_count - (w_inf + w_arc + w_cav + w_sp)
        for _ in range(rem):
            if (g_inf - w_inf) > 0:
                w_inf += 1
            elif (g_arc - w_arc) > 0:
                w_arc += 1
            elif (g_cav - w_cav) > 0:
                w_cav += 1
            elif (g_sp - w_sp) > 0:
                w_sp += 1

    tot_w = w_inf + w_arc + w_cav + w_sp
    if tot_w <= 0:
        return False, "Qaytarib olinadigan askar miqdori 0 ga teng.", {}

    territory.garrison_infantry = max(0, (territory.garrison_infantry or 0) - w_inf)
    territory.garrison_archers = max(0, (territory.garrison_archers or 0) - w_arc)
    territory.garrison_cavalry = max(0, (territory.garrison_cavalry or 0) - w_cav)
    territory.garrison_spearmen = max(0, (territory.garrison_spearmen or 0) - w_sp)

    army.infantry = (army.infantry or 0) + w_inf
    army.archers = (army.archers or 0) + w_arc
    army.cavalry = (army.cavalry or 0) + w_cav
    army.spearmen = (army.spearmen or 0) + w_sp

    await session.commit()
    withdrawn_dict = {
        "infantry": w_inf,
        "archers": w_arc,
        "cavalry": w_cav,
        "spearmen": w_sp,
        "total": tot_w,
    }
    return True, f"✅ Qal'adan +{tot_w:,} askar shaxsiy armiyangizga qaytarildi!", withdrawn_dict


async def station_dragon_in_castle(session: AsyncSession, user_id: int, territory_id: int, dragon_id: Optional[int] = None) -> Tuple[bool, str]:
    """Ajdarni qal'a mudofaasiga joylashtirish"""
    user = await get_user_any(session, user_id)
    territory = await session.get(models.Territory, territory_id)
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi."

    if not user.house_id or territory.owner_house_id != user.house_id:
        active_alliances = await get_active_alliances_for_house(session, user.house_id) if user.house_id else []
        is_ally = any(
            (a.house_a_id == territory.owner_house_id or a.house_b_id == territory.owner_house_id)
            for a in active_alliances
        )
        if not is_ally:
            return False, "❌ Faqat o'z xonadoningiz yoki rasmiy ittifoqchingiz qal'asiga ajdar joylashtira olasiz!"

    # Ajdarni aniqlash
    if dragon_id:
        dragon = await session.get(models.Dragon, dragon_id)
        if not dragon or dragon.user_id != user.id:
            return False, "❌ Ushbu ajdar sizga tegishli emas!"
    else:
        available = await get_user_available_dragons(session, user.id)
        if not available:
            all_dragons = await get_user_dragons(session, user.id)
            if not all_dragons:
                return False, "❌ Sizda ajdar yo'q! Avval /dragons bo'limidan ajdar xarid qiling."
            combat = [d for d in all_dragons if d.stage in ["baby", "adult"]]
            if not combat:
                return False, "❌ Sizdagi ajdar hali tuxum holatida! Avval tuxumni ochiring (/dragons)."
            if any(d.hunger < 20 for d in combat):
                return False, "❌ Ajdaringiz juda och (to'qlik < 20%)! Avval uni boqing (/dragons)."
            return False, "❌ Barcha jangovar ajdarlaringiz band (qal'alarda yoki yurishda)!"
        dragon = max(available, key=lambda d: d.power)

    if dragon.stage not in ["baby", "adult"]:
        return False, "❌ Ajdar hali tuxum holatida! Qal'ani himoya qilish uchun avval uni ochiring."

    if dragon.hunger < 20:
        return False, f"❌ {dragon.name} juda och (to'qlik: {dragon.hunger}%)! Mudofaa uchun to'qlik kamida 20% bo'lishi kerak."

    cur_status = await get_dragon_deployment_status(session, dragon.id)
    if cur_status["type"] == "stationed":
        t_name = cur_status.get("territory_name", "boshqa qal'a")
        return False, f"⚠️ {dragon.name} allaqachon **{t_name}** qal'asi mudofaasida xizmat qilmoqda! Avval uni u yerdan qaytaring."
    elif cur_status["type"] == "marching":
        return False, f"⚠️ {dragon.name} hozirda dushmanga qarshi harbiy yurishda/jangda qatnashmoqda!"

    reinf_data = {}
    if territory.reinforcements_json:
        try:
            reinf_data = json.loads(territory.reinforcements_json)
        except Exception:
            reinf_data = {}

    stationed_list = reinf_data.get("stationed_dragons", [])
    if not stationed_list and "stationed_dragon" in reinf_data and isinstance(reinf_data["stationed_dragon"], dict):
        stationed_list.append(reinf_data["stationed_dragon"])

    if any(st.get("dragon_id") == dragon.id for st in stationed_list):
        return False, f"⚠️ {dragon.name} allaqachon ushbu qal'a osmonida qo'riqchilik qilmoqda!"

    char_res = await session.execute(select(models.Character.name).where(models.Character.user_id == user.id).limit(1))
    char_name = char_res.scalar_one_or_none() or user.full_name

    new_st = {
        "user_id": user.id,
        "user_name": char_name,
        "dragon_id": dragon.id,
        "dragon_name": dragon.name,
        "power": dragon.power,
        "stationed_at": datetime.utcnow().isoformat(),
    }
    stationed_list.append(new_st)
    reinf_data["stationed_dragons"] = stationed_list

    best_dr = max(stationed_list, key=lambda d: d.get("power", 0))
    reinf_data["stationed_dragon"] = best_dr

    territory.reinforcements_json = json.dumps(reinf_data)
    await session.commit()
    return True, f"🐉🔥 Ulug'vor {dragon.name} (Kuch: {dragon.power}⚡) {territory.name} qal'asi mudofaasiga muvaffaqiyatli joylashtirildi!"


async def recall_dragon_from_castle(session: AsyncSession, user_id: int, territory_id: int, dragon_id: Optional[int] = None) -> Tuple[bool, str]:
    """Ajdarni qal'a mudofaasidan o'z uyasiga qaytarish (aniq ajdar yoki foydalanuvchi ajdari)"""
    user = await get_user_any(session, user_id)
    territory = await session.get(models.Territory, territory_id)
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi."

    if not territory.reinforcements_json:
        return False, "Qal'ada joylashtirilgan ajdar yo'q."

    try:
        reinf_data = json.loads(territory.reinforcements_json)
    except Exception:
        reinf_data = {}

    stationed_list = reinf_data.get("stationed_dragons", [])
    if not stationed_list and "stationed_dragon" in reinf_data and isinstance(reinf_data["stationed_dragon"], dict):
        stationed_list.append(reinf_data["stationed_dragon"])

    if not stationed_list:
        return False, "Qal'ada joylashtirilgan ajdar topilmadi."

    house = await session.get(models.House, user.house_id) if user.house_id else None
    is_lord = house and (house.lord_user_id == user.telegram_id or user.rank == "king")

    target_idx = None
    target_st = None
    for i, st in enumerate(stationed_list):
        if dragon_id and st.get("dragon_id") == dragon_id:
            if st.get("user_id") == user.id or is_lord:
                target_idx = i
                target_st = st
                break
        elif not dragon_id and st.get("user_id") == user.id:
            target_idx = i
            target_st = st
            break

    if target_idx is None:
        if is_lord and stationed_list:
            target_idx = 0
            target_st = stationed_list[0]
        else:
            return False, "❌ Ushbu qal'ada sizga tegishli ajdar topilmadi!"

    dragon_name = target_st.get("dragon_name", "Ajdar")
    stationed_list.pop(target_idx)
    reinf_data["stationed_dragons"] = stationed_list

    if stationed_list:
        best_dr = max(stationed_list, key=lambda d: d.get("power", 0))
        reinf_data["stationed_dragon"] = best_dr
    else:
        if "stationed_dragon" in reinf_data:
            del reinf_data["stationed_dragon"]

    territory.reinforcements_json = json.dumps(reinf_data)
    await session.commit()
    return True, f"🐉 {dragon_name} qal'a mudofaasidan o'z uyasiga eson-omon qaytarildi."


def get_stationed_dragon_info(territory: models.Territory) -> Optional[Dict[str, Any]]:
    """Qal'ada joylashtirilgan asosiy/eng kuchli ajdar haqida ma'lumot"""
    if not territory or not territory.reinforcements_json:
        return None
    try:
        data = json.loads(territory.reinforcements_json)
        return data.get("stationed_dragon")
    except Exception:
        return None


def get_stationed_dragons_list(territory: models.Territory) -> List[Dict[str, Any]]:
    """Qal'ada joylashtirilgan barcha ajdarlar ro'yxati"""
    if not territory or not territory.reinforcements_json:
        return []
    try:
        data = json.loads(territory.reinforcements_json)
        s_list = data.get("stationed_dragons", [])
        if not s_list and "stationed_dragon" in data and isinstance(data["stationed_dragon"], dict):
            s_list = [data["stationed_dragon"]]
        return s_list
    except Exception:
        return []


async def get_dragon_deployment_status(session: AsyncSession, dragon_id: int) -> Dict[str, Any]:
    """Ajdarning joriy joylashuvini aniqlash:
    - type: 'stationed' (qal'ada mudofaada), territory_id, territory_name
    - type: 'marching' (harbiy yurishda), march_id, target_name
    - type: 'resting' (uyada, erkin)
    """
    march_res = await session.execute(
        select(models.BattleMarch).where(
            models.BattleMarch.dragon_id == dragon_id,
            models.BattleMarch.status == "marching",
        ).limit(1)
    )
    march = march_res.scalar_one_or_none()
    if march:
        target_t = await session.get(models.Territory, march.target_territory_id)
        t_name = target_t.name if target_t else "Dushman qal'asi"
        return {"type": "marching", "march_id": march.id, "target_name": t_name}

    terr_res = await session.execute(select(models.Territory))
    for terr in terr_res.scalars().all():
        if terr.reinforcements_json:
            try:
                data = json.loads(terr.reinforcements_json)
                st_list = data.get("stationed_dragons", [])
                for st in st_list:
                    if st.get("dragon_id") == dragon_id:
                        return {"type": "stationed", "territory_id": terr.id, "territory_name": terr.name}
                single_st = data.get("stationed_dragon")
                if single_st and single_st.get("dragon_id") == dragon_id:
                    return {"type": "stationed", "territory_id": terr.id, "territory_name": terr.name}
            except Exception:
                pass

    return {"type": "resting"}


async def get_user_available_dragons(session: AsyncSession, user_id: int) -> List[models.Dragon]:
    """Faqat uyada bo'sh turgan, jangovar va to'qligi yetarli ajdarlar ro'yxati"""
    dragons = await get_user_dragons(session, user_id)
    available = []
    for d in dragons:
        if d.stage in ["baby", "adult"] and d.hunger >= 20:
            st = await get_dragon_deployment_status(session, d.id)
            if st["type"] == "resting":
                available.append(d)
    return available


# ============================================================
# HOUSE TREASURY & CONTRIBUTIONS CRUD
# ============================================================

async def donate_to_house_treasury(
    session: AsyncSession,
    user_id: int,
    gold: int = 0,
    food: int = 0,
    iron: int = 0,
) -> Tuple[bool, str]:
    """Xonadon umumiy g'aznasiga shaxsiy resurslarni ehson qilish"""
    user = await get_user_any(session, user_id)
    if not user or not user.house_id:
        return False, "Siz hali xonadonga a'zo emassiz."

    if gold < 0 or food < 0 or iron < 0:
        return False, "❌ Ehson miqdori manfiy bo'lishi mumkin emas!"

    if gold + food + iron <= 0:
        return False, "❌ Ehson qilish uchun kamida bitta resurs miqdorini kiriting!"

    if user.gold < gold or user.food < food or user.iron < iron:
        return False, "Xazinaga topshirish uchun resurslaringiz yetarli emas!"

    house = await session.get(models.House, user.house_id)
    if not house:
        return False, "Xonadon topilmadi."

    # Foydalanuvchidan yechish
    user.gold -= gold
    user.food -= food
    user.iron -= iron

    # Xonadon xazinasiga qo'shish
    house.gold += gold
    house.food += food
    house.iron += iron

    # HouseMember dagi hissani yangilash (Eng saxiy a'zolar reytingi uchun)
    hm_res = await session.execute(
        select(models.HouseMember).where(
            models.HouseMember.user_id == user.id,
            models.HouseMember.house_id == house.id,
        )
    )
    hm = hm_res.scalar_one_or_none()
    if hm:
        hm.contribution_gold += gold
        hm.contribution_food += food
        hm.contribution_iron += iron

    await session.commit()
    parts_desc = []
    if gold > 0:
        parts_desc.append(f"{gold:,}🪙")
    if food > 0:
        parts_desc.append(f"{food:,}🌾")
    if iron > 0:
        parts_desc.append(f"{iron:,}⛓️")
    don_str = " + ".join(parts_desc) if parts_desc else "resurslar"
    return True, f"✅ Xonadon g'aznasiga ehson qabul qilindi ({don_str})!"


async def get_top_house_contributors(session: AsyncSession, house_id: int, limit: int = 5) -> List[Tuple[str, str, int]]:
    """Xonadonning eng saxiy homiylari ro'yxati"""
    res = await session.execute(
        select(
            models.User.full_name,
            models.User.rank,
            (models.HouseMember.contribution_gold + models.HouseMember.contribution_iron).label("total_contrib")
        )
        .join(models.HouseMember, models.HouseMember.user_id == models.User.id)
        .where(models.HouseMember.house_id == house_id)
        .order_by(desc("total_contrib"))
        .limit(limit)
    )
    return list(res.all())


async def withdraw_house_treasury(
    session: AsyncSession,
    house_id: int,
    user_id: int,
    gold: int = 0,
    food: int = 0,
    iron: int = 0,
) -> Tuple[bool, str]:
    """Lord xonadon umumiy g'aznasidan shaxsiy hisobiga mablag' yechib olishi"""
    user = await get_user_any(session, user_id)
    house = await session.get(models.House, house_id)
    if not user or not house:
        return False, "Foydalanuvchi yoki xonadon topilmadi."

    # 1. Hukmdorlik huquqini tekshirish:
    # Lord (lord_user_id == telegram_id yoki user.id), King yoki Commander unvoni,
    # yoki agar xonadonda hali Lord tayinlanmagan bo'lsa (lord_user_id is None) - har bir xonadon a'zosi regent sifatida
    is_lord = (
        (house.lord_user_id and (house.lord_user_id == user.telegram_id or house.lord_user_id == user.id))
        or (getattr(user, "rank", "") in ["king", "commander"])
        or (house.lord_user_id is None and user.house_id == house.id)
    )

    if not is_lord:
        # Oddiy a'zo uchun ruxsat: o'zining hissasi + kunlik xonadon ulushi (2,500 oltin, 5,000 oziq, 2,500 temir)
        hm_res = await session.execute(
            select(models.HouseMember).where(
                models.HouseMember.user_id == user.id,
                models.HouseMember.house_id == house.id
            )
        )
        hm = hm_res.scalar_one_or_none()
        c_gold = (hm.contribution_gold if hm else 0) + 2500
        c_food = (hm.contribution_food if hm else 0) + 5000
        c_iron = (hm.contribution_iron if hm else 0) + 2500

        if gold > c_gold:
            return False, f"❌ Siz oddiy a'zo sifatida ko'pi bilan o'z hissangiz va kunlik ulushingiz ({c_gold:,}🪙) miqdorida yecha olasiz! Undan ortig'ini faqat Xonadon Lordi tasarruf eta oladi."
        if food > c_food:
            return False, f"❌ Siz oddiy a'zo sifatida ko'pi bilan o'z hissangiz va kunlik ulushingiz ({c_food:,}🌾) miqdorida yecha olasiz! Undan ortig'ini faqat Xonadon Lordi tasarruf eta oladi."
        if iron > c_iron:
            return False, f"❌ Siz oddiy a'zo sifatida ko'pi bilan o'z hissangiz va kunlik ulushingiz ({c_iron:,}⛓️) miqdorida yecha olasiz! Undan ortig'ini faqat Xonadon Lordi tasarruf eta oladi."

    if gold < 0 or food < 0 or iron < 0:
        return False, "Miqdor manfiy bo'lishi mumkin emas!"

    if gold > house.gold:
        return False, f"❌ Xonadon g'aznasida yetarli oltin yo'q! (G'aznada: {house.gold:,}🪙)"
    if food > house.food:
        return False, f"❌ Xonadon g'aznasida yetarli oziq yo'q! (G'aznada: {house.food:,}🌾)"
    if iron > house.iron:
        return False, f"❌ Xonadon g'aznasida yetarli temir yo'q! (G'aznada: {house.iron:,}⛓️)"

    house.gold -= gold
    house.food -= food
    house.iron -= iron

    user.gold += gold
    user.food += food
    user.iron += iron

    await session.commit()
    msg_parts = []
    if gold > 0: msg_parts.append(f"+{gold:,}🪙 oltin")
    if food > 0: msg_parts.append(f"+{food:,}🌾 oziq-ovqat")
    if iron > 0: msg_parts.append(f"+{iron:,}⛓️ temir")
    return True, f"✅ G'aznadan muvaffaqiyatli shaxsiy hisobingizga olindi:\n" + "\n".join(msg_parts)


async def distribute_house_treasury(
    session: AsyncSession,
    house_id: int,
    user_id: int,
    gold: int = 0,
    food: int = 0,
    iron: int = 0,
) -> Tuple[bool, str, int]:
    """Lord xonadon umumiy g'aznasidan barcha a'zolarga teng miqdorda ulashishi"""
    user = await get_user_any(session, user_id)
    house = await session.get(models.House, house_id)
    if not user or not house:
        return False, "Foydalanuvchi yoki xonadon topilmadi.", 0

    is_lord = (house.lord_user_id == user.telegram_id) or user.rank == "king"
    if not is_lord:
        return False, "❌ Faqat Xonadon Lordi g'aznani a'zolarga ulasha oladi!", 0

    members = await get_house_members_with_characters(session, house_id)
    if not members:
        return False, "Xonadonda birorta ham a'zo topilmadi.", 0

    count = len(members)
    tot_gold = gold * count
    tot_food = food * count
    tot_iron = iron * count

    if tot_gold > house.gold:
        return False, f"❌ G'aznada yetarli oltin yo'q! {count} a'zoga jami {tot_gold:,}🪙 kerak (G'aznada: {house.gold:,}🪙).", 0
    if tot_food > house.food:
        return False, f"❌ G'aznada yetarli oziq yo'q! {count} a'zoga jami {tot_food:,}🌾 kerak (G'aznada: {house.food:,}🌾).", 0
    if tot_iron > house.iron:
        return False, f"❌ G'aznada yetarli temir yo'q! {count} a'zoga jami {tot_iron:,}⛓️ kerak (G'aznada: {house.iron:,}⛓️).", 0

    house.gold -= tot_gold
    house.food -= tot_food
    house.iron -= tot_iron

    for m in members:
        m.gold += gold
        m.food += food
        m.iron += iron

    await session.commit()
    return True, f"🎉 {count} nafar xonadon a'zosining har biriga +{gold:,}🪙, +{food:,}🌾, +{iron:,}⛓️ ulashildi!", count


# ============================================================
# DRAGONS CRUD (MAX 2 DRAGONS, 20-LEVEL CAP, EGG LAYING)
# ============================================================

async def get_user_dragons(session: AsyncSession, user_id: int) -> List[models.Dragon]:
    """Foydalanuvchining barcha ajdarlarini olish (maksimal 3 ta)"""
    user = await get_user_any(session, user_id)
    actual_user_id = user.id if user else user_id

    res = await session.execute(
        select(models.Dragon).where(models.Dragon.user_id == actual_user_id).order_by(models.Dragon.id)
    )
    return res.scalars().all()


async def get_user_dragon(session: AsyncSession, user_id: int, dragon_id: Optional[int] = None) -> Optional[models.Dragon]:
    """Foydalanuvchining asosiy yoki tanlangan ajdarini olish"""
    user = await get_user_any(session, user_id)
    actual_user_id = user.id if user else user_id

    if dragon_id:
        res = await session.execute(
            select(models.Dragon).where(models.Dragon.id == dragon_id, models.Dragon.user_id == actual_user_id)
        )
        return res.scalar_one_or_none()

    dragons = await get_user_dragons(session, actual_user_id)
    if not dragons:
        return None
    # Agar jangovar (baby yoki adult) ajdar bo'lsa, eng yuqori quvvatlisini tanlash
    combat_dragons = [d for d in dragons if d.stage in ["baby", "adult"]]
    if combat_dragons:
        return max(combat_dragons, key=lambda d: d.power)
    return dragons[0]


def get_dragon_species_config(name_or_grade: Optional[str] = None, fallback_grade: str = "C") -> Dict[str, Any]:
    """config.DRAGON_SPECIES_CONFIG dan ajdar turi sozlamalarini olish"""
    from config import DRAGON_SPECIES_CONFIG
    if name_or_grade:
        clean = str(name_or_grade).replace(" Nasli", "").strip()
        for k, v in DRAGON_SPECIES_CONFIG.items():
            if k.lower() == clean.lower():
                return v
    grade_map = {
        "S": "Balerion",
        "A+": "Vhagar",
        "A": "Caraxes",
        "B+": "Meleys",
        "B": "Syrax",
        "C": "Arrax",
        "COMMON": "Arrax",
    }
    mapped_name = grade_map.get(str(fallback_grade or "C").upper(), "Arrax")
    return DRAGON_SPECIES_CONFIG.get(mapped_name, DRAGON_SPECIES_CONFIG["Arrax"])


def get_base_dragon_power_for_level(level: int, stage: str = "adult", name: Optional[str] = None, grade: str = "C") -> int:
    """Ajdar darajasi, turi va bosqichiga mos asosiy quvvat (config asosida)"""
    from config import DRAGON_BALANCE_CONFIG
    max_lvl = DRAGON_BALANCE_CONFIG.get("max_level", 20)
    level = max(1, min(max_lvl, level or 1))
    spec = get_dragon_species_config(name, grade)
    base_p = spec.get("base_power", 1200)
    max_p = spec.get("max_level_power", 5200)
    if stage == "egg":
        return max(150, int(base_p * 0.25))
    growth_per_lvl = (max_p - base_p) / float(max(1, max_lvl - 1))
    curr = int(base_p + (level - 1) * growth_per_lvl)
    if stage == "baby":
        return int(curr * 0.85)
    return curr


def get_max_dragon_power(level: int, stage: str = "adult", artifact_code: Optional[str] = None, name: Optional[str] = None, grade: str = "C") -> int:
    """Ajdar darajasiga ko'ra ruxsat etilgan maksimal jangovar quvvat"""
    from config import DRAGON_BALANCE_CONFIG
    max_lvl = DRAGON_BALANCE_CONFIG.get("max_level", 20)
    level = max(1, min(max_lvl, level or 1))
    base = get_base_dragon_power_for_level(level, stage, name=name, grade=grade)
    care_bonus = level * 150
    total = base + care_bonus

    if artifact_code:
        from data.artifacts_data import ARTIFACTS_DATA
        art = ARTIFACTS_DATA.get(artifact_code)
        if art:
            bonus_pct = art.get("dragon_bonus", 0.0)
            total = int(total * (1.0 + bonus_pct))

    return total


def get_dragon_combat_stats(dragon: models.Dragon) -> Dict[str, Any]:
    """Ajdarning jangovar ko'rsatkichlari: Hujum (ATK), Himoya (DEF), Jon (HP), Quvvat va Yaradorlik holati"""
    from config import DRAGON_BALANCE_CONFIG
    spec = get_dragon_species_config(dragon.name, getattr(dragon, "grade", "C"))
    lvl = max(1, min(20, dragon.level or 1))
    stage = getattr(dragon, "stage", "adult") or "adult"
    hunger = getattr(dragon, "hunger", 100) if getattr(dragon, "hunger", None) is not None else 100

    # Darajaga qarab ATK, DEF, HP o'sishi (har darajada +8% o'sish)
    lvl_mult = 1.0 + ((lvl - 1) * 0.08)
    stage_mult = 0.25 if stage == "egg" else (0.80 if stage == "baby" else 1.0)
    atk = int(spec["attack"] * lvl_mult * stage_mult)
    dfn = int(spec["defense"] * lvl_mult * stage_mult)
    max_hp = int(spec["hp"] * lvl_mult * stage_mult)

    min_battle_hunger = DRAGON_BALANCE_CONFIG.get("min_hunger_for_battle", 30)
    is_wounded = (hunger < min_battle_hunger) or (stage == "egg")
    current_hp = int(max_hp * max(0.15, min(1.0, hunger / 100.0)))

    return {
        "species_name": spec["name"],
        "species_title": spec["title"],
        "grade": spec["grade"],
        "attack": atk,
        "defense": dfn,
        "hp": current_hp,
        "max_hp": max_hp,
        "power": dragon.power or get_base_dragon_power_for_level(lvl, stage, dragon.name, dragon.grade),
        "max_power": get_max_dragon_power(lvl, stage, dragon.artifact_code, dragon.name, dragon.grade),
        "is_wounded": is_wounded,
        "recovery_status": "⚠️ Yarador / Och (Jangga kirish uchun boqing!)" if (hunger < min_battle_hunger and stage != "egg") else "✅ Jangga tayyor",
    }


async def get_user_max_castle_level(session: AsyncSession, user: models.User) -> int:
    """Foydalanuvchi yoki uning xonadoniga tegishli eng yuqori Qal'a (Ajdarlar uyasi) darajasini aniqlash"""
    max_lvl = 1
    if user.house_id:
        res = await session.execute(
            select(models.Territory).where(models.Territory.owner_house_id == user.house_id)
        )
        terrs = res.scalars().all()
        for t in terrs:
            c_lvl = getattr(t, "castle_level", 1) or 1
            if c_lvl > max_lvl:
                max_lvl = c_lvl
    res_conq = await session.execute(
        select(models.Territory).where(models.Territory.conquered_by_user_id == user.id)
    )
    for t in res_conq.scalars().all():
        c_lvl = getattr(t, "castle_level", 1) or 1
        if c_lvl > max_lvl:
            max_lvl = c_lvl
    return max_lvl


async def claim_dragon_egg(session: AsyncSession, user_id: int, name: str, grade: str = "C") -> Tuple[bool, str, Optional[models.Dragon]]:
    """Yangi ajdar tuxumini xarid qilish (config.DRAGON_SPECIES_CONFIG narxlari va shartlari asosida)"""
    from config import DRAGON_SPECIES_CONFIG, DRAGON_BALANCE_CONFIG

    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi.", None

    existing = await get_user_dragons(session, user.id)
    max_buy = DRAGON_BALANCE_CONFIG.get("max_dragons_per_player", 2)
    if len(existing) >= max_buy:
        return False, f"❌ Do'kondan maksimal {max_buy} ta ajdar xarid qilish mumkin! (3-ajdarni faqat 10-darajali ulg'aygan ajdardan nasl olish orqali ko'paytirish mumkin).", None

    spec = get_dragon_species_config(name, grade)
    actual_name = spec["name"]
    actual_grade = spec["grade"]

    # 1. Shartlarni tekshirish: Lord darajasi, Qal'a (Ajdarlar uyasi), Temir koni va Don tegirmoni
    user_lvl = getattr(user, "level", 1) or 1
    iron_mine_lvl = getattr(user, "iron_mine_level", 1) or 1
    grain_mill_lvl = getattr(user, "grain_mill_level", 1) or 1
    castle_lvl = await get_user_max_castle_level(session, user)

    missing_reqs = []
    if user_lvl < spec["req_player_level"]:
        missing_reqs.append(f"• 👤 Lord darajasi: **{spec['req_player_level']}** (sizda: {user_lvl})")
    if castle_lvl < spec["req_castle_level"]:
        missing_reqs.append(f"• 🏰 Qal'a (Ajdarlar uyasi): **{spec['req_castle_level']}-daraja** (sizda: {castle_lvl})")
    if iron_mine_lvl < spec["req_iron_mine_level"]:
        missing_reqs.append(f"• ⛏️ Temir koni: **{spec['req_iron_mine_level']}-daraja** (sizda: {iron_mine_lvl})")
    if grain_mill_lvl < spec["req_grain_mill_level"]:
        missing_reqs.append(f"• 🌾 Don tegirmoni: **{spec['req_grain_mill_level']}-daraja** (sizda: {grain_mill_lvl})")

    if missing_reqs:
        reqs_text = "\n".join(missing_reqs)
        return False, (
            f"❌ **{spec['title']}** tuxumini olish uchun quyidagi shartlar bajarilishi kerak:\n\n"
            f"{reqs_text}\n\n"
            f"💡 Avval **Qurilish** bo'limidan binolaringizni va darajangizni oshiring!"
        ), None

    # 2. Narxni tekshirish (Oltin, Temir, Bug'doy)
    cost_gold = spec["price_gold"]
    cost_iron = spec["price_iron"]
    cost_food = spec["price_food"]

    if (user.gold or 0) < cost_gold or (user.iron or 0) < cost_iron or (user.food or 0) < cost_food:
        return False, (
            f"❌ **{spec['title']}** tuxumini xarid qilish uchun resurslar yetarli emas!\n\n"
            f"Talab etiladi:\n"
            f"• 🪙 Oltin: **{cost_gold:,}** (sizda: {user.gold or 0:,})\n"
            f"• ⛓️ Temir: **{cost_iron:,}** (sizda: {user.iron or 0:,})\n"
            f"• 🌾 Bug'doy: **{cost_food:,}** (sizda: {user.food or 0:,})"
        ), None

    user.gold -= cost_gold
    user.iron -= cost_iron
    user.food -= cost_food

    dragon = models.Dragon(
        user_id=user.id,
        name=actual_name,
        grade=actual_grade,
        stage="egg",
        level=1,
        hunger=80,
        power=get_base_dragon_power_for_level(1, "egg", actual_name, actual_grade),
        last_fed=datetime.utcnow(),
    )
    session.add(dragon)
    await session.commit()
    return True, (
        f"🎉 Tabriklaymiz! Siz **{spec['title']}** tuxumini xarid qildingiz!\n"
        f"⏳ Tuxum ochilish vaqti: {spec['hatch_hours']} soat (yoki Olovli Marosim orqali ochirishingiz mumkin)."
    ), dragon


async def hatch_dragon(session: AsyncSession, user_id: int, dragon_id: Optional[int] = None) -> Tuple[bool, str]:
    """Ajdar tuxumini ochirish (config.DRAGON_SPECIES_CONFIG asosida)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await get_user_dragon(session, user.id, dragon_id)
    if not dragon:
        return False, "Ajdar topilmadi."

    if dragon.stage != "egg":
        return False, "Ushbu ajdar allaqachon tuxumdan chiqqan!"

    spec = get_dragon_species_config(dragon.name, dragon.grade)
    h_gold = spec.get("hatch_cost_gold", 3000)
    h_iron = spec.get("hatch_cost_iron", 2500)
    h_food = spec.get("hatch_cost_food", 5000)

    if (user.food or 0) < h_food or (user.iron or 0) < h_iron or (user.gold or 0) < h_gold:
        return False, (
            f"🔥 **{dragon.name}** tuxumini olovda isitib ochirish marosimi uchun quyidagi resurslar kerak:\n"
            f"• 🪙 Oltin: **{h_gold:,}** (sizda: {user.gold or 0:,})\n"
            f"• ⛓️ Temir: **{h_iron:,}** (sizda: {user.iron or 0:,})\n"
            f"• 🌾 Bug'doy: **{h_food:,}** (sizda: {user.food or 0:,})"
        )

    user.food -= h_food
    user.iron -= h_iron
    user.gold -= h_gold
    dragon.stage = "baby"
    dragon.hunger = 100
    dragon.power = spec.get("base_power", 1200)
    user.prestige = (user.prestige or 0) + 50
    user.xp = (user.xp or 0) + 500

    await session.commit()
    return True, f"🔥 AJOYIB MO'JIZA! {dragon.name} olov bag'rida tuxumdan chiqdi! Jangovar quvvati: {dragon.power:,} (+50 Prestige)"


def get_dragon_feed_cost(dragon: models.Dragon) -> int:
    """Ajdarni boqish narxi (config.DRAGON_BALANCE_CONFIG asosida)"""
    from config import DRAGON_BALANCE_CONFIG
    lvl = max(1, dragon.level or 1)
    base_f = DRAGON_BALANCE_CONFIG.get("feed_base_food", 600)
    per_lvl = DRAGON_BALANCE_CONFIG.get("feed_food_per_level", 150)
    return base_f + (lvl * per_lvl)


async def feed_dragon(session: AsyncSession, user_id: int, dragon_id: Optional[int] = None) -> Tuple[bool, str]:
    """Ajdarni boqish, yaradorlikdan tiklash va quvvatini oshirish"""
    from config import DRAGON_BALANCE_CONFIG

    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await get_user_dragon(session, user.id, dragon_id)
    if not dragon:
        return False, "Ajdar topilmadi."

    if dragon.stage == "egg":
        return False, "Tuxumni boqib bo'lmaydi, avval uni ochiring!"

    feed_cost = get_dragon_feed_cost(dragon)
    if (user.food or 0) < feed_cost:
        return False, f"❌ {dragon.name}ni to'ydirish va tiklash uchun {feed_cost:,}🌾 bug'doy kerak! (Sizda: {user.food or 0:,}🌾)"

    was_wounded = (dragon.hunger or 0) < DRAGON_BALANCE_CONFIG.get("min_hunger_for_battle", 30)
    user.food -= feed_cost
    restore_amt = DRAGON_BALANCE_CONFIG.get("feed_hunger_restore", 35)
    dragon.hunger = min(100, (dragon.hunger or 0) + restore_amt)

    pwr_gain = DRAGON_BALANCE_CONFIG.get("feed_power_gain_base", 40) + ((dragon.level or 1) * DRAGON_BALANCE_CONFIG.get("feed_power_gain_per_level", 10))
    max_pwr = get_max_dragon_power(dragon.level, dragon.stage, dragon.artifact_code, dragon.name, dragon.grade)
    dragon.power = min(max_pwr, (dragon.power or 0) + pwr_gain)
    dragon.last_fed = datetime.utcnow()
    await session.commit()

    heal_note = " ❤️ Yaradorlikdan to'liq tiklandi!" if was_wounded and dragon.hunger >= 30 else ""
    return True, f"🍗 {dragon.name} to'yib oziqlandi! Quvvat: {dragon.power:,} (To'qlik: {dragon.hunger}%){heal_note}"


def get_dragon_upgrade_cost(dragon: models.Dragon) -> Dict[str, int]:
    """Ajdar darajasini ko'tarish uchun kerakli resurslar (config.DRAGON_BALANCE_CONFIG asosida)"""
    from config import DRAGON_BALANCE_CONFIG
    lvl = max(1, dragon.level or 1)
    spec = get_dragon_species_config(dragon.name, getattr(dragon, "grade", "C"))
    # Yuqori toifali ajdarlarni mashq qildirish ham ulushiga yarasha qimmatroq
    grade_mult_map = {"C": 1.0, "B": 1.25, "B+": 1.5, "A": 1.85, "A+": 2.25, "S": 2.8}
    g_mult = grade_mult_map.get(spec["grade"], 1.0)

    base_gold = DRAGON_BALANCE_CONFIG.get("train_base_gold", 1200) + (lvl * DRAGON_BALANCE_CONFIG.get("train_gold_per_level", 650))
    base_iron = DRAGON_BALANCE_CONFIG.get("train_base_iron", 900) + (lvl * DRAGON_BALANCE_CONFIG.get("train_iron_per_level", 500))
    base_food = DRAGON_BALANCE_CONFIG.get("train_base_food", 1500) + (lvl * DRAGON_BALANCE_CONFIG.get("train_food_per_level", 800))

    return {
        "food": int(base_food * g_mult),
        "iron": int(base_iron * g_mult),
        "gold": int(base_gold * g_mult),
        "min_hunger": DRAGON_BALANCE_CONFIG.get("min_hunger_for_train", 40),
    }


async def train_dragon(session: AsyncSession, user_id: int, dragon_id: Optional[int] = None) -> Tuple[bool, str]:
    """Ajdarni parvoz va olovga mashq qildirish (Maksimal 20-daraja)"""
    from config import DRAGON_BALANCE_CONFIG

    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await get_user_dragon(session, user.id, dragon_id)
    if not dragon:
        return False, "Ajdar topilmadi."

    if dragon.stage == "egg":
        return False, "Tuxumni mashq qildirib bo'lmaydi! Avval uni ochiring."

    max_lvl = DRAGON_BALANCE_CONFIG.get("max_level", 20)
    if (dragon.level or 1) >= max_lvl:
        return False, f"👑 {dragon.name} maksimal {max_lvl}-darajaga yetgan! U o'zining eng yuqori cho'qqisida turibdi."

    costs = get_dragon_upgrade_cost(dragon)
    if (dragon.hunger or 0) < costs["min_hunger"]:
        return False, f"❌ {dragon.name} och yoki charchagan (to'qlik: {dragon.hunger}%). Mashq uchun kamida {costs['min_hunger']}% to'qlik kerak — avval uni boqing!"

    if (user.food or 0) < costs["food"] or (user.iron or 0) < costs["iron"] or (user.gold or 0) < costs["gold"]:
        return False, (
            f"❌ {dragon.name}ni {dragon.level+1}-darajaga ko'tarish uchun resurslar yetarli emas!\n\n"
            f"Talab etiladi:\n"
            f"• 🪙 Oltin: **{costs['gold']:,}** (sizda: {user.gold or 0:,})\n"
            f"• ⛓️ Temir: **{costs['iron']:,}** (sizda: {user.iron or 0:,})\n"
            f"• 🌾 Bug'doy: **{costs['food']:,}** (sizda: {user.food or 0:,})\n"
            f"• 🍗 To'qlik: **{costs['min_hunger']}%+**"
        )

    user.food -= costs["food"]
    user.iron -= costs["iron"]
    user.gold -= costs["gold"]
    hunger_cost = DRAGON_BALANCE_CONFIG.get("train_hunger_cost", 25)
    dragon.hunger = max(0, (dragon.hunger or 0) - hunger_cost)
    dragon.level = (dragon.level or 1) + 1

    if dragon.level >= 5 and dragon.stage == "baby":
        dragon.stage = "adult"

    new_base = get_base_dragon_power_for_level(dragon.level, dragon.stage, dragon.name, dragon.grade)
    max_pwr = get_max_dragon_power(dragon.level, dragon.stage, dragon.artifact_code, dragon.name, dragon.grade)
    old_pwr = dragon.power or 0
    dragon.power = min(max_pwr, max(new_base, old_pwr + int((new_base - old_pwr) * 0.75) + 250))
    pwr_gain = max(50, dragon.power - old_pwr)
    user.xp = (user.xp or 0) + 150 + (dragon.level * 15)

    if dragon.stage == "adult" and dragon.level == 5:
        await session.commit()
        return True, f"🦅 TABRIKLAYMIZ! {dragon.name} balog'atga yetib, bahaybat jangovar ajdarga aylandi! (Daraja: {dragon.level}, Quvvat: {dragon.power:,})"

    await session.commit()
    return True, f"🔥 Dracarys! {dragon.name} kuchaytirildi: Daraja {dragon.level}/{max_lvl}, Jang Quvvati: +{pwr_gain:,} ({dragon.power:,})!"


async def dragon_lay_egg(session: AsyncSession, user_id: int, dragon_id: int) -> Tuple[bool, str]:
    """Ulg'aygan 10-darajali ajdarning tuxum qo'yishi va ikkinchi ajdarga ega bo'lish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await session.get(models.Dragon, dragon_id)
    if not dragon or dragon.user_id != user.id:
        return False, "Ajdar topilmadi."

    dragons = await get_user_dragons(session, user.id)
    if len(dragons) >= 3:
        return False, "❌ Sizda allaqachon maksimal 3 ta ajdar mavjud!"

    if dragon.stage != "adult" or dragon.level < 10:
        return False, "❌ Faqat ulg'aygan (Adult) va kamida 10-darajaga yetgan ajdar tuxum qo'ya oladi!"

    if dragon.has_laid_egg:
        return False, "❌ Ushbu ajdar allaqachon nasl qoldirgan."

    if user.gold < 1500 or user.food < 2000 or user.iron < 1000:
        return False, (
            f"Tuxumni parvarishlash va nasl qoldirish marosimi uchun quyidagi resurslar kerak:\n"
            f"• 🪙 Oltin: 1,500 (sizda: {user.gold:,})\n"
            f"• 🌾 Oziq: 2,000 (sizda: {user.food:,})\n"
            f"• ⛓️ Temir: 1,000 (sizda: {user.iron:,})"
        )

    user.gold -= 1500
    user.food -= 2000
    user.iron -= 1000
    dragon.has_laid_egg = True

    new_name = f"{dragon.name} Nasli"
    new_egg = models.Dragon(
        user_id=user.id,
        name=new_name,
        grade=dragon.grade,
        stage="egg",
        level=1,
        hunger=60,
        power=100,
        last_fed=datetime.utcnow(),
    )
    session.add(new_egg)
    user.prestige += 50
    user.xp += 600
    await session.commit()
    return True, f"🥚 AJOYIB MO'JIZA! {dragon.name} yangi ajdar tuxumini qo'ydi! Endi sizda 2 ta ajdar bo'ladi! (+50 Prestige)"


def recalculate_dragon_power(dragon: models.Dragon, old_artifact_code: Optional[str] = None) -> int:
    """
    Ajdarning bazaviy kuchi (turi, darajasi, bosqichi va parvarish/mashq yutuqlari)
    ustiga taqilgan artefakt bonusini to'g'ri qayta hisoblaydi.
    Artefakt taqilganda, almashtirilganda yoki yechilganda quvvat noto'g'ri pasayib ketmaydi.
    """
    from data.artifacts_data import ARTIFACTS_DATA

    lvl = max(1, dragon.level or 1)
    stage = getattr(dragon, "stage", "adult") or "adult"
    name = getattr(dragon, "name", None)
    grade = getattr(dragon, "grade", "C") or "C"

    species_base = get_base_dragon_power_for_level(lvl, stage, name=name, grade=grade)
    max_no_art = get_max_dragon_power(lvl, stage, None, name=name, grade=grade)
    max_with_art = get_max_dragon_power(lvl, stage, dragon.artifact_code, name=name, grade=grade)

    old_bonus = 0.0
    if old_artifact_code and old_artifact_code in ARTIFACTS_DATA:
        old_bonus = float(ARTIFACTS_DATA[old_artifact_code].get("dragon_bonus", 0.0) or 0.0)

    curr_pwr = dragon.power or species_base
    if old_bonus > 0:
        base_pwr = int(round(curr_pwr / (1.0 + old_bonus)))
    else:
        base_pwr = curr_pwr

    # Bazaviy quvvat hech qachon turning o'z darajasidagi minimal bazaviy quvvatidan pastga tushmaydi
    base_pwr = max(species_base, min(max_no_art, base_pwr))

    new_bonus = 0.0
    if dragon.artifact_code and dragon.artifact_code in ARTIFACTS_DATA:
        new_bonus = float(ARTIFACTS_DATA[dragon.artifact_code].get("dragon_bonus", 0.0) or 0.0)

    new_pwr = int(round(base_pwr * (1.0 + new_bonus)))
    dragon.power = min(max_with_art, new_pwr)
    return dragon.power


async def equip_dragon_artifact(session: AsyncSession, user_id: int, dragon_id: int, artifact_code: str) -> Tuple[bool, str]:
    """Ajdarga maxsus artefakt sotib olib taqish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await session.get(models.Dragon, dragon_id)
    if not dragon or dragon.user_id != user.id:
        return False, "Ajdar topilmadi."

    if dragon.artifact_code == artifact_code:
        return False, "❌ Ushbu artefakt allaqachon bu ajdarga taqilgan!"

    from data.artifacts_data import ARTIFACTS_DATA
    if artifact_code not in ARTIFACTS_DATA:
        return False, "Artefakt topilmadi."

    art_info = ARTIFACTS_DATA[artifact_code]
    p_gold = art_info.get("price_gold", 6000)
    p_iron = art_info.get("price_iron", 3000)

    if user.gold < p_gold or user.iron < p_iron:
        return False, f"❌ {art_info['name']} uchun {p_gold:,}🪙 oltin va {p_iron:,}⛓️ temir kerak! (Sizda: {user.gold:,}🪙, {user.iron:,}⛓️)"

    user.gold -= p_gold
    user.iron -= p_iron

    old_art_code = dragon.artifact_code
    dragon.artifact_code = artifact_code
    recalculate_dragon_power(dragon, old_artifact_code=old_art_code)

    await session.commit()
    return True, f"✨ {dragon.name} ga {art_info['name']} taqildi! Ajdarning quvvati: {dragon.power:,}⚡"


async def unequip_dragon_artifact(session: AsyncSession, user_id: int, dragon_id: int) -> Tuple[bool, str]:
    """Ajdardan taqilgan artefaktni yechish va quvvatni to'g'ri qayta hisoblash"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await session.get(models.Dragon, dragon_id)
    if not dragon or dragon.user_id != user.id:
        return False, "Ajdar topilmadi."

    if not dragon.artifact_code:
        return False, "❌ Bu ajdarga hech qanday artefakt taqilmagan."

    from data.artifacts_data import ARTIFACTS_DATA
    old_art_code = dragon.artifact_code
    old_name = ARTIFACTS_DATA.get(old_art_code, {}).get("name", old_art_code)
    dragon.artifact_code = None
    recalculate_dragon_power(dragon, old_artifact_code=old_art_code)

    await session.commit()
    return True, f"🔓 {dragon.name} dan {old_name} yechildi! Ajdarning bazaviy quvvati: {dragon.power:,}⚡"


def get_user_castle_tax_hours(user: models.User, territory: models.Territory, now: Optional[datetime] = None) -> Tuple[int, int]:
    """Foydalanuvchi uchun ushbu qal'adan o'lpon olish taymerini hisoblash.
    Qal'alardan o'lpon har 1 soatda to'planadi (maksimal 24 soatgacha jamlanadi).
    Qaytaradi: (hours, rem_min)
    hours: agar kamida 1 soat to'plangan bo'lsa to'plangan soatlar soni (1..24), aks holda 0.
    rem_min: 1 soat to'lishiga qolgan daqiqalar soni.
    """
    if not now:
        now = datetime.utcnow()

    last_tax = None
    if getattr(user, "castle_taxes_json", None):
        try:
            taxes = json.loads(user.castle_taxes_json)
            if str(territory.id) in taxes:
                last_tax = datetime.fromisoformat(taxes[str(territory.id)])
        except Exception:
            last_tax = None

    if not last_tax or last_tax > now:
        # Foydalanuvchi hali bu qal'adan o'lpon olmagan bo'lsa yoki vaqt zonasi xatosi bo'lsa, kamida 4 soatlik to'liq o'lpon tayyor holatda beriladi!
        last_tax = now - timedelta(hours=4)

    elapsed_seconds = max(0, (now - last_tax).total_seconds())
    hours = int(elapsed_seconds // 3600)
    if hours >= 1:
        capped_hours = min(24, hours)
        return capped_hours, 0
    else:
        rem_min = max(1, int((3600 - elapsed_seconds) // 60))
        return 0, rem_min


async def get_user_and_house_castles(session: AsyncSession, user: models.User) -> List[models.Territory]:
    """Foydalanuvchi xonadoniga tegishli yoki shaxsan o'zi zabt etgan barcha qal'alar"""
    conditions = []
    if user.house_id:
        conditions.append(models.Territory.owner_house_id == user.house_id)
    if user.id:
        conditions.append(models.Territory.conquered_by_user_id == user.id)

    if not conditions:
        return []

    res = await session.execute(
        select(models.Territory).where(or_(*conditions)).order_by(models.Territory.id)
    )
    seen = set()
    unique_terrs = []
    for t in res.scalars().all():
        if t.id not in seen:
            seen.add(t.id)
            unique_terrs.append(t)
    return unique_terrs


async def collect_castle_tax(session: AsyncSession, user_id: int, territory_id: int) -> Tuple[bool, str, Dict[str, int]]:
    """Qal'adan to'plangan soatlik o'lponni yig'ib olish (kamida 1 soat to'plangan bo'lishi kerak, 24 soatgacha jamlanadi)"""
    user = await get_user_any(session, user_id)
    terr = await session.get(models.Territory, territory_id)
    if not user or not terr:
        return False, "Ma'lumot topilmadi.", {}

    is_own = (
        (user.house_id and terr.owner_house_id == user.house_id)
        or (getattr(terr, 'conquered_by_user_id', None) == user.id)
    )
    if not is_own:
        return False, "❌ Bu qal'a sizga yoki xonadoningizga tegishli emas!", {}

    now = datetime.utcnow()
    hours, rem_min = get_user_castle_tax_hours(user, terr, now)
    if hours < 1:
        return False, f"⏳ O'lpon yig'ishga hali erta! Qal'ada o'lpon har 1 soatda to'planadi (~{rem_min} daqiqa qoldi).", {}

    c_lvl = getattr(terr, 'castle_level', 1) or 1
    lvl_mult = 1.0 + (max(1, c_lvl) - 1) * 0.25

    g_inc = int((terr.gold_income or 20) * hours * lvl_mult)
    f_inc = int((terr.food_income or 50) * hours * lvl_mult)
    i_inc = int((terr.iron_income or 15) * hours * lvl_mult)

    user.gold = (user.gold or 0) + g_inc
    user.food = (user.food or 0) + f_inc
    user.iron = (user.iron or 0) + i_inc
    track_user_gold_gain(user, g_inc)

    user_taxes = {}
    if getattr(user, "castle_taxes_json", None):
        try:
            user_taxes = json.loads(user.castle_taxes_json)
        except Exception:
            user_taxes = {}
    user_taxes[str(terr.id)] = now.isoformat()
    user.castle_taxes_json = json.dumps(user_taxes)
    terr.last_tax_collected_at = now

    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="collect_castle_tax",
        details=f"💰 {terr.name} qal'asidan {hours} soatlik o'lpon yig'ildi",
        amount_gold=g_inc,
        amount_food=f_inc,
        amount_iron=i_inc,
    )

    await session.commit()

    return True, (
        f"💰 **{terr.name.upper()} QAL'ASIDAN O'LPON OLINDI!**\n\n"
        f"⏱️ To'plangan davr: **{hours} soatlik to'liq o'lpon**\n"
        f"• 🪙 Oltin: **+{g_inc:,}**\n"
        f"• 🌾 Oziq-ovqat: **+{f_inc:,}**\n"
        f"• ⛓️ Temir: **+{i_inc:,}**\n\n"
        f"Resurslar sizning shaxsiy xazinangizga muvaffaqiyatli qo'shildi!"
    ), {"gold": g_inc, "food": f_inc, "iron": i_inc, "hours": hours}


async def collect_all_castles_tax(session: AsyncSession, user_id: int) -> Tuple[bool, str, Dict[str, int]]:
    """Xonadonga tegishli yoki o'zi zabt etgan barcha qal'alardan bir vaqtda to'plangan o'lponni yig'ib olish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi.", {}

    castles = await get_user_and_house_castles(session, user)
    if not castles:
        return False, "Xonadoningizga yoki sizga tegishli birorta ham qal'a yo'q!", {}

    now = datetime.utcnow()
    tot_gold = 0
    tot_food = 0
    tot_iron = 0
    collected_castles = []
    min_rem_wait = 60

    user_taxes = {}
    if getattr(user, "castle_taxes_json", None):
        try:
            user_taxes = json.loads(user.castle_taxes_json)
        except Exception:
            user_taxes = {}

    for terr in castles:
        hours, rem_min = get_user_castle_tax_hours(user, terr, now)
        if hours >= 1:
            c_lvl = getattr(terr, 'castle_level', 1) or 1
            lvl_mult = 1.0 + (max(1, c_lvl) - 1) * 0.25

            g_inc = int((terr.gold_income or 20) * hours * lvl_mult)
            f_inc = int((terr.food_income or 50) * hours * lvl_mult)
            i_inc = int((terr.iron_income or 15) * hours * lvl_mult)

            tot_gold += g_inc
            tot_food += f_inc
            tot_iron += i_inc
            user_taxes[str(terr.id)] = now.isoformat()
            terr.last_tax_collected_at = now
            collected_castles.append({
                "name": terr.castle_name or terr.name,
                "hours": hours,
                "gold": g_inc,
            })
        else:
            if rem_min > 0 and rem_min < min_rem_wait:
                min_rem_wait = rem_min

    if not collected_castles:
        return False, f"⏳ Hozircha birorta ham qal'ada 1 soatlik o'lpon to'planmagan. Keyingi o'lpon tayyor bo'lishiga taxminan {min_rem_wait} daqiqa qoldi.", {}

    user.gold = (user.gold or 0) + tot_gold
    user.food = (user.food or 0) + tot_food
    user.iron = (user.iron or 0) + tot_iron
    track_user_gold_gain(user, tot_gold)
    user.castle_taxes_json = json.dumps(user_taxes)
    await session.commit()

    details = "\n".join([f"• 🏰 **{c['name']}**: {c['hours']} soatlik (+{c['gold']:,}🪙)" for c in collected_castles])
    msg = (
        f"💰 **BARCHA QAL'ALARDAN O'LPON YIG'ILDI!**\n\n"
        f"{details}\n\n"
        f"📊 **JAMI QABUL QILINDI ({len(collected_castles)} ta qal'a):**\n"
        f"• 🪙 Oltin: **+{tot_gold:,}**\n"
        f"• 🌾 Oziq-ovqat: **+{tot_food:,}**\n"
        f"• ⛓️ Temir: **+{tot_iron:,}**\n\n"
        f"Resurslar sizning shaxsiy xazinangizga muvaffaqiyatli qo'shildi!"
    )
    return True, msg, {"gold": tot_gold, "food": tot_food, "iron": tot_iron, "count": len(collected_castles)}


# ============================================================
# EGALLANGAN QAL'ALARNI OZOD QILISH (CASTLE LIBERATION CRUD)
# ============================================================

async def get_npc_house_for_liberation(session: AsyncSession, territory: models.Territory) -> Optional[models.House]:
    """
    Qal'ani ozod qilishda uni neytral (egasiz) holatga keltirish.
    Xonadonlar NPC qilinmaydi va qal'alar hech qaysi xonadonga berilmaydi.
    """
    return None


def is_ancestral_capital_of_house(terr: models.Territory, house_id: int) -> bool:
    """Territory berilgan xonadonning asl poytaxt qal'asi ekanligini aniqlash"""
    if terr.id and terr.id > 60:
        return bool(terr.is_capital and terr.owner_house_id == house_id)
    from data.map_data import TERRITORIES_DATA
    t_info = TERRITORIES_DATA.get(terr.code, {})
    return bool(
        terr.is_capital
        and t_info.get("initial_owner_id") == house_id
    )


def is_castle_liberable(user: models.User, terr: models.Territory, user_castles_count: int = 5) -> bool:
    """Qal'ani ozod qilish mumkinligini tekshirish"""
    from config import ADMIN_IDS, OWNER_ID
    try:
        if user.telegram_id in [int(x) for x in ADMIN_IDS] or user.telegram_id == int(OWNER_ID):
            if getattr(terr, "conquered_by_user_id", None) is not None or not is_ancestral_capital_of_house(terr, terr.owner_house_id or 0):
                return True
    except Exception:
        pass

    # 1. Shaxsan o'zi zabt etgan bo'lsa
    if user.id is not None and getattr(terr, "conquered_by_user_id", None) is not None and terr.conquered_by_user_id == user.id:
        return True

    # 2. Xonadoniga qarashli bo'lsa
    if user.house_id and terr.owner_house_id == user.house_id:
        # Asl poytaxt qal'a bo'lmasa, har qanday qo'shimcha/egallangan qal'ani ozod qilsa bo'ladi!
        if not is_ancestral_capital_of_house(terr, user.house_id):
            return True

    return False


async def get_user_conquered_castles(session: AsyncSession, user_id: int) -> List[Dict[str, Any]]:
    """
    Foydalanuvchi yoki uning xonadoni tomonidan ozod qilish mumkin bo'lgan barcha qal'alar.
    Ozod qilingan qal'a egasiz (neytral) holatga keltiriladi.
    """
    user = await get_user_any(session, user_id)
    if not user:
        return []

    h_castles_count = await get_house_castle_count(session, user.house_id) if user.house_id else 0

    conditions = [models.Territory.conquered_by_user_id == user.id]
    if user.house_id:
        conditions.append(models.Territory.owner_house_id == user.house_id)
    res = await session.execute(
        select(models.Territory)
        .where(or_(*conditions))
        .order_by(models.Territory.id)
    )

    terrs = res.scalars().all()

    result = []
    seen_ids = set()
    for t in terrs:
        if t.id in seen_ids:
            continue

        if not is_castle_liberable(user, t, user_castles_count=h_castles_count):
            continue

        seen_ids.add(t.id)

        conqueror_user = await session.get(models.User, t.conquered_by_user_id) if t.conquered_by_user_id else None
        tot_gar = (t.garrison_infantry or 0) + (t.garrison_archers or 0) + (t.garrison_cavalry or 0) + (t.garrison_spearmen or 0)

        result.append({
            "id": t.id,
            "code": t.code,
            "name": t.name,
            "castle_name": t.castle_name or t.name,
            "region": t.region,
            "defense": t.defense or 0,
            "garrison_total": tot_gar,
            "garrison_infantry": t.garrison_infantry or 0,
            "garrison_archers": t.garrison_archers or 0,
            "garrison_cavalry": t.garrison_cavalry or 0,
            "garrison_spearmen": t.garrison_spearmen or 0,
            "conquered_by_name": conqueror_user.full_name if conqueror_user else (user.full_name or "Xonadoningiz"),
            "conquered_by_user_id": t.conquered_by_user_id,
            "status_after_liberation": "🏳️ Egasiz (Neytral) Qal'a",
            "npc_house_id": None,
            "npc_house_name": "Egasiz (Neytral) Qal'a",
            "npc_house_emoji": "🏳️",
        })

    return result


async def liberate_conquered_castle(session: AsyncSession, user_id: int, territory_id: int) -> Tuple[bool, str]:
    """
    Egallangan qal'ani ozod qilish va uni butunlay egasiz (neytral) holatga keltirish.
    Qal'a hech qanday NPC xonadoniga berilmaydi, egasiz turadi.
    Garnizondagi barcha askarlar o'yinchining shaxsiy armiyasiga to'liq qaytariladi.
    """
    user = await get_user_any(session, user_id)
    terr = await session.get(models.Territory, territory_id)
    if not user or not terr:
        return False, "❌ Foydalanuvchi yoki qal'a topilmadi."

    h_castles_count = await get_house_castle_count(session, user.house_id) if user.house_id else 0

    from config import ADMIN_IDS, OWNER_ID
    is_admin_user = (user.telegram_id in [int(x) for x in ADMIN_IDS] or user.telegram_id == int(OWNER_ID))

    if not is_admin_user:
        if not is_castle_liberable(user, terr, user_castles_count=h_castles_count):
            if user.house_id and terr.owner_house_id == user.house_id and is_ancestral_capital_of_house(terr, user.house_id):
                return False, "❌ Bu sizning xonadoningizning asosiy poytaxt qal'asi! Poytaxt qal'ani ozod qilib bo'lmaydi."
            if h_castles_count <= 1:
                return False, "❌ Sizning xonadoningizda faqat bitta qal'a qolgan. Yagona qal'adan voz kechib bo'lmaydi."
            return False, "❌ Siz ushbu qal'aning egasi yoki xonadoni a'zosi emassiz!"

    # 1. Garnizon askarlarini o'yinchining armiyasiga qaytarish
    army = await get_user_army(session, user.id)
    gar_inf = terr.garrison_infantry or 0
    gar_arc = terr.garrison_archers or 0
    gar_cav = terr.garrison_cavalry or 0
    gar_sp = terr.garrison_spearmen or 0
    tot_gar = gar_inf + gar_arc + gar_cav + gar_sp

    if army and tot_gar > 0:
        army.infantry = (army.infantry or 0) + gar_inf
        army.archers = (army.archers or 0) + gar_arc
        army.cavalry = (army.cavalry or 0) + gar_cav
        army.spearmen = (army.spearmen or 0) + gar_sp

    # 2. Ajdarni zaxiraga qaytarish (agar qal'ada bo'lsa)
    st_dragons = get_stationed_dragons_list(terr)
    recalled_dragons = []
    for d_info in st_dragons:
        d_id = d_info.get("dragon_id")
        d_user_id = d_info.get("user_id")
        if d_id and d_user_id:
            d_obj = await session.get(models.Dragon, d_id)
            if d_obj:
                d_obj.stage = "adult"
                recalled_dragons.append(d_obj.name)

    # 3. Qal'ani butunlay EGASIZ (NEYTRAL) holatga o'tkazish
    was_house_castle = bool(user.house_id and terr.owner_house_id == user.house_id)
    old_castle_name = terr.castle_name or terr.name
    terr.conquered_by_user_id = None
    terr.owner_house_id = None  # Butunlay egasiz neytral qal'a
    terr.castle_level = 1
    terr.wildfire_count = 0
    terr.reinforcements_json = "{}"
    terr.gates_compromised_until = None

    # Qal'aning barcha kanonik parametrlarini map_data dan asl holatiga qaytarish
    from data.map_data import TERRITORIES_DATA
    canon_info = TERRITORIES_DATA.get(terr.code, {})

    if canon_info:
        tier_val = canon_info.get("castle_tier", 2)
        terr.gold_income = canon_info.get("gold_income", 350)
        terr.food_income = canon_info.get("food_income", 1000)
        terr.iron_income = canon_info.get("iron_income", 300)
        terr.castle_tier = canon_info.get("castle_tier", tier_val)
        terr.defense = canon_info.get("defense", 600)
        terr.garrison_infantry = canon_info.get("garrison_infantry", 200)
        terr.garrison_archers = canon_info.get("garrison_archers", 100)
        terr.garrison_cavalry = canon_info.get("garrison_cavalry", 50)
        terr.garrison_spearmen = canon_info.get("garrison_spearmen", 50)
    else:
        # Yangi ochilgan yoki custom qal'alar boshlang'ich Tier 3 holatiga qaytariladi
        c_std = CUSTOM_CASTLE_LEVEL_STANDARDS[1]
        terr.gold_income = c_std["gold"]
        terr.food_income = c_std["food"]
        terr.iron_income = c_std["iron"]
        terr.castle_tier = c_std["tier"]
        terr.defense = c_std["defense"]
        terr.garrison_infantry = 150
        terr.garrison_archers = 80
        terr.garrison_cavalry = 30
        terr.garrison_spearmen = 40
        terr.garrison_cavalry = 50
        terr.garrison_spearmen = 50

    await session.commit()

    dragon_msg = f"\n🐉 Qal'adan qaytarilgan ajdarlar: **{', '.join(recalled_dragons)}**" if recalled_dragons else ""
    troops_msg = (
        f"• 🛡️ Piyoda: +{gar_inf:,}\n"
        f"• 🏹 Kamonchi: +{gar_arc:,}\n"
        f"• 🐎 Otliq: +{gar_cav:,}\n"
        f"• 🗡️ Nayzachi: +{gar_sp:,}"
    ) if tot_gar > 0 else "• Qal'ada shaxsiy garnizon askarlari yo'q edi."

    new_h_count = max(0, h_castles_count - 1) if was_house_castle else h_castles_count

    return True, (
        f"🏳️🕊️ **QAL'A MUVAFFAQIYATLI OZOD QILINDI!**\n\n"
        f"🏰 Qal'a: **{old_castle_name}** ({terr.region})\n"
        f"🏛️ Yangi Holati: **🏳️ Egasiz (Neytral) Qal'a**\n\n"
        f"👥 **SHAXSIY ARMIYANGIZGA QAYTARILGAN ASKARLAR ({tot_gar:,} ta):**\n"
        f"{troops_msg}"
        f"{dragon_msg}\n\n"
        f"📊 Xonadoningiz qal'alari: **{new_h_count}/{MAX_HOUSE_CASTLES} ta**.\n"
        f"⚔️ Endi bemalol boshqa hududlarga yurish qilib, yangi qal'a zabt etishingiz mumkin!"
    )


# ============================================================
# ARTIFACTS CRUD
# ============================================================

async def get_user_artifacts(session: AsyncSession, user_id: int) -> List[models.Artifact]:
    """Foydalanuvchining artefaktlari ro'yxati"""
    res = await session.execute(
        select(models.Artifact).where(models.Artifact.user_id == user_id)
    )
    return res.scalars().all()


async def get_equipped_artifact(session: AsyncSession, user_id: int) -> Optional[models.Artifact]:
    """Hozir taqilgan artefakt"""
    res = await session.execute(
        select(models.Artifact).where(models.Artifact.user_id == user_id, models.Artifact.is_equipped == True)
    )
    return res.scalar_one_or_none()


async def equip_artifact(session: AsyncSession, user_id: int, artifact_id: int) -> Tuple[bool, str]:
    """Artefaktni taqish"""
    arts = await get_user_artifacts(session, user_id)
    target_art = None
    for a in arts:
        if a.id == artifact_id:
            target_art = a
        a.is_equipped = False

    if not target_art:
        return False, "Artefakt topilmadi."

    target_art.is_equipped = True
    user = await get_user_any(session, user_id)
    if user:
        user.equipped_artifact_id = target_art.id
    await session.commit()
    return True, f"⚔️ {target_art.name} muvaffaqiyatli taqildi!"


async def buy_artifact(session: AsyncSession, user_id: int, code: str) -> Tuple[bool, str]:
    """Artefaktni xarid qilish"""
    from data.artifacts_data import ARTIFACTS_DATA
    if code not in ARTIFACTS_DATA:
        return False, "Noto'g'ri artefakt."

    art_info = ARTIFACTS_DATA[code]
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    existing = await session.execute(
        select(models.Artifact).where(models.Artifact.user_id == user_id, models.Artifact.code == code)
    )
    if existing.scalar_one_or_none():
        return False, "Sizda ushbu afsonaviy artefakt allaqachon mavjud!"

    if user.gold < art_info["price_gold"] or user.iron < art_info["price_iron"]:
        return False, f"Yetarli resurs yo'q! Kerak: {art_info['price_gold']:,}🪙 oltin, {art_info['price_iron']:,}⛓️ temir."

    user.gold -= art_info["price_gold"]
    user.iron -= art_info["price_iron"]

    new_art = models.Artifact(
        user_id=user.id,
        code=code,
        name=art_info["name"],
        type=art_info["type"],
        is_equipped=True,
    )
    # Boshqa artefaktlarni yechish
    other_arts = await get_user_artifacts(session, user_id)
    for a in other_arts:
        a.is_equipped = False

    session.add(new_art)
    await session.flush()
    user.equipped_artifact_id = new_art.id
    user.xp += 300

    # Faqat birinchi marta artefakt olganda (+25 Prestige) bir marta beriladi
    first_tx_res = await session.execute(
        select(models.Transaction.id).where(
            models.Transaction.user_id == user.id,
            models.Transaction.action_type == "first_artifact_prestige",
        ).limit(1)
    )
    prestige_note = ""
    if len(other_arts) == 0 and first_tx_res.scalar_one_or_none() is None:
        user.prestige = (user.prestige or 0) + 25
        track_user_prestige_gain(user, 25)
        session.add(models.Transaction(
            user_id=user.id,
            amount_gold=0,
            amount_food=0,
            amount_iron=0,
            action_type="first_artifact_prestige",
            details=f"Birinchi artefakt: {art_info['name']} (+25 Prestige)",
            created_at=datetime.utcnow(),
        ))
        prestige_note = " (+25 Prestige)"

    await session.commit()
    return True, f"🏆 TABRIKLAYMIZ! Siz {art_info['name']} sohibiga aylandingiz!{prestige_note}"


# ============================================================
# NIGHT KING RAID CONTRIBUTION CRUD
# ============================================================

async def record_night_king_damage(session: AsyncSession, user_id: int, damage: int) -> models.NightKingContribution:
    """Tun Qiroliga yetkazilgan ziyonni hisoblash"""
    res = await session.execute(
        select(models.NightKingContribution).where(models.NightKingContribution.user_id == user_id)
    )
    contrib = res.scalar_one_or_none()
    if not contrib:
        contrib = models.NightKingContribution(
            user_id=user_id,
            damage_dealt=damage,
            attacks_count=1,
            last_attack=datetime.utcnow(),
        )
        session.add(contrib)
    else:
        contrib.damage_dealt += damage
        contrib.attacks_count += 1
        contrib.last_attack = datetime.utcnow()
    await session.commit()
    return contrib


async def get_night_king_leaderboard(session: AsyncSession, limit: int = 10) -> List[Tuple[str, str, int, int]]:
    """Tun Qiroliga eng ko'p ziyon yetkazgan o'yinchilar ro'yxati"""
    res = await session.execute(
        select(models.NightKingContribution)
        .order_by(models.NightKingContribution.damage_dealt.desc())
        .limit(limit)
    )
    contribs = res.scalars().all()
    results = []
    for c in contribs:
        u = await get_user_any(session, c.user_id)
        if u:
            char_res = await session.execute(select(models.Character.name).where(models.Character.user_id == u.id))
            char_name = char_res.scalar_one_or_none() or u.full_name
            h = await session.get(models.House, u.house_id) if u.house_id else None
            h_name = f"{h.emoji} {h.name}" if h else "Vesteros"
            results.append((char_name, h_name, c.damage_dealt, c.attacks_count))
    return results


async def reset_night_king_leaderboard(session: AsyncSession) -> None:
    """Tun Qiroli reytingini va unga yetkazilgan barcha ziyonlarni 0 ga tushirish"""
    await session.execute(delete(models.NightKingContribution))
    await session.execute(
        update(models.User).values(daily_ww_attack_count=0)
    )
    ev_res = await session.execute(select(models.EventState).where(models.EventState.event_name == "white_walkers"))
    ww_ev = ev_res.scalar_one_or_none()
    if ww_ev:
        ww_ev.data_json = json.dumps({"hp": 500000, "max_hp": 500000, "status": "active"})
        ww_ev.is_active = True
    else:
        session.add(models.EventState(
            event_name="white_walkers",
            data_json=json.dumps({"hp": 500000, "max_hp": 500000, "status": "active"}),
            is_active=True,
        ))
    await session.commit()


async def award_night_king_victory(session: AsyncSession, bot_app=None) -> Dict[str, Any]:
    """Tun Qiroli yengilganda Top 1 o'yinchiga 'Shimol Najotkori' unvoni va +500 Prestige berish"""
    res = await session.execute(
        select(models.NightKingContribution)
        .order_by(models.NightKingContribution.damage_dealt.desc())
        .limit(10)
    )
    contribs = res.scalars().all()
    if not contribs:
        return {"awarded": False, "reason": "No contributions found"}

    top1 = contribs[0]
    winner = await get_user_any(session, top1.user_id)
    if not winner:
        return {"awarded": False, "reason": "Winner not found"}

    # Top 1 ga "Shimol Najotkori" unvoni, +500 Prestige, +750 Gold
    winner.title = "Shimol Najotkori"
    winner.prestige = (winner.prestige or 0) + 500
    winner.gold = (winner.gold or 0) + 750
    winner.xp = (winner.xp or 0) + 1000

    # Top 2 va Top 3 ga ham sovrinlar
    if len(contribs) > 1:
        top2_user = await get_user_any(session, contribs[1].user_id)
        if top2_user:
            top2_user.prestige = (top2_user.prestige or 0) + 300
            top2_user.gold = (top2_user.gold or 0) + 450

    if len(contribs) > 2:
        top3_user = await get_user_any(session, contribs[2].user_id)
        if top3_user:
            top3_user.prestige = (top3_user.prestige or 0) + 200
            top3_user.gold = (top3_user.gold or 0) + 250

    await session.commit()

    winner_name = winner.full_name or winner.username or f"Lord {winner.id}"
    # Winner ga shaxsiy tabrik xabari
    if bot_app and winner.telegram_id:
        try:
            win_msg = (
                f"❄️👑 **TABRIKLAYMIZ, VESTEROS XALOSKORI!**\n\n"
                f"Siz Tun Qiroli va Oq Yuruvchilar armiyasiga eng katta zarba (**{top1.damage_dealt:,}** ziyon) yetkazdingiz va reyd g'olibi bo'ldingiz!\n\n"
                f"🎖️ **MUKOFOTLARINGIZ:**\n"
                f"• 👑 Faxriy Unvon: **Shimol Najotkori**\n"
                f"• 🏆 Nufuz: **+500 Prestige**\n"
                f"• 🪙 Xazina: **+750 Oltin**\n"
                f"• ⭐ Tajriba: **+1,000 XP**\n\n"
                f"Bu unvon endi sizning profilingiz va butun Vesteros reytingida mangu aks etadi!"
            )
            await bot_app.bot.send_message(chat_id=winner.telegram_id, text=win_msg, parse_mode="Markdown")
        except Exception:
            pass

    return {
        "awarded": True,
        "winner_id": winner.id,
        "winner_name": winner_name,
        "damage": top1.damage_dealt,
    }


async def set_user_title(session: AsyncSession, user_id: int, title: Optional[str]) -> bool:
    """O'yinchiga maxsus faxriy unvon biriktirish yoki olib tashlash"""
    user = await get_user_any(session, user_id)
    if not user:
        return False
    user.title = title.strip() if title else None
    await session.commit()
    return True


# ============================================================
# DUEL CRUD
# ============================================================

async def fight_ai_champion(
    session: AsyncSession,
    user_id: int,
    champion_name: str,
    bet_gold: int,
    player_tactic: str,
) -> Dict[str, Any]:
    """AI chempioni bilan 1v1 duel"""
    user = await get_user_any(session, user_id)
    if not user:
        return {"success": False, "error": "Foydalanuvchi topilmadi."}

    if bet_gold > 0 and user.gold < bet_gold:
        return {"success": False, "error": f"Duel uchun kamida {bet_gold}🪙 oltin kerak!"}

    await check_and_reset_daily_limits(session, user)
    duel_cnt = getattr(user, "daily_duel_count", 0) or 0
    if duel_cnt >= DAILY_DUEL_LIMIT:
        return {"success": False, "error": f"❌ Bugungi {DAILY_DUEL_LIMIT} ta duel limitingiz tugagan! Ertaga yana maydonga tushishingiz mumkin."}

    user.daily_duel_count = duel_cnt + 1
    try:
        await record_guild_quest_activity(session, user.id, "duel", 1)
    except Exception:
        pass

    # Qahramon ko'rsatkichlari
    char_res = await session.execute(select(models.Character).where(models.Character.user_id == user.id))
    hero = char_res.scalars().first()
    hero_name = hero.name if hero else "Lord"
    hero_atk = hero.attack if hero else 50
    hero_def = hero.defense if hero else 50

    # Daraja (level) o'sishi bilan qahramonning jismoniy kuchi oshishi (+4 Atk, +4 Def har bir darajaga)
    hero_lvl = user.level or 1
    eff_atk = hero_atk + (hero_lvl * 4)
    eff_def = hero_def + (hero_lvl * 4)

    # Chempion statistikasi (adolatli darajalar bo'yicha)
    champions = {
        "Bronn": {"atk": 50, "def": 45, "tactic": "parry"},
        "Sandor Clegane": {"atk": 65, "def": 60, "tactic": "heavy"},
        "Brienne of Tarth": {"atk": 70, "def": 75, "tactic": "parry"},
        "Oberyn Martell": {"atk": 78, "def": 68, "tactic": "agile"},
        "Jaime Lannister": {"atk": 82, "def": 72, "tactic": "agile"},
        "Barristan Selmy": {"atk": 85, "def": 78, "tactic": "parry"},
        "Daemon Targaryen": {"atk": 88, "def": 75, "tactic": "agile"},
        "Gregor Clegane": {"atk": 92, "def": 82, "tactic": "heavy"},
        "Arthur Dayne": {"atk": 95, "def": 85, "tactic": "heavy"},
    }
    champ = champions.get(champion_name, {"atk": 60, "def": 55, "tactic": "agile"})
    champ_tactic = champ["tactic"]

    # Taktika ustunligi: heavy > agile > parry > heavy
    tactics_win = {"heavy": "agile", "agile": "parry", "parry": "heavy"}
    tactic_bonus = 1.0
    if tactics_win.get(player_tactic) == champ_tactic:
        tactic_bonus = 1.45  # To'g'ri taktika uchun +45% kuchli ustunlik
    elif tactics_win.get(champ_tactic) == player_tactic:
        tactic_bonus = 0.80

    art_bonus = 0.0
    equipped = await get_equipped_artifact(session, user.id)
    if equipped:
        from data.artifacts_data import ARTIFACTS_DATA
        art_bonus = ARTIFACTS_DATA.get(equipped.code, {}).get("duel_bonus", 0.0)

    player_score = (eff_atk * 1.2 + eff_def * 0.8) * tactic_bonus * (1.0 + art_bonus) * random.uniform(0.90, 1.25)
    champ_score = (champ["atk"] * 1.2 + champ["def"] * 0.8) * random.uniform(0.85, 1.15)

    won = player_score >= champ_score
    if won:
        reward_gold = bet_gold if bet_gold > 0 else 150
        reward_prestige = 2 if bet_gold >= 250 else 1
        reward_xp = 25 if bet_gold > 0 else 20
        user.gold += reward_gold
        user.prestige += reward_prestige
        user.xp += reward_xp
        track_user_gold_gain(user, reward_gold)
        track_user_prestige_gain(user, reward_prestige)
        outcome = (
            f"🏆 **G'ALABA!** Sizning qilich zarbangiz {champion_name}ning mudofaasini teshib o'tdi!\n"
            f"🎁 Mukofot: **+{reward_gold:,}🪙 Oltin, +{reward_prestige} Prestige, +{reward_xp} XP** ({user.daily_duel_count}/{DAILY_DUEL_LIMIT})"
        )
    else:
        reward_gold = 0
        reward_prestige = 0
        reward_xp = 5
        if bet_gold > 0:
            user.gold = max(0, user.gold - bet_gold)
            outcome = f"💀 **MAG'LUBIYAT!** {champion_name} chaqqonlik bilan ustun keldi. (-{bet_gold:,}🪙 Garov yo'qotildi)"
        else:
            outcome = f"💀 **MAG'LUBIYAT!** Mashg'ulot jangida {champion_name} tajribasi ustun keldi."
        user.xp += 5

    from core.leveling import check_user_level_up
    check_user_level_up(user)

    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="duel",
        details=f"⚔️ Duel ({'G\'alaba' if won else 'Mag\'lubiyat'}): {champion_name} ga qarshi",
        amount_gold=reward_gold if won else (-bet_gold if bet_gold > 0 else 0),
    )

    await session.commit()
    return {
        "success": True,
        "won": won,
        "hero_name": hero_name,
        "champion_name": champion_name,
        "bet_gold": bet_gold,
        "outcome": outcome,
        "player_tactic": player_tactic,
        "champ_tactic": champ_tactic,
        "daily_duels": user.daily_duel_count,
        "reward_gold": reward_gold,
        "reward_prestige": reward_prestige,
        "reward_xp": reward_xp,
    }


async def create_pvp_duel(
    session: AsyncSession,
    challenger_tg_or_id: int,
    opponent_target: str,
    bet_gold: int,
    tactic: str,
) -> Tuple[bool, str, Optional[models.Duel], Optional[int]]:
    """O'yinchi boshqa o'yinchiga duel taklif qiladi (Lordlararo limitsiz va pulsiz do'stona duel)"""
    challenger = await get_user_any(session, challenger_tg_or_id)
    if not challenger:
        return False, "Foydalanuvchi topilmadi.", None, None

    # Lordlar o'rtasida duel limitsiz va pulsiz (0 oltin, sof mahorat sinovi)
    bet_gold = 0

    opponent = None
    if opponent_target.isdigit():
        target_int = int(opponent_target)
        opponent = await get_user_any(session, target_int)
    else:
        clean_user = opponent_target.lstrip("@").lower()
        res = await session.execute(select(models.User).where(func.lower(models.User.username) == clean_user))
        opponent = res.scalar_one_or_none()

    if not opponent:
        return False, f"'{opponent_target}' nomli lord topilmadi!", None, None

    if opponent.id == challenger.id:
        return False, "O'zingizga qarshi duel e'lon qila olmaysiz!", None, None

    duel = models.Duel(
        challenger_id=challenger.id,
        opponent_id=opponent.id,
        bet_gold=0,
        challenger_tactic=tactic,
        status="pending",
    )
    session.add(duel)
    await session.commit()
    return True, f"⚔️ {opponent.full_name}ga do'stona duel chaqirig'i yuborildi!", duel, opponent.telegram_id


async def get_pending_duels_for_user(session: AsyncSession, user_tg_or_id: int) -> List[Tuple[models.Duel, str]]:
    """Foydalanuvchiga kelgan kutilayotgan duel takliflari"""
    user = await get_user_any(session, user_tg_or_id)
    if not user:
        return []

    res = await session.execute(
        select(models.Duel, models.User.full_name)
        .join(models.User, models.User.id == models.Duel.challenger_id)
        .where(models.Duel.opponent_id == user.id, models.Duel.status == "pending")
        .order_by(desc(models.Duel.created_at))
    )
    return list(res.all())


async def resolve_pvp_duel(
    session: AsyncSession,
    duel_id: int,
    opponent_tg_or_id: int,
    opponent_tactic: str,
) -> Dict[str, Any]:
    """PvP duelini hisoblash va yakunlash (Lordlararo limitsiz va pulsiz do'stona duel)"""
    duel = await session.get(models.Duel, duel_id)
    if not duel or duel.status != "pending":
        return {"success": False, "error": "Duel topilmadi yoki allaqachon yakunlangan."}

    challenger = await get_user_any(session, duel.challenger_id)
    opponent = await get_user_any(session, duel.opponent_id)
    if not challenger or not opponent:
        return {"success": False, "error": "Jang ishtirokchilaridan biri topilmadi."}

    bet_gold = 0
    duel.bet_gold = 0

    c_char_res = await session.execute(select(models.Character).where(models.Character.user_id == challenger.id))
    c_hero = c_char_res.scalars().first()
    c_atk = c_hero.attack if c_hero else 50
    c_def = c_hero.defense if c_hero else 50
    c_name = c_hero.name if c_hero else challenger.full_name

    o_char_res = await session.execute(select(models.Character).where(models.Character.user_id == opponent.id))
    o_hero = o_char_res.scalars().first()
    o_atk = o_hero.attack if o_hero else 50
    o_def = o_hero.defense if o_hero else 50
    o_name = o_hero.name if o_hero else opponent.full_name

    tactics_win = {"heavy": "agile", "agile": "parry", "parry": "heavy"}
    c_bonus = 1.0
    o_bonus = 1.0
    if tactics_win.get(duel.challenger_tactic) == opponent_tactic:
        c_bonus = 1.35
    elif tactics_win.get(opponent_tactic) == duel.challenger_tactic:
        o_bonus = 1.35

    c_art_bonus = 0.0
    c_equipped = await get_equipped_artifact(session, challenger.id)
    if c_equipped:
        from data.artifacts_data import ARTIFACTS_DATA
        c_art_bonus = ARTIFACTS_DATA.get(c_equipped.code, {}).get("duel_bonus", 0.0)

    o_art_bonus = 0.0
    o_equipped = await get_equipped_artifact(session, opponent.id)
    if o_equipped:
        from data.artifacts_data import ARTIFACTS_DATA
        o_art_bonus = ARTIFACTS_DATA.get(o_equipped.code, {}).get("duel_bonus", 0.0)

    c_score = (c_atk * 1.2 + c_def * 0.8) * c_bonus * (1.0 + c_art_bonus) * random.uniform(0.85, 1.25)
    o_score = (o_atk * 1.2 + o_def * 0.8) * o_bonus * (1.0 + o_art_bonus) * random.uniform(0.85, 1.25)

    challenger_won = c_score >= o_score
    duel.opponent_tactic = opponent_tactic
    duel.status = "completed"

    if challenger_won:
        winner = challenger
        loser = opponent
        winner_name = c_name
        loser_name = o_name
        duel.winner_id = challenger.id
    else:
        winner = opponent
        loser = challenger
        winner_name = o_name
        loser_name = c_name
        duel.winner_id = opponent.id

    session.add(challenger)
    session.add(opponent)

    tactic_names = {"heavy": "🗡️ Og'ir Zarba", "parry": "🛡️ Qalqonli Mudofaa", "agile": "⚡ Epchil Hamla"}
    outcome = (
        f"⚔️ **LORDLARARO DO'STONA DUEL YAKUNLANDI!**\n\n"
        f"🏆 G'olib: **{winner.full_name}** ({winner_name}) — {tactic_names.get(duel.challenger_tactic if challenger_won else opponent_tactic)}\n"
        f"🛡️ Ishtirokchi: **{loser.full_name}** ({loser_name}) — {tactic_names.get(opponent_tactic if challenger_won else duel.challenger_tactic)}\n\n"
        f"🤝 *Ushbu duel lordlar o'rtasida limitsiz va do'stona tarzda o'tkazildi (hech qanday oltin yoki nufuz berilmaydi/olinmaydi).* "
        f"Har ikki jangchi maydonda o'z mahorati va sharafini namoyish etdi!"
    )
    duel.details = outcome
    await session.commit()

    return {
        "success": True,
        "challenger_won": challenger_won,
        "winner_tg_id": winner.telegram_id,
        "loser_tg_id": loser.telegram_id,
        "challenger_tg_id": challenger.telegram_id,
        "opponent_tg_id": opponent.telegram_id,
        "outcome": outcome,
    }


async def reject_pvp_duel(session: AsyncSession, duel_id: int, user_tg_or_id: int) -> Tuple[bool, str, Optional[int]]:
    """Duelni rad etish"""
    duel = await session.get(models.Duel, duel_id)
    if not duel or duel.status != "pending":
        return False, "Duel topilmadi yoki muddati o'tgan.", None

    challenger = await get_user_any(session, duel.challenger_id)
    duel.status = "rejected"
    await session.commit()
    return True, "Duel chaqirig'i rad etildi.", challenger.telegram_id if challenger else None


# ============================================================
# RAVEN MAIL CRUD
# ============================================================

MAX_DAILY_RAVEN_GOLD = 0


async def get_daily_raven_gold_sent(session: AsyncSession, user_id: int) -> int:
    """Foydalanuvchining bugun qarg'alar orqali yuborgan jami oltini"""
    return 0


async def send_raven(
    session: AsyncSession,
    sender_id: int,
    recipient_username_or_id: str,
    text: str,
    gold: int = 0,
) -> Tuple[bool, str, Optional[int]]:
    """Qarg'a orqali xat jo'natish (faqat yozma maktublar)"""
    if gold > 0:
        return False, "❌ Xat orqali oltin jo'natish butunlay to'xtatilgan! Qarg'alar faqat yozma maktublarni tashiydi.", None

    sender = await get_user_any(session, sender_id)
    if not sender:
        return False, "Foydalanuvchi topilmadi.", None

    # Qabul qiluvchini qidirish
    recipient = None
    if recipient_username_or_id.isdigit():
        recipient = await get_user_any(session, int(recipient_username_or_id))
        if not recipient:
            recipient = await get_user_by_telegram_id(session, int(recipient_username_or_id))
    else:
        clean_user = recipient_username_or_id.lstrip("@").lower()
        res = await session.execute(select(models.User).where(func.lower(models.User.username) == clean_user))
        recipient = res.scalar_one_or_none()

    if not recipient:
        return False, "Qabul qiluvchi lord topilmadi!", None

    if recipient.id == sender.id:
        return False, "O'zingizga qarg'a xabari yubora olmaysiz!", None

    if gold > 0:
        sender.gold -= gold
        recipient.gold += gold

    msg = models.RavenMessage(
        sender_id=sender.id,
        recipient_id=recipient.id,
        message_text=text,
        gold_attached=gold,
        is_read=False,
    )
    session.add(msg)
    await session.commit()
    return True, f"🐦 Qarg'a parvoz qildi! Xabar {recipient.full_name}ga yetkazildi.", recipient.telegram_id


async def get_inbox_ravens(session: AsyncSession, user_id: int, limit: int = 5) -> List[Tuple[models.RavenMessage, str]]:
    """Foydalanuvchining so'nggi xabarlari"""
    res = await session.execute(
        select(models.RavenMessage, models.User.full_name)
        .join(models.User, models.User.id == models.RavenMessage.sender_id)
        .where(models.RavenMessage.recipient_id == user_id)
        .order_by(desc(models.RavenMessage.created_at))
        .limit(limit)
    )
    return list(res.all())


# ============================================================
# DAILY BONUS & REFERRAL CRUD
# ============================================================
# DAILY BONUS, LUCKY CHEST & DAILY QUESTS RETENTION SYSTEM
# ============================================================

# ============================================================
# DAILY BONUS & DAILY QUESTS RETENTION SYSTEM
# ============================================================

STREAK_REWARDS = {
    1: {
        "title": "1-Kun: Boshlang'ich Safarbarlik",
        "gold": 400, "food": 800, "iron": 250, "prestige": 10, "xp": 25,
        "troops": {},
        "extra_desc": ""
    },
    2: {
        "title": "2-Kun: Xonadon Zaxirasi",
        "gold": 700, "food": 1400, "iron": 450, "prestige": 15, "xp": 40,
        "troops": {},
        "extra_desc": ""
    },
    3: {
        "title": "3-Kun: Qalqonbardorlar Kelishi",
        "gold": 1100, "food": 2200, "iron": 700, "prestige": 20, "xp": 60,
        "troops": {"infantry": 10},
        "extra_desc": "🛡️ +10 ta Piyoda saflaringizga qo'shildi!"
    },
    4: {
        "title": "4-Kun: Mohir Merganlar",
        "gold": 1600, "food": 3200, "iron": 1000, "prestige": 25, "xp": 80,
        "troops": {"archers": 8},
        "extra_desc": "🏹 +8 ta Kamonchi armiyangizga qo'shildi!"
    },
    5: {
        "title": "5-Kun: Ritsarlar Hamlasi",
        "gold": 2400, "food": 4500, "iron": 1500, "prestige": 35, "xp": 100,
        "troops": {"cavalry": 5},
        "extra_desc": "🐎 +5 ta Og'ir Otliq bayrog'ingiz ostida!"
    },
    6: {
        "title": "6-Kun: Nayzadorlar Qal'asi",
        "gold": 3500, "food": 6500, "iron": 2200, "prestige": 50, "xp": 140,
        "troops": {"spearmen": 6, "archers": 4},
        "extra_desc": "🗡️ +6 ta Nayzachi va 🏹 +4 ta Kamonchi armiyangizda!"
    },
    7: {
        "title": "7-Kun: 👑 VALIRIYA TUHFASI",
        "gold": 6000, "food": 12000, "iron": 4000, "prestige": 80, "xp": 200,
        "troops": {"special_troops": 8},
        "dragon_power": 20,
        "extra_desc": "🔥 +8 ta Maxsus Gvardiya va Ajdaringizga +20 Quvvat (Ozuqa)!"
    },
}

LUCKY_CHEST_POOLS = []

DAILY_ACTIVITY_QUESTS = {
    "duel": {
        "title": "⚔️ Ritsarlar Duela yoki Mashg'ulot",
        "desc": "Bugun kamida 1 marta duel o'tkazing yoki mashg'ulot qiling",
        "target": 1,
        "reward_desc": "+350 🪙 | +600 🌾 | +150 ⛓️ | +10 🏆 | +25 ⭐",
        "gold": 350, "food": 600, "iron": 150, "prestige": 10, "xp": 25,
    },
    "citadel": {
        "title": "🏛️ Sitadel Viktorinasi / Kengash",
        "desc": "Sitadel viktorinasida qatnashing yoki Buyuk Kengashda ovoz bering",
        "target": 1,
        "reward_desc": "+300 🪙 | +400 🌾 | +250 ⛓️ | +10 🏆 | +20 ⭐",
        "gold": 300, "food": 400, "iron": 250, "prestige": 10, "xp": 20,
    },
    "recruit": {
        "title": "🛡️ Qo'shin Yollash",
        "desc": "Kazarmada yangi askarlarni saflarga qo'shing",
        "target": 1,
        "reward_desc": "+350 🪙 | +700 🌾 | +200 ⛓️ | +8 🛡️ | +10 🏆",
        "gold": 350, "food": 700, "iron": 200, "prestige": 10, "xp": 25,
        "infantry": 8,
    },
    "caravan": {
        "title": "🐪 Savdo Karvoni / Qaroqchilik",
        "desc": "Savdo karvonini jo'nating yoki qaroqchilarga zarba bering",
        "target": 1,
        "reward_desc": "+400 🪙 | +500 🌾 | +300 ⛓️ | +10 🏆 | +30 ⭐",
        "gold": 400, "food": 500, "iron": 300, "prestige": 10, "xp": 30,
    },
    "grand": {
        "title": "👑 BARCHA VAZIFALAR GRAND-BONUSI",
        "desc": "Bugungi barcha 4 ta vazifani muvaffaqiyatli yakunlang",
        "target": 4,
        "reward_desc": "+2,000 🪙 | +4,000 🌾 | +1,500 ⛓️ | +5 🛡️ | +15 🔥 | +40 🏆",
        "gold": 2000, "food": 4000, "iron": 1500, "prestige": 40, "xp": 100,
        "special_troops": 5, "dragon_power": 15,
    }
}


UNIT_NAMES_UZ = {
    "infantry": "Piyoda",
    "archers": "Kamonchi",
    "cavalry": "Otliq",
    "spearmen": "Nayzachi",
    "special_troops": "Maxsus Gvardiya",
    "catapults": "Katapulta",
    "siege_towers": "Qamal Minorasi",
}


def format_streak_calendar(current_streak: int, claimed_today: bool) -> str:
    """7 kunlik kirish taqvimini chiroyli vizual ko'rinishda shakllantirish"""
    lines = []
    for day in range(1, 8):
        info = STREAK_REWARDS[day]
        if day < current_streak or (day == current_streak and claimed_today):
            status = "✅ (Olingan)"
        elif day == current_streak and not claimed_today:
            status = "🎁 (Bugun oling!)"
        elif claimed_today and day == ((current_streak % 7) + 1):
            status = "⏳ (Ertaga)"
        else:
            status = "🔒 (Kutilmoqda)"

        bonus_summary = f"{info['gold']:,}🪙 {info['food']:,}🌾 {info['iron']:,}⛓️"
        if info.get("troops"):
            t_parts = [f"+{cnt} {UNIT_NAMES_UZ.get(t_name, t_name)}" for t_name, cnt in info["troops"].items()]
            bonus_summary += f" | {', '.join(t_parts)}"
        if info.get("dragon_power"):
            bonus_summary += f" | 🔥+{info['dragon_power']} Ajdar"

        lines.append(f"• **{day}-kun:** {status} — _{bonus_summary}_")
    return "\n".join(lines)


async def claim_daily_bonus(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """7 kunlik uzluksiz kirish (Streak) tizimi"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    tashkent_now = datetime.utcnow() + timedelta(hours=5)
    today_str = tashkent_now.strftime("%Y-%m-%d")
    today_date = tashkent_now.date()

    # 1. Bugun allaqachon olinganmi?
    if user.last_streak_date == today_str:
        remaining_hours = 23 - tashkent_now.hour
        remaining_mins = 59 - tashkent_now.minute
        cal = format_streak_calendar(user.streak_count or 1, claimed_today=True)
        msg = (
            f"⏳ **BUGUNGI TUHFA ALLAQACHON QABUL QILINGAN!**\n\n"
            f"🔥 Sizning ketma-ket kirish ko'rsatkichingiz: **{user.streak_count}-kun**\n"
            f"Yangi sovg'a {remaining_hours} soat {remaining_mins} daqiqadan so'ng (ertaga) ochiladi.\n\n"
            f"📅 **7 KUNLIK TUHFALAR TAQVIMI:**\n{cal}\n\n"
            f"💡 _Har kuni botga kiring va 7-kunda Katta Ajdar Tuhfasini qo'lga kiriting!_"
        )
        return False, msg

    # 2. Yangi streak hisoblash
    streak_reset = False
    if user.last_streak_date:
        try:
            last_date = datetime.strptime(user.last_streak_date, "%Y-%m-%d").date()
            diff_days = (today_date - last_date).days
            if diff_days == 1:
                # Uzluksiz davom etmoqda
                new_streak = (user.streak_count or 0) + 1
                if new_streak > 7:
                    new_streak = 1  # 7-kundan so'ng yangi davr boshlanadi
            else:
                # Orada kun o'tkazib yuborilgan - qayta boshlanadi
                new_streak = 1
                streak_reset = True
        except Exception:
            new_streak = 1
    else:
        new_streak = 1

    reward = STREAK_REWARDS.get(new_streak, STREAK_REWARDS[1])

    # 3. Resurslar va sovrinlarni taqsimlash
    user.streak_count = new_streak
    user.last_streak_date = today_str
    user.last_daily_bonus = datetime.utcnow()

    # Muddatli Premium / VIP status muddatini tekshirish
    now_utc = datetime.utcnow()
    if user.vip_until and user.vip_until <= now_utc:
        if user.vip_tier in ("noble", "starter", "premium_pass"):
            user.vip_tier = None
        user.vip_until = None

    user.gold = (user.gold or 0) + reward["gold"]
    user.food = (user.food or 0) + reward["food"]
    user.iron = (user.iron or 0) + reward["iron"]
    user.prestige = (user.prestige or 0) + reward["prestige"]
    user.xp = (user.xp or 0) + reward["xp"]
    track_user_gold_gain(user, reward["gold"])
    track_user_prestige_gain(user, reward["prestige"])

    # VIP faol muddat davomida qo'shimcha kunlik VIP resurs sovg'asi (0 Pay-To-Win)
    premium_bonus_msg = ""
    has_active_premium = bool(
        (user.vip_until and user.vip_until > now_utc)
        or (user.vip_until is None and user.vip_tier in ("noble", "knight", "lord", "dragonlord", "sovereign"))
    )
    if has_active_premium:
        from config import DONATE_TIERS, PREMIUM_PASS_CONFIG
        tier_cfg = DONATE_TIERS.get(user.vip_tier or "", {})
        p_gold = int(tier_cfg.get("daily_bonus_gold") or PREMIUM_PASS_CONFIG.get("daily_bonus_gold", 300))
        p_food = int(tier_cfg.get("daily_bonus_food") or PREMIUM_PASS_CONFIG.get("daily_bonus_food", 600))
        p_iron = int(tier_cfg.get("daily_bonus_iron") or PREMIUM_PASS_CONFIG.get("daily_bonus_iron", 200))
        tier_label = tier_cfg.get("name", "VIP Homiy")
        user.gold = (user.gold or 0) + p_gold
        user.food = (user.food or 0) + p_food
        user.iron = (user.iron or 0) + p_iron
        track_user_gold_gain(user, p_gold)
        premium_bonus_msg = (
            f"\n👑 **{tier_label} — Kunlik VIP Sovg'asi:** "
            f"+{p_gold:,} 🪙 Oltin, +{p_food:,} 🌾 Bug'doy, +{p_iron:,} ⛓️ Temir"
        )

    # Askarlarni qo'shish
    troops_msg = ""
    if reward.get("troops"):
        army = await get_user_army(session, user.id)
        if army:
            for t_type, count in reward["troops"].items():
                if hasattr(army, t_type):
                    setattr(army, t_type, (getattr(army, t_type) or 0) + count)
            troops_msg = f"\n{reward.get('extra_desc', '')}"

    # Ajdar quvvati
    dragon_msg = ""
    if reward.get("dragon_power"):
        dragons = await get_user_dragons(session, user.id)
        if dragons:
            best_dragon = max(dragons, key=lambda d: d.power)
            max_p = get_max_dragon_power(best_dragon.level, best_dragon.stage, best_dragon.artifact_code, best_dragon.name, best_dragon.grade)
            best_dragon.power = min(max_p, (best_dragon.power or 0) + reward["dragon_power"])
            best_dragon.hunger = min(100, (best_dragon.hunger or 50) + 40)
            dragon_msg = f"\n🐉 Ajdaringiz ({best_dragon.name}) to'yintirildi: +{reward['dragon_power']} quvvat!"

    # Level up tekshirish
    from core.leveling import check_user_level_up
    lvl_up, new_lvl, lvl_msg = check_user_level_up(user)
    extra_lvl = f"\n\n{lvl_msg}" if lvl_up else ""

    await session.commit()

    cal = format_streak_calendar(new_streak, claimed_today=True)

    reset_note = "⚠️ _Kechagi kun o'tkazib yuborilgani sababli streak 1-kundan qayta boshlandi._\n\n" if streak_reset else ""

    success_msg = (
        f"🎁 **KUNLIK QIROL TUHFASI QABUL QILINDI!**\n\n"
        f"{reset_note}"
        f"🔥 **{reward['title']}** (Streak: {new_streak}/7)\n\n"
        f"• 🪙 Oltin: **+{reward['gold']:,}**\n"
        f"• 🌾 Oziq-ovqat: **+{reward['food']:,}**\n"
        f"• ⛓️ Temir: **+{reward['iron']:,}**\n"
        f"• 🏆 Nufuz: **+{reward['prestige']:,}**\n"
        f"• ⭐ Tajriba: **+{reward['xp']:,} XP**"
        f"{premium_bonus_msg}"
        f"{troops_msg}"
        f"{dragon_msg}"
        f"{extra_lvl}\n\n"
        f"📅 **7 KUNLIK TAQVIM:**\n{cal}\n\n"
        f"💡 _Ertaga kirib navbatdagi sovg'ani olishni unutmang!_"
    )
    return True, success_msg


async def open_daily_lucky_chest(session: AsyncSession, user_id: int) -> Tuple[bool, str, Optional[dict]]:
    """Qirollik Omad Sandig'i (olib tashlangan)"""
    return False, "⚠️ Qirollik omad sandig'i tizimi olib tashlangan.", None


async def get_daily_quests_data(session: AsyncSession, user: models.User) -> dict:
    """Kunlik faollik vazifalari holatini hisoblash"""
    await check_and_reset_daily_limits(session, user)

    claimed_map = {}
    if getattr(user, "daily_quests_claimed_json", None):
        try:
            claimed_map = json.loads(user.daily_quests_claimed_json or "{}")
        except Exception:
            claimed_map = {}

    duel_cnt = getattr(user, "daily_duel_count", 0) or 0
    citadel_cnt = (getattr(user, "daily_quiz_count", 0) or 0) + (getattr(user, "daily_council_count", 0) or 0)
    recruit_cnt = getattr(user, "daily_recruit_count", 0) or 0
    caravan_cnt = (
        (getattr(user, "daily_caravan_send_count", 0) or 0) +
        (getattr(user, "daily_bandit_count", 0) or 0) +
        (getattr(user, "daily_caravan_raid_count", 0) or 0)
    )

    quests = {
        "duel": {
            **DAILY_ACTIVITY_QUESTS["duel"],
            "current": min(1, duel_cnt),
            "is_done": duel_cnt >= 1,
            "is_claimed": claimed_map.get("duel", False),
        },
        "citadel": {
            **DAILY_ACTIVITY_QUESTS["citadel"],
            "current": min(1, citadel_cnt),
            "is_done": citadel_cnt >= 1,
            "is_claimed": claimed_map.get("citadel", False),
        },
        "recruit": {
            **DAILY_ACTIVITY_QUESTS["recruit"],
            "current": min(1, recruit_cnt),
            "is_done": recruit_cnt >= 1,
            "is_claimed": claimed_map.get("recruit", False),
        },
        "caravan": {
            **DAILY_ACTIVITY_QUESTS["caravan"],
            "current": min(1, caravan_cnt),
            "is_done": caravan_cnt >= 1,
            "is_claimed": claimed_map.get("caravan", False),
        },
    }

    done_count = sum(1 for q in quests.values() if q["is_done"])
    grand_done = (done_count >= 4)
    grand_claimed = claimed_map.get("grand", False)

    quests["grand"] = {
        **DAILY_ACTIVITY_QUESTS["grand"],
        "current": done_count,
        "is_done": grand_done,
        "is_claimed": grand_claimed,
    }

    return {
        "quests": quests,
        "done_count": done_count,
        "total_count": 4,
        "grand_done": grand_done,
        "grand_claimed": grand_claimed,
    }


async def claim_daily_quest_reward(session: AsyncSession, user_id: int, quest_key: str) -> Tuple[bool, str]:
    """Kunlik faollik vazifasi mukofotini qabul qilish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    if quest_key not in DAILY_ACTIVITY_QUESTS:
        return False, "Bunday vazifa mavjud emas."

    q_data = await get_daily_quests_data(session, user)
    quest_info = q_data["quests"].get(quest_key)
    if not quest_info:
        return False, "Vazifa ma'lumotlari topilmadi."

    if quest_info["is_claimed"]:
        return False, "Bu vazifa mukofoti bugun allaqachon qabul qilingan."

    if not quest_info["is_done"]:
        return False, "Bu vazifa hali bajarilmagan! Avval shartini bajaring."

    # Mukofotni berish
    claimed_map = {}
    if getattr(user, "daily_quests_claimed_json", None):
        try:
            claimed_map = json.loads(user.daily_quests_claimed_json or "{}")
        except Exception:
            claimed_map = {}

    # Mukofotni hisoblash (Catch-up bonusi bilan)
    from core.anti_cheat import get_catchup_multiplier
    catchup_mult, is_catchup = get_catchup_multiplier(user.level or 1)

    r_gold = int(quest_info.get("gold", 0) * catchup_mult)
    r_food = int(quest_info.get("food", 0) * catchup_mult)
    r_iron = int(quest_info.get("iron", 0) * catchup_mult)
    r_prestige = int(quest_info.get("prestige", 0) * catchup_mult)
    r_xp = int(quest_info.get("xp", 0) * catchup_mult)

    user.gold = (user.gold or 0) + r_gold
    user.food = (user.food or 0) + r_food
    user.iron = (user.iron or 0) + r_iron
    user.prestige = (user.prestige or 0) + r_prestige
    user.xp = (user.xp or 0) + r_xp
    if r_gold > 0:
        track_user_gold_gain(user, r_gold)
    if r_prestige > 0:
        track_user_prestige_gain(user, r_prestige)

    army = await get_user_army(session, user.id)
    extra_units = []
    if army:
        if quest_info.get("infantry"):
            army.infantry = (army.infantry or 0) + quest_info["infantry"]
            extra_units.append(f"+{quest_info['infantry']} Piyoda")
        if quest_info.get("special_troops"):
            army.special_troops = (army.special_troops or 0) + quest_info["special_troops"]
            extra_units.append(f"+{quest_info['special_troops']} Maxsus Gvardiya")

    dp_msg = ""
    if quest_info.get("dragon_power"):
        dragons = await get_user_dragons(session, user.id)
        if dragons:
            best_dragon = max(dragons, key=lambda d: d.power)
            max_p = get_max_dragon_power(best_dragon.level, best_dragon.stage, best_dragon.artifact_code, best_dragon.name, best_dragon.grade)
            best_dragon.power = min(max_p, (best_dragon.power or 0) + quest_info["dragon_power"])
            best_dragon.hunger = min(100, (best_dragon.hunger or 50) + 30)
            dp_msg = f"\n🐉 Ajdaringiz ({best_dragon.name}) quvvati: +{quest_info['dragon_power']}!"

    claimed_map[quest_key] = True
    user.daily_quests_claimed_json = json.dumps(claimed_map)

    from core.leveling import check_user_level_up
    lvl_up, new_lvl, lvl_msg = check_user_level_up(user)
    extra_lvl = f"\n\n{lvl_msg}" if lvl_up else ""

    await session.commit()

    reward_summary = []
    if r_gold:
        bonus_tag = " _(Catch-up +35%)_" if is_catchup else ""
        reward_summary.append(f"• 🪙 Oltin: **+{r_gold:,}**{bonus_tag}")
    if r_food:
        reward_summary.append(f"• 🌾 Oziq-ovqat: **+{r_food:,}**")
    if r_iron:
        reward_summary.append(f"• ⛓️ Temir: **+{r_iron:,}**")
    if r_prestige:
        reward_summary.append(f"• 🏆 Nufuz: **+{r_prestige:,}**")
    if r_xp:
        reward_summary.append(f"• ⭐ Tajriba: **+{r_xp:,} XP**")
    if extra_units:
        reward_summary.append(f"• 🛡️ Qo'shin: **{', '.join(extra_units)}**")
    if is_catchup:
        reward_summary.append("• 🚀 **Catch-up Faol:** Siz yangi lord bo'lganingiz sababli mukofotlar +35% oshirildi!")

    msg = (
        f"🎯 **VAZIFA MUKOFOTI QABUL QILINDI!**\n\n"
        f"📋 **{quest_info['title']}**\n\n"
        f"🎁 **Taqdim etilgan boyliklar:**\n"
        f"{chr(10).join(reward_summary)}"
        f"{dp_msg}"
        f"{extra_lvl}\n\n"
        f"⚔️ _Barcha vazifalarni yakunlab Katta Grand-Bonusni qo'lga kiriting!_"
    )
    return True, msg


async def set_house_group_chat(session: AsyncSession, house_id: int, chat_id: int, chat_title: str) -> bool:
    """Xonadon rasmiy Telegram guruhini biriktirish"""
    house = await session.get(models.House, house_id)
    if not house:
        return False
    house.group_chat_id = chat_id
    house.group_title = chat_title
    await session.commit()
    return True


async def get_house_by_group_chat_id(session: AsyncSession, chat_id: int) -> Optional[models.House]:
    """Guruh chat ID si bo'yicha xonadonni topish"""
    res = await session.execute(select(models.House).where(models.House.group_chat_id == chat_id))
    return res.scalar_one_or_none()

# RESOURCE MARKET (IRON & FOOD) CRUD
# ============================================================

IRON_MARKET_PACKS = {
    "pack_1": {"gold": 500, "iron": 300, "title": "📦 Kichik Savdo Qopi (300 temir)"},
    "pack_2": {"gold": 1000, "iron": 700, "title": "🐎 Savdo Karvoni (700 temir, +100 bonus)"},
    "pack_3": {"gold": 2500, "iron": 1900, "title": "🚢 Dengiz Savdo Kemasi (1,900 temir, +400 bonus)"},
    "pack_4": {"gold": 5000, "iron": 4200, "title": "👑 Qirollik Savdo Floti (4,200 temir, +1,200 bonus)"},
}

FOOD_MARKET_PACKS = {
    "food_1": {"gold": 300, "food": 300, "title": "🌾 Kichik Don Qopi (300 oziq)"},
    "food_2": {"gold": 500, "food": 500, "title": "🌾 Savdo Karvoni (500 oziq)"},
    "food_3": {"gold": 1000, "food": 1050, "title": "🌾 Don Ombori Zaxirasi (1,050 oziq, +50 bonus)"},
    "food_4": {"gold": 2500, "food": 2700, "title": "🌾 Savdo Kemasi (2,700 oziq, +200 bonus)"},
    "food_5": {"gold": 5000, "food": 5500, "title": "🌾 Qirollik Zaxirasi (5,500 oziq, +500 bonus)"},
}


async def upgrade_iron_mine(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Temir konini keyingi darajaga ko'tarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    current_lvl = getattr(user, "iron_mine_level", 1) or 1
    if current_lvl >= 10:
        return False, "❌ Temir koningiz maksimal 10-darajaga yetgan! Tog'ning eng chuqur qatlamlarigacha qazilgan."

    next_lvl = current_lvl + 1
    gold_cost = current_lvl * 400
    food_cost = current_lvl * 250

    if user.gold < gold_cost or user.food < food_cost:
        return False, f"❌ Konni kuchaytirish uchun {gold_cost:,}🪙 oltin va {food_cost:,}🌾 oziq-ovqat kerak! (Sizda: {user.gold:,}🪙 / {user.food:,}🌾)"

    user.gold -= gold_cost
    user.food -= food_cost
    user.iron_mine_level = next_lvl
    user.prestige += max(1, (next_lvl * 10) // 4)
    user.xp += next_lvl * 50

    from core.leveling import check_user_level_up
    check_user_level_up(user)

    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="upgrade_iron_mine",
        details=f"⛓️ Temir konini {next_lvl}-darajaga ko'tardi",
        amount_gold=-gold_cost,
        amount_food=-food_cost,
    )

    await session.commit()
    return True, f"🎉 TABRIKLAYMIZ! Temir koni {next_lvl}-darajaga ko'tarildi! (+{next_lvl*50}⛓️ temir/soat ishlab chiqariladi)"


async def buy_iron_with_gold(session: AsyncSession, user_id: int, pack_code_or_gold: Any) -> Tuple[bool, str]:
    """Bozordan oltin evaziga tayyor temir xarid qilish (paket kodi yoki ixtiyoriy oltin miqdori)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    if isinstance(pack_code_or_gold, str) and pack_code_or_gold in IRON_MARKET_PACKS:
        pack = IRON_MARKET_PACKS[pack_code_or_gold]
        gold_cost = pack["gold"]
        iron_amount = pack["iron"]
    else:
        try:
            gold_cost = int(pack_code_or_gold)
        except (ValueError, TypeError):
            return False, "Noto'g'ri tovar yoki oltin miqdori tanlandi."

        if gold_cost < 50:
            return False, "❌ Minimal xarid miqdori — 50🪙 oltin!"

        # Muvozanatli stavkalar (IRON_MARKET_PACKS bilan mos, arbitraj yo'q: < 1.0)
        if gold_cost >= 5000:
            multiplier = 0.84
        elif gold_cost >= 2500:
            multiplier = 0.76
        elif gold_cost >= 1000:
            multiplier = 0.70
        else:
            multiplier = 0.60

        iron_amount = int(gold_cost * multiplier)

    if (user.gold or 0) < gold_cost:
        return False, f"❌ Xarid uchun yetarli oltin yo'q!\nKerak: {gold_cost:,}🪙 (Sizda: {user.gold:,}🪙)"

    user.gold -= gold_cost
    user.iron = (user.iron or 0) + iron_amount
    await session.commit()
    return True, f"✅ Bitim muvaffaqiyatli! -{gold_cost:,}🪙 ➡️ +{iron_amount:,}⛓️ temir omboringizga yetkazildi."


async def buy_food_with_gold(session: AsyncSession, user_id: int, pack_code_or_gold: Any) -> Tuple[bool, str]:
    """Bozordan oltin evaziga tayyor oziq-ovqat (don) xarid qilish (muvozanatli narxda)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    # 1. Agar to'plam kodi uzatilgan bo'lsa (masalan, food_1, food_2...)
    if isinstance(pack_code_or_gold, str) and pack_code_or_gold in FOOD_MARKET_PACKS:
        pack = FOOD_MARKET_PACKS[pack_code_or_gold]
        gold_cost = pack["gold"]
        food_amount = pack["food"]
    else:
        # 2. Agar foydalanuvchi ixtiyoriy oltin miqdorini kiritgan bo'lsa
        try:
            gold_cost = int(pack_code_or_gold)
        except (ValueError, TypeError):
            return False, "Noto'g'ri tovar yoki oltin miqdori tanlandi."

        if gold_cost < 50:
            return False, "❌ Minimal xarid miqdori — 50🪙 oltin!"

        # Muvozanatli stavkalar (arbitraj va cheksiz oltin botini to'sish uchun):
        if gold_cost >= 5000:
            multiplier = 1.10
        elif gold_cost >= 2500:
            multiplier = 1.08
        elif gold_cost >= 1000:
            multiplier = 1.05
        else:
            multiplier = 1.0

        food_amount = int(gold_cost * multiplier)

    if (user.gold or 0) < gold_cost:
        return False, f"❌ Xarid uchun yetarli oltin yo'q!\nKerak: {gold_cost:,}🪙 (Sizda: {user.gold:,}🪙)"

    user.gold -= gold_cost
    user.food = (user.food or 0) + food_amount
    await session.commit()
    return True, f"✅ Bitim muvaffaqiyatli!\n\n💰 Sarflandi: -{gold_cost:,}🪙 Oltin\n🌾 Olingan: +{food_amount:,}🌾 Oziq-ovqat\n📦 Yangi zaxirangiz: {user.food:,}🌾 oziq, {user.gold:,}🪙 oltin."


async def upgrade_grain_mill(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Don tegirmonini (Grain Mill) keyingi darajaga ko'tarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    current_lvl = getattr(user, "grain_mill_level", 1) or 1
    if current_lvl >= 10:
        return False, "❌ Don tegirmoni maksimal 10-darajaga yetgan! Butun vodiy donlari sizning tegirmoningizda yanchilmoqda."

    next_lvl = current_lvl + 1
    gold_cost = current_lvl * 350
    iron_cost = current_lvl * 200

    if (user.gold or 0) < gold_cost or (user.iron or 0) < iron_cost:
        return False, f"❌ Tegirmonni kuchaytirish uchun {gold_cost:,}🪙 oltin va {iron_cost:,}⛓️ temir kerak! (Sizda: {user.gold:,}🪙 / {user.iron:,}⛓️)"

    user.gold -= gold_cost
    user.iron -= iron_cost
    user.grain_mill_level = next_lvl
    user.prestige = (user.prestige or 0) + 3
    user.xp = (user.xp or 0) + next_lvl * 25

    from core.leveling import check_user_level_up
    check_user_level_up(user)

    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="upgrade_grain_mill",
        details=f"🌾 Don tegirmonini {next_lvl}-darajaga ko'tardi",
        amount_gold=-gold_cost,
        amount_iron=-iron_cost,
    )

    await session.commit()
    return True, f"🎉 TABRIKLAYMIZ! Don tegirmoni {next_lvl}-darajaga ko'tarildi! (+{next_lvl*75}🌾 oziq-ovqat/soat ishlab chiqariladi)"


def get_castle_upgrade_cost(current_lvl: int) -> Tuple[int, int, int]:
    """Qal'a istehkomini ko'tarish narxini config'dan qaytaradi: (gold, iron, food)"""
    import config
    c_cfg = getattr(config, "BUILDINGS_CONFIG", {}).get("castle_keep", {})
    lvl = max(1, int(current_lvl or 1))
    gold_cost = lvl * int(c_cfg.get("gold_per_level", 1000))
    iron_cost = lvl * int(c_cfg.get("iron_per_level", 750))
    food_cost = lvl * int(c_cfg.get("food_per_level", 0))
    return gold_cost, iron_cost, food_cost


async def upgrade_castle_keep(session: AsyncSession, user_id: int, territory_id: int) -> Tuple[bool, str]:
    """Qal'a qasrini (Keep Tier) 1 dan 5 gacha ko'tarish"""
    import config
    user = await get_user_any(session, user_id)
    territory = await session.get(models.Territory, territory_id)
    if not user or not territory:
        return False, "Foydalanuvchi yoki qal'a topilmadi."

    if territory.owner_house_id != user.house_id and territory.conquered_by_user_id != user.id:
        return False, "❌ Siz faqat o'z xonadoningizga yoki o'zingizga tegishli qal'alarni kengaytira olasiz!"

    c_cfg = getattr(config, "BUILDINGS_CONFIG", {}).get("castle_keep", {})
    max_lvl = int(c_cfg.get("max_level", 5))
    current_lvl = getattr(territory, "castle_level", 1) or 1
    if current_lvl >= max_lvl:
        return False, f"❌ Qal'a maksimal {max_lvl}-darajaga (Afsonaviy Istehkom) yetgan!"

    next_lvl = current_lvl + 1
    gold_cost, iron_cost, food_cost = get_castle_upgrade_cost(current_lvl)

    if (user.gold or 0) < gold_cost or (user.iron or 0) < iron_cost or (user.food or 0) < food_cost:
        return False, f"❌ Qal'ani {next_lvl}-bosqichga ko'tarish uchun {gold_cost:,}🪙 oltin va {iron_cost:,}⛓️ temir kerak! (Sizda: {user.gold:,}🪙 / {user.iron:,}⛓️)"

    user.gold -= gold_cost
    user.iron -= iron_cost
    user.food = max(0, (user.food or 0) - food_cost)
    territory.castle_level = next_lvl
    territory.defense = (territory.defense or 0) + int(c_cfg.get("defense_per_level", 300))
    
    # Baza daromadlarini map_data kanoniga muvofiq saqlash (ustiga qayta ko'paytirilmaydi)
    from data.map_data import TERRITORIES_DATA
    canon_info = TERRITORIES_DATA.get(territory.code, {})
    if canon_info:
        territory.gold_income = canon_info.get("gold_income", territory.gold_income)
        territory.food_income = canon_info.get("food_income", territory.food_income)
        territory.iron_income = canon_info.get("iron_income", territory.iron_income)
        territory.castle_tier = canon_info.get("castle_tier", territory.castle_tier)
    else:
        # Yangi ochilgan yoki custom qal'alar uchun Level bo'yicha me'yoriy o'sish (Tier 3 dan boshlanadi)
        custom_std = CUSTOM_CASTLE_LEVEL_STANDARDS.get(next_lvl, CUSTOM_CASTLE_LEVEL_STANDARDS[5])
        territory.gold_income = custom_std["gold"]
        territory.food_income = custom_std["food"]
        territory.iron_income = custom_std["iron"]
        territory.castle_tier = custom_std["tier"]

    user.xp = (user.xp or 0) + next_lvl * 30

    from core.leveling import check_user_level_up
    check_user_level_up(user)

    await log_player_activity(
        session=session,
        user_id=user.id,
        action_type="upgrade_castle",
        details=f"🏰 {territory.name} qal'asini Tier {next_lvl} darajaga ko'tardi",
        amount_gold=-gold_cost,
        amount_iron=-iron_cost,
    )

    await session.commit()
    return True, f"🏰 TABRIKLAYMIZ! {territory.name} qal'asi {next_lvl}-bosqichga (Tier {next_lvl}) ko'tarildi!\n🛡️ Mudofaa: +300\n💰 Soatlik daromad: +25%"


async def upgrade_castle_fortification(session: AsyncSession, user_id: int, territory_id: int) -> Tuple[bool, str]:
    """Qal'a istehkomini ko'tarish (upgrade_castle_keep uchun alias)"""
    return await upgrade_castle_keep(session, user_id, territory_id)


async def upgrade_building(session: AsyncSession, user_id: int, building_type: str) -> Tuple[bool, str]:
    """Inshoot darajasini ko'tarish (mine / mill)"""
    b_key = (building_type or "").strip().lower()
    if b_key in ("mine", "iron_mine"):
        return await upgrade_iron_mine(session, user_id)
    if b_key in ("mill", "grain_mill"):
        return await upgrade_grain_mill(session, user_id)
    return False, "Noma'lum inshoot turi."


async def release_user_dragon(session: AsyncSession, user_id: int, dragon_id: int) -> Tuple[bool, str]:
    """Ajdardan voz kechish (tashlash) va uyani bo'shatish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    dragon = await session.get(models.Dragon, dragon_id) if (dragon_id and dragon_id <= 2147483647) else None
    if not dragon or dragon.user_id != user.id:
        u_dragons = await get_user_dragons(session, user.id)
        if u_dragons:
            dragon = u_dragons[0]
        else:
            return False, "❌ Ajdar topilmadi yoki u allaqachon tashlangan."

    # Qal'alardagi qo'riqchilik ro'yxatidan tozalash
    t_res = await session.execute(select(models.Territory))
    for terr in t_res.scalars().all():
        if terr.reinforcements_json:
            try:
                r_data = json.loads(terr.reinforcements_json)
                changed = False
                if "stationed_dragons" in r_data and isinstance(r_data["stationed_dragons"], list):
                    orig_len = len(r_data["stationed_dragons"])
                    r_data["stationed_dragons"] = [st for st in r_data["stationed_dragons"] if st.get("dragon_id") != dragon.id]
                    if len(r_data["stationed_dragons"]) != orig_len:
                        changed = True
                if "stationed_dragon" in r_data and r_data["stationed_dragon"].get("dragon_id") == dragon.id:
                    if r_data.get("stationed_dragons"):
                        r_data["stationed_dragon"] = max(r_data["stationed_dragons"], key=lambda d: d.get("power", 0))
                    else:
                        del r_data["stationed_dragon"]
                    changed = True
                if changed:
                    terr.reinforcements_json = json.dumps(r_data)
            except Exception:
                pass

    # Ajdarlar duelidagi tashqi kalit (FK) bog'lanishlarini tozalash
    await session.execute(
        update(models.DragonDuel)
        .where(models.DragonDuel.defender_dragon_id == dragon.id)
        .values(defender_dragon_id=None)
    )
    await session.execute(
        delete(models.DragonDuel).where(models.DragonDuel.challenger_dragon_id == dragon.id)
    )

    dragon_name = dragon.name
    await session.delete(dragon)
    await session.commit()
    return True, f"🗑️ **{dragon_name}** tashlandi (ozod qilindi)! Bo'shagan o'ringa yangi ajdar xarid qilishingiz mumkin."


async def reset_entire_game(session: AsyncSession) -> None:
    """Butun o'yin ma'lumotlarini 0 ga tushirish (yangi mavsum / to'liq restart)"""
    from data.houses_data import HOUSES_DATA
    from data.map_data import TERRITORIES_DATA

    # 1. Hududlarni (qal'alarni) boshlang'ich holatiga qaytarish va tashqi kalitlarni uzish
    terrs_res = await session.execute(select(models.Territory))
    all_terrs = terrs_res.scalars().all()
    tier_defaults = {
        1: {"gold": 1000, "food": 2000, "iron": 900},
        2: {"gold": 600, "food": 1600, "iron": 520},
        3: {"gold": 380, "food": 1100, "iron": 340},
    }
    for t in all_terrs:
        t_info = TERRITORIES_DATA.get(t.code, {})
        t.owner_house_id = t_info.get("initial_owner_id", t.owner_house_id)
        tier_val = t_info.get("castle_tier", getattr(t, "castle_tier", 2) or 2)
        d_inc = tier_defaults.get(tier_val, tier_defaults[2])
        t.gold_income = t_info.get("gold_income", d_inc["gold"])
        t.food_income = t_info.get("food_income", d_inc["food"])
        t.iron_income = t_info.get("iron_income", d_inc["iron"])
        t.castle_tier = tier_val
        t.garrison_infantry = t_info.get("garrison_infantry", 200)
        t.garrison_archers = t_info.get("garrison_archers", 100)
        t.garrison_cavalry = t_info.get("garrison_cavalry", 50)
        t.garrison_spearmen = t_info.get("garrison_spearmen", 50)
        t.defense = t_info.get("defense", 500)
        t.castle_level = 1
        t.wildfire_count = 0
        t.gates_compromised_until = None
        t.last_tax_collected_at = None
        t.reinforcements_json = None
        t.conquered_by_user_id = None

    # 2. Xonadonlarni boshlang'ich holatiga qaytarish va lord_user_id ni tozalash
    houses_res = await session.execute(select(models.House))
    all_houses = houses_res.scalars().all()
    custom_house_ids = []
    for h in all_houses:
        h.lord_user_id = None
        h.lord_elected_at = None
        if h.code not in HOUSES_DATA and (h.id or 0) > 50:
            custom_house_ids.append(h.id)
            continue
        h_info = HOUSES_DATA.get(h.code, {})
        h.gold = h_info.get("starting_gold", 5000)
        h.food = h_info.get("starting_food", 10000)
        h.iron = h_info.get("starting_iron", 2000)
        h.prestige = h_info.get("prestige", 100)

    # 3. Eski mavsumdan qolgan barcha pending donat so'rovlarini yopish (yangi mavsumda tasdiqlab bo'lmasligi uchun)
    await session.execute(
        update(models.DonationRequest)
        .where(models.DonationRequest.status == "pending")
        .values(
            status="rejected",
            admin_notes="Eski mavsum yakunlandi — restart oldidan avtomatik yopildi.",
            reviewed_at=datetime.utcnow(),
        )
    )

    # PostgreSQL uchun eskirgan cheklovlarni (FK constraints) xavfsiz olib tashlash
    try:
        bind = session.bind
        if bind and "sqlite" not in getattr(bind.dialect, "name", "").lower():
            for drop_sql in [
                "ALTER TABLE donation_requests DROP CONSTRAINT IF EXISTS donation_requests_user_id_fkey;",
                "ALTER TABLE donation_requests ALTER COLUMN user_id DROP NOT NULL;",
                "ALTER TABLE hall_of_fame DROP CONSTRAINT IF EXISTS hall_of_fame_king_user_id_fkey;",
                "ALTER TABLE territories DROP CONSTRAINT IF EXISTS territories_conquered_by_user_id_fkey;",
                "ALTER TABLE tournaments DROP CONSTRAINT IF EXISTS tournaments_winner_user_id_fkey;",
            ]:
                try:
                    async with session.begin_nested():
                        await session.execute(text(drop_sql))
                except Exception:
                    pass
    except Exception as e:
        logger.warning(f"FK constraint drop check in reset_entire_game: {e}")

    # 4. Foydalanuvchilar bilan bog'langan doimiy jadvallar tashqi kalitlarini tozalash
    await session.execute(update(models.Territory).values(conquered_by_user_id=None, last_tax_collected_at=None, gates_compromised_until=None, reinforcements_json=None, wildfire_count=0, castle_level=1))
    await session.execute(update(models.House).values(lord_user_id=None, lord_elected_at=None))
    await session.execute(update(models.HallOfFame).values(king_user_id=None, top_so_user_id=None))
    await session.execute(update(models.Tournament).values(winner_user_id=None))
    for fk_model in (models.DonationRequest, models.PaymentTransaction):
        try:
            async with session.begin_nested():
                await session.execute(update(fk_model).values(user_id=None))
        except Exception:
            pass

    await session.flush()

    # 5. Bog'langan barcha jadvallarni ketma-ket (child -> parent tartibida) tozalash
    table_models = [
        models.DailyDragonTournamentParticipant,
        models.DailyDragonTournament,
        models.DailyEventParticipant,
        models.DailyScheduledEvent,
        models.DragonDuel,
        models.TournamentBet,
        models.TournamentParticipant,
        models.Tournament,
        models.GuildQuestProgress,
        models.GuildQuest,
        models.GuildTreasuryTransaction,
        models.GuildApplication,
        models.GuildCooldown,
        models.GuildLog,
        models.GuildMember,
        models.Guild,
        models.SeasonRewardClaim,
        models.SeasonPlayerState,
        models.UserCosmetic,
        models.TradeCaravan,
        models.HouseTrade,
        models.SpyMission,
        models.BattleMarch,
        models.Building,
        models.BattleReport,
        models.QuestProgress,
        models.RavenMessage,
        models.Duel,
        models.Dragon,
        models.HouseVote,
        models.Transaction,
        models.War,
        models.Alliance,
        models.Artifact,
        models.NightKingContribution,
        models.Character,
        models.Army,
        models.HouseMember,
        models.IronBank,
        models.MissionClaim,
        models.MissionProgress,
        models.NavalBattleReport,
        models.UserFleet,
        models.UserSectionMedia,
        models.UserProfileExtra,
        models.UserAchievement,
        models.SeasonTopBonus,
        models.HallOfFame,
        models.PromoCodeUsage,
    ]
    for tm in table_models:
        try:
            async with session.begin_nested():
                await session.execute(delete(tm))
        except Exception as te:
            logger.warning(f"reset_entire_game delete warning on {tm.__tablename__}: {te}")

    # O'yinchilarning akkaunti saqlanadi; xonadon, resurslar, reytinglar, VIP, binolar va limitlar 0 ga tushiriladi
    await session.execute(
        update(models.User).values(
            house_id=None,
            rank="member",
            gold=0,
            food=0,
            iron=0,
            prestige=0,
            xp=0,
            level=1,
            vip_tier=None,
            vip_until=None,
            custom_photo_file_id=None,
            custom_video_file_id=None,
            custom_audio_file_id=None,
            custom_audio_title=None,
            avatar_frame=None,
            castle_skin=None,
            dragon_skin=None,
            message_effect=None,
            referred_by_id=None,
            royal_decree_count=0,
            has_starter_pack=False,
            iron_mine_level=1,
            grain_mill_level=1,
            peace_shield_until=None,
            equipped_artifact_id=None,
            streak_count=0,
            last_streak_date="",
            last_daily_bonus=None,
            daily_chest_date="",
            daily_quests_claimed_json="{}",
            castle_taxes_json="{}",
            daily_limit_date="",
            weekly_limit_date="",
            daily_gold_earned=0,
            daily_prestige_earned=0,
            weekly_gold_earned=0,
            weekly_prestige_earned=0,
            title=None,
            custom_status=None,
            daily_quiz_count=0,
            daily_council_count=0,
            daily_secret_quest_count=0,
            daily_donation_count=0,
            daily_story_quest_count=0,
            daily_rank_quest_count=0,
            daily_ww_attack_count=0,
            daily_bandit_count=0,
            daily_plague_count=0,
            daily_duel_count=0,
            daily_recruit_count=0,
            daily_caravan_send_count=0,
            daily_caravan_raid_count=0,
            daily_spy_scout_count=0,
            daily_spy_sabotage_count=0,
            daily_spy_gates_count=0,
            daily_ai_requests_count=0,
        )
    )

    try:
        async with session.begin_nested():
            await session.execute(
                delete(models.EventState).where(
                    models.EventState.event_name.in_(["last_weekly_leaderboard", "last_war_recap"])
                )
            )
    except Exception as ev_err:
        logger.warning(f"reset_entire_game EventState clear warning: {ev_err}")

    if custom_house_ids:
        try:
            async with session.begin_nested():
                await session.execute(
                    update(models.User)
                    .where(models.User.house_id.in_(custom_house_ids))
                    .values(house_id=None)
                )
                await session.execute(delete(models.Territory).where(models.Territory.owner_house_id.in_(custom_house_ids)))
                await session.execute(delete(models.House).where(models.House.id.in_(custom_house_ids)))
        except Exception as he:
            logger.warning(f"reset_entire_game custom house delete warning: {he}")

    # Boshlang'ich faol turnirni qayta tiklash
    new_tourney = models.Tournament(
        name="Qirol Qo'li Turniri #1",
        status="active",
        prize_pool=6250,
        details="Qirollikning eng qudratli ritsarlari jangi! G'olibga 70% xazina va 'Qirollik Chempioni' sharafli unvoni beriladi.",
        created_at=datetime.utcnow()
    )
    session.add(new_tourney)

    await session.commit()



async def get_player_conquered_castles_summary(session: AsyncSession) -> Dict[str, Any]:
    """Admin paneli uchun: qaysi o'yinchi nechta va qaysi qalalarni egallaganligi to'liq hisoboti"""
    # 1. Barcha hududlar (qalalar)
    terrs_res = await session.execute(
        select(models.Territory).order_by(models.Territory.name)
    )
    all_terrs = terrs_res.scalars().all()

    # 2. Barcha foydalanuvchilar
    users_res = await session.execute(
        select(models.User)
    )
    all_users = {u.id: u for u in users_res.scalars().all()}
    users_by_tg = {u.telegram_id: u for u in all_users.values()}

    # 3. Barcha xonadonlar
    houses_res = await session.execute(
        select(models.House)
    )
    all_houses = {h.id: h for h in houses_res.scalars().all()}

    # 4. G'olib bo'lingan so'nggi jang hisobotlari
    reports_res = await session.execute(
        select(models.BattleReport)
        .where(models.BattleReport.result == "attacker_won")
        .order_by(desc(models.BattleReport.id))
    )
    battle_reports = reports_res.scalars().all()
    latest_conqueror_by_terr: Dict[int, int] = {}
    for r in battle_reports:
        if r.territory_id not in latest_conqueror_by_terr:
            latest_conqueror_by_terr[r.territory_id] = r.attacker_user_id

    # 5. O'yinchilar ro'yxatini shakllantirish
    player_stats: Dict[int, Dict[str, Any]] = {}

    def ensure_player_entry(usr: models.User) -> Dict[str, Any]:
        if usr.id not in player_stats:
            h = all_houses.get(usr.house_id)
            player_stats[usr.id] = {
                "user_id": usr.id,
                "telegram_id": usr.telegram_id,
                "name": usr.full_name or usr.username or f"Lord {usr.id}",
                "username": usr.username or "",
                "rank": usr.rank or "member",
                "house_name": h.name if h else "Xonadonsiz",
                "house_emoji": h.emoji if h else "🏰",
                "is_lord": bool(h and h.lord_user_id == usr.telegram_id),
                "total_castles": 0,
                "direct_conquests": 0,
                "conquered_castles": [],
                "house_castles": [],
                "castles": [],
            }
        return player_stats[usr.id]

    # Avval barcha ro'yxatdan o'tgan o'yinchilarni ro'yxatga kiritamiz
    for u in all_users.values():
        ensure_player_entry(u)

    npc_castles_count = 0
    player_castles_count = 0
    neutral_castles_count = 0
    all_castles_overview = []

    for t in all_terrs:
        tot_garrison = (
            (t.garrison_infantry or 0)
            + (t.garrison_archers or 0)
            + (t.garrison_cavalry or 0)
            + (t.garrison_spearmen or 0)
        )
        terr_dict = {
            "id": t.id,
            "code": t.code,
            "name": t.name,
            "castle_name": t.castle_name or "Qal'a",
            "region": t.region,
            "is_capital": bool(t.is_capital),
            "castle_level": t.castle_level or 1,
            "defense": t.defense or 0,
            "garrison_total": tot_garrison,
            "is_direct_conquest": False,
        }

        # Egalikni tekshirish
        conqueror_user = all_users.get(t.conquered_by_user_id) if getattr(t, "conquered_by_user_id", None) else None

        if not conqueror_user and t.id in latest_conqueror_by_terr:
            rep_uid = latest_conqueror_by_terr[t.id]
            rep_user = all_users.get(rep_uid)
            if rep_user and rep_user.house_id == t.owner_house_id:
                conqueror_user = rep_user

        owner_house = all_houses.get(t.owner_house_id) if t.owner_house_id else None

        holder_name = "Hech kim"
        holder_user_id = None
        is_direct = False

        if conqueror_user:
            terr_dict["is_direct_conquest"] = True
            is_direct = True
            entry = ensure_player_entry(conqueror_user)
            entry["total_castles"] += 1
            entry["direct_conquests"] += 1
            entry["conquered_castles"].append(terr_dict)
            entry["castles"].append(terr_dict)
            player_castles_count += 1
            holder_name = f"{conqueror_user.full_name} (⚔️ Fath etilgan)"
            holder_user_id = conqueror_user.id
        elif owner_house and not owner_house.is_npc:
            lord_user = users_by_tg.get(owner_house.lord_user_id) if owner_house.lord_user_id else None
            if not lord_user:
                for u in all_users.values():
                    if u.house_id == owner_house.id:
                        lord_user = u
                        break

            if lord_user:
                entry = ensure_player_entry(lord_user)
                entry["total_castles"] += 1
                entry["house_castles"].append(terr_dict)
                entry["castles"].append(terr_dict)
                player_castles_count += 1
                holder_name = f"{owner_house.emoji} {owner_house.name} ({lord_user.full_name})"
                holder_user_id = lord_user.id
            else:
                npc_castles_count += 1
                holder_name = f"{owner_house.emoji} {owner_house.name} (Bo'sh)"
        elif owner_house and owner_house.is_npc:
            npc_castles_count += 1
            holder_name = f"{owner_house.emoji} {owner_house.name} (NPC)"
        else:
            neutral_castles_count += 1
            holder_name = "Egasi yo'q"

        all_castles_overview.append({
            "id": t.id,
            "name": t.name,
            "castle_name": t.castle_name or "Qal'a",
            "region": t.region,
            "owner_house_name": owner_house.name if owner_house else "Egasi yo'q",
            "owner_house_emoji": owner_house.emoji if owner_house else "🏰",
            "holder_name": holder_name,
            "holder_user_id": holder_user_id,
            "is_direct_conquest": is_direct,
            "garrison_total": tot_garrison,
            "defense": t.defense or 0,
        })

    sorted_players = sorted(
        player_stats.values(),
        key=lambda x: (x["direct_conquests"], x["total_castles"], len(x["castles"])),
        reverse=True
    )
    conquerors_list = [p for p in sorted_players if p["direct_conquests"] > 0]

    return {
        "total_territories": len(all_terrs),
        "player_controlled": player_castles_count,
        "npc_controlled": npc_castles_count,
        "neutral_controlled": neutral_castles_count,
        "players": sorted_players,
        "conquerors": conquerors_list,
        "direct_conquests_total": sum(p["direct_conquests"] for p in conquerors_list),
        "castles_overview": all_castles_overview,
    }


# ============================================================
# WAR MODE / HARBIY HOLAT CRUD
# ============================================================

async def get_or_create_war_event(session: AsyncSession) -> models.EventState:
    """'war_mode' EventState yozuvini olish yoki yaratish"""
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "war_mode")
    )
    ev = res.scalar_one_or_none()
    if not ev:
        ev = models.EventState(
            event_name="war_mode",
            data_json=json.dumps({
                "auto_close_at": None,
                "duration_hours": None,
                "opened_by": None,
                "opened_at": None,
                "closed_at": None,
            }),
            is_active=False,  # Standart holat: Sulh (Urush yopiq)
            started_at=datetime.utcnow(),
        )
        session.add(ev)
        await session.commit()
    return ev


async def get_war_status(session: AsyncSession) -> Dict[str, Any]:
    """Joriy urush holatini olish (muddati o'tgan bo'lsa avto-yopish)"""
    ev = await get_or_create_war_event(session)
    data = {}
    try:
        data = json.loads(ev.data_json or "{}")
    except Exception:
        data = {}

    is_active = bool(ev.is_active)
    auto_close_str = data.get("auto_close_at")
    auto_close_at = None
    remaining_seconds = None

    if auto_close_str:
        try:
            auto_close_at = datetime.fromisoformat(auto_close_str)
            now = datetime.utcnow()
            diff = (auto_close_at - now).total_seconds()
            if diff <= 0 and is_active:
                # Muddat o'tgan, urushni yopamiz
                ev.is_active = False
                data["closed_at"] = now.isoformat()
                data["auto_close_at"] = None
                ev.data_json = json.dumps(data)
                await session.commit()
                is_active = False
                remaining_seconds = 0
            else:
                remaining_seconds = max(0, int(diff))
        except Exception:
            auto_close_at = None

    return {
        "is_active": is_active,
        "auto_close_at": auto_close_at,
        "remaining_seconds": remaining_seconds,
        "duration_hours": data.get("duration_hours"),
        "opened_by": data.get("opened_by"),
        "opened_at": data.get("opened_at"),
        "closed_at": data.get("closed_at"),
        "started_at": ev.started_at,
    }


async def set_war_status(
    session: AsyncSession,
    is_active: bool,
    duration_hours: Optional[float] = None,
    opened_by: Optional[int] = None,
) -> Dict[str, Any]:
    """Urush holatini yoqish yoki o'chirish"""
    ev = await get_or_create_war_event(session)
    now = datetime.utcnow()
    data = {}
    try:
        data = json.loads(ev.data_json or "{}")
    except Exception:
        data = {}

    if is_active:
        ev.is_active = True
        ev.started_at = now
        data["opened_by"] = opened_by
        data["opened_at"] = now.isoformat()
        data["closed_at"] = None
        if duration_hours and duration_hours > 0:
            auto_close = now + timedelta(hours=duration_hours)
            data["auto_close_at"] = auto_close.isoformat()
            data["duration_hours"] = duration_hours
        else:
            data["auto_close_at"] = None
            data["duration_hours"] = None
    else:
        ev.is_active = False
        data["closed_at"] = now.isoformat()
        data["auto_close_at"] = None
        data["duration_hours"] = None

    ev.data_json = json.dumps(data)
    await session.commit()
    return await get_war_status(session)


async def extend_war_duration(
    session: AsyncSession,
    additional_hours: float = 1.0,
) -> Dict[str, Any]:
    """Ochiq urush vaqtini uzaytirish"""
    ev = await get_or_create_war_event(session)
    if not ev.is_active:
        return await get_war_status(session)

    now = datetime.utcnow()
    data = {}
    try:
        data = json.loads(ev.data_json or "{}")
    except Exception:
        data = {}

    current_close_str = data.get("auto_close_at")
    base_time = now
    if current_close_str:
        try:
            cur_dt = datetime.fromisoformat(current_close_str)
            if cur_dt > now:
                base_time = cur_dt
        except Exception:
            base_time = now

    new_close = base_time + timedelta(hours=additional_hours)
    data["auto_close_at"] = new_close.isoformat()
    ev.data_json = json.dumps(data)
    await session.commit()
    return await get_war_status(session)


# ============================================================
# RESOURCE EXCHANGE (FOOD / IRON ➡️ GOLD) CRUD
# ============================================================

async def sell_food_for_gold(session: AsyncSession, user_id: int, food_amount: int) -> Tuple[bool, str]:
    """Donni (oziq-ovqat) oltinga almashtirish (700 Don = 500 Oltin kursi)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    if food_amount < 50:
        return False, "❌ Minimal sotish miqdori — 50🌾 don!"

    if (user.food or 0) < food_amount:
        return False, f"❌ Sizda buncha don yo'q!\nSizda: {(user.food or 0):,}🌾 | So'ralgan: {food_amount:,}🌾"

    gold_earned = max(1, int(food_amount * 500 / 700))
    user.food = (user.food or 0) - food_amount
    user.gold = (user.gold or 0) + gold_earned
    await session.commit()
    return True, f"✅ Bitim muvaffaqiyatli!\n\n🌾 Sotildi: -{food_amount:,}🌾 Don\n🪙 Qabul qilindi: +{gold_earned:,}🪙 Oltin\n💰 Yangi xazinangiz: {user.food:,}🌾 don, {user.gold:,}🪙 oltin."


async def sell_iron_for_gold(session: AsyncSession, user_id: int, iron_amount: int) -> Tuple[bool, str]:
    """Temirni oltinga almashtirish (1 Temir = 1 Oltin)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    if iron_amount < 50:
        return False, "❌ Minimal sotish miqdori — 50⛓️ temir!"

    if (user.iron or 0) < iron_amount:
        return False, f"❌ Sizda buncha temir yo'q!\nSizda: {(user.iron or 0):,}⛓️ | So'ralgan: {iron_amount:,}⛓️"

    gold_earned = iron_amount
    user.iron = (user.iron or 0) - iron_amount
    user.gold = (user.gold or 0) + gold_earned
    await session.commit()
    return True, f"✅ Bitim muvaffaqiyatli!\n\n⛓️ Sotildi: -{iron_amount:,}⛓️ Temir\n🪙 Qabul qilindi: +{gold_earned:,}🪙 Oltin\n💰 Yangi xazinangiz: {user.iron:,}⛓️ temir, {user.gold:,}🪙 oltin."


# ============================================================
# HOUSE TRADES (XONADONLARARO SAVDO BIRJASI) CRUD
# ============================================================

async def create_house_trade(
    session: AsyncSession,
    user_id: int,
    offer_resource: str,
    offer_amount: int,
    request_resource: str,
    request_amount: int,
) -> Tuple[bool, str, Optional[models.HouseTrade]]:
    """Xonadonlararo savdo loti yaratish (taklif qilingan tovar zaxiraga/escrow olinadi)"""
    user = await get_user_with_relations(session, user_id)
    if not user or not user.house_id:
        return False, "❌ Siz biror xonadonga a'zo bo'lishingiz kerak!", None

    valid_res = ["food", "iron", "gold"]
    if offer_resource not in valid_res or request_resource not in valid_res:
        return False, "❌ Noto'g'ri resurs turi tanlandi! (food, iron, gold)", None

    if offer_resource == request_resource:
        return False, "❌ Bir xil resursni bir-biriga almashtirib bo'lmaydi!", None

    if offer_amount <= 0 or request_amount <= 0:
        return False, "❌ Resurs miqdori 0 dan katta bo'lishi kerak!", None

    # Anti-cheat: Barcha kanal (/createtrade, tugmalar, Mini App) uchun bozor nisbati tekshiruvi
    from core.anti_cheat import validate_market_trade_offer
    is_fair, fair_msg = validate_market_trade_offer(
        offer_type=offer_resource,
        offer_amount=offer_amount,
        request_type=request_resource,
        request_amount=request_amount,
    )
    if not is_fair:
        return False, fair_msg, None

    # Qator blokirovkasi (concurrent ikki marta escrow yechilmasligi uchun)
    u_locked = (
        await session.execute(select(models.User).where(models.User.id == user.id).with_for_update())
    ).scalar_one_or_none()
    if not u_locked or not u_locked.house_id:
        return False, "❌ Foydalanuvchi topilmadi.", None

    res_names = {"food": "🌾 Don", "iron": "⛓️ Temir", "gold": "🪙 Oltin"}
    cur_val = getattr(u_locked, offer_resource, 0) or 0
    if cur_val < offer_amount:
        return False, f"❌ Sizda yetarli {res_names[offer_resource]} yo'q!\nKerak: {offer_amount:,} (Sizda: {cur_val:,})", None

    # Zaxiraga olish
    setattr(u_locked, offer_resource, cur_val - offer_amount)

    trade = models.HouseTrade(
        seller_user_id=u_locked.id,
        seller_house_id=u_locked.house_id,
        offer_resource=offer_resource,
        offer_amount=offer_amount,
        request_resource=request_resource,
        request_amount=request_amount,
        status="active",
        created_at=datetime.utcnow(),
    )
    session.add(trade)
    await session.commit()
    return True, f"⚖️ **SAVDO LOTI BIRJAGA JOYLASHDIRILDI!**\n\nTaklif: **{offer_amount:,}** {res_names[offer_resource]}\nTalab: **{request_amount:,}** {res_names[request_resource]}\n\nBoshqa xonadon a'zolari ushbu lotni xarid qilishi mumkin.", trade


async def get_active_house_trades(session: AsyncSession) -> List[models.HouseTrade]:
    """Barcha faol savdo takliflarini olish"""
    stmt = (
        select(models.HouseTrade)
        .options(
            selectinload(models.HouseTrade.seller),
            selectinload(models.HouseTrade.seller_house),
        )
        .where(models.HouseTrade.status == "active")
        .order_by(models.HouseTrade.created_at.desc())
        .limit(40)
    )
    res = await session.execute(stmt)
    return res.scalars().all()


async def get_user_active_trades(session: AsyncSession, user_id: int) -> List[models.HouseTrade]:
    """Foydalanuvchining o'zi joylashtirgan faol takliflari"""
    user = await get_user_any(session, user_id)
    if not user:
        return []
    res = await session.execute(
        select(models.HouseTrade)
        .where(models.HouseTrade.seller_user_id == user.id, models.HouseTrade.status == "active")
        .order_by(models.HouseTrade.created_at.desc())
    )
    return res.scalars().all()


async def cancel_house_trade(session: AsyncSession, user_id: int, trade_id: int) -> Tuple[bool, str]:
    """Savdo taklifini bekor qilish va zaxirani qaytarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    trade = await session.get(models.HouseTrade, trade_id)
    if not trade or trade.status != "active":
        return False, "❌ Savdo taklifi topilmadi yoki allaqachon yakunlangan."

    if trade.seller_user_id != user.id:
        return False, "❌ Bu savdo taklifi sizga tegishli emas!"

    # Poyga holati (race condition) va resurs dublikatsiyasiga qarshi atomik o'zgartirish
    stmt = (
        update(models.HouseTrade)
        .where(
            models.HouseTrade.id == trade_id,
            models.HouseTrade.status == "active",
            models.HouseTrade.seller_user_id == user.id,
        )
        .values(
            status="cancelled",
            completed_at=datetime.utcnow(),
        )
    )
    res = await session.execute(stmt)
    if res.rowcount != 1:
        await session.rollback()
        return False, "❌ Savdo taklifi topilmadi, allaqachon bekor qilingan yoki sotib olingan."

    curr = getattr(user, trade.offer_resource, 0) or 0
    setattr(user, trade.offer_resource, curr + trade.offer_amount)
    await session.commit()
    res_names = {"food": "🌾 Don", "iron": "⛓️ Temir", "gold": "🪙 Oltin"}
    return True, f"✅ Savdo loti bekor qilindi. +{trade.offer_amount:,} {res_names.get(trade.offer_resource, '')} hamyoningizga qaytarildi."


async def fulfill_house_trade(session: AsyncSession, buyer_user_id: int, trade_id: int) -> Tuple[bool, str]:
    """Boshqa xonadon savdo lotini xarid qilish"""
    buyer = await get_user_with_relations(session, buyer_user_id)
    if not buyer or not buyer.house_id:
        return False, "❌ Bitim tuzish uchun avval biror xonadonga a'zo bo'lishingiz kerak."

    trade = await session.get(models.HouseTrade, trade_id)
    if not trade or trade.status != "active":
        return False, "❌ Ushbu savdo loti faol emas yoki allaqachon sotib olingan."

    if trade.seller_house_id == buyer.house_id:
        return False, "❌ Xonadonlararo savdoda o'z xonadoningiz taklifini xarid qila olmaysiz!\nBoshqa xonadonlar bilan savdo qiling."

    buyer_res = getattr(buyer, trade.request_resource, 0) or 0
    res_names = {"food": "🌾 Don", "iron": "⛓️ Temir", "gold": "🪙 Oltin"}
    if buyer_res < trade.request_amount:
        return False, f"❌ Sizda yetarli {res_names.get(trade.request_resource, '')} yo'q!\nKerak: {trade.request_amount:,} (Sizda: {buyer_res:,})"

    seller = await session.get(models.User, trade.seller_user_id)
    if not seller:
        return False, "Sotuvchi topilmadi."

    # Poyga holati (race condition) va resurs dublikatsiyasiga qarshi atomik o'zgartirish
    stmt = (
        update(models.HouseTrade)
        .where(
            models.HouseTrade.id == trade_id,
            models.HouseTrade.status == "active",
        )
        .values(
            status="completed",
            buyer_user_id=buyer.id,
            buyer_house_id=buyer.house_id,
            completed_at=datetime.utcnow(),
        )
    )
    res = await session.execute(stmt)
    if res.rowcount != 1:
        await session.rollback()
        return False, "❌ Ushbu savdo loti allaqachon boshqa lord tomonidan xarid qilindi yoki bekor qilindi."

    # Xaridor va sotuvchini deadlock'siz tartibda bloklab olish
    pair_ids = sorted({buyer.id, trade.seller_user_id})
    locked_users_res = await session.execute(
        select(models.User).where(models.User.id.in_(pair_ids)).order_by(models.User.id).with_for_update()
    )
    locked_by_id = {u.id: u for u in locked_users_res.scalars().all()}
    buyer_locked = locked_by_id.get(buyer.id)
    seller_locked = locked_by_id.get(trade.seller_user_id)
    if not buyer_locked or not seller_locked:
        await session.rollback()
        return False, "Sotuvchi yoki xaridor topilmadi."

    buyer_res_locked = getattr(buyer_locked, trade.request_resource, 0) or 0
    if buyer_res_locked < trade.request_amount:
        await session.rollback()
        return False, f"❌ Sizda yetarli {res_names.get(trade.request_resource, '')} yo'q!\nKerak: {trade.request_amount:,} (Sizda: {buyer_res_locked:,})"

    # Resurslar o'tkazmasi
    setattr(buyer_locked, trade.request_resource, buyer_res_locked - trade.request_amount)
    buyer_get = getattr(buyer_locked, trade.offer_resource, 0) or 0
    setattr(buyer_locked, trade.offer_resource, buyer_get + trade.offer_amount)

    seller_get = getattr(seller_locked, trade.request_resource, 0) or 0
    setattr(seller_locked, trade.request_resource, seller_get + trade.request_amount)

    seller = seller_locked
    buyer = buyer_locked

    seller_house = await session.get(models.House, trade.seller_house_id)
    buyer_house = await session.get(models.House, buyer.house_id)

    # Sotuvchiga Qarg'a xabarnomasi yuborish
    seller_h_name = seller_house.name if seller_house else "Xonadon"
    buyer_h_name = buyer_house.name if buyer_house else "Xonadon"
    raven_msg = models.RavenMessage(
        sender_id=buyer.id,
        recipient_id=seller.id,
        message_text=(
            f"🤝 **SAVDO BITIMI MUVAFFAQIShLI YAKUNLANDI!**\n\n"
            f"**{buyer_h_name}** xonadonidan {buyer.full_name} sizning savdo lotingizni xarid qildi:\n"
            f"• Berildi: -{trade.offer_amount:,} {res_names.get(trade.offer_resource, '')}\n"
            f"• Qabul qilindi: +{trade.request_amount:,} {res_names.get(trade.request_resource, '')}"
        ),
        gold_attached=0,
        is_read=False,
    )
    session.add(raven_msg)

    await session.commit()
    return True, f"🎉 Bitim muvaffaqiyatli!\n\n+{trade.offer_amount:,} {res_names.get(trade.offer_resource, '')} qabul qildingiz.\n-{trade.request_amount:,} {res_names.get(trade.request_resource, '')} to'landi.\nXonadoningizga +10 Prestige! ⚖️"


# ============================================================
# SIEGE WEAPONS WORKSHOP CRUD
# ============================================================

SIEGE_WEAPON_CONFIG = {
    "catapult": {
        "name": "Qamal Trebusheti (Katapulta)",
        "gold": 400, "iron": 600, "food": 100,
        "max": 20,
        "field": "catapults",
        "desc": "Qal'a devorlarini uzoqdan yemirib tashlaydi (-35 mudofaa/dona)."
    },
    "siege_tower": {
        "name": "Qamal Minorasi",
        "gold": 300, "iron": 500, "food": 50,
        "max": 10,
        "field": "siege_towers",
        "desc": "Piyodalarni devor kamonchilari o'qlaridan himoya qiladi (-35% yo'qotish)."
    }
}


async def build_siege_weapon(session: AsyncSession, user_id: int, weapon_type: str, amount: int = 1) -> Tuple[bool, str]:
    """Qamal qurolini ustaxonada yasash"""
    if weapon_type not in SIEGE_WEAPON_CONFIG or amount <= 0:
        return False, "Noto'g'ri qurol turi yoki miqdor."

    conf = SIEGE_WEAPON_CONFIG[weapon_type]
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    army = await get_user_army(session, user.id)
    if not army:
        return False, "Armiya topilmadi."

    current_val = getattr(army, conf["field"], 0) or 0
    if current_val + amount > conf["max"]:
        return False, f"❌ Siz ko'pi bilan {conf['max']} ta {conf['name']} yasashingiz mumkin! Hozirda sizda: {current_val} ta bor."

    tot_gold = conf["gold"] * amount
    tot_iron = conf["iron"] * amount
    tot_food = conf["food"] * amount

    if user.gold < tot_gold or user.iron < tot_iron or user.food < tot_food:
        return False, (
            f"❌ Resurslar yetarli emas!\n\n"
            f"{amount} ta {conf['name']} yasash uchun kerak:\n"
            f"• 🪙 {tot_gold:,} Oltin (sizda: {user.gold:,})\n"
            f"• ⛓️ {tot_iron:,} Temir (sizda: {user.iron:,})\n"
            f"• 🌾 {tot_food:,} Oziq-ovqat (sizda: {user.food:,})"
        )

    user.gold -= tot_gold
    user.iron -= tot_iron
    user.food -= tot_food
    setattr(army, conf["field"], current_val + amount)

    await session.commit()
    return True, (
        f"✅ **QAMAL QUROLI MUVAFFAQIYATLI YASALDI!**\n\n"
        f"+{amount} ta **{conf['name']}** armiyangiz safiga qo'shildi!\n"
        f"Mavjud zaxira: **{current_val + amount} / {conf['max']} ta**\n"
        f"💡 _{conf['desc']}_"
    )


async def buy_wildfire_defense(session: AsyncSession, user_id: int, territory_id: int, amount: int = 1) -> Tuple[bool, str]:
    """Qal'aga Alkimyogarlar Yovvoyi Olovini o'rnatish (Har bir qal'ada max 5 ta)"""
    user = await get_user_with_relations(session, user_id)
    terr = await get_territory_by_id(session, territory_id)
    if not user or not terr:
        return False, "Ma'lumot topilmadi."

    is_lord = (user.house and user.house.lord_user_id == user.telegram_id) or (user.rank == "king")
    if not is_lord or terr.owner_house_id != user.house_id:
        return False, "❌ Faqat qal'a tegishli bo'lgan xonadon Lordi Yovvoyi Olov o'rnata oladi!"

    curr_wf = getattr(terr, "wildfire_count", 0) or 0
    if curr_wf + amount > 5:
        return False, f"❌ Ushbu qal'ada maksimal 5 ta Yovvoyi Olov saqlanishi mumkin! Hozirda: {curr_wf}/5 ta."

    cost_gold = 450 * amount
    cost_iron = 250 * amount

    if user.gold < cost_gold or user.iron < cost_iron:
        return False, f"❌ Yovvoyi Olov tayyorlash uchun {cost_gold:,}🪙 Oltin va {cost_iron:,}⛓️ Temir kerak!"

    user.gold -= cost_gold
    user.iron -= cost_iron
    terr.wildfire_count = curr_wf + amount
    await session.commit()

    return True, (
        f"💚🔥 **YOVVOYI OLOV (WILDFIRE) O'RNATILDI!**\n\n"
        f"🏰 **{terr.name}** qal'asi xandaqlariga +{amount} ta Yovvoyi Olov joylashtirildi!\n"
        f"Mavjud zaxira: **{curr_wf + amount} / 5 ta**\n\n"
        f"Dushman qal'aga hujum qilgan zahoti yashil olov avtomatik portlab, dushmanning ulkan qo'shinini yoqib yuboradi!"
    )


# ============================================================
# BRAAVOS TEMIR BANKI (IRON BANK) CRUD
# ============================================================

MAX_BANK_DEPOSIT = 50000
HOURLY_INTEREST_RATE = 0.01  # 1.0% soatlik daromad (soatiga +1.0%)
DAILY_INTEREST_RATE = HOURLY_INTEREST_RATE * 24  # orqaga moslik uchun
LOAN_INTEREST_RATE = 0.10    # 10% kredit foizi
LOAN_DAYS = 5                # 5 kunlik muddat


async def get_or_create_iron_bank(session: AsyncSession, user_id: int) -> Optional[models.IronBank]:
    """Foydalanuvchining Temir Bank hisobini olish yoki yaratish (har doim to'g'ri user.id ga bog'lanadi)"""
    user = await get_user_any(session, user_id)
    if not user:
        return None

    res = await session.execute(select(models.IronBank).where(models.IronBank.user_id == user.id))
    bank = res.scalar_one_or_none()
    if not bank:
        now = datetime.utcnow()
        bank = models.IronBank(
            user_id=user.id,
            deposit_gold=0,
            deposit_updated_at=now,
            last_interest_claimed_at=now,
            loan_gold=0,
            is_defaulted=False,
            created_at=now,
        )
        session.add(bank)
        await session.commit()
    return bank


async def deposit_to_iron_bank(session: AsyncSession, user_id: int, amount: int) -> Tuple[bool, str]:
    """Temir bankka omonat qo'yish"""
    if amount <= 0:
        return False, "❌ Omonat miqdori 0 dan katta bo'lishi kerak."

    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    if user.gold < amount:
        return False, f"❌ Sizda yetarli oltin yo'q (mavjud: {user.gold:,}🪙)."

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank:
        return False, "❌ Bank hisobi topilmadi."

    if bank.is_defaulted:
        return False, "❌ Sizning qarz muddati o'tib ketgan! Avval qarzni to'lang."

    curr_dep = bank.deposit_gold or 0
    if curr_dep + amount > MAX_BANK_DEPOSIT:
        rem_allow = max(0, MAX_BANK_DEPOSIT - curr_dep)
        return False, f"❌ Maksimal omonat limiti: {MAX_BANK_DEPOSIT:,}🪙. Siz yana eng ko'pi bilan {rem_allow:,}🪙 qo'ya olasiz."

    now = datetime.utcnow()
    # Agar avvalgi omonatdan foiz yig'ilgan bo'lsa, yangi mablag' qo'shilishidan oldin uni foydalanuvchiga to'laymiz
    accrued_note = ""
    if curr_dep > 0:
        last_claim = bank.last_interest_claimed_at or bank.deposit_updated_at or now
        elapsed_sec = max(0, (now - last_claim).total_seconds())
        hours_elapsed = int(elapsed_sec // 3600)
        if hours_elapsed >= 1:
            raw_accrued = curr_dep * HOURLY_INTEREST_RATE * hours_elapsed
            accrued = int(raw_accrued)
            if accrued <= 0 and raw_accrued >= 0.25:
                accrued = 1
            if accrued > 0:
                user.gold = (user.gold or 0) + accrued
                accrued_note = f"\n🪙 Avvalgi depozitingizdan to'plangan **+{accrued:,}🪙** foiz hamyoningizga o'tkazildi!"

    user.gold -= amount
    bank.deposit_gold = curr_dep + amount
    bank.deposit_updated_at = now
    bank.last_interest_claimed_at = now
    await session.commit()

    hourly_yield = int(bank.deposit_gold * HOURLY_INTEREST_RATE)
    return True, (
        f"🏦 **OMONAT QABUL QILINDI!**\n\n"
        f"Braavos Temir Bankiga **+{amount:,}🪙 Oltin** topshirdingiz.{accrued_note}\n"
        f"Jami omonatingiz: **{bank.deposit_gold:,}🪙**\n"
        f"Soatlik daromad: **+{hourly_yield:,}🪙/soat** (soatiga +1.0%)\n"
        f"Hamyoningizda qoldi: **{user.gold:,}🪙**"
    )


async def withdraw_from_iron_bank(session: AsyncSession, user_id: int, amount: int) -> Tuple[bool, str]:
    """Temir bankdan omonatni yechish"""
    if amount <= 0:
        return False, "❌ Yechiladigan miqdor 0 dan katta bo'lishi kerak."

    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank:
        return False, "❌ Bank hisobi topilmadi."

    curr_dep = bank.deposit_gold or 0
    if curr_dep < amount:
        return False, f"❌ Depozitingizda buncha oltin yo'q! (Mavjud: {curr_dep:,}🪙)"

    now = datetime.utcnow()
    # Yechishdan oldin to'plangan foizni hisoblab beramiz
    accrued_note = ""
    if curr_dep > 0:
        last_claim = bank.last_interest_claimed_at or bank.deposit_updated_at or now
        elapsed_sec = max(0, (now - last_claim).total_seconds())
        hours_elapsed = int(elapsed_sec // 3600)
        if hours_elapsed >= 1:
            raw_accrued = curr_dep * HOURLY_INTEREST_RATE * hours_elapsed
            accrued = int(raw_accrued)
            if accrued <= 0 and raw_accrued >= 0.25:
                accrued = 1
            if accrued > 0:
                user.gold = (user.gold or 0) + accrued
                accrued_note = f"\n🪙 Omonatdan to'plangan **+{accrued:,}🪙** foiz ham hamyoningizga qo'shildi!"

    bank.deposit_gold = curr_dep - amount
    user.gold = (user.gold or 0) + amount
    bank.deposit_updated_at = now
    bank.last_interest_claimed_at = now
    await session.commit()

    return True, (
        f"🏦 **MABLAG' YECHILDI!**\n\n"
        f"Temir Bankdan **-{amount:,}🪙 Oltin** yechib oldingiz.{accrued_note}\n"
        f"Qolgan omonat: **{bank.deposit_gold:,}🪙**\n"
        f"Hamyoningizda jami: **{user.gold:,}🪙**"
    )


async def claim_iron_bank_interest(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Omonat bo'yicha to'plangan soatlik foizni yechib olish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank:
        return False, "❌ Bank hisobi topilmadi."

    curr_dep = bank.deposit_gold or 0
    if curr_dep <= 0:
        return False, "❌ Sizda faol omonat mavjud emas."

    now = datetime.utcnow()
    last_claim = bank.last_interest_claimed_at or bank.deposit_updated_at or now
    elapsed_seconds = max(0, (now - last_claim).total_seconds())
    hours_elapsed = int(elapsed_seconds // 3600)

    if hours_elapsed < 1:
        rem_mins = max(1, int((3600 - (elapsed_seconds % 3600)) // 60))
        return False, f"⏳ Foizlar har soatda to'planadi (soatiga +1.0%). Keyingi soatlik foizga: {rem_mins} daqiqa qoldi."

    raw_profit = curr_dep * HOURLY_INTEREST_RATE * hours_elapsed
    profit = int(raw_profit)
    if profit <= 0 and raw_profit >= 0.25:
        profit = 1

    if profit <= 0:
        return False, "⏳ Hozircha foiz miqdori yetarli emas. Birozdan so'ng qayta tekshiring."

    user.gold = (user.gold or 0) + profit
    # Keyingi hisob uchun olingan soatlar miqdorini siljitamiz (qolgan daqiqalar saqlanadi)
    bank.last_interest_claimed_at = last_claim + timedelta(hours=hours_elapsed)
    await session.commit()

    days_str = f"{hours_elapsed // 24} kun " if hours_elapsed >= 24 else ""
    hours_str = f"{hours_elapsed % 24} soatlik" if hours_elapsed >= 24 else f"{hours_elapsed} soatlik"
    period_str = f"{days_str}{hours_str}"

    return True, (
        f"🪙 **BANK FOIZI MUVAFFAQIYATLI OLINDI!**\n\n"
        f"Braavos Temir Banki omonatingizdan **+{profit:,}🪙 Oltin** sof foyda berdi! ({period_str} +1.0% soatlik daromad)\n"
        f"Hamyoningizdagi jami oltin: **{user.gold:,}🪙**"
    )


async def take_iron_bank_loan(session: AsyncSession, user_id: int, amount: int) -> Tuple[bool, str]:
    """Temir Bankdan kredit (qarz) olish"""
    if not await is_bank_loans_enabled(session):
        return False, "❌ Hozirda Temir Bank tomonidan qarz berish xizmati to'xtatilgan! Ma'muriyat bilan bog'laning."

    user = await get_user_with_relations(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    is_lord = (user.house and user.house.lord_user_id == user.telegram_id) or (user.rank == "king")
    if (user.level or 1) < 3 and not is_lord:
        return False, "❌ Temir Bank faqat 3-darajadan yuqori ritsarlar yoki Xonadon Lordlariga qarz beradi!"

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank:
        return False, "❌ Bank hisobi topilmadi."
    if (bank.loan_gold or 0) > 0:
        return False, f"❌ Sizda allaqachon to'lanmagan qarz mavjud: {bank.loan_gold:,}🪙. Yangi qarz olishdan oldin eskisini to'lang!"

    max_loan = 30000 if is_lord else 10000
    if amount <= 0 or amount > max_loan:
        return False, f"❌ Siz ko'pi bilan {max_loan:,}🪙 qarz ola olasiz!"

    now = datetime.utcnow()
    bank.loan_gold = amount
    bank.loan_due_at = now + timedelta(days=LOAN_DAYS)
    bank.loan_interest_rate = LOAN_INTEREST_RATE
    bank.is_defaulted = False

    user.gold = (user.gold or 0) + amount
    await session.commit()

    repay_total = int(amount * (1.0 + LOAN_INTEREST_RATE))
    due_str = bank.loan_due_at.strftime("%Y-%m-%d %H:%M UTC")

    return True, (
        f"🏦📜 **BRAAVOS TEMIR BANKI QARZ SHARTNOMASI IMZOLANDI!**\n\n"
        f"Sizga **+{amount:,}🪙 Oltin** berildi.\n\n"
        f"⚠️ **Qaytarish shartlari:**\n"
        f"• Qaytariladigan summa: **{repay_total:,}🪙** (+10% foiz bilan)\n"
        f"• Qaytarish muddati: **5 kun** ({due_str} gacha)\n\n"
        f"☠️ _Qoida: 'Temir Bank o'z hisob-kitobini hech qachon unutmaydi!' Agar muddatida qaytarmasangiz, bank sizga qarshi 'Oltin Gala' yollanma armiyasini yuboradi!_"
    )


async def repay_iron_bank_loan(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Kreditni foizi bilan to'liq qaytarish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank:
        return False, "❌ Bank hisobi topilmadi."

    if (bank.loan_gold or 0) <= 0:
        return False, "❌ Sizda to'lanishi kerak bo'lgan qarz yo'q."

    total_due = int(bank.loan_gold * (1.0 + (bank.loan_interest_rate or LOAN_INTEREST_RATE)))
    if user.gold < total_due:
        return False, f"❌ Qarzni to'lash uchun {total_due:,}🪙 Oltin kerak! (Sizda: {user.gold:,}🪙)"

    user.gold -= total_due
    bank.loan_gold = 0
    bank.loan_due_at = None
    bank.is_defaulted = False
    await session.commit()

    return True, (
        f"✅ **QARZ TO'LIQ QAYTARILDI!**\n\n"
        f"Temir Bankka {total_due:,}🪙 Oltin to'landi va shartnoma bekor qilindi.\n"
        f"Endi sizning bank oldidagi obro'yingiz toza! 🏛️"
    )


# ============================================================
# BANK & LOANS ADMIN CRUD
# ============================================================

async def is_bank_loans_enabled(session: AsyncSession) -> bool:
    """Bank qarz berish tizimi yoqilganligini tekshirish"""
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "bank_loan_system")
    )
    ev = res.scalar_one_or_none()
    if not ev:
        return True  # Standart holatda ochiq
    return bool(ev.is_active)


async def admin_toggle_bank_loans(session: AsyncSession) -> Tuple[bool, str]:
    """Admin tomonidan bank qarz tizimini yoqish yoki o'chirish"""
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "bank_loan_system")
    )
    ev = res.scalar_one_or_none()
    if not ev:
        ev = models.EventState(event_name="bank_loan_system", is_active=True, data_json="{}")
        session.add(ev)
        await session.flush()

    ev.is_active = not ev.is_active
    await session.commit()
    state_str = "YOQILDI 🟢 (O'yinchilar qarz olishi mumkin)" if ev.is_active else "O'CHIRILDI 🔴 (Qarz berish to'xtatildi)"
    return ev.is_active, f"✅ Temir Bank qarz berish xizmati {state_str}!"


async def admin_get_bank_stats(session: AsyncSession) -> Dict[str, Any]:
    """Bank statistikasi: jami depozit, jami qarz, qarzdorlar soni, muddati o'tganlar"""
    dep_res = await session.execute(select(func.sum(models.IronBank.deposit_gold)))
    total_deposits = dep_res.scalar() or 0

    loan_res = await session.execute(
        select(func.sum(models.IronBank.loan_gold)).where(models.IronBank.loan_gold > 0)
    )
    total_loans = loan_res.scalar() or 0

    debtors_res = await session.execute(
        select(func.count(models.IronBank.id)).where(models.IronBank.loan_gold > 0)
    )
    debtors_count = debtors_res.scalar() or 0

    defaulted_res = await session.execute(
        select(func.count(models.IronBank.id)).where(
            models.IronBank.loan_gold > 0,
            models.IronBank.is_defaulted == True
        )
    )
    defaulted_count = defaulted_res.scalar() or 0

    loans_enabled = await is_bank_loans_enabled(session)

    return {
        "total_deposits": total_deposits,
        "total_loans": total_loans,
        "debtors_count": debtors_count,
        "debtor_count": debtors_count,
        "defaulted_count": defaulted_count,
        "loans_enabled": loans_enabled,
    }


async def admin_get_loan_debtors(session: AsyncSession, limit: int = 15, offset: int = 0) -> List[Dict[str, Any]]:
    """Qarzga ega bo'lgan o'yinchilar ro'yxati"""
    res = await session.execute(
        select(models.User, models.IronBank)
        .join(models.IronBank, models.User.id == models.IronBank.user_id)
        .where(models.IronBank.loan_gold > 0)
        .order_by(models.IronBank.loan_gold.desc())
        .offset(offset)
        .limit(limit)
    )
    debtors = []
    for row in res.all():
        user_obj, bank_obj = row
        debtors.append({
            "user": user_obj,
            "loan_gold": bank_obj.loan_gold or 0,
            "deposit_gold": bank_obj.deposit_gold or 0,
            "is_defaulted": bool(bank_obj.is_defaulted),
            "loan_due_at": bank_obj.loan_due_at,
        })
    return debtors


async def admin_forgive_user_loan(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Admin tomonidan bitta o'yinchining qarzini kechirish (nollash)"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    bank = await get_or_create_iron_bank(session, user.id)
    if not bank or (bank.loan_gold or 0) <= 0:
        return False, f"⚠️ {user.full_name} da to'lanmagan qarz mavjud emas."

    old_loan = bank.loan_gold
    bank.loan_gold = 0
    bank.is_defaulted = False
    bank.loan_due_at = None
    await session.commit()
    return True, f"✅ {user.full_name}ning {old_loan:,}🪙 miqdoridagi qarzi to'liq kechirildi va nollashtirildi!"


async def admin_forgive_all_loans(session: AsyncSession) -> Tuple[int, str]:
    """Admin tomonidan barcha o'yinchilarning qarzlarini nollash"""
    res = await session.execute(
        select(models.IronBank).where(models.IronBank.loan_gold > 0)
    )
    all_loans = res.scalars().all()
    count = len(all_loans)
    for b in all_loans:
        b.loan_gold = 0
        b.is_defaulted = False
        b.loan_due_at = None
    await session.commit()
    return count, f"✅ Jami {count} ta o'yinchining qarzlari to'liq kechirildi va nollashtirildi!"


async def admin_grant_user_loan(session: AsyncSession, user_id: int, amount: int) -> Tuple[bool, str]:
    """Admin tomonidan foydalanuvchiga to'g'ridan-to'g'ri qarz/grant berish"""
    user = await get_user_any(session, user_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    bank = await get_or_create_iron_bank(session, user.id)
    bank.loan_gold = (bank.loan_gold or 0) + amount
    bank.loan_due_at = datetime.utcnow() + timedelta(days=LOAN_DAYS)
    bank.is_defaulted = False
    user.gold = (user.gold or 0) + amount
    await session.commit()
    return True, f"✅ {user.full_name} ga +{amount:,}🪙 qarz mablag'i o'tkazildi! (Jami qarzi: {bank.loan_gold:,}🪙)"


async def admin_set_weather(session: AsyncSession, weather_type: str) -> Tuple[bool, str]:
    """Admin tomonidan ob-havoni majburiy o'zgartirish"""
    if weather_type not in WEATHER_TYPES:
        return False, "Noto'g'ri ob-havo turi!"

    w_info = WEATHER_TYPES[weather_type]
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "world_weather")
    )
    ev = res.scalar_one_or_none()
    data = {
        "weather_type": weather_type,
        "name": w_info["name"],
        "description": w_info["description"],
        "emoji": w_info["emoji"],
        "updated_at": datetime.utcnow().isoformat(),
        "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        "manual_override": True,
    }
    if not ev:
        ev = models.EventState(
            event_name="world_weather",
            data_json=json.dumps(data),
            is_active=True,
        )
        session.add(ev)
    else:
        ev.data_json = json.dumps(data)
        ev.is_active = True

    await session.commit()
    return True, f"✅ Dunyo ob-havosi {w_info['emoji']} {w_info['name']} ga o'zgartirildi!"


# ============================================================
# 23. MAVSUMLAR VA SHON-SHARAF ZALI (SEASONS & HALL OF FAME)
# ============================================================
async def get_active_season(session: AsyncSession) -> Optional[models.SeasonState]:
    """Faol 30 kunlik mavsum holatini olish"""
    res = await session.execute(
        select(models.SeasonState).where(models.SeasonState.is_active == True).order_by(models.SeasonState.season_number.desc())
    )
    season = res.scalar_one_or_none()
    if not season:
        now = datetime.utcnow()
        season = models.SeasonState(
            season_number=1,
            start_date=now,
            end_date=now + timedelta(days=30),
            is_active=True,
        )
        session.add(season)
        await session.commit()
        await session.refresh(season)
    return season


async def get_hall_of_fame(session: AsyncSession, limit: int = 10) -> List[models.HallOfFame]:
    """Shon-sharaf zalidagi g'oliblar ro'yxati"""
    res = await session.execute(
        select(models.HallOfFame).order_by(models.HallOfFame.season_number.desc()).limit(limit)
    )
    return list(res.scalars().all())


async def check_and_conclude_season(session: AsyncSession, bot_app=None) -> Tuple[bool, Optional[str]]:
    """
    30 kunlik mavsum vaqti tugaganligini tekshirish va yangi mavsumga o'tish (Soft-Reset).
    G'oliblarni Shon-sharaf zaliga yozadi va barcha xonadon guruhlariga xabar beradi.
    """
    season = await get_active_season(session)
    if not season:
        return False, None

    now = datetime.utcnow()
    if now < season.end_date:
        return False, None  # Mavsum hali davom etmoqda

    # 1. G'olib Lord (Temir Taxt Qiroli) va G'olib Xonadonni aniqlash
    champ = await get_season_champion_candidate(session)
    champion_user = champ.get("user")
    winner_house = champ.get("house")

    winner_house_name = winner_house.name if winner_house else "Vesteros Ittifoqi"
    winner_house_id = winner_house.id if winner_house else None

    king_name = champion_user.full_name if champion_user else "Noma'lum Qahramon"
    king_uid = champion_user.id if champion_user else None

    # G'olib o'yinchiga abadiy unvon va qirollik mukofotlarini berish
    if champion_user:
        champion_user.title = "👑 Temir Taxt Sohibi (Mavsum G'olibi)"
        champion_user.gold = (champion_user.gold or 0) + 10000
        champion_user.prestige = (champion_user.prestige or 0) + 500

    # Eng kuchli jangchi (Mavsum bo'yicha eng yuqori prestige)
    top_w_res = await session.execute(
        select(models.User).order_by(models.User.prestige.desc()).limit(1)
    )
    top_warrior = top_w_res.scalar_one_or_none()
    top_warrior_name = top_warrior.full_name if top_warrior else "Noma'lum Botir"
    top_warrior_prestige = top_warrior.prestige if top_warrior else 0

    # 2. Shon-sharaf zaliga yozish
    hof_entry = models.HallOfFame(
        season_number=season.season_number,
        winner_house_id=winner_house_id,
        winner_house_name=winner_house_name,
        king_user_id=king_uid,
        king_name=king_name,
        top_warrior_name=top_warrior_name,
        top_warrior_prestige=top_warrior_prestige,
        concluded_at=now,
    )
    session.add(hof_entry)

    # 3. Mavsumni yopish va yangi mavsum ochish
    season.is_active = False
    next_season = models.SeasonState(
        season_number=season.season_number + 1,
        start_date=now,
        end_date=now + timedelta(days=30),
        is_active=True,
    )
    session.add(next_season)

    # 4. Soft-reset
    # Qal'alarni dastlabki egalariga qaytarish, devor va olovlarni reset qilish
    from data.map_data import TERRITORIES_DATA
    terr_all = await session.execute(select(models.Territory))
    tier_defaults = {
        1: {"gold": 1000, "food": 2000, "iron": 900},
        2: {"gold": 600, "food": 1600, "iron": 520},
        3: {"gold": 380, "food": 1100, "iron": 340},
    }
    for t in terr_all.scalars().all():
        init_info = TERRITORIES_DATA.get(t.code, {})
        t.owner_house_id = init_info.get("initial_owner_id", t.owner_house_id)
        tier_val = init_info.get("castle_tier", getattr(t, "castle_tier", 2) or 2)
        d_inc = tier_defaults.get(tier_val, tier_defaults[2])
        t.gold_income = init_info.get("gold_income", d_inc["gold"])
        t.food_income = init_info.get("food_income", d_inc["food"])
        t.iron_income = init_info.get("iron_income", d_inc["iron"])
        t.castle_tier = tier_val
        t.conquered_by_user_id = None
        t.defense = init_info.get("defense", 500)
        t.castle_level = 1
        t.wildfire_count = 0
        t.reinforcements_json = None

    # Armiyalarni qisman yangilash (veteran bonus saqlanadi, progress yo'qolmaydi)
    armies_all = await session.execute(select(models.Army))
    for a in armies_all.scalars().all():
        a.infantry = max(100, int(a.infantry * 0.1))
        a.archers = max(50, int(a.archers * 0.1))
        a.cavalry = max(25, int(a.cavalry * 0.1))
        a.spearmen = max(25, int(a.spearmen * 0.1))
        a.special_troops = 0
        a.catapults = 0
        a.siege_towers = 0

    await session.commit()

    announcement = (
        f"👑🏆 **VESTEROSDA YANGI DAVR: {season.season_number}-MAVSUM YAKUNLANDI!** 🏆👑\n\n"
        f"🏛️ **TEMIR TAXT G'OLIBI:** **{winner_house_name}** xonadoni!\n"
        f"👑 **Yetti Qirollik Qiroli:** **{king_name}**\n"
        f"⚔️ **Mavsumning Eng Buyuk Jangchisi:** **{top_warrior_name}** ({top_warrior_prestige:,} nufuz)\n\n"
        f"📜 G'oliblar nomi abadiy **Shon-sharaf Zali (Hall of Fame)** solnomalariga oltin harflar bilan muhrlandi!\n\n"
        f"🌟 **{next_season.season_number}-MAVSUM BOSHLANDI!** (30 kunlik yangi kurash)\n"
        f"Vesteros qal'alari qayta taqsimlandi, armiyalar yangi g'alabalar uchun saflanmoqda!"
    )

    if bot_app:
        from core.notifier import notify_house_group
        h_res = await session.execute(select(models.House).where(models.House.group_chat_id.isnot(None)))
        for h in h_res.scalars().all():
            try:
                await notify_house_group(bot_app, h.id, announcement)
            except Exception:
                pass

    return True, announcement


async def get_season_status_summary(session: AsyncSession) -> Dict[str, Any]:
    """Mavsum haqida to'liq xulosaviy ma'lumot (admin paneli uchun)"""
    season = await get_active_season(session)
    now = datetime.utcnow()
    rem_seconds = max(0, int((season.end_date - now).total_seconds())) if season else 0
    rem_days = rem_seconds // 86400
    rem_hours = (rem_seconds % 86400) // 3600
    rem_mins = (rem_seconds % 3600) // 60

    # Mavsum bo'yicha eng yaxshi o'yinchilarni aniqlash
    # 1. Avval joriy mavsumdagi SeasonPlayerState (SO ochkosi bo'yicha) tekshiriladi
    top_players = []
    if season:
        pss_res = await session.execute(
            select(models.SeasonPlayerState)
            .where(
                models.SeasonPlayerState.season_number == season.season_number,
                models.SeasonPlayerState.season_points > 0,
            )
            .order_by(models.SeasonPlayerState.season_points.desc())
            .limit(3)
        )
        pss_list = pss_res.scalars().all()
        for pss in pss_list:
            u_res = await session.execute(
                select(models.User)
                .options(
                    selectinload(models.User.characters),
                    selectinload(models.User.house),
                    selectinload(models.User.army),
                )
                .where(models.User.id == pss.user_id)
            )
            u = u_res.scalar_one_or_none()
            if u:
                top_players.append(u)

    # 2. Agar mavsumiy holat bo'lmasa, umumiy User reytingi (prestige, level, gold) bo'yicha olinadi
    if not top_players:
        top_users_res = await session.execute(
            select(models.User)
            .options(
                selectinload(models.User.characters),
                selectinload(models.User.house),
                selectinload(models.User.army),
            )
            .order_by(models.User.prestige.desc(), models.User.level.desc(), models.User.gold.desc())
            .limit(3)
        )
        top_players = list(top_users_res.scalars().all())

    kl_res = await session.execute(
        select(models.Territory).where(models.Territory.code == "kings_landing")
    )
    kl_terr = kl_res.scalar_one_or_none()
    winner_house = None
    if kl_terr and kl_terr.owner_house_id:
        winner_house = await session.get(models.House, kl_terr.owner_house_id)
    if not winner_house and top_players and top_players[0].house:
        winner_house = top_players[0].house
    if not winner_house:
        top_h_res = await session.execute(
            select(models.House)
            .where(models.House.code != "white_walkers")
            .order_by(models.House.prestige.desc())
            .limit(1)
        )
        winner_house = top_h_res.scalar_one_or_none()

    winner_house_name = winner_house.name if winner_house else "Vesteros Ittifoqi"
    winner_house_emoji = winner_house.emoji if winner_house else "🏰"
    winner_house_id = winner_house.id if winner_house else None
    king_name = "Noma'lum Lord"
    king_user = None
    if winner_house and winner_house.lord_user_id and winner_house.lord_user_id >= 100000000:
        king_user = await get_user_by_telegram_id(session, winner_house.lord_user_id)
        if king_user:
            k_char_res = await session.execute(
                select(models.Character.name).where(models.Character.user_id == king_user.id).limit(1)
            )
            k_name = k_char_res.scalar_one_or_none()
            king_name = f"{king_user.full_name} ({k_name})" if k_name and k_name != king_user.full_name else king_user.full_name
    elif top_players:
        king_user = top_players[0]
        k_name = king_user.characters[0].name if king_user.characters else None
        king_name = f"{king_user.full_name} ({k_name})" if k_name and k_name != king_user.full_name else king_user.full_name

    top3_list = []
    for rank, p in enumerate(top_players, start=1):
        char_name = p.characters[0].name if p.characters else p.full_name
        display_name = f"{p.full_name} ({char_name})" if char_name and char_name != p.full_name else p.full_name
        h_name = p.house.name if p.house else "Mustaqil"
        top3_list.append({
            "rank": rank,
            "telegram_id": p.telegram_id,
            "name": display_name,
            "house": h_name,
            "prestige": p.prestige or 0,
            "level": p.level or 1,
        })

    season_num = season.season_number if season else 1

    if season_num == 1:
        from config import SEASON_1_LEGACY_WINNERS
        winner_house_id = SEASON_1_LEGACY_WINNERS["winner_house_id"]
        winner_house_name = SEASON_1_LEGACY_WINNERS["winner_house_name"]
        winner_house_emoji = "🐉"
        king_name = SEASON_1_LEGACY_WINNERS["king_name"]
        top3_list = SEASON_1_LEGACY_WINNERS["top3"]

    return {
        "season_number": season_num,
        "start_date": season.start_date if season else now,
        "end_date": season.end_date if season else now,
        "rem_days": rem_days,
        "rem_hours": rem_hours,
        "rem_mins": rem_mins,
        "winner_house_id": winner_house_id,
        "winner_house_name": winner_house_name,
        "winner_house_emoji": winner_house_emoji,
        "king_name": king_name,
        "king_user": king_user,
        "top3_players": top3_list,
        "raw_top_players": top_players,
    }


async def admin_conclude_and_restart_season(session: AsyncSession, bot_app=None) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Admin tomonidan mavsumni yakunlash va yangi mavsum boshlash:
    1. O'yin g'olibi (Temir Taxt sohibi / Qirol) Shon-sharaf zaliga (Hall of Fame) yoziladi.
    2. TOP 3 o'yinchilariga yangi mavsum uchun SeasonTopBonus yoziladi.
    3. Butun o'yin 0 ga tushiriladi (reset_entire_game).
    4. Yangi mavsum (SeasonState) yaratiladi va xabarnomalar yuboriladi.
    """
    summary = await get_season_status_summary(session)
    season = await get_active_season(session)
    if not season:
        return False, "Faol mavsum topilmadi.", {}

    now = datetime.utcnow()
    current_season_num = summary["season_number"]
    next_season_num = current_season_num + 1

    # Agar 1-Mavsum yakunlanayotgan bo'lsa, test va eski sinov HallOfFame / SeasonState yozuvlarini tozalash
    if current_season_num == 1:
        await session.execute(delete(models.HallOfFame))
        await session.execute(delete(models.SeasonTopBonus))
        await session.execute(delete(models.SeasonState))
        s1_record = models.SeasonState(
            season_number=1,
            title="1-Mavsum: Temir Taxt Qadami",
            theme_description="Vesterosda hukmronlik uchun kurashning ilk mavsumi.",
            start_date=now - timedelta(days=30),
            end_date=now,
            is_active=False,
            is_concluded=True,
            snapshot_data="{}",
            created_at=now - timedelta(days=30),
        )
        session.add(s1_record)
        await session.flush()
    else:
        await session.execute(
            delete(models.HallOfFame).where(
                or_(
                    models.HallOfFame.winner_house_name == "The White Walkers",
                    models.HallOfFame.king_name == "Lord Alpha (Champion)",
                )
            )
        )
        await session.execute(
            delete(models.SeasonState).where(models.SeasonState.season_number >= next_season_num)
        )
        await session.execute(
            update(models.SeasonState).values(is_active=False, is_concluded=True)
        )
        await session.flush()

    if current_season_num == 1:
        from config import SEASON_1_LEGACY_WINNERS
        winner_house_name = SEASON_1_LEGACY_WINNERS["winner_house_name"]
        winner_house_id = SEASON_1_LEGACY_WINNERS["winner_house_id"]
        overall_winner_name = SEASON_1_LEGACY_WINNERS["king_name"]
        top_warrior_name = SEASON_1_LEGACY_WINNERS["top_warrior_name"]
        top_warrior_prestige = SEASON_1_LEGACY_WINNERS["top_warrior_prestige"]

        # 1. Shon-sharaf zaliga yozish (faqat o'yinni yutgan shaxs va xonadon)
        hof_entry = models.HallOfFame(
            season_number=1,
            winner_house_id=winner_house_id,
            winner_house_name=winner_house_name,
            king_user_id=None,
            king_name=overall_winner_name,
            top_warrior_name=top_warrior_name,
            top_warrior_prestige=top_warrior_prestige,
            top_so_user_id=None,
            top_so_player_name=overall_winner_name,
            top_so_points=top_warrior_prestige,
            top_guild_name=winner_house_name,
            snapshot_json=json.dumps([
                {"rank": item["rank"], "name": item["name"], "house_name": item["house"], "prestige": item["prestige"]}
                for item in SEASON_1_LEGACY_WINNERS["top3"]
            ]),
            concluded_at=now,
        )
        session.add(hof_entry)

        # 2. Yangi mavsum uchun TOP 3 o'yinchilariga bonus yozish
        top3_custom = SEASON_1_LEGACY_WINNERS["top3"]
        top3_details = []
        for item in top3_custom:
            bonus_entry = models.SeasonTopBonus(
                season_number=1,
                telegram_id=item["telegram_id"],
                character_name=item["name"],
                rank_position=item["rank"],
                prestige=item["prestige"],
                is_claimed=False,
                created_at=now,
            )
            session.add(bonus_entry)
            top3_details.append(item)
    else:
        winner_house_name = summary["winner_house_name"]
        winner_house_id = summary["winner_house_id"]
        king_name = summary["king_name"]

        raw_top = summary["raw_top_players"]
        top1_player = raw_top[0] if len(raw_top) > 0 else None
        top_warrior_prestige = top1_player.prestige if top1_player else 0

        # O'yinni yutgan odam (Temir Taxt Qiroli yoki Top 1 jangchi)
        overall_winner_name = king_name if king_name and king_name != "Noma'lum Lord" else (top1_player.full_name if top1_player else "Vesteros Qiroli")

        # 1. Shon-sharaf zaliga yozish (faqat o'yinni yutgan shaxs)
        hof_entry = models.HallOfFame(
            season_number=current_season_num,
            winner_house_id=winner_house_id,
            winner_house_name=winner_house_name,
            king_user_id=None,
            king_name=overall_winner_name,
            top_warrior_name=overall_winner_name,
            top_warrior_prestige=top_warrior_prestige,
            concluded_at=now,
        )
        session.add(hof_entry)

        # 2. Yangi mavsum uchun TOP 3 o'yinchilariga bonus yozish
        top3_details = []
        for rank, p in enumerate(raw_top, start=1):
            char_name = p.characters[0].name if p.characters else p.full_name
            bonus_entry = models.SeasonTopBonus(
                season_number=current_season_num,
                telegram_id=p.telegram_id,
                character_name=char_name,
                rank_position=rank,
                prestige=p.prestige or 0,
                is_claimed=False,
                created_at=now,
            )
            session.add(bonus_entry)
            top3_details.append({
                "rank": rank,
                "name": char_name,
                "prestige": p.prestige or 0,
                "telegram_id": p.telegram_id,
            })

    # 3. Joriy mavsumni yopish va yangi mavsumni ochish
    next_season = models.SeasonState(
        season_number=next_season_num,
        title=f"{next_season_num}-Mavsum: Ajdarlar va Muz Davri",
        theme_description="Vesterosda yangi mavsum boshlandi! Qal'alar qayta taqsimlandi, 6 xil qudratli ajdarlar va yangi shon-sharaf sizni kutmoqda.",
        start_date=now,
        end_date=now + timedelta(days=30),
        is_active=True,
        is_concluded=False,
        snapshot_data="{}",
        created_at=now,
    )
    session.add(next_season)

    # Shon-sharaf zali va mavsum bonuslarini avval xavfsiz saqlash
    await session.commit()

    # 4. Butun o'yinni 0 ga tushirish (reset_entire_game)
    await reset_entire_game(session)

    # E'lon matni
    top_lines = ""
    for item in top3_details:
        badge = "🥇" if item["rank"] == 1 else ("🥈" if item["rank"] == 2 else "🥉")
        top_lines += f"{badge} *{item['rank']}-o'rin:* {item['name']} ({item['prestige']:,}🎖️)\n"

    if not top_lines:
        top_lines = "Jangchilar ro'yxati shakllanmagan edi.\n"

    announcement = (
        f"👑🏆 *VESTEROSDA YANGI DAVR: {current_season_num}-MAVSUM YAKUNLANDI!* 🏆👑\n\n"
        f"🏛️ *TEMIR TAXT G'OLIBI:* *{winner_house_name}* xonadoni!\n"
        f"👑 *Vesteros Chempioni (Qirol):* *{overall_winner_name}*\n\n"
        f"📜 O'yin g'olibi nomi abadiy *Shon-sharaf Zali (Hall of Fame)* solnomalariga oltin harflar bilan muhrlandi!\n\n"
        f"🎖️ *YANGI MAVSUM UCHUN BONUSGA EGA BO'LGAN TOP 3 LORDLAR:*\n"
        f"{top_lines}\n"
        f"🌟 *{next_season_num}-MAVSUM RASMAN BOSHLANDI!*\n"
        f"Barcha o'yinchilar ma'lumotlari 0 ga tushirildi. Qal'alar qayta taqsimlandi!\n"
        f"Barcha lordlar /start buyrug'i orqali qaytadan o'z taqdirini tanlashi va jangga kirishi mumkin!"
    )

    if bot_app:
        from core.notifier import notify_house_group
        h_res = await session.execute(select(models.House).where(models.House.group_chat_id.isnot(None)))
        for h in h_res.scalars().all():
            try:
                await notify_house_group(bot_app, h.id, announcement, parse_mode="Markdown")
            except Exception:
                pass

    return True, announcement, {
        "season_number": current_season_num,
        "next_season_number": next_season_num,
        "winner_name": overall_winner_name,
        "winner_house": winner_house_name,
        "top3_players": top3_details,
        "rewards_granted_count": len(top3_details),
    }


async def admin_restart_current_season(session: AsyncSession, bot_app=None) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Admin tomonidan joriy mavsumni (mavsum raqamini o'zgartirmasdan) 0 dan qayta boshlash:
    1. Barcha o'yinchilar, armiyalar va qal'alar 0 ga tushiriladi (reset_entire_game).
    2. Joriy mavsumning muddati (start_date = now, end_date = now + 30 days) yangilanadi.
    3. Mavsum raqami (masalan 1-mavsum) o'zgarishsiz qoladi.
    """
    season = await get_active_season(session)
    if not season:
        return False, "Faol mavsum topilmadi.", {}

    now = datetime.utcnow()
    current_season_num = season.season_number

    # 1. Butun o'yinni 0 ga tushirish
    await reset_entire_game(session)

    # 2. Mavsum muddatini qayta yangilash
    await session.execute(
        update(models.SeasonState)
        .where(models.SeasonState.season_number == current_season_num)
        .values(start_date=now, end_date=now + timedelta(days=30), is_active=True)
    )
    await session.commit()

    announcement = (
        f"🔄⚡ **QIROL FARMONI: {current_season_num}-MAVSUM QAYTA BOSHLANDI (RESTART)!** ⚡🔄\n\n"
        f"Administrator qarori bilan **{current_season_num}-Mavsum** barcha lordlar uchun 0 dan qayta boshlandi!\n\n"
        f"• Barcha xazinolar, armiyalar va darajalar boshlang'ich holatiga qaytarildi.\n"
        f"• 60 ta qal'a mudofaasi va taqsimoti qayta tiklandi.\n"
        f"• Hozirning o'zida /start buyrug'i orqali yangi taqdiringizni tanlang va Temir Taxt uchun kurashga kiring!"
    )

    if bot_app:
        from core.notifier import notify_house_group
        h_res = await session.execute(select(models.House).where(models.House.group_chat_id.isnot(None)))
        for h in h_res.scalars().all():
            try:
                await notify_house_group(bot_app, h.id, announcement, parse_mode="Markdown")
            except Exception:
                pass

    return True, announcement, {"season_number": current_season_num}


async def get_pending_season_bonus(session: AsyncSession, telegram_id: int) -> Optional[models.SeasonTopBonus]:
    """O'yinchi uchun o'tgan mavsumdan qolgan kutilayotgan bonusni olish"""
    res = await session.execute(
        select(models.SeasonTopBonus)
        .where(
            models.SeasonTopBonus.telegram_id == telegram_id,
            models.SeasonTopBonus.is_claimed == False,
        )
        .order_by(models.SeasonTopBonus.season_number.desc())
    )
    return res.scalars().first()


async def apply_season_top_bonus(session: AsyncSession, user: models.User, bonus: models.SeasonTopBonus) -> Tuple[bool, str]:
    """Foydalanuvchiga mavsumiy TOP bonusini biriktirish"""
    if not user or not bonus or bonus.is_claimed:
        return False, ""

    season_num = bonus.season_number
    pos = bonus.rank_position

    if pos == 1:
        title = f"🏆 {season_num}-Mavsum Chempioni"
        gold_bonus = 2500
        food_bonus = 5000
        iron_bonus = 1500
        prestige_bonus = 100
        inf_bonus = 150
        arc_bonus = 100
        cav_bonus = 50
        spear_bonus = 50
        pos_badge = "🥇 1-o'rin (Mavsum Chempioni)"
    elif pos == 2:
        title = f"🥈 {season_num}-Mavsum Vitse-Chempioni"
        gold_bonus = 1500
        food_bonus = 3000
        iron_bonus = 1000
        prestige_bonus = 60
        inf_bonus = 100
        arc_bonus = 60
        cav_bonus = 30
        spear_bonus = 30
        pos_badge = "🥈 2-o'rin (Vitse-Chempion)"
    else:
        title = f"🥉 {season_num}-Mavsum Bronza Botiri"
        gold_bonus = 1000
        food_bonus = 2000
        iron_bonus = 600
        prestige_bonus = 30
        inf_bonus = 70
        arc_bonus = 40
        cav_bonus = 20
        spear_bonus = 20
        pos_badge = "🥉 3-o'rin (Bronza Botiri)"

    user.title = title
    user.gold = (user.gold or 0) + gold_bonus
    user.food = (user.food or 0) + food_bonus
    user.iron = (user.iron or 0) + iron_bonus
    user.prestige = (user.prestige or 0) + prestige_bonus

    user_army = await get_user_army(session, user.id)
    if user_army:
        user_army.infantry = (user_army.infantry or 0) + inf_bonus
        user_army.archers = (user_army.archers or 0) + arc_bonus
        user_army.cavalry = (user_army.cavalry or 0) + cav_bonus
        user_army.spearmen = (user_army.spearmen or 0) + spear_bonus
        session.add(user_army)

    bonus.is_claimed = True
    bonus.claimed_at = datetime.utcnow()
    await session.commit()

    army_total = inf_bonus + arc_bonus + cav_bonus + spear_bonus
    bonus_note = (
        f"\n\n🌟 **OLDINGI MAVSUM CHEMPIONLIK BONSI!**\n"
        f"Siz o'tgan **{season_num}-Mavsumda** {pos_badge} bo'lganingiz uchun:\n"
        f"👑 Sharafli Unvon: **{title}**\n"
        f"🪙 **+{gold_bonus:,}** Oltin | 🌾 **+{food_bonus:,}** Oziq-ovqat | ⛓️ **+{iron_bonus:,}** Temir\n"
        f"🎖️ **+{prestige_bonus}** Nufuz\n"
        f"🛡️ **+{army_total}** ta Saralangan Qo'shin hamyoningiz va armiyangizga qo'shildi!"
    )
    return True, bonus_note



# ============================================================
# 24. AFSONAVIY QAHRAMONLAR (LEGENDARY CHAMPIONS)
# ============================================================
from data.champions_data import LEGENDARY_CHAMPIONS

async def get_user_champion(session: AsyncSession, user_id: int) -> Optional[dict]:
    """Foydalanuvchi armiyasidagi faol qahramon ma'lumotlarini olish"""
    res = await session.execute(select(models.Army).where(models.Army.user_id == user_id))
    army = res.scalar_one_or_none()
    if army and army.champion and army.champion in LEGENDARY_CHAMPIONS:
        return LEGENDARY_CHAMPIONS[army.champion]
    return None


async def recruit_champion(session: AsyncSession, user_id: int, champion_id: str) -> Tuple[bool, str]:
    """Afsonaviy sarkardani xizmatga tayinlash"""
    if champion_id not in LEGENDARY_CHAMPIONS:
        return False, "❌ Noma'lum qahramon."

    champ = LEGENDARY_CHAMPIONS[champion_id]
    user = await get_user_any(session, user_id)
    if not user:
        return False, "Foydalanuvchi topilmadi."

    res = await session.execute(select(models.Army).where(models.Army.user_id == user_id))
    army = res.scalar_one_or_none()
    if not army:
        return False, "Armiya topilmadi."

    if army.champion == champion_id:
        return False, f"❌ {champ['name']} allaqachon armiyangiz bosh qo'mondoni!"

    cost_gold = champ.get("cost_gold", 3000)
    cost_prestige = champ.get("cost_prestige", 80)

    if (user.gold or 0) < cost_gold:
        return False, f"❌ Qahramonni yollash uchun {cost_gold:,}🪙 Oltin kerak! (Sizda: {user.gold:,}🪙)"
    if (user.prestige or 0) < cost_prestige:
        return False, f"❌ Qahramonni yollash uchun {cost_prestige:,}🎖️ Nufuz kerak! (Sizda: {user.prestige:,}🎖️)"

    user.gold -= cost_gold
    user.prestige -= cost_prestige
    army.champion = champion_id
    await session.commit()

    return True, (
        f"⚔️🎖️ **QAHRAMON TAYINLANDI!**\n\n"
        f"{champ['emoji']} **{champ['name']}** endi armiyangiz Bosh Sarkardasi!\n"
        f"📜 _'{champ['description']}'_\n\n"
        f"Janglarda ushbu qahramon qo'shiningizga xos ustunlik beradi!"
    )


async def dismiss_champion(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Qahramonni vazifasidan ozod qilish"""
    res = await session.execute(select(models.Army).where(models.Army.user_id == user_id))
    army = res.scalar_one_or_none()
    if not army or not army.champion:
        return False, "❌ Sizda faol bosh sarkarda tayinlanmagan."

    old_champ = LEGENDARY_CHAMPIONS.get(army.champion, {}).get("name", "Qahramon")
    army.champion = None
    await session.commit()

    return True, f"✅ **{old_champ}** sarkardalik vazifasidan ozod etildi."


# ============================================================
# 25. JOSUSLIK VA QIZIL TO'Y (ESPIONAGE & SABOTAGE CRUD)
# ============================================================

SPY_MISSION_COSTS = {
    "scout": 100,
    "sabotage": 400,
    "open_gates": 800,
}


def get_spy_mission_odds(territory: models.Territory, mission_type: str) -> Dict[str, Any]:
    """Qal'a bo'yicha josuslik ehtimolliklari va qarshi-josuslik (counter-espionage) bonuslarini hisoblash"""
    base_rates = {"scout": 0.85, "sabotage": 0.65, "open_gates": 0.55}
    base = base_rates.get(mission_type, 0.50)
    c_lvl = getattr(territory, "castle_level", 1) or 1
    # Bino bonusi: Har bir qal'a bosqichi (castle_level) dushman josuslarini aniqlash ehtimolini +7% ga oshiradi
    keep_bonus = max(0.0, (c_lvl - 1) * 0.07)
    wall_def = getattr(territory, "defense", 0) or 0
    wall_bonus = 0.05 if wall_def >= 1000 else (0.10 if wall_def >= 2000 else 0.0)
    total_counter = keep_bonus + wall_bonus
    effective_success = max(0.20, min(0.95, base - total_counter))
    return {
        "base_rate": base,
        "effective_success": effective_success,
        "success_pct": int(round(effective_success * 100)),
        "detection_pct": int(round((1.0 - effective_success) * 100)),
        "counter_bonus_pct": int(round(total_counter * 100)),
        "castle_level": c_lvl,
    }


async def send_spy_mission(
    session: AsyncSession,
    user_id: int,
    target_territory_id: int,
    mission_type: str,
    bot_app=None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Qal'aga josus yuborish (Razvedka, Sabotaj, Darvozalarni ochish).
    """
    if mission_type not in SPY_MISSION_COSTS:
        return False, "❌ Noma'lum josuslik topshirig'i.", {}

    cost = SPY_MISSION_COSTS[mission_type]

    user_res = await session.execute(select(models.User).where(models.User.id == user_id))
    user = user_res.scalar_one_or_none()
    if not user:
        return False, "❌ O'yinchi topilmadi.", {}

    await check_and_reset_daily_limits(session, user)

    # Kunlik limit tekshiruvi: har biriga 2 tadan
    if mission_type == "scout":
        if getattr(user, "daily_spy_scout_count", 0) >= 2:
            return False, "❌ Bugungi Razvedka limitingiz (2/2) tugagan! Ertaga yana urinib ko'rishingiz mumkin.", {}
    elif mission_type == "sabotage":
        if getattr(user, "daily_spy_sabotage_count", 0) >= 2:
            return False, "❌ Bugungi Sabotaj limitingiz (2/2) tugagan! Ertaga yana urinib ko'rishingiz mumkin.", {}
    elif mission_type == "open_gates":
        if getattr(user, "daily_spy_gates_count", 0) >= 2:
            return False, "❌ Bugungi Darvozalarni ochish limitingiz (2/2) tugagan! Ertaga yana urinib ko'rishingiz mumkin.", {}

    if user.gold < cost:
        return False, f"❌ Josus yollash uchun {cost:,}💰 Oltin kerak! (Sizda: {user.gold:,}💰)", {}

    terr_res = await session.execute(
        select(models.Territory).where(models.Territory.id == target_territory_id)
    )
    territory = terr_res.scalar_one_or_none()
    if not territory:
        return False, "❌ Maqsadli hudud/qal'a topilmadi.", {}

    if getattr(territory, "conquered_by_user_id", None) == user.id:
        return False, "❌ O'zingiz egallagan qal'aga josus yubora olmaysiz!", {}

    if user.house_id and territory.owner_house_id == user.house_id:
        return False, "❌ O'z xonadoningiz qal'asiga josus yubora olmaysiz!", {}

    # Oltinni yechish va limitni oshirish
    user.gold -= cost
    if mission_type == "scout":
        user.daily_spy_scout_count = getattr(user, "daily_spy_scout_count", 0) + 1
        limit_str = f"\n📊 Bugungi Razvedka limitingiz: **{user.daily_spy_scout_count}/2** ta"
    elif mission_type == "sabotage":
        user.daily_spy_sabotage_count = getattr(user, "daily_spy_sabotage_count", 0) + 1
        limit_str = f"\n📊 Bugungi Sabotaj limitingiz: **{user.daily_spy_sabotage_count}/2** ta"
    elif mission_type == "open_gates":
        user.daily_spy_gates_count = getattr(user, "daily_spy_gates_count", 0) + 1
        limit_str = f"\n📊 Bugungi Darvozalarni ochish limitingiz: **{user.daily_spy_gates_count}/2** ta"
    else:
        limit_str = ""

    # Ehtimolliklar va Qal'a Istehkomi (Keep/Castle Level) bonusi:
    # scout: 85% base, sabotage: 65% base, open_gates: 55% base
    success_rates = {
        "scout": 0.85,
        "sabotage": 0.65,
        "open_gates": 0.55,
    }

    base_rate = success_rates.get(mission_type, 0.50)
    c_lvl = getattr(territory, "castle_level", 1) or 1
    # Bino bonusi: Har bir qal'a bosqichi (castle_level) dushman josuslarini aniqlash ehtimolini +7% ga oshiradi
    keep_detection_bonus = max(0.0, (c_lvl - 1) * 0.07)
    wall_def = getattr(territory, "defense", 0) or 0
    wall_detection_bonus = 0.05 if wall_def >= 1000 else (0.10 if wall_def >= 2000 else 0.0)
    total_counter_bonus = keep_detection_bonus + wall_detection_bonus
    effective_success = max(0.20, min(0.95, base_rate - total_counter_bonus))

    roll = random.random()
    is_success = roll <= effective_success

    report_data = {}
    now = datetime.utcnow()

    # Himoyachi qal'a sohibini yoki xonadon lordini topish
    defender_lord = None
    if getattr(territory, "conquered_by_user_id", None):
        defender_lord = await session.get(models.User, territory.conquered_by_user_id)
    elif territory.owner_house_id:
        h_obj = await session.get(models.House, territory.owner_house_id)
        if h_obj and h_obj.lord_user_id:
            defender_lord = await get_user_by_telegram_id(session, h_obj.lord_user_id)

    if not is_success:
        # Josus fosh bo'ldi va qatl etildi
        penalties = {"scout": 5, "sabotage": 15, "open_gates": 25}
        pen = penalties.get(mission_type, 10)
        user.prestige = max(0, user.prestige - pen)

        report_text = (
            f"🕵️🚨 **JOSUS QO'LGA OLINDI VA QATL ETILDI!**\n\n"
            f"🏰 Qal'a: **{territory.name}**\n"
            f"Siz yuborgan ayg'oqchi devordan oshib o'tayotganda sergak soqchilar tomonidan ushlandi.\n"
            f"Qiynoqlardan so'ng josus omma oldida dorga osildi!\n\n"
            f"📉 Yo'qotish: -{cost:,}💰 Oltin, -{pen}🎖️ Nufuz.{limit_str}"
        )

        mission = models.SpyMission(
            user_id=user.id,
            target_territory_id=territory.id,
            mission_type=mission_type,
            cost_gold=cost,
            status="caught",
            report_text=report_text,
            created_at=now,
        )
        session.add(mission)
        await session.commit()

        # Himoyachiga ogohlantirish yuborish
        if bot_app and defender_lord and defender_lord.telegram_id:
            try:
                await bot_app.bot.send_message(
                    chat_id=defender_lord.telegram_id,
                    text=(
                        f"🛡️🚨 **QAL'ADA DUSHMAN JOSUSI USHLANDI!**\n\n"
                        f"🏰 **{territory.name}** qal'angizga yashirincha suqilib kirmoqchi bo'lgan noma'lum josus qo'riqchilar tomonidan qo'lga olindi va qatl etildi!"
                    ),
                    parse_mode="Markdown"
                )
            except Exception:
                pass

        return False, report_text, {"status": "caught"}

    # MUVAFFAQIYATLI TOPSHIRIQ
    if mission_type == "scout":
        # Razvedka
        user.prestige += 2
        # Ajdar bormi?
        dr_info = get_stationed_dragon_info(territory)
        dr_text = "🐉 Ajdar: *Qal'ada ajdar yo'q*"
        if dr_info and isinstance(dr_info, dict):
            dr_name = dr_info.get("name", "Noma'lum Ajdar")
            dr_pow = dr_info.get("power", 0)
            dr_text = f"🐉 Ajdar: **{dr_name}** (⚡ {dr_pow} quvvat)"

        report_text = (
            f"🕵️📜 **JOSUSLIK RAZVEDKA HISOBOTI**\n\n"
            f"🏰 Qal'a: **{territory.name}** ({territory.castle_name})\n"
            f"🛡️ Devor mudofaasi: **{territory.defense}** | Istehkom Tier: **{territory.castle_level}**\n"
            f"💚 Wildfire bochkalari: **{territory.wildfire_count}** ta\n"
            f"{dr_text}\n\n"
            f"👥 **GARNIZON KUCHLARI:**\n"
            f"• 🗡️ Piyodalar: **{territory.garrison_infantry:,}**\n"
            f"• 🏹 Kamonchilar: **{territory.garrison_archers:,}**\n"
            f"• 🐎 Otliqlar: **{territory.garrison_cavalry:,}**\n"
            f"• 🔱 Nayzadorlar: **{territory.garrison_spearmen:,}**\n\n"
            f"🎖️ Nufuz: +2 ball qo'shildi.{limit_str}"
        )
        report_data = {
            "infantry": territory.garrison_infantry,
            "archers": territory.garrison_archers,
            "cavalry": territory.garrison_cavalry,
            "spearmen": territory.garrison_spearmen,
            "defense": territory.defense,
            "wildfire": territory.wildfire_count,
        }

    elif mission_type == "sabotage":
        # Sabotaj
        user.prestige += 5
        sabotage_effect = ""
        if territory.wildfire_count > 0:
            destroyed_wf = min(territory.wildfire_count, random.randint(1, 2))
            territory.wildfire_count -= destroyed_wf
            sabotage_effect = f"💚🔥 Josus yashirincha kirib, **{destroyed_wf}** bochka Yovvoyi Olovni (Wildfire) xandaqqa to'kib yoqib yubordi!"
        else:
            dmg = random.randint(60, 140)
            territory.defense = max(50, territory.defense - dmg)
            sabotage_effect = f"🏰💥 Josuslar qal'a yog'och konstruksiyalari va mudofaa moslamalariga o't qo'ydi: devor mustahkamligi **-{dmg}** ballga tushirildi! (Hozirgi devor: **{territory.defense}**)"

        report_text = (
            f"🔥🕵️ **SABOTAJ MUVAFFAQIYATLI AMALGA OSHIRILDI!**\n\n"
            f"🏰 Qal'a: **{territory.name}**\n"
            f"{sabotage_effect}\n\n"
            f"🎖️ Jasorat uchun +5 Nufuz berildi.{limit_str}"
        )
        report_data = {
            "status": "success",
            "type": "sabotage",
            "defense": territory.defense,
            "wildfire": territory.wildfire_count,
        }

        if bot_app and defender_lord and defender_lord.telegram_id:
            try:
                await bot_app.bot.send_message(
                    chat_id=defender_lord.telegram_id,
                    text=(
                        f"🔥🚨 **DIQQAT! QAL'ANGIZDA SABOTAJ SODIR ETILDI!**\n\n"
                        f"🏰 **{territory.name}** qal'asiga suqilib kirgan sabotajchilar mudofaaga zarba berib, qochib ketishga ulgurdi!"
                    ),
                    parse_mode="Markdown"
                )
            except Exception:
                pass

    elif mission_type == "open_gates":
        # Darvozalarni ochish
        user.prestige += 7
        territory.gates_compromised_until = now + timedelta(hours=2)
        report_text = (
            f"🚪🔓 **DARVOZALAR OCHILDI (QIZIL TO'Y NIFOG'I)!**\n\n"
            f"🏰 Qal'a: **{territory.name}**\n"
            f"Siz yuborgan josus soqchilarni chalg'itib, qal'aning temir darvoza zanjirini buzdi va ichkaridan ochib qo'ydi!\n\n"
            f"⏱️ Muddat: **2 soat** davomida ushbu qal'aga qilingan har qanday hujumda devor himoyasi **-30%** ga pasayadi!\n"
            f"🎖️ Nufuz: +7 ball qo'shildi.{limit_str}"
        )
        report_data = {
            "status": "success",
            "type": "open_gates",
            "gates_compromised_until": str(territory.gates_compromised_until),
        }

        if bot_app and defender_lord and defender_lord.telegram_id:
            try:
                await bot_app.bot.send_message(
                    chat_id=defender_lord.telegram_id,
                    text=(
                        f"🚪⚠️ **XAVF: DARVOZALAR BUZIB OCHILDI!**\n\n"
                        f"🏰 **{territory.name}** qal'angiz darvozalari dushman josusi tomonidan buzib ochildi! Keyingi 2 soat ichida qal'a devor himoyasi -30% zaif holatda bo'ladi!"
                    ),
                    parse_mode="Markdown"
                )
            except Exception:
                pass

    mission = models.SpyMission(
        user_id=user.id,
        target_territory_id=territory.id,
        mission_type=mission_type,
        cost_gold=cost,
        status="success",
        report_text=report_text,
        created_at=now,
    )
    session.add(mission)
    await session.commit()

    return True, report_text, report_data


async def get_user_spy_reports(session: AsyncSession, user_id: int, limit: int = 5) -> List[models.SpyMission]:
    """Foydalanuvchining oxirgi josuslik hisobotlari"""
    try:
        res = await session.execute(
            select(models.SpyMission)
            .where(models.SpyMission.user_id == user_id)
            .options(selectinload(models.SpyMission.target_territory))
            .order_by(desc(models.SpyMission.created_at))
            .limit(limit)
        )
        return res.scalars().all()
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning(f"get_user_spy_reports xatosi: {e}")
        return []


# ============================================================
# 26. RITSARLAR TURNIRI VA STAVKALAR (TOURNAMENT & BETS CRUD)
# ============================================================

async def get_active_tournament(session: AsyncSession) -> Optional[models.Tournament]:
    """Faol turnirni ishtirokchilari va stavkalari bilan olish"""
    res = await session.execute(
        select(models.Tournament)
        .where(models.Tournament.status == "active")
        .options(
            selectinload(models.Tournament.participants),
            selectinload(models.Tournament.bets),
        )
        .order_by(desc(models.Tournament.id))
        .limit(1)
        .execution_options(populate_existing=True)
    )
    return res.scalars().first()


async def get_or_create_active_tournament(session: AsyncSession) -> Optional[models.Tournament]:
    """Faol turnirni olish"""
    return await get_active_tournament(session)


NPC_LEGENDARY_KNIGHTS = [
    {"name": "🗡️ Ser Arthur Dayne (Tong Qilichi)", "power": 250, "tactic": "random", "tactics_seq": "rock,scissors,paper"},
    {"name": "⚔️ Ser Gregor Clegane (Tog')", "power": 245, "tactic": "rock", "tactics_seq": "rock,rock,rock"},
    {"name": "🦁 Ser Jaime Lannister (Qirolo'ldiruvchi)", "power": 240, "tactic": "scissors", "tactics_seq": "scissors,rock,scissors"},
    {"name": "🛡️ Ser Barristan Selmy (Jasur)", "power": 235, "tactic": "paper", "tactics_seq": "paper,rock,paper"},
    {"name": "🐍 Oberyn Martell (Qizil Ilon)", "power": 235, "tactic": "scissors", "tactics_seq": "scissors,paper,scissors"},
    {"name": "🐺 Jon Snow (Oq Bo'ri)", "power": 225, "tactic": "rock", "tactics_seq": "rock,paper,rock"},
    {"name": "🐕 Sandor Clegane (Tazi)", "power": 225, "tactic": "rock", "tactics_seq": "rock,scissors,rock"},
    {"name": "🌹 Ser Loras Tyrell (Gullar Ritsari)", "power": 215, "tactic": "paper", "tactics_seq": "paper,scissors,paper"},
    {"name": "🐉 Shahzoda Daemon Targaryen (Murtad)", "power": 248, "tactic": "rock", "tactics_seq": "rock,scissors,rock"},
    {"name": "🐲 Shahzoda Aemon (Ajdarlar Ritsari)", "power": 246, "tactic": "paper", "tactics_seq": "paper,paper,rock"},
    {"name": "🛡️ Ser Criston Cole (Qirol Tuzuvchi)", "power": 242, "tactic": "scissors", "tactics_seq": "scissors,scissors,paper"},
    {"name": "👑 Shahzoda Rhaegar Targaryen", "power": 238, "tactic": "rock", "tactics_seq": "rock,scissors,paper"},
    {"name": "🦌 Robert Baratheon (G'olib)", "power": 244, "tactic": "rock", "tactics_seq": "rock,rock,rock"},
    {"name": "🌻 Ser Garlan Tyrell (Mardonavor)", "power": 232, "tactic": "scissors", "tactics_seq": "scissors,rock,paper"},
    {"name": "🗡️ Syrio Forel (Braavos Birinchi Qilichi)", "power": 228, "tactic": "scissors", "tactics_seq": "scissors,scissors,paper"},
    {"name": "🗡️ Bronn (Qora Suv Lordi)", "power": 218, "tactic": "random", "tactics_seq": "random,random,random"},
    {"name": "🐻 Ser Jorah Mormont (Sadoqatli)", "power": 212, "tactic": "paper", "tactics_seq": "paper,rock,paper"},
    {"name": "⚡ Beric Dondarrion (Yashin Lordi)", "power": 215, "tactic": "rock", "tactics_seq": "rock,scissors,rock"},
    {"name": "🐙 Victarion Greyjoy (Temir Qo'l)", "power": 226, "tactic": "rock", "tactics_seq": "rock,rock,rock"},
    {"name": "🐎 Xal Drogo (Buyuk Otliq)", "power": 236, "tactic": "rock", "tactics_seq": "rock,scissors,rock"},
    {"name": "🏹 Brynden Tully (Qora Baliq)", "power": 220, "tactic": "paper", "tactics_seq": "paper,paper,rock"},
    {"name": "🛡️ Ser Gerold Hightower (Oq Buqa)", "power": 234, "tactic": "paper", "tactics_seq": "paper,paper,rock"},
    {"name": "🦇 Ser Oswell Whent", "power": 228, "tactic": "scissors", "tactics_seq": "scissors,rock,scissors"},
    {"name": "☀️ Shahzoda Lewyn Martell", "power": 226, "tactic": "scissors", "tactics_seq": "scissors,scissors,paper"},
    {"name": "🗡️ Gerold Dayne (Qorong'u Yulduz)", "power": 220, "tactic": "rock", "tactics_seq": "rock,scissors,rock"},
    {"name": "🪓 Areo Hotah (Norvos Qo'riqchisi)", "power": 225, "tactic": "rock", "tactics_seq": "rock,rock,rock"},
    {"name": "❄️ Tormund Giantsbane (Devkush)", "power": 214, "tactic": "rock", "tactics_seq": "rock,rock,scissors"},
    {"name": "🐺 Robb Stark (Yosh Bo'ri)", "power": 228, "tactic": "rock", "tactics_seq": "rock,scissors,paper"},
    {"name": "🦁 Tywin Lannister (Kasterli Qoyasi)", "power": 210, "tactic": "paper", "tactics_seq": "paper,paper,paper"},
    {"name": "⚔️ Ser Duncan the Tall (Baland)", "power": 230, "tactic": "rock", "tactics_seq": "rock,paper,rock"},
    {"name": "🗡️ Qhorin Halfhand (Yarimqo'l)", "power": 224, "tactic": "scissors", "tactics_seq": "scissors,scissors,paper"},
    {"name": "🐻 Greatjon Umber (Devqomat)", "power": 222, "tactic": "rock", "tactics_seq": "rock,rock,rock"},
]


def get_bracket_size(num_participants: int) -> int:
    """Turnir setkasi o'lchamini hisoblash (Olimpiya kamida 32 talik setka: 32, 64...)"""
    if num_participants <= 32:
        return 32
    else:
        p = 32
        while p < num_participants:
            p *= 2
        return p


def parse_participant_tactics(part: models.TournamentParticipant) -> dict:
    """Ishtirokchining umumiy va bosqichlar bo'yicha taktikalarini olish"""
    raw_seq = getattr(part, "tactics_seq", "") or ""
    tactic = getattr(part, "tactic", "rock") or "rock"
    result = {
        "default": raw_seq if raw_seq and not raw_seq.startswith("{") else f"{tactic},{tactic},{tactic}",
        "stages": {},
    }
    if raw_seq.startswith("{"):
        try:
            data = json.loads(raw_seq)
            if "default" in data:
                result["default"] = data["default"]
            for k, v in data.items():
                if k != "default":
                    result["stages"][k] = v
        except Exception:
            pass
    return result


def format_participant_tactics_summary(part: models.TournamentParticipant) -> str:
    """Foydalanuvchi interfeysi uchun taktikalar xulosasi"""
    p_info = parse_participant_tactics(part)
    icons = {"rock": "🪨 Tosh", "scissors": "✂️ Qaychi", "paper": "📜 Qog'oz", "random": "🎲 Kutilmagan"}

    def _fmt_seq(seq_str):
        if not seq_str:
            return "🪨 Tosh"
        items = [icons.get(x.strip().lower(), x) for x in seq_str.split(",")[:3]]
        return " ➔ ".join(items) if len(items) > 1 else items[0]

    stage_names = {
        "r16": "⚔️ 1/8 Nimchorak",
        "qf": "🛡️ 1/4 Chorak Final",
        "sf": "⚡ 1/2 Yarim Final",
        "final": "👑 Grand Final",
    }

    lines = [
        f"• **Umumiy Asosiy Taktika:** {_fmt_seq(p_info['default'])}"
    ]
    for st_key, st_title in stage_names.items():
        if st_key in p_info["stages"]:
            lines.append(f"• **{st_title}:** {_fmt_seq(p_info['stages'][st_key])}")
        else:
            lines.append(f"• **{st_title}:** _Umumiy taktika bo'yicha_")

    return "\n".join(lines)


async def enter_tournament(
    session: AsyncSession,
    user_id: int,
    use_champion: bool = False,
    tactic: str = "rock",
    tactics_seq: str = "rock,scissors,paper",
) -> Tuple[bool, str]:
    """Turnirga qatnashish (Cheklovsiz ishtirokchilar, Kirish to'lovi: 500 Oltin)"""
    tourney = await get_active_tournament(session)
    if not tourney:
        return False, "❌ Ayni paytda faol ritsarlar turniri mavjud emas. Yangi turnir e'lon qilinishini kuting!"

    user_res = await session.execute(select(models.User).where(models.User.id == user_id))
    user = user_res.scalar_one_or_none()
    if not user:
        return False, "❌ O'yinchi topilmadi."

    # Allaqachon qatnashayotganini tekshirish
    part_res = await session.execute(
        select(models.TournamentParticipant).where(
            models.TournamentParticipant.tournament_id == tourney.id,
            models.TournamentParticipant.user_id == user.id,
        )
    )
    if part_res.scalar_one_or_none():
        return False, "❌ Siz allaqachon ushbu turnirga qatnashgansiz!"

    fee = 500
    if user.gold < fee:
        return False, f"❌ Turnirga kirish to'lovi uchun {fee:,}💰 Oltin kerak! (Sizda: {user.gold:,}💰)"

    user.gold -= fee
    tourney.prize_pool += fee

    # Jangchi nomi va kuchi
    fighter_name = user.username or user.full_name or f"Ritsar #{user.id}"
    fighter_power = 120 + min(80, (user.prestige // 25))

    if use_champion:
        army_res = await session.execute(select(models.Army).where(models.Army.user_id == user.id))
        army = army_res.scalar_one_or_none()
        if army and army.champion and army.champion in LEGENDARY_CHAMPIONS:
            champ_data = LEGENDARY_CHAMPIONS[army.champion]
            fighter_name = f"{champ_data['emoji']} {champ_data['name']} (Sarkarda)"
            champ_powers = {
                "jaime_lannister": 240,
                "robb_stark": 235,
                "oberyn_martell": 235,
                "stannis_baratheon": 230,
                "arya_stark": 230,
                "jon_snow": 225,
                "brienne_tarth": 220,
            }
            fighter_power = champ_powers.get(army.champion, 210)

    presets = {
        "wall": ("paper", "paper,paper,rock", "🛡️ Devor Mudofaasi (📜 Qog'oz ➔ 📜 Qog'oz ➔ 🪨 Tosh)"),
        "strike": ("rock", "rock,scissors,rock", "⚔️ Shiddatli Hujum (🪨 Tosh ➔ ✂️ Qaychi ➔ 🪨 Tosh)"),
        "viper": ("scissors", "scissors,scissors,paper", "⚡ Ilon Hamlasi (✂️ Qaychi ➔ ✂️ Qaychi ➔ 📜 Qog'oz)"),
        "whirlwind": ("rock", "rock,scissors,paper", "🌪️ Girdob Taktikasi (🪨 Tosh ➔ ✂️ Qaychi ➔ 📜 Qog'oz)"),
        "random": ("random", "random,random,random", "🎲 Aralash / Kutilmagan"),
    }
    if tactic in presets:
        eff_tactic, eff_seq, t_label = presets[tactic]
    else:
        eff_tactic = tactic
        eff_seq = tactics_seq if tactics_seq else f"{tactic},{tactic},{tactic}"
        tactic_labels = {
            "rock": "🪨 Tosh (Og'ir Zarba)",
            "scissors": "✂️ Qaychi (Epchil Hamla)",
            "paper": "📜 Qog'oz (Qalqonli Mudofaa)",
            "random": "🎲 Aralash / Tasodifiy",
        }
        t_label = tactic_labels.get(tactic, "🪨 Tosh")

    # Gildiyani aniqlash (Stage 5)
    mem_res = await session.execute(
        select(models.GuildMember).where(models.GuildMember.user_id == user.id)
    )
    user_mem = mem_res.scalar_one_or_none()
    user_guild_id = None
    if user_mem:
        user_guild = await session.get(models.Guild, user_mem.guild_id)
        if user_guild and user_guild.is_active:
            user_guild_id = user_guild.id
            if user_guild.tag and not fighter_name.startswith(user_guild.tag):
                fighter_name = f"{user_guild.tag} {fighter_name}"

    part = models.TournamentParticipant(
        tournament_id=tourney.id,
        user_id=user.id,
        guild_id=user_guild_id,
        fighter_name=fighter_name,
        fighter_power=fighter_power,
        tactic=eff_tactic,
        tactics_seq=eff_seq,
        joined_at=datetime.utcnow(),
    )
    session.add(part)
    await session.commit()

    parts_count = len(tourney.participants or [])
    return True, (
        f"🏇⚔️ **TURNIRGA QO'SHILDINGIZ!**\n\n"
        f"Jangchi: **{fighter_name}**\n"
        f"Jang kuchi: **{fighter_power}** quvvat\n"
        f"🎯 Boshlang'ich Taktika: **{t_label}**\n"
        f"💰 Xazinaga +{fee:,} Oltin qo'shildi. Umumiy Jamg'arma: **{tourney.prize_pool:,}** Oltin!\n"
        f"👥 Hozircha ishtirokchilar: **{parts_count}** nafar\n\n"
        f"💡 _Eslatma: Har bir bosqich/bellashuvdan oldin o'z taktikangizni [⚙️ Taktikani Sozlash] orqali alohida o'zgartirishingiz mumkin!_"
    )


async def update_tournament_tactic(
    session: AsyncSession,
    user_id: int,
    tactic: str,
    tactics_seq: Optional[str] = None,
    stage: Optional[str] = None,
) -> Tuple[bool, str]:
    """Turnir ishtirokchisining jang taktikasini o'zgartirish (Umumiy yoki har bir bosqich uchun alohida)"""
    tourney = await get_active_tournament(session)
    if not tourney:
        return False, "❌ Faol turnir topilmadi."

    part_res = await session.execute(
        select(models.TournamentParticipant).where(
            models.TournamentParticipant.tournament_id == tourney.id,
            models.TournamentParticipant.user_id == user_id,
        )
    )
    part = part_res.scalar_one_or_none()
    if not part:
        return False, "❌ Siz ushbu turnirda ishtirok etmayapsiz."

    presets = {
        "wall": {
            "tactic": "paper",
            "seq": "paper,paper,rock",
            "label": "🛡️ Devor Mudofaasi (📜 Qog'oz ➔ 📜 Qog'oz ➔ 🪨 Tosh)",
        },
        "strike": {
            "tactic": "rock",
            "seq": "rock,scissors,rock",
            "label": "⚔️ Shiddatli Hujum (🪨 Tosh ➔ ✂️ Qaychi ➔ 🪨 Tosh)",
        },
        "viper": {
            "tactic": "scissors",
            "seq": "scissors,scissors,paper",
            "label": "⚡ Ilon Hamlasi (✂️ Qaychi ➔ ✂️ Qaychi ➔ 📜 Qog'oz)",
        },
        "whirlwind": {
            "tactic": "rock",
            "seq": "rock,scissors,paper",
            "label": "🌪️ Girdob Taktikasi (🪨 Tosh ➔ ✂️ Qaychi ➔ 📜 Qog'oz)",
        },
        "random": {
            "tactic": "random",
            "seq": "random,random,random",
            "label": "🎲 Aralash / Kutilmagan (Har raundda tasodifiy)",
        },
    }

    if tactic in presets:
        preset_info = presets[tactic]
        eff_tactic = preset_info["tactic"]
        eff_seq = preset_info["seq"]
        display_label = preset_info["label"]
    elif tactics_seq and "," in tactics_seq:
        eff_tactic = tactic
        eff_seq = tactics_seq
        seq_parts = [p.strip().lower() for p in tactics_seq.split(",")]
        icons = {"rock": "🪨 Tosh", "scissors": "✂️ Qaychi", "paper": "📜 Qog'oz", "random": "🎲 Tasodifiy"}
        seq_str = " ➔ ".join([icons.get(x, x) for x in seq_parts[:3]])
        display_label = f"🛠️ Maxsus Ketma-ketlik ({seq_str})"
    else:
        eff_tactic = tactic
        eff_seq = f"{tactic},{tactic},{tactic}" if tactic != "random" else "random,random,random"
        tactic_labels = {
            "rock": "🪨 Tosh (Og'ir Zarba)",
            "scissors": "✂️ Qaychi (Epchil Hamla)",
            "paper": "📜 Qog'oz (Qalqonli Mudofaa)",
            "random": "🎲 Aralash / Tasodifiy",
        }
        display_label = tactic_labels.get(tactic, tactic)

    # Agar ma'lum bir bosqich uchun belgilansa (masalan, qf, sf, final, r16)
    stage_names = {
        "r16": "⚔️ 1/8 Nimchorak Final",
        "qf": "🛡️ 1/4 Chorak Final",
        "sf": "⚡ 1/2 Yarim Final",
        "final": "👑 Grand Final",
    }

    if stage and stage in stage_names:
        raw_seq = getattr(part, "tactics_seq", "") or ""
        data = {}
        if raw_seq.startswith("{"):
            try:
                data = json.loads(raw_seq)
            except Exception:
                data = {}
        else:
            data["default"] = raw_seq if raw_seq else f"{part.tactic},{part.tactic},{part.tactic}"
        data[stage] = eff_seq
        part.tactics_seq = json.dumps(data, ensure_ascii=False)
        msg_title = f"**{stage_names[stage]}** bellashuvi uchun maxsus taktikangiz"
    else:
        # Umumiy asosiy taktika
        part.tactic = eff_tactic
        raw_seq = getattr(part, "tactics_seq", "") or ""
        if raw_seq.startswith("{"):
            try:
                data = json.loads(raw_seq)
            except Exception:
                data = {}
            data["default"] = eff_seq
            part.tactics_seq = json.dumps(data, ensure_ascii=False)
        else:
            part.tactics_seq = eff_seq
        msg_title = "Turnirdagi umumiy asosiy jang taktikangiz"

    await session.commit()
    return True, f"✅ {msg_title} muvaffaqiyatli belgilandi:\n**{display_label}**!"


def format_tournament_bracket_view(bracket_data: dict, is_completed: bool = False) -> str:
    """Turnir setkasini chiroyli matn va grafik ko'rinishda formatlash (8, 16, 32 talik setkalar)"""
    if not bracket_data:
        return "📊 *Turnir setkasi hali shakllantirilmagan.*"

    stages = bracket_data.get("stages", {})
    if not stages:
        stages = {}
        if bracket_data.get("quarterfinals"):
            stages["qf"] = bracket_data["quarterfinals"]
        if bracket_data.get("semifinals"):
            stages["sf"] = bracket_data["semifinals"]
        if bracket_data.get("final"):
            f_val = bracket_data["final"]
            stages["final"] = [f_val] if isinstance(f_val, dict) else f_val

    b_size = bracket_data.get("bracket_size", 8)
    champ = bracket_data.get("champion", {})
    runner = bracket_data.get("runner_up", {})

    stage_order = [
        ("r32", "1/16 SARALASH FINALLAR (32 Talik)"),
        ("r16", "1/8 NIMCHORAK FINALLAR (16 Talik)"),
        ("qf", "1/4 CHORAK FINALLAR"),
        ("sf", "1/2 YARIM FINALLAR"),
        ("final", "GRAND FINAL (QIROLLIK CHEMPIONLIGI)"),
    ]

    lines = [
        f"📊 ══════ ⚔️ **TURNIR SETKASI ({b_size} TALIK PLAY-OFF)** ⚔️ ══════ 📊\n"
    ]

    for st_code, st_header in stage_order:
        matches = stages.get(st_code, [])
        if not matches:
            continue
        lines.append(f"🤺 **{st_header}:**")
        for idx, m in enumerate(matches, 1):
            f1_name = m.get("f1_name", "Noma'lum")
            f2_name = m.get("f2_name", "Noma'lum")
            score = m.get("score", "-:-")
            win_name = m.get("winner_name", "Kutilmoqda")
            tag = f"{st_code.upper()}-{idx}" if st_code != "final" else "FINAL"
            lines.append(f"  **{tag}:** {f1_name} 🆚 {f2_name}")
            lines.append(f"       ┗ 🏅 G'olib: **{win_name}** ({score})\n")

    if is_completed and champ:
        lines.append(f"🥇 **QIROLLIK CHEMPIONI:** {champ.get('name')}")
        if runner:
            lines.append(f"🥈 **2-O'RIN (Finalist):** {runner.get('name')}")

    guild_standings = bracket_data.get("guild_standings", [])
    if guild_standings:
        lines.append("\n🛡️ ══════ **GILDIYALAR NATIJASI** ══════ 🛡️")
        for g_idx, gs in enumerate(guild_standings[:5], 1):
            lines.append(f"{g_idx}. {gs.get('banner', '🛡️')} **{gs.get('name')} {gs.get('tag')}**: {gs.get('wins', 0)} ta g'alaba (+{gs.get('prestige_earned', 0)} Nufuz)")

    return "\n".join(lines)


async def get_tournament_bracket_display(session: AsyncSession, tourney_id: Optional[int] = None) -> str:
    """Turnir setkasini ko'rish uchun formatlangan xabar olish (Kim bilan kim bellashishi to'liq ko'rsatiladi)"""
    tourney = None
    if tourney_id:
        tourney = await session.get(models.Tournament, tourney_id)
    else:
        tourney = await get_active_tournament(session)
        if not tourney:
            last_res = await session.execute(
                select(models.Tournament)
                .where(models.Tournament.status == "completed")
                .order_by(desc(models.Tournament.id))
                .limit(1)
            )
            tourney = last_res.scalar_one_or_none()

    if not tourney:
        return "❌ Turnirlar ma'lumoti topilmadi."

    # Agar allaqachon hisoblangan bracket_json bo'lsa
    if tourney.bracket_json and tourney.bracket_json != "{}":
        try:
            b_data = json.loads(tourney.bracket_json)
            return format_tournament_bracket_view(b_data, is_completed=(tourney.status == "completed"))
        except Exception:
            pass

    # Faol turnirning kutilayotgan setkasi va qur'a juftliklari
    parts = list(tourney.participants or [])
    num_p = len(parts)
    k_size = get_bracket_size(num_p)
    npc_needed = max(0, k_size - num_p)

    stage_title = "1/4 Chorak Final" if k_size == 8 else ("1/8 Nimchorak Final" if k_size == 16 else "1/16 Saralash")

    lines = [
        f"📊 ══════ ⚔️ **{tourney.name} SETKASI** ⚔️ ══════ 📊\n",
        f"📋 **Holat:** 🟢 Ro'yxatdan o'tish ochiq (Jami: **{num_p}** nafar ritsar)",
        f"⚔️ **Format:** **{k_size} talik Olimpiya Play-off tizimi**",
        f"💰 **Jamg'arma:** **{tourney.prize_pool:,}** Oltin",
        f"🛡️ *Bo'sh o'rinlar ({npc_needed} ta) Vesteros afsonaviy NPC ritsarlari bilan to'ldiriladi.*\n",
        f"🤺 **1-BOSQICH JUFTLIKLARI VA QUR'A ({stage_title}):**",
    ]

    slots = []
    for i in range(k_size):
        if i < num_p:
            p = parts[i]
            tactic_icon = "🪨" if getattr(p, "tactic", "rock") == "rock" else ("✂️" if getattr(p, "tactic", "") == "scissors" else "📜")
            clean_pname = p.fighter_name
            slots.append(f"[{i+1}] {clean_pname} ({p.fighter_power}⚡ {tactic_icon})")
        else:
            slots.append(f"[{i+1}] _(Kutilayotgan ritsar / Afsonaviy NPC)_")

    num_pairs = k_size // 2
    for j in range(num_pairs):
        f1_str = slots[j * 2]
        f2_str = slots[j * 2 + 1]
        lines.append(f"  • **Juftlik #{j+1}:** {f1_str} 🆚 {f2_str}")

    lines.append("\n⚡ **Musobaqa zanjiri (Yo'l xaritasi):**")
    if k_size == 16:
        lines.append("• 1/4 Chorak Final: J1 vs J2  |  J3 vs J4  |  J5 vs J6  |  J7 vs J8")
        lines.append("• 1/2 Yarim Final: QF1 vs QF2  |  QF3 vs QF4")
        lines.append("• 👑 Grand Final: SF1 vs SF2")
    elif k_size == 8:
        lines.append("• 1/2 Yarim Final: J1 vs J2  |  J3 vs J4")
        lines.append("• 👑 Grand Final: SF1 vs SF2")
    elif k_size == 32:
        lines.append("• 1/8 Nimchorak Final ➔ 1/4 Chorak Final ➔ 1/2 Yarim Final ➔ Grand Final")

    lines.append("\n💡 *Cheklov yo'q: istalgancha o'yinchi qo'shilishi mumkin! Har bir bellashuvdan oldin o'z taktikangizni erkin o'zgartirishingiz mumkin.*")

    return "\n".join(lines)


async def resolve_tournament(session: AsyncSession, bot_app=None) -> Tuple[bool, str]:
    """
    Turnirni yakunlash va g'oliblarni taqdirlash.
    Cheklovsiz ishtirokchilar (8, 16, 32 talik dinamik setka) va har bir bellashuv uchun alohida taktika.
    """
    from core.battle_engine import resolve_tourney_duel

    tourney = await get_active_tournament(session)
    if not tourney:
        return False, "❌ Faol turnir topilmadi."

    parts = list(tourney.participants or [])
    num_real = len(parts)

    # Kamida 8 talik yoki keyingi power-of-2 setka
    k_size = get_bracket_size(num_real)

    existing_names = {p.fighter_name for p in parts}
    npc_ids = set()

    sys_uid_res = await session.execute(select(models.User.id).limit(1))
    sys_uid = sys_uid_res.scalar() or 1

    # Bo'sh o'rinlarni NPC afsonaviy ritsarlar bilan to'ldirish
    for npc in NPC_LEGENDARY_KNIGHTS:
        if len(parts) >= k_size:
            break
        if npc["name"] in existing_names:
            continue
        npc_part = models.TournamentParticipant(
            tournament_id=tourney.id,
            user_id=sys_uid,
            fighter_name=npc["name"],
            fighter_power=npc["power"],
            tactic=npc["tactic"],
            tactics_seq=npc["tactics_seq"],
            joined_at=datetime.utcnow(),
        )
        session.add(npc_part)
        tourney.prize_pool += 500
        parts.append(npc_part)
        npc_ids.add(npc_part.id)

    # Agar 32 tadan ko'p bo'lsa va zaxira yetmasa
    idx_counter = 1
    while len(parts) < k_size:
        gen_name = f"🛡️ Ser Vesteros Ritsari #{idx_counter}"
        npc_part = models.TournamentParticipant(
            tournament_id=tourney.id,
            user_id=sys_uid,
            fighter_name=gen_name,
            fighter_power=210 + (idx_counter % 25),
            tactic="random",
            tactics_seq="rock,scissors,paper",
            joined_at=datetime.utcnow(),
        )
        session.add(npc_part)
        tourney.prize_pool += 500
        parts.append(npc_part)
        npc_ids.add(npc_part.id)
        idx_counter += 1

    await session.flush()
    for p in parts:
        if any(npc["name"] == p.fighter_name for npc in NPC_LEGENDARY_KNIGHTS):
            npc_ids.add(p.id)

    # Qur'a tashlash
    random.shuffle(parts)

    fighters = []
    for p in parts[:k_size]:
        t_info = parse_participant_tactics(p)
        fighters.append({
            "id": p.id,
            "user_id": p.user_id,
            "guild_id": getattr(p, "guild_id", None),
            "name": p.fighter_name,
            "power": p.fighter_power,
            "tactic": getattr(p, "tactic", "rock") or "rock",
            "tactics_seq": t_info["default"],
            "stage_tactics": t_info["stages"],
            "is_npc": (p.id in npc_ids),
        })
    guild_wins = {}

    # Bosqichlar ketma-ketligi
    if k_size == 32:
        stage_sequence = [("r32", "1/16 Final"), ("r16", "1/8 Nimchorak Final"), ("qf", "1/4 Chorak Final"), ("sf", "1/2 Yarim Final")]
    elif k_size == 16:
        stage_sequence = [("r16", "1/8 Nimchorak Final"), ("qf", "1/4 Chorak Final"), ("sf", "1/2 Yarim Final")]
    else:
        stage_sequence = [("qf", "1/4 Chorak Final"), ("sf", "1/2 Yarim Final")]

    duel_chronicle = []
    bracket_stages = {}
    current_fighters = fighters
    sf_losers = []

    for st_code, st_title in stage_sequence:
        duel_chronicle.append(f"\n\n⚔️ **{st_title.upper()} (Tosh-Qaychi-Qog'oz):**")
        stage_matches = []
        next_fighters = []
        n_duels = len(current_fighters) // 2
        for i in range(n_duels):
            f1 = current_fighters[i * 2]
            f2 = current_fighters[i * 2 + 1]
            res = resolve_tourney_duel(f1, f2, stage=st_code)
            winner = res["winner"]
            loser = res["loser"]
            next_fighters.append(winner)
            if winner.get("guild_id") and not winner.get("is_npc"):
                g_id = winner["guild_id"]
                guild_wins[g_id] = guild_wins.get(g_id, 0) + 1
            if st_code == "sf":
                sf_losers.append(loser)

            stage_matches.append({
                "match": i + 1,
                "f1_id": f1["id"],
                "f1_name": f1["name"],
                "f2_id": f2["id"],
                "f2_name": f2["name"],
                "winner_id": winner["id"],
                "winner_name": winner["name"],
                "score": f"{res['score_winner']}:{res['score_loser']}",
                "log": res["log"],
            })

            tag = f"{st_code.upper()}-{i+1}"
            duel_chronicle.append(
                f"\n⚔️ **{tag}: {f1['name']}** VS **{f2['name']}**\n"
                f"{res['log']}\n"
                f"🏅 G'olib: **{winner['name']}** ({res['score_winner']}:{res['score_loser']})"
            )
        bracket_stages[st_code] = stage_matches
        current_fighters = next_fighters

    # 3-O'RIN UCHUN BAHIS (KICHIK FINAL)
    third_place = None
    if len(sf_losers) >= 2:
        duel_chronicle.append("\n\n🥉 **3-O'RIN UCHUN JANG (KICHIK FINAL):**")
        bronze_res = resolve_tourney_duel(sf_losers[0], sf_losers[1], stage="sf")
        third_place = bronze_res["winner"]
        bronze_loser = bronze_res["loser"]
        if third_place.get("guild_id") and not third_place.get("is_npc"):
            g_id = third_place["guild_id"]
            guild_wins[g_id] = guild_wins.get(g_id, 0) + 1
        bronze_match_dict = {
            "f1_id": sf_losers[0]["id"],
            "f1_name": sf_losers[0]["name"],
            "f2_id": sf_losers[1]["id"],
            "f2_name": sf_losers[1]["name"],
            "winner_id": third_place["id"],
            "winner_name": third_place["name"],
            "score": f"{bronze_res['score_winner']}:{bronze_res['score_loser']}",
            "log": bronze_res["log"],
        }
        bracket_stages["bronze"] = [bronze_match_dict]
        duel_chronicle.append(
            f"\n🥉 **3-O'RIN BAHSI: {sf_losers[0]['name']}** VS **{sf_losers[1]['name']}**\n"
            f"{bronze_res['log']}\n"
            f"🥉 **3-O'RIN SOVRINDORI:** **{third_place['name']}** ({bronze_res['score_winner']}:{bronze_res['score_loser']})"
        )
    elif len(sf_losers) == 1:
        third_place = sf_losers[0]
    else:
        third_place = {"id": 0, "user_id": 0, "name": "Noma'lum ritsar", "is_npc": True}

    # GRAND FINAL
    duel_chronicle.append("\n\n👑 **GRAND FINAL (QIROLLIK CHEMPIONLIGI UCHUN):**")
    f_final1 = current_fighters[0]
    f_final2 = current_fighters[1]
    final_res = resolve_tourney_duel(f_final1, f_final2, stage="final")
    champion = final_res["winner"]
    runner_up = final_res["loser"]
    if champion.get("guild_id") and not champion.get("is_npc"):
        g_id = champion["guild_id"]
        guild_wins[g_id] = guild_wins.get(g_id, 0) + 1

    final_match_dict = {
        "f1_id": f_final1["id"],
        "f1_name": f_final1["name"],
        "f2_id": f_final2["id"],
        "f2_name": f_final2["name"],
        "winner_id": champion["id"],
        "winner_name": champion["name"],
        "score": f"{final_res['score_winner']}:{final_res['score_loser']}",
        "log": final_res["log"],
    }
    bracket_stages["final"] = [final_match_dict]

    duel_chronicle.append(
        f"\n🏆 **FINAL: {f_final1['name']}** VS **{f_final2['name']}**\n"
        f"{final_res['log']}\n"
        f"👑 **QIROLLIK CHEMPIONI:** **{champion['name']}** ({final_res['score_winner']}:{final_res['score_loser']})"
    )

    # Setka ma'lumotlarini JSON formatda saqlash
    bracket_dict = {
        "bracket_size": k_size,
        "stages": bracket_stages,
        "quarterfinals": bracket_stages.get("qf", []),
        "semifinals": bracket_stages.get("sf", []),
        "bronze": bracket_stages.get("bronze", []),
        "final": final_match_dict,
        "champion": {"id": champion["id"], "user_id": champion["user_id"], "name": champion["name"], "is_npc": champion["is_npc"]},
        "runner_up": {"id": runner_up["id"], "user_id": runner_up["user_id"], "name": runner_up["name"], "is_npc": runner_up["is_npc"]},
        "third_place": {"id": third_place["id"], "user_id": third_place.get("user_id", 0), "name": third_place["name"], "is_npc": third_place.get("is_npc", True)},
    }

    # STAGE 5: Gildiyalarni taqdirlash va Natijalar (Guild Standings)
    guild_standings_data = []
    champ_gid = champion.get("guild_id")
    if champ_gid and not champion.get("is_npc"):
        c_guild = await session.get(models.Guild, champ_gid)
        if c_guild and c_guild.is_active:
            c_guild.prestige = (c_guild.prestige or 0) + 50
            c_guild.xp = (c_guild.xp or 0) + 150
            g_log = models.GuildLog(
                guild_id=c_guild.id,
                user_id=champion["user_id"],
                action="tourney_win",
                details=f"🏆 QIROLLIK CHEMPIONI! {champion['name']} turnirda g'alaba qozonib, gildiyaga +50 Nufuz va +150 XP keltirdi!",
                created_at=datetime.utcnow()
            )
            session.add(g_log)

    runner_gid = runner_up.get("guild_id")
    if runner_gid and not runner_up.get("is_npc") and runner_gid != champ_gid:
        r_guild = await session.get(models.Guild, runner_gid)
        if r_guild and r_guild.is_active:
            r_guild.prestige = (r_guild.prestige or 0) + 25
            r_guild.xp = (r_guild.xp or 0) + 75
            g_log = models.GuildLog(
                guild_id=r_guild.id,
                user_id=runner_up["user_id"],
                action="tourney_runner_up",
                details=f"🥈 Turnir Finalisti! {runner_up['name']} 2-o'rinni egallab, gildiyaga +25 Nufuz va +75 XP keltirdi!",
                created_at=datetime.utcnow()
            )
            session.add(g_log)

    third_gid = third_place.get("guild_id") if third_place else None
    if third_gid and not third_place.get("is_npc") and third_gid not in (champ_gid, runner_gid):
        t_guild = await session.get(models.Guild, third_gid)
        if t_guild and t_guild.is_active:
            t_guild.prestige = (t_guild.prestige or 0) + 15
            t_guild.xp = (t_guild.xp or 0) + 40

    for gid, wins in guild_wins.items():
        g_obj = await session.get(models.Guild, gid)
        if g_obj and g_obj.is_active:
            add_prestige = wins * 5
            add_xp = wins * 15
            g_obj.prestige = (g_obj.prestige or 0) + add_prestige
            g_obj.xp = (g_obj.xp or 0) + add_xp
            bonus_prest = 50 if gid == champ_gid else (25 if gid == runner_gid else (15 if gid == third_gid else 0))
            guild_standings_data.append({
                "guild_id": g_obj.id,
                "name": g_obj.name,
                "tag": g_obj.tag,
                "banner": g_obj.banner or "🛡️",
                "wins": wins,
                "prestige_earned": add_prestige + bonus_prest,
            })

    guild_standings_data.sort(key=lambda x: (x["wins"], x["prestige_earned"]), reverse=True)
    bracket_dict["guild_standings"] = guild_standings_data
    tourney.bracket_json = json.dumps(bracket_dict, ensure_ascii=False)

    # Mukofotlarni hisoblash (1-o'rin 60%, 2-o'rin 25%, 3-o'rin 15%)
    first_prize = int(tourney.prize_pool * 0.60)
    second_prize = int(tourney.prize_pool * 0.25)
    third_prize = int(tourney.prize_pool * 0.15)

    tourney.status = "completed"
    tourney.concluded_at = datetime.utcnow()
    tourney.winner_user_id = champion["user_id"]
    tourney.winner_name = champion["name"]

    # 1-O'rin: Chempion
    champ_prize_info = ""
    if not champion.get("is_npc"):
        champ_user = await session.get(models.User, champion["user_id"])
        if champ_user:
            champ_user.gold = (champ_user.gold or 0) + first_prize
            champ_user.prestige = (champ_user.prestige or 0) + 100
            champ_user.title = "Qirollik Chempioni"
            champ_prize_info = f"💰 Mukofot: **+{first_prize:,}** Oltin va **+100** Nufuz!\n👑 Sharafli unvon: **Qirollik Chempioni**"
    else:
        champ_prize_info = f"🛡️ Afsonaviy Vesteros ritsari g'olib bo'ldi! Sovrin fondi qirollik xazinasida saqlanadi."

    # 2-O'rin: Finalist
    runner_prize_info = ""
    if not runner_up.get("is_npc") and runner_up["user_id"] != champion["user_id"]:
        runner_user = await session.get(models.User, runner_up["user_id"])
        if runner_user:
            runner_user.gold = (runner_user.gold or 0) + second_prize
            runner_user.prestige = (runner_user.prestige or 0) + 50
            runner_prize_info = f"💰 Mukofot: **+{second_prize:,}** Oltin va **+50** Nufuz!"
    else:
        runner_prize_info = f"🥈 2-O'rin sharafi topshirildi."

    # 3-O'rin: Bronza sovrindori
    third_prize_info = ""
    if third_place and not third_place.get("is_npc") and third_place.get("user_id") and third_place["user_id"] != champion["user_id"] and third_place["user_id"] != runner_up["user_id"]:
        third_user = await session.get(models.User, third_place["user_id"])
        if third_user:
            third_user.gold = (third_user.gold or 0) + third_prize
            third_user.prestige = (third_user.prestige or 0) + 25
            third_prize_info = f"💰 Mukofot: **+{third_prize:,}** Oltin va **+25** Nufuz!"
    else:
        third_prize_info = f"🥉 3-O'rin sharafi topshirildi."

    # Stavkalarni to'lash
    bets_res = await session.execute(
        select(models.TournamentBet).where(models.TournamentBet.tournament_id == tourney.id)
    )
    all_bets = bets_res.scalars().all()
    payout_summary = []
    for bet in all_bets:
        if bet.participant_id == champion["id"]:
            bet.status = "won"
            payout = int(bet.bet_gold * 1.8)
            bet.payout_gold = payout
            bet_user = await session.get(models.User, bet.user_id)
            if bet_user:
                bet_user.gold += payout
                payout_summary.append(f"• {bet_user.username or bet_user.full_name}: +{payout:,}💰 (1.8x)")
        else:
            bet.status = "lost"

    payout_text = "\n".join(payout_summary) if payout_summary else "• Hech kim to'g'ri stavka tikmagan."

    visual_bracket_text = format_tournament_bracket_view(bracket_dict, is_completed=True)

    full_report = (
        f"👑🏆 **QIROL QO'LI RITSARLAR TURNIRI YAKUNLANDI!**\n\n"
        f"{visual_bracket_text}\n\n"
        f"🥇 **QIROLLIK CHEMPIONI (1-O'rin):** {champion['name']}\n"
        f"{champ_prize_info}\n\n"
        f"🥈 **FINALIST (2-O'rin):** {runner_up['name']}\n"
        f"{runner_prize_info}\n\n"
        f"🥉 **BRONZA SOVRINDORI (3-O'rin):** {third_place['name']}\n"
        f"{third_prize_info}\n\n"
        f"{''.join(duel_chronicle)}\n\n"
        f"🎰 **YUTUQLI STAVKALAR TO'LOVI (1.8x):**\n"
        f"{payout_text}\n\n"
        f"🏁 Turnir muvaffaqiyatli yakunlandi! Barcha mukofotlar va stavkalar topshirildi.\n"
        f"Yangi ritsarlar turniri Admin / Qirol tomonidan e'lon qilinadi!"
    )
    tourney.details = full_report
    await session.commit()

    if bot_app:
        from config import COMMUNITY_CHANNEL_ID
        channel_post = (
            f"🏆 TURNIR YAKUNLANDI!\n\n"
            f"👑 Turnir chempioni: {champion['name']}\n\n"
            f"🥇 1-o‘rin: {champion['name']}\n"
            f"🥈 2-o‘rin: {runner_up['name']}\n"
            f"🥉 3-o‘rin: {third_place['name']}\n\n"
            f"⚔️ Ishtirokchilar soni: {len(parts)} ta."
        )
        if COMMUNITY_CHANNEL_ID:
            try:
                await bot_app.bot.send_message(
                    chat_id=COMMUNITY_CHANNEL_ID,
                    text=channel_post
                )
            except Exception as e:
                print(f"Kanalga turnir yakuni xabarini yuborishda xatolik: {e}")

        users_res = await session.execute(select(models.User.telegram_id))
        all_ids = users_res.scalars().all()
        for tg_id in all_ids:
            try:
                await bot_app.bot.send_message(
                    chat_id=tg_id,
                    text=full_report,
                    parse_mode="Markdown"
                )
            except Exception:
                try:
                    await bot_app.bot.send_message(chat_id=tg_id, text=full_report)
                except Exception:
                    pass

    return True, full_report


async def admin_start_tournament(
    session: AsyncSession,
    name: Optional[str] = None,
    prize_pool: int = 6250,
    bot_app=None,
) -> Tuple[bool, str]:
    """Admin tomonidan yangi ritsarlar turnirini e'lon qilish va boshlash"""
    active = await get_active_tournament(session)
    if active:
        return False, f"❌ Ayni paytda allaqachon faol turnir mavjud: '{active.name}'! Avval uni yakunlash lozim."

    count_res = await session.execute(select(func.count(models.Tournament.id)))
    total_tourneys = count_res.scalar() or 0
    t_name = name or f"Qirol Qo'li Turniri #{total_tourneys + 1}"

    new_tourney = models.Tournament(
        name=t_name,
        status="active",
        prize_pool=prize_pool,
        details="Yangi ritsarlar turniri boshlandi! Ritsarlaringizni maydonga tushiring yoki omadingizni sinab stavka tiking!",
        created_at=datetime.utcnow(),
    )
    session.add(new_tourney)
    await session.commit()

    broadcast_msg = (
        f"🏇🏆 **QIROLNING FARMONI: YANGI RITSARLAR TURNIRI BOSHLANDI!**\n\n"
        f"Arena: **{t_name}**\n"
        f"💰 Boshlang'ich Jamg'arma: **{prize_pool:,}** Oltin\n\n"
        f"Vesterosning barcha dovyurak ritsarlari va jangchilari arena maydoniga chorlanadi! Shon-sharaf, nufuz va boylik uchun kurashing!\n\n"
        f"👉 /tourney buyrug'i orqali arenaga kiring va o'z omadingizni sinang!"
    )

    if bot_app:
        users_res = await session.execute(select(models.User.telegram_id))
        all_ids = users_res.scalars().all()
        for tg_id in all_ids:
            try:
                await bot_app.bot.send_message(
                    chat_id=tg_id,
                    text=broadcast_msg,
                    parse_mode="Markdown",
                )
            except Exception:
                pass

    return True, f"✅ Yangi turnir muvaffaqiyatli boshlandi: **{t_name}** (Jamg'arma: {prize_pool:,}💰) va barcha o'yinchilarga e'lon qilindi!"


async def check_and_resolve_weekly_tournament(session: AsyncSession, bot_app=None) -> None:
    """Turnir vaqti tugashini tekshirish (Turnir boshlanishi va yakuni faqat admin tomonidan boshqariladi)"""
    pass


# ============================================================
# 27. SAVDO KARVONLARI VA PISTIRMALAR (TRADE CARAVANS CRUD)
# ============================================================

async def dispatch_trade_caravan(
    session: AsyncSession,
    user_id: int,
    origin_territory_id: int,
    destination_territory_id: int,
    resource_type: str,
    amount: int,
    escort_cav: int,
    escort_inf: int,
) -> Tuple[bool, str]:
    """Savdo karvonini yo'lga chiqarish (3 daqiqalik marshrut)"""
    if resource_type not in ["food", "iron"]:
        return False, "❌ Karvon faqat Oziq-ovqat (food) yoki Temir (iron) tashiydi."

    valid_tiers = {
        700: 500,
        1500: 1100,
        3000: 2200,
        5000: 3800,
        10000: 8000,
        20000: 16000,
    }
    if amount not in valid_tiers:
        return False, "❌ Karvon yuki miqdori 700, 1,500, 3,000 yoki 5,000 bo'lishi kerak."

    user_res = await session.execute(select(models.User).where(models.User.id == user_id))
    user = user_res.scalar_one_or_none()
    if not user:
        return False, "❌ O'yinchi topilmadi."

    await check_and_reset_daily_limits(session, user)

    # Kunlik karvon jo'natish limiti (kuniga 2 ta)
    if getattr(user, "daily_caravan_send_count", 0) >= 2:
        return False, "❌ Kunlik karvon jo'natish limitingiz (2/2) tugagan! Ertaga yana karvon jo'natishingiz mumkin."

    # Resurs yetarliligini tekshirish
    user_res_val = getattr(user, resource_type, 0)
    if user_res_val < amount:
        return False, f"❌ Sizda {amount:,} ta {resource_type.capitalize()} yetarli emas! (Mavjud: {user_res_val:,})"

    # Soqchilar yetarliligini tekshirish
    army_res = await session.execute(select(models.Army).where(models.Army.user_id == user.id))
    army = army_res.scalar_one_or_none()
    if not army or army.cavalry < escort_cav or army.infantry < escort_inf:
        return False, "❌ Karvonni himoya qilish uchun armiyangizda yetarli askarlar mavjud emas."

    # Faol harakatdagi karvonlar soni limiti (max 2)
    active_res = await session.execute(
        select(models.TradeCaravan).where(
            models.TradeCaravan.owner_user_id == user.id,
            models.TradeCaravan.status == "moving",
        )
    )
    if len(active_res.scalars().all()) >= 2:
        return False, "❌ Sizda ayni paytda yo'lda bo'lgan 2 ta faol karvon mavjud. Yangisini chiqarishdan oldin ularning yetib borishini kuting!"

    # Resurs va askarlarni yechish
    if resource_type == "food":
        user.food -= amount
    else:
        user.iron -= amount

    army.cavalry -= escort_cav
    army.infantry -= escort_inf
    user.daily_caravan_send_count = getattr(user, "daily_caravan_send_count", 0) + 1
    try:
        await record_guild_quest_activity(session, user.id, "caravan", 1)
    except Exception:
        pass

    now = datetime.utcnow()
    # 30 daqiqa yo'l vaqti (1800 soniya)
    arrival = now + timedelta(minutes=30)
    reward_gold = valid_tiers[amount]

    caravan = models.TradeCaravan(
        owner_user_id=user.id,
        owner_house_id=user.house_id or 1,
        origin_territory_id=origin_territory_id,
        destination_territory_id=destination_territory_id,
        resource_type=resource_type,
        resource_amount=amount,
        expected_gold_reward=reward_gold,
        escort_cavalry=escort_cav,
        escort_infantry=escort_inf,
        departure_time=now,
        arrival_time=arrival,
        status="moving",
    )
    session.add(caravan)
    await session.commit()

    return True, (
        f"🐪📦 **SAVDO KARVONI YO'LGA CHIQDI!**\n\n"
        f"📦 Yuk: **{amount:,}** {resource_type.capitalize()}\n"
        f"🛡️ Soqchilar: **{escort_cav}** Otliq, **{escort_inf}** Piyoda\n"
        f"💰 Manzilga yetgach kutilayotgan foyda: **+{reward_gold:,}** Oltin\n"
        f"⏱️ Yetib borish vaqti: **30 daqiqa**\n"
        f"📊 Bugungi karvonlaringiz: **{user.daily_caravan_send_count}/2** ta\n\n"
        f"⚠️ Eslatma: Karvoningiz yo'lda raqiblar tomonidan talanishi mumkin! Kuchli soqchilar xavfsizlik kafolatidir."
    )


async def get_active_trade_caravans(
    session: AsyncSession,
    user_id: Optional[int] = None,
) -> List[models.TradeCaravan]:
    """Yo'ldagi barcha faol karvonlarni olish"""
    stmt = (
        select(models.TradeCaravan)
        .where(models.TradeCaravan.status == "moving")
        .options(
            selectinload(models.TradeCaravan.owner),
            selectinload(models.TradeCaravan.owner_house),
            selectinload(models.TradeCaravan.origin_territory),
            selectinload(models.TradeCaravan.destination_territory),
        )
        .order_by(models.TradeCaravan.arrival_time.asc())
    )
    if user_id:
        stmt = stmt.where(models.TradeCaravan.owner_user_id == user_id)
    res = await session.execute(stmt)
    return res.scalars().all()


async def raid_trade_caravan(
    session: AsyncSession,
    user_id: int,
    caravan_id: int,
    raid_inf: int,
    raid_cav: int,
    bot_app=None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Karvonga qaroqchilik pistirmasi uyushtirish"""
    from core.battle_engine import calculate_caravan_raid

    raider_res = await session.execute(select(models.User).where(models.User.id == user_id))
    raider = raider_res.scalar_one_or_none()
    if not raider:
        return False, "❌ Qaroqchi o'yinchi topilmadi.", {}

    await check_and_reset_daily_limits(session, raider)

    # Kunlik qaroqchilik/pistirma limiti (kuniga 2 ta)
    if getattr(raider, "daily_caravan_raid_count", 0) >= 2:
        return False, "❌ Kunlik qaroqchilik/pistirma limitingiz (2/2) tugagan! Ertaga yana urinib ko'rishingiz mumkin.", {}

    if raid_inf < 0 or raid_cav < 0:
        return False, "❌ Askar soni manfiy bo'lishi mumkin emas!", {}

    if raid_inf < 10 and raid_cav < 10:
        return False, "❌ Pistirma uchun kamida 10 ta piyoda yoki 10 ta otliq kerak!", {}

    caravan = await session.get(models.TradeCaravan, caravan_id)
    if not caravan or caravan.status != "moving":
        return False, "❌ Ushbu karvon allaqachon manzilga yetgan yoki talangan!", {}

    if caravan.owner_user_id == user_id:
        return False, "❌ O'z karvoningizga qaroqchilik qila olmaysiz!", {}

    if raider.house_id and raider.house_id == caravan.owner_house_id:
        return False, "❌ O'z xonadoningiz karvoniga hujum qila olmaysiz!", {}

    army_res = await session.execute(select(models.Army).where(models.Army.user_id == raider.id))
    army = army_res.scalar_one_or_none()
    if not army or army.infantry < raid_inf or army.cavalry < raid_cav:
        return False, "❌ Armiyangizda pistirma uchun yetarli askarlar yo'q!", {}

    # Pistirma limitini oshirish
    raider.daily_caravan_raid_count = getattr(raider, "daily_caravan_raid_count", 0) + 1

    # Jangni hisoblash
    raider_troops = {"infantry": raid_inf, "cavalry": raid_cav}
    escort_troops = {"infantry": caravan.escort_infantry, "cavalry": caravan.escort_cavalry}
    raider_champion = getattr(army, "champion", None)

    battle_res = calculate_caravan_raid(raider_troops, escort_troops, raider_champion)

    # Qaroqchi yo'qotishlari
    army.infantry -= battle_res["raider_losses"]["infantry"]
    army.cavalry -= battle_res["raider_losses"]["cavalry"]

    # Karvon soqchilari yo'qotishlari
    caravan.escort_infantry = battle_res["remaining_escort"]["infantry"]
    caravan.escort_cavalry = battle_res["remaining_escort"]["cavalry"]

    owner_res = await session.execute(select(models.User).where(models.User.id == caravan.owner_user_id))
    owner = owner_res.scalar_one_or_none()

    if battle_res["winner"] == "raiders":
        # Qaroqchilar g'olib - karvon talandi
        caravan.status = "looted"
        caravan.raider_user_id = raider.id
        caravan.raid_report = battle_res["details"]

        stolen_res = int(caravan.resource_amount * 0.20)
        bounty_gold = 200

        if caravan.resource_type == "food":
            raider.food += stolen_res
        else:
            raider.iron += stolen_res

        raider.gold += bounty_gold
        raider.prestige += 5

        msg = (
            f"⚔️💰 **PISTIRMA MUVAFFAQIYATLI BO'LDI!**\n\n"
            f"Siz savdo karvonini tor-mor keltirib, yuklarni talon-toroj qildingiz!\n\n"
            f"📦 O'lja: **+{stolen_res:,}** {caravan.resource_type.capitalize()}\n"
            f"💰 O'lja Oltin: **+{bounty_gold:,}** Oltin\n"
            f"🎖️ Nufuz: **+5** ball\n"
            f"📉 Yo'qotishlaringiz: -{battle_res['raider_losses']['infantry']} Piyoda, -{battle_res['raider_losses']['cavalry']} Otliq.\n"
            f"📊 Bugungi pistirma limitingiz: **{raider.daily_caravan_raid_count}/2** ta"
        )

        if bot_app and owner and owner.telegram_id:
            try:
                await bot_app.bot.send_message(
                    chat_id=owner.telegram_id,
                    text=(
                        f"🚨🐪 **QAROQCHILIK! SAVDO KARVONINGIZ TALANDI!**\n\n"
                        f"Vesteros yo'llarida pistirmaga tushgan karvoningiz dushman qaroqchilari tomonidan talandi!\n"
                        f"Soqchilar halok bo'ldi yoki tarqaldi, yuklarning katta qismi o'g'irlab ketildi!"
                    ),
                    parse_mode="Markdown"
                )
            except Exception:
                pass
    else:
        # Soqchilar hujumni qaytardi
        msg = (
            f"🛡️❌ **PISTIRMA MUVAFFAQIYATSIZ TUGADI!**\n\n"
            f"Karvon soqchilari mohirona mudofaa tashkil qilib, hujumingizni qaytardi!\n\n"
            f"📉 Yo'qotishlaringiz: -{battle_res['raider_losses']['infantry']} Piyoda, -{battle_res['raider_losses']['cavalry']} Otliq.\n"
            f"📊 Bugungi pistirma limitingiz: **{raider.daily_caravan_raid_count}/2** ta"
        )

    await log_player_activity(
        session=session,
        user_id=raider.id,
        action_type="raid_caravan",
        details=f"🐪 Karvonga pistirma: {'G\'alaba (+'+str(bounty_gold)+'🪙)' if battle_res['winner'] == 'raiders' else 'Mag\'lubiyat'}",
        amount_gold=bounty_gold if battle_res['winner'] == 'raiders' else 0,
    )

    await session.commit()
    return True, msg, battle_res


# ============================================================
# 28. DINAMIK FASLLAR VA OB-HAVO (DYNAMIC WEATHER CRUD)
# ============================================================

WEATHER_TYPES = {
    "severe_winter": {
        "name": "Qattiq Qish (Severe Winter)",
        "emoji": "❄️",
        "description": "Shimol qal'alari mudofaasi +15%, ammo qattiq ayoz tufayli armiyalarning oziq-ovqat sarfi +25% oshadi.",
    },
    "summer_abundance": {
        "name": "Yozgi Mo'l-ko'llik (Summer Abundance)",
        "emoji": "☀️",
        "description": "Westeros bo'ylab serquyosh issiq. Hosildorlik +50%, shaharlar va qal'alardan tushadigan o'lpon +25% oshadi.",
    },
    "storm_season": {
        "name": "Bo'ron Fasli (Storm Season)",
        "emoji": "⛈️",
        "description": "Kuchli yomg'ir va shiddatli shamol kamonchilar aniqligini -15% ga pasaytiradi, yurishlar +20% sekinlashadi, ammo qamal trebushetlari devorlarga +10% kuchliroq zarba beradi.",
    },
    "wild_winds": {
        "name": "Vahshiy Shamollar (Wild Winds)",
        "emoji": "🌪️",
        "description": "Tog'lardan qadimiy qudratli bo'ron shamollari esmoqda. Ajdarlarning drakarys alangasi va parvoz quvvati +25% ga kuchayadi!",
    },
}

async def get_current_weather(session: AsyncSession) -> Dict[str, Any]:
    """Hozirgi Westeros ob-havosi ma'lumotlarini olish"""
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "world_weather")
    )
    ev = res.scalar_one_or_none()
    if not ev or not ev.data_json:
        return {
            "weather_type": "severe_winter",
            "name": "Qattiq Qish (Severe Winter)",
            "emoji": "❄️",
            "description": "Shimolda mudofaa +15%, oziq-ovqat sarfi +25%.",
            "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        }

    try:
        data = json.loads(ev.data_json)
        w_type = data.get("weather_type", "severe_winter")
        info = WEATHER_TYPES.get(w_type, WEATHER_TYPES["severe_winter"])
        data["name"] = info["name"]
        data["emoji"] = info["emoji"]
        data["description"] = info["description"]
        return data
    except Exception:
        return {
            "weather_type": "severe_winter",
            "name": "Qattiq Qish (Severe Winter)",
            "emoji": "❄️",
            "description": "Shimolda mudofaa +15%, oziq-ovqat sarfi +25%.",
            "expires_at": (datetime.utcnow() + timedelta(days=7)).isoformat(),
        }


async def rotate_world_weather(
    session: AsyncSession,
    new_weather_type: Optional[str] = None,
    bot_app=None,
) -> Dict[str, Any]:
    """Westeros ob-havosini yangilash / aylantirish"""
    types_list = list(WEATHER_TYPES.keys())
    if not new_weather_type or new_weather_type not in WEATHER_TYPES:
        new_weather_type = random.choice(types_list)

    now = datetime.utcnow()
    expires = now + timedelta(days=7)
    weather_info = WEATHER_TYPES[new_weather_type]

    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "world_weather")
    )
    ev = res.scalar_one_or_none()
    new_data = {
        "weather_type": new_weather_type,
        "name": weather_info["name"],
        "description": weather_info["description"],
        "updated_at": now.isoformat(),
        "expires_at": expires.isoformat(),
    }

    if not ev:
        ev = models.EventState(
            event_name="world_weather",
            data_json=json.dumps(new_data),
            is_active=True,
        )
        session.add(ev)
    else:
        ev.data_json = json.dumps(new_data)
        ev.is_active = True

    await session.commit()

    if bot_app:
        announcement = (
            f"🌤️📜 **WESTEROS OB-HAVO VA FASLI O'ZGARDI!**\n\n"
            f"{weather_info['emoji']} Yangi Fasl: **{weather_info['name']}**\n\n"
            f"📖 *Ta'siri:* {weather_info['description']}\n\n"
            f"⏱️ Ushbu fasl keyingi **7 kun** davomida butun qit'a uzra hukm suradi!"
        )
        users_res = await session.execute(select(models.User.telegram_id))
        all_ids = users_res.scalars().all()
        for tg_id in all_ids:
            try:
                await bot_app.bot.send_message(
                    chat_id=tg_id,
                    text=announcement,
                    parse_mode="Markdown"
                )
            except Exception:
                pass

    return new_data


async def check_and_rotate_weather(session: AsyncSession, bot_app=None) -> None:
    """Agar ob-havo muddati (7 kun) o'tgan bo'lsa avtomatik aylantirish"""
    weather = await get_current_weather(session)
    exp_str = weather.get("expires_at")
    if not exp_str:
        return

    try:
        exp_dt = datetime.fromisoformat(exp_str)
        if datetime.utcnow() >= exp_dt:
            await rotate_world_weather(session, bot_app=bot_app)
    except Exception:
        pass


# ============================================================
# VIP & DONATE MUKOFOTLARI
# ============================================================

async def apply_donate_rewards(session: AsyncSession, telegram_id: int, tier_id: str) -> Tuple[bool, str, dict]:
    """
    VIP / Donate / Premium Pass / Kosmetika to'plami bo'yicha mukofotlarni taqdim etish:
    - Oltin, oziq-ovqat, temir, nufuz (prestige)
    - Muddatli Premium / VIP status (vip_until, masalan 30 kun)
    - Season Pass faollashtirish (retroaktiv mukofotlar bilan)
    - Kosmetika, ramka va faxriy unvon
    """
    from config import DONATE_TIERS, DONATE_BONUSES_CONFIG
    from core.cosmetics import get_cosmetic_item, grant_cosmetic_item

    user = await get_user_with_relations(session, telegram_id)
    if not user:
        user = await get_user_any(session, telegram_id)
    if not user:
        return False, "Foydalanuvchi ma'lumotlar bazasidan topilmadi.", {}

    tier = DONATE_TIERS.get(tier_id)
    cosmetic = get_cosmetic_item(tier_id)

    # Agar faqat kosmetika katalogidagi buyum bo'lsa (va DONATE_TIERS da bo'lmasa)
    if not tier and cosmetic:
        ok_c, msg_c = await grant_cosmetic_item(session, user, tier_id)
        if not ok_c:
            return False, msg_c, {}
        return True, msg_c, {
            "tier_name": cosmetic["name"],
            "price_label": f"{cosmetic.get('price_uzs', 0):,} so'm",
            "gold": 0,
            "food": 0,
            "iron": 0,
            "prestige": 0,
            "troops": {},
            "dragon": None,
            "title": cosmetic["name"] if cosmetic.get("category") == "title" else None,
            "shield_hours": 0,
            "vip_tier": user.vip_tier,
        }

    if not tier:
        return False, f"Bunday to'plam topilmadi: {tier_id}", {}

    base_gold = tier.get("gold", 0)
    base_food = tier.get("food", 0)
    base_iron = tier.get("iron", 0)
    first_donate_bonus_applied = False

    # Birinchi tasdiqlangan donatga +25% qo'shimcha resurs bonusi
    if tier_id in ("noble", "knight", "lord", "dragonlord", "sovereign", "speedup_pack"):
        prev_app_res = await session.execute(
            select(func.count(models.DonationRequest.id)).where(
                models.DonationRequest.telegram_id == user.telegram_id,
                models.DonationRequest.status == "approved",
            )
        )
        prev_approved_cnt = prev_app_res.scalar() or 0
        # Eslatma: approve_donation_request_service statusni oldin yoki keyin o'zgartirishi mumkin, <= 1 tekshiramiz
        if prev_approved_cnt <= 1:
            bonus_pct = DONATE_BONUSES_CONFIG.get("first_donate_bonus_pct", 20)
            if bonus_pct > 0:
                mult = 1.0 + (bonus_pct / 100.0)
                base_gold = int(base_gold * mult)
                base_food = int(base_food * mult)
                base_iron = int(base_iron * mult)
                first_donate_bonus_applied = True

    applied_details = {
        "tier_id": tier_id,
        "tier_name": tier["name"],
        "price_label": tier["price_label"],
        "gold": base_gold,
        "food": base_food,
        "iron": base_iron,
        "prestige": tier.get("prestige", 0),
        "troops": {},
        "dragon": None,
        "title": tier.get("title"),
        "shield_hours": tier.get("shield_hours", 0),
        "duration_days": tier.get("duration_days", 0),
        "daily_bonus_gold": tier.get("daily_bonus_gold", 0),
        "daily_bonus_food": tier.get("daily_bonus_food", 0),
        "daily_bonus_iron": tier.get("daily_bonus_iron", 0),
        "first_donate_bonus_applied": first_donate_bonus_applied,
        "bulk_bonus_pct": tier.get("bulk_bonus_pct", 0),
    }

    # 1. Resurslar va nufuz
    user.gold = (user.gold or 0) + base_gold
    user.food = (user.food or 0) + base_food
    user.iron = (user.iron or 0) + base_iron
    user.prestige = (user.prestige or 0) + tier.get("prestige", 0)

    # 2. Armiya (faqat maxsus ko'rsatilgan bo'lsa)
    army = getattr(user, "army", None)
    if not army:
        army = await get_user_army(session, user.id)
    if not army:
        army = models.Army(user_id=user.id)
        session.add(army)

    if tier.get("infantry"):
        army.infantry = (army.infantry or 0) + tier["infantry"]
        applied_details["troops"]["infantry"] = tier["infantry"]
    if tier.get("archers"):
        army.archers = (army.archers or 0) + tier["archers"]
        applied_details["troops"]["archers"] = tier["archers"]
    if tier.get("cavalry"):
        army.cavalry = (army.cavalry or 0) + tier["cavalry"]
        applied_details["troops"]["cavalry"] = tier["cavalry"]
    if tier.get("spearmen"):
        army.spearmen = (army.spearmen or 0) + tier["spearmen"]
        applied_details["troops"]["spearmen"] = tier["spearmen"]
    if tier.get("special_troops"):
        army.special_troops = (army.special_troops or 0) + tier["special_troops"]
        applied_details["troops"]["special_troops"] = tier["special_troops"]
    if tier.get("catapults"):
        army.catapults = min(20, (army.catapults or 0) + tier["catapults"])
        applied_details["troops"]["catapults"] = tier["catapults"]
    if tier.get("siege_towers"):
        army.siege_towers = min(10, (army.siege_towers or 0) + tier["siege_towers"])
        applied_details["troops"]["siege_towers"] = tier["siege_towers"]

    # 3. Tinchlik Qalqoni (agar to'plamda ko'rsatilgan bo'lsa)
    shield_h = tier.get("shield_hours", 0)
    if shield_h > 0:
        now = datetime.utcnow()
        current_shield = user.peace_shield_until
        base_time = current_shield if (current_shield and current_shield > now) else now
        user.peace_shield_until = base_time + timedelta(hours=shield_h)
        applied_details["shield_hours"] = shield_h
    else:
        applied_details["shield_hours"] = 0

    # 4. Faxriy Unvon va Ramka
    if tier.get("title"):
        user.title = tier["title"]
    if tier.get("avatar_frame"):
        user.avatar_frame = tier["avatar_frame"]
    if tier.get("is_starter_pack"):
        user.has_starter_pack = True

    # Kosmetika jadvaliga ham yozib qo'yish (agar mos kelsa)
    if cosmetic:
        try:
            await grant_cosmetic_item(session, user, tier_id)
        except Exception:
            pass
    if tier.get("avatar_frame"):
        try:
            await grant_cosmetic_item(session, user, tier["avatar_frame"])
        except Exception:
            pass

    # 5. Wildfire
    wf_amount = tier.get("wildfire", 0)
    if wf_amount > 0 and user.house_id:
        terr_res = await session.execute(
            select(models.Territory)
            .where(models.Territory.owner_house_id == user.house_id)
            .order_by(models.Territory.is_capital.desc(), models.Territory.id.asc())
        )
        terr = terr_res.scalars().first()
        if terr:
            terr.wildfire_count = min(5, (terr.wildfire_count or 0) + wf_amount)
            applied_details["wildfire_castle"] = terr.name
            applied_details["wildfire_count"] = terr.wildfire_count

    # 6. Tezlashtirish (Speedup): Mavjud ajdarlarning tuxumini ochirish yoki charchog'ini/to'qligini 100% tiklash
    # ESLATMA: Donat orqali yangi ajdar to'g'ridan-to'g'ri berilmaydi!
    if tier.get("instant_dragon_heal") or tier.get("instant_egg_hatch_boost"):
        dragons = await get_user_dragons(session, user.id)
        healed_names = []
        for d in dragons:
            if tier.get("instant_egg_hatch_boost") and d.stage == "egg":
                spec = get_dragon_species_config(d.name, d.grade)
                d.stage = "baby"
                d.power = max(d.power or 0, spec.get("base_power", 1200))
            d.hunger = 100
            d.last_fed = datetime.utcnow()
            healed_names.append(d.name)
        if healed_names:
            applied_details["dragon_boost"] = f"⚡ Tezlashtirish qo'llandi ({', '.join(healed_names)}: 100% to'qlik va tayyorlik)!"

    # 7. VIP Darajasini va Muddatini (masalan 30 kun) biriktirish
    duration_days = tier.get("duration_days", 0)
    if duration_days > 0:
        now = datetime.utcnow()
        base_vip_time = user.vip_until if (user.vip_until and user.vip_until > now) else now
        user.vip_until = base_vip_time + timedelta(days=duration_days)
        applied_details["vip_until"] = user.vip_until.strftime("%Y-%m-%d %H:%M UTC")

    vip_ranks = {"noble": 1, "knight": 2, "lord": 3, "dragonlord": 4, "sovereign": 5}
    target_vip = tier.get("vip_tier") or (tier_id if tier_id in vip_ranks else "noble")
    curr_rank = vip_ranks.get(user.vip_tier, 0)
    new_rank = vip_ranks.get(target_vip, 1)
    if new_rank >= curr_rank or not user.vip_tier:
        user.vip_tier = target_vip
    applied_details["vip_tier"] = user.vip_tier

    if tier_id == "sovereign":
        user.royal_decree_count = max(4, (user.royal_decree_count or 0) + 4)
        applied_details["royal_decree_count"] = user.royal_decree_count

    # 7b. Paketga biriktirilgan kosmetika va doimiy nishonlar
    for cid in tier.get("cosmetics", []):
        try:
            await grant_cosmetic_item(session, user, cid)
        except Exception as c_err:
            logger.warning(f"apply_donate_rewards cosmetic ({cid}) xatosi: {c_err}")

    perm_badges = tier.get("permanent_badges", [])
    if perm_badges:
        try:
            import json as _json
            ex_res = await session.execute(
                select(models.UserProfileExtra).where(models.UserProfileExtra.user_id == user.id)
            )
            ex = ex_res.scalar_one_or_none()
            if not ex:
                ex = models.UserProfileExtra(user_id=user.id, badges="[]")
                session.add(ex)
                await session.flush()
            cur_badges = _json.loads(ex.badges or "[]")
            for b in perm_badges:
                if b not in cur_badges:
                    cur_badges.append(b)
            ex.badges = _json.dumps(cur_badges)
            ex.updated_at = datetime.utcnow()
        except Exception as b_err:
            logger.warning(f"apply_donate_rewards permanent_badges xatosi: {b_err}")

    # 8. Agar Premium Season Pass bo'lsa, mavsumiy chiptani faollashtirish
    if tier.get("is_season_pass") or tier.get("grants_season_pass") or tier_id == "premium_pass":
        try:
            from services.season_service import activate_premium_season_pass_after_approval
            _, pass_msg, claimed_cnt = await activate_premium_season_pass_after_approval(session, user)
            applied_details["is_season_pass"] = True
            applied_details["premium_pass_activated"] = True
            applied_details["pass_claimed_tiers"] = claimed_cnt
        except Exception as e:
            print(f"Season pass activation error: {e}")

    await session.commit()
    return True, "Mukofotlar muvaffaqiyatli taqdim etildi!", applied_details


# ============================================================
# VIP PROFIL SOZLAMALARI (CUSTOM PHOTO, STATUS, AUDIO, DECREE)
# ============================================================

async def update_user_custom_photo(session: AsyncSession, user_id: int, file_id: Optional[str]) -> Tuple[bool, str]:
    """Lord profil rasmini o'rnatish yoki olib tashlash (Noble, Ritsar, Lord, Valyriya, Sovereign uchun)"""
    from services.profile_extras_service import has_min_vip_tier
    user = await get_user_any(session, user_id, load_relations=False)
    if not user:
        return False, "O'yinchi topilmadi."

    if file_id is not None and not has_min_vip_tier(user, "noble"):
        return False, "❌ Profilga fotosurat qo'yish uchun kamida «🛡️ Noble Homiy» (9,000+ so'm) faol VIP talab qilinadi."

    user.custom_photo_file_id = file_id
    await session.commit()
    if file_id:
        return True, "✅ Profil fotosuratingiz muvaffaqiyatli o'rnatildi! Endi profilingiz guruh va botda ushbu rasm bilan ko'rinadi."
    else:
        return True, "🗑️ Profil fotosurati olib tashlandi."


async def update_user_custom_status(session: AsyncSession, user_id: int, status_text: Optional[str]) -> Tuple[bool, str]:
    """Profil shiori / statusini o'rnatish (Noble, Ritsar, Lord, Valyriya, Sovereign uchun)"""
    from services.profile_extras_service import has_min_vip_tier, sanitize_profile_text
    user = await get_user_any(session, user_id, load_relations=False)
    if not user:
        return False, "O'yinchi topilmadi."

    if status_text is not None and not has_min_vip_tier(user, "noble"):
        return False, "❌ Shaxsiy status/shior qo'yish uchun kamida «🛡️ Noble Homiy» (9,000+ so'm) faol VIP talab qilinadi."

    if status_text is not None:
        ok_txt, cleaned_or_err = sanitize_profile_text(status_text, max_len=100)
        if not ok_txt:
            return False, cleaned_or_err
        user.custom_status = cleaned_or_err
    else:
        user.custom_status = None

    await session.commit()
    if user.custom_status:
        return True, f"✅ Shaxsiy shioringiz o'rnatildi: «{user.custom_status}»"
    else:
        return True, "🗑️ Shaxsiy shior olib tashlandi."


async def update_user_custom_audio(session: AsyncSession, user_id: int, file_id: Optional[str], audio_title: Optional[str] = None) -> Tuple[bool, str]:
    """Profil fon musiqasi / gimnini o'rnatish (Lord, Valyriya, Sovereign uchun)"""
    from services.profile_extras_service import has_min_vip_tier
    user = await get_user_any(session, user_id, load_relations=False)
    if not user:
        return False, "O'yinchi topilmadi."

    if (file_id is not None or audio_title is not None) and not has_min_vip_tier(user, "lord"):
        return False, "❌ Shaxsiy musiqa biriktirish uchun kamida «🏰 Lord Homiy» (40,000+ so'm) faol VIP talab qilinadi."

    user.custom_audio_file_id = file_id
    if audio_title or file_id:
        user.custom_audio_title = (audio_title or "Lord Gimni")[:100]
    else:
        user.custom_audio_title = None

    await session.commit()
    if user.custom_audio_title or user.custom_audio_file_id:
        return True, f"✅ Profil fon musiqasi saqlandi: 🎶 «{user.custom_audio_title}»"
    else:
        return True, "🗑️ Profil musiqasi olib tashlandi."


async def update_user_custom_video(session: AsyncSession, user_id: int, file_id: Optional[str]) -> Tuple[bool, str]:
    """25,000+ so'mlik VIP foydalanuvchilar (Ritsar, Lord, Valyriya, Sovereign) profiliga video/GIF o'rnatish"""
    from services.profile_extras_service import has_min_vip_tier
    user = await get_user_any(session, user_id, load_relations=False)
    if not user:
        return False, "O'yinchi topilmadi."

    if file_id is not None and not has_min_vip_tier(user, "knight"):
        return False, "❌ Profilga video yoki GIF joylash uchun kamida «🗡️ Ritsar Homiy» (25,000+ so'm) faol VIP talab qilinadi."

    user.custom_video_file_id = file_id
    await session.commit()
    if file_id:
        return True, "✅ Profil videosi/GIF muvaffaqiyatli o'rnatildi! Endi profilingiz barcha lordlarga ushbu media bilan ko'rinadi."
    else:
        return True, "🗑️ Profil videosi/GIF olib tashlandi."


async def use_royal_decree(session: AsyncSession, user_id: int) -> Tuple[bool, str]:
    """Qirollik Farmoni (King's Decree) chiqarish imkoniyatidan foydalanish"""
    user = await session.get(models.User, user_id)
    if not user:
        return False, "O'yinchi topilmadi."

    if user.vip_tier != "sovereign":
        return False, "❌ Qirollik farmoni chiqarish huquqi faqat «👑 Temir Taxt Sohibi» imperatorlariga xosdir."

    if (user.royal_decree_count or 0) <= 0:
        return False, "❌ Sizda mavjud Qirollik Farmoni chiqarish huquqlari qolmagan."

    user.royal_decree_count -= 1
    await session.commit()
    return True, "Farmon qabul qilindi."


async def get_payment_settings(session: AsyncSession) -> dict:
    """Admin tomonidan kiritilgan karta raqami va karta egasi ismini bazadan olish (yoki config default)."""
    from config import DONATE_CARD_NUMBER, DONATE_CARD_HOLDER
    default_data = {
        "card_number": DONATE_CARD_NUMBER,
        "card_holder": DONATE_CARD_HOLDER,
        "updated_at": None,
        "updated_by": None,
    }
    try:
        res = await session.execute(
            select(models.EventState).where(models.EventState.event_name == "payment_requisites")
        )
        ev = res.scalar_one_or_none()
        if ev and ev.data_json:
            parsed = json.loads(ev.data_json)
            if isinstance(parsed, dict):
                return {
                    "card_number": parsed.get("card_number") or DONATE_CARD_NUMBER,
                    "card_holder": parsed.get("card_holder") or DONATE_CARD_HOLDER,
                    "updated_at": parsed.get("updated_at"),
                    "updated_by": parsed.get("updated_by"),
                }
    except Exception:
        pass
    return default_data


async def update_payment_settings(
    session: AsyncSession,
    card_number: str,
    card_holder: str,
    admin_id: Optional[int] = None,
) -> Tuple[bool, str, dict]:
    """Karta raqami va karta egasi ismini bazada yangilash."""
    clean_card = (card_number or "").strip()
    clean_holder = (card_holder or "").strip()
    if not clean_card or len(clean_card.replace(" ", "")) < 8:
        return False, "Karta raqami noto'g'ri kiritildi.", {}
    if not clean_holder or len(clean_holder) < 2:
        return False, "Karta egasi ismi kiritilishi shart.", {}

    payload = {
        "card_number": clean_card,
        "card_holder": clean_holder,
        "updated_at": datetime.utcnow().isoformat(),
        "updated_by": admin_id,
    }
    res = await session.execute(
        select(models.EventState).where(models.EventState.event_name == "payment_requisites")
    )
    ev = res.scalar_one_or_none()
    if not ev:
        ev = models.EventState(
            event_name="payment_requisites",
            is_active=True,
            started_at=datetime.utcnow(),
            data_json=json.dumps(payload, ensure_ascii=False),
        )
        session.add(ev)
    else:
        ev.data_json = json.dumps(payload, ensure_ascii=False)
        ev.started_at = datetime.utcnow()

    await session.commit()
    return True, "✅ Karta rekvizitlari muvaffaqiyatli yangilandi!", payload


async def get_user_pending_donation_request(
    session: AsyncSession,
    telegram_id: Optional[int] = None,
    user_id: Optional[int] = None,
) -> Optional[models.DonationRequest]:
    """Foydalanuvchining ko'rib chiqilayotgan (pending) donat so'rovi bor-yo'qligini tekshirish."""
    try:
        query = select(models.DonationRequest).where(models.DonationRequest.status == "pending")
        if user_id is not None and telegram_id is not None:
            from sqlalchemy import or_
            query = query.where(
                or_(
                    models.DonationRequest.user_id == user_id,
                    models.DonationRequest.telegram_id == telegram_id,
                )
            )
        elif user_id is not None:
            query = query.where(models.DonationRequest.user_id == user_id)
        elif telegram_id is not None:
            query = query.where(models.DonationRequest.telegram_id == telegram_id)
        else:
            return None
        query = query.order_by(models.DonationRequest.id.desc()).limit(1)
        res = await session.execute(query)
        return res.scalar_one_or_none()
    except Exception:
        return None


async def create_donation_request(
    session: AsyncSession,
    user_id: int,
    telegram_id: int,
    user_full_name: str,
    user_username: str,
    tier_id: Optional[str] = None,
    receipt_file_id: Optional[str] = None,
    request_type: str = "tier",
    troop_type: Optional[str] = None,
    troop_count: int = 0,
    price_uzs: Optional[int] = None,
    price_label: Optional[str] = None,
    tier_name: Optional[str] = None,
    amount: Optional[int] = None,
    package: Optional[str] = None,
) -> Optional[models.DonationRequest]:
    """Yangi to'lov cheki so'rovini bazaga saqlash (VIP to'plam, Premium Pass, kosmetika yoki Qo'shin)"""
    if package and not tier_id:
        tier_id = package
    if amount is not None and price_uzs is None:
        price_uzs = amount

    if request_type == "troops":
        req = models.DonationRequest(
            user_id=user_id,
            telegram_id=telegram_id,
            user_full_name=user_full_name or "",
            user_username=user_username or "",
            tier_id="troops",
            tier_name=tier_name or f"Qo'shin: {troop_count:,} ta",
            price_uzs=price_uzs or 0,
            price_label=price_label or f"{(price_uzs or 0):,} so'm",
            receipt_file_id=receipt_file_id,
            status="pending",
            request_type="troops",
            troop_type=troop_type,
            troop_count=troop_count,
            created_at=datetime.utcnow()
        )
    else:
        from config import DONATE_TIERS
        from core.cosmetics import COSMETICS_CATALOG
        tier = DONATE_TIERS.get(tier_id or "")
        if not tier and tier_id in COSMETICS_CATALOG:
            c_item = COSMETICS_CATALOG[tier_id]
            tier = {
                "name": f"{c_item.get('icon', '✨')} {c_item.get('name', tier_id)}",
                "price_uzs": int(c_item.get("price_uzs", 15000)),
                "price_label": c_item.get("price_label") or f"{int(c_item.get('price_uzs', 15000)):,} so'm",
            }
        if not tier and price_uzs is not None:
            tier = {
                "name": tier_name or str(tier_id or "Maxsus Paket"),
                "price_uzs": int(price_uzs),
                "price_label": price_label or f"{int(price_uzs):,} so'm",
            }
        if not tier:
            return None

        req = models.DonationRequest(
            user_id=user_id,
            telegram_id=telegram_id,
            user_full_name=user_full_name or "",
            user_username=user_username or "",
            tier_id=tier_id,
            tier_name=tier_name or tier["name"],
            price_uzs=price_uzs if price_uzs is not None else tier["price_uzs"],
            price_label=price_label or tier["price_label"],
            receipt_file_id=receipt_file_id,
            status="pending",
            request_type="tier",
            created_at=datetime.utcnow()
        )
    session.add(req)
    await session.commit()
    await session.refresh(req)
    return req


async def get_pending_donations_count(session: AsyncSession) -> int:
    """Kutilayotgan (tasdiqlanmagan) donat so'rovlari soni"""
    try:
        res = await session.execute(
            select(func.count(models.DonationRequest.id))
            .where(models.DonationRequest.status == "pending")
        )
        return res.scalar() or 0
    except Exception:
        return 0


async def get_donation_requests(
    session: AsyncSession,
    status: Optional[str] = "pending",
    limit: int = 20,
    offset: int = 0
) -> List[models.DonationRequest]:
    """Donat so'rovlarini olish (status bo'yicha saralangan)"""
    try:
        query = select(models.DonationRequest)
        if status:
            query = query.where(models.DonationRequest.status == status)
        query = query.order_by(models.DonationRequest.id.desc()).offset(offset).limit(limit)
        res = await session.execute(query)
        return list(res.scalars().all())
    except Exception:
        return []


async def get_donation_request_by_id(session: AsyncSession, request_id: int) -> Optional[models.DonationRequest]:
    """ID bo'yicha donat so'rovini olish"""
    try:
        res = await session.execute(
            select(models.DonationRequest).where(models.DonationRequest.id == request_id)
        )
        return res.scalar_one_or_none()
    except Exception:
        return None


async def approve_donation_request(
    session: AsyncSession,
    request_id: int,
    admin_telegram_id: int
) -> Tuple[bool, str, dict]:
    """Admin tomonidan donat so'rovini tasdiqlash va mukofotlarni berish (dublikatdan himoyalangan)"""
    req = await get_donation_request_by_id(session, request_id)
    if not req:
        return False, f"#{request_id} so'rovi topilmadi.", {}

    if req.status != "pending":
        return False, f"Ushbu so'rov allaqachon ko'rib chiqilgan (Holati: {req.status})!", {}

    # Eski mavsumga tegishli so'rovni yangi mavsumda tasdiqlashni taqiqlash
    active_season = await get_active_season(session)
    if req.user_id is None or (
        active_season
        and (active_season.season_number or 1) > 1
        and active_season.start_date
        and req.created_at
        and req.created_at < active_season.start_date
    ):
        req.status = "rejected"
        req.admin_notes = "Eski mavsumga tegishli so'rov (yangi mavsumda tasdiqlash yopilgan)"
        req.reviewed_by_admin_id = admin_telegram_id
        req.reviewed_at = datetime.utcnow()
        await session.commit()
        return False, "❌ Ushbu donat so'rovi oldingi mavsumga tegishli! Restartdan keyin eski sezonga tegishli so'rovni tasdiqlash yopilgan.", {}

    if getattr(req, "request_type", "tier") == "troops" or req.tier_id == "troops":
        # Qo'shin sotib olish so'rovini tasdiqlash
        army_res = await session.execute(
            select(models.Army).where(models.Army.user_id == req.user_id)
        )
        army = army_res.scalar_one_or_none()
        if not army:
            army = models.Army(user_id=req.user_id, infantry=100, archers=50, cavalry=25, spearmen=25)
            session.add(army)
            await session.flush()

        t_type = getattr(req, "troop_type", "infantry") or "infantry"
        t_count = getattr(req, "troop_count", 0) or 0
        if t_type == "infantry":
            army.infantry = (army.infantry or 0) + t_count
        elif t_type == "archers":
            army.archers = (army.archers or 0) + t_count
        elif t_type == "cavalry":
            army.cavalry = (army.cavalry or 0) + t_count
        elif t_type == "spearmen":
            army.spearmen = (army.spearmen or 0) + t_count

        session.add(models.Transaction(
            user_id=req.user_id,
            amount_gold=0,
            amount_food=0,
            amount_iron=0,
            action_type="buy_troops_donate",
            details=f"Admin #{admin_telegram_id} tasdiqladi: +{t_count:,} ta {t_type} ({req.price_uzs:,} so'm)"
        ))

        req.status = "approved"
        req.reviewed_by_admin_id = admin_telegram_id
        req.reviewed_at = datetime.utcnow()
        await session.commit()

        troop_names = {
            "infantry": "Oddiy askar",
            "archers": "Kamonchi",
            "cavalry": "Otliq",
            "spearmen": "Nayzachi",
        }
        details = {
            "is_troops": True,
            "troop_type": t_type,
            "troop_name": troop_names.get(t_type, t_type),
            "troop_count": t_count,
            "tier_name": req.tier_name,
            "price_label": req.price_label,
            "amount": req.price_uzs or 0,
        }
        return True, f"+{t_count:,} ta {troop_names.get(t_type, t_type)} armiyaga muvaffaqiyatli qo'shildi!", details

    reward_tg_id = req.telegram_id
    if getattr(req, "admin_notes", None) and str(req.admin_notes).startswith("GIFT_TO:"):
        try:
            gift_part = str(req.admin_notes).split(":", 1)[1].strip()
            if gift_part.isdigit():
                reward_tg_id = int(gift_part)
        except Exception:
            pass

    ok, msg, details = await apply_donate_rewards(session, reward_tg_id, req.tier_id)
    if not ok:
        return False, msg, {}
    if reward_tg_id != req.telegram_id:
        details["gift_recipient_tg_id"] = reward_tg_id

    req.status = "approved"
    req.reviewed_by_admin_id = admin_telegram_id
    req.reviewed_at = datetime.utcnow()
    await session.commit()

    return True, "To'lov muvaffaqiyatli tasdiqlandi va mukofotlar berildi!", details


async def reject_donation_request(
    session: AsyncSession,
    request_id: int,
    admin_telegram_id: int,
    reason: Optional[str] = None,
) -> Tuple[bool, str, Optional[models.DonationRequest]]:
    """Admin tomonidan donat so'rovini rad etish (sababi bilan)"""
    req = await get_donation_request_by_id(session, request_id)
    if not req:
        return False, f"#{request_id} so'rovi topilmadi.", None

    if req.status != "pending":
        return False, f"Ushbu so'rov allaqachon ko'rib chiqilgan (Holati: {req.status})!", req

    req.status = "rejected"
    req.reviewed_by_admin_id = admin_telegram_id
    req.reviewed_at = datetime.utcnow()
    if reason:
        req.admin_notes = str(reason).strip()[:250]
    await session.commit()
    await session.refresh(req)
    return True, "To'lov so'rovi rad etildi.", req

# ============================================================
# 32. ERKIN AJDARLAR DUELI CRUD
# ============================================================

async def create_dragon_duel_entry(
    session: AsyncSession,
    challenger_user_id: int,
    challenger_dragon_id: int,
    defender_user_id: Optional[int] = None,
    is_open_lobby: bool = False
) -> models.DragonDuel:
    """Yangi ajdarlar dueli yaratish (ochiq zal yoki to'g'ridan-to'g'ri chaqiruv)"""
    duel = models.DragonDuel(
        challenger_user_id=challenger_user_id,
        challenger_dragon_id=challenger_dragon_id,
        defender_user_id=defender_user_id,
        status="open_lobby" if is_open_lobby else "pending",
        is_open_lobby=is_open_lobby,
        created_at=datetime.utcnow()
    )
    session.add(duel)
    await session.commit()
    await session.refresh(duel)
    return duel


async def get_open_dragon_duels(session: AsyncSession, exclude_user_id: Optional[int] = None, limit: int = 15) -> List[models.DragonDuel]:
    """Ochiq duel zalidagi faol takliflarni olish"""
    stmt = (
        select(models.DragonDuel)
        .options(
            selectinload(models.DragonDuel.challenger),
            selectinload(models.DragonDuel.challenger_dragon)
        )
        .where(models.DragonDuel.status == "open_lobby")
    )
    if exclude_user_id:
        stmt = stmt.where(models.DragonDuel.challenger_user_id != exclude_user_id)
    stmt = stmt.order_by(models.DragonDuel.id.desc()).limit(limit)
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def get_dragon_duel_by_id(session: AsyncSession, duel_id: int) -> Optional[models.DragonDuel]:
    """Duelni ID bo'yicha to'liq ma'lumotlari bilan olish"""
    stmt = (
        select(models.DragonDuel)
        .options(
            selectinload(models.DragonDuel.challenger),
            selectinload(models.DragonDuel.defender),
            selectinload(models.DragonDuel.challenger_dragon),
            selectinload(models.DragonDuel.defender_dragon),
        )
        .where(models.DragonDuel.id == duel_id)
    )
    res = await session.execute(stmt)
    return res.scalar_one_or_none()


async def get_user_pending_dragon_duels(session: AsyncSession, user_id: int) -> List[models.DragonDuel]:
    """Foydalanuvchiga yuborilgan kutilayotgan duel chaqiruvlari"""
    stmt = (
        select(models.DragonDuel)
        .options(
            selectinload(models.DragonDuel.challenger),
            selectinload(models.DragonDuel.challenger_dragon)
        )
        .where(
            models.DragonDuel.defender_user_id == user_id,
            models.DragonDuel.status == "pending"
        )
        .order_by(models.DragonDuel.id.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def complete_dragon_duel(
    session: AsyncSession,
    duel_id: int,
    defender_user_id: int,
    defender_dragon_id: int,
    winner_dragon_id: int,
    winner_user_id: int,
    duel_log: str
) -> Tuple[bool, str, Optional[models.DragonDuel]]:
    """Ajdarlar duelini yakunlash va natijasini saqlash"""
    duel = await get_dragon_duel_by_id(session, duel_id)
    if not duel:
        return False, "Duel topilmadi.", None

    if duel.status not in ["pending", "open_lobby"]:
        return False, f"Ushbu duel allaqachon yakunlangan (Holati: {duel.status}).", duel

    duel.defender_user_id = defender_user_id
    duel.defender_dragon_id = defender_dragon_id
    duel.winner_dragon_id = winner_dragon_id
    duel.winner_user_id = winner_user_id
    duel.duel_log = duel_log
    duel.status = "completed"
    duel.completed_at = datetime.utcnow()

    await session.commit()
    await session.refresh(duel)
    return True, "Duel muvaffaqiyatli yakunlandi.", duel


async def cancel_or_reject_dragon_duel(
    session: AsyncSession,
    duel_id: int,
    user_id: int
) -> Tuple[bool, str]:
    """Duelni bekor qilish yoki rad etish"""
    duel = await get_dragon_duel_by_id(session, duel_id)
    if not duel:
        return False, "Duel topilmadi."

    if duel.status not in ["pending", "open_lobby"]:
        return False, "Ushbu duelni bekor qilib bo'lmaydi."

    if duel.challenger_user_id == user_id:
        duel.status = "cancelled"
        duel.completed_at = datetime.utcnow()
        await session.commit()
        return True, "Duel bekor qilindi."
    elif duel.defender_user_id == user_id:
        duel.status = "rejected"
        duel.completed_at = datetime.utcnow()
        await session.commit()
        return True, "Duel rad etildi."

    return False, "Sizda bu duelni bekor qilish huquqi yo'q."


# ============================================================
# 33. KUNLIK AVTOMATIK AJDARLAR TURNIRI CRUD
# ============================================================

async def get_or_create_daily_dragon_tourney(
    session: AsyncSession,
    tourney_date: Optional[str] = None
) -> models.DailyDragonTournament:
    """Bugungi kunlik ajdarlar turnirini olish yoki yaratish"""
    if not tourney_date:
        now_uzb = datetime.utcnow() + timedelta(hours=5)
        tourney_date = now_uzb.strftime("%Y-%m-%d")

    stmt = (
        select(models.DailyDragonTournament)
        .options(selectinload(models.DailyDragonTournament.participants))
        .where(models.DailyDragonTournament.tourney_date == tourney_date)
        .order_by(models.DailyDragonTournament.id.desc())
    )
    res = await session.execute(stmt)
    tourney = res.scalars().first()

    if not tourney:
        tourney = models.DailyDragonTournament(
            tourney_date=tourney_date,
            status="registration",
            created_at=datetime.utcnow()
        )
        session.add(tourney)
        await session.commit()
        res_reload = await session.execute(
            select(models.DailyDragonTournament)
            .options(selectinload(models.DailyDragonTournament.participants))
            .where(models.DailyDragonTournament.id == tourney.id)
        )
        tourney = res_reload.scalars().first() or tourney

    return tourney


async def register_dragon_for_daily_tourney(
    session: AsyncSession,
    tourney_id: int,
    user_id: int,
    dragon_id: int
) -> Tuple[bool, str]:
    """Ajdarni bugungi kunlik turnirga ro'yxatdan o'tkazish"""
    tourney = await session.get(models.DailyDragonTournament, tourney_id)
    if not tourney:
        return False, "Turnir topilmadi."

    if tourney.status != "registration":
        return False, "Turnirga ro'yxatdan o'tish yakunlangan!"

    # Foydalanuvchi allaqachon ro'yxatdan o'tganmi?
    part_chk = await session.execute(
        select(models.DailyDragonTournamentParticipant).where(
            models.DailyDragonTournamentParticipant.tournament_id == tourney_id,
            models.DailyDragonTournamentParticipant.user_id == user_id
        )
    )
    if part_chk.scalar_one_or_none():
        return False, "Siz allaqachon bugungi turnirga ajdaringizni ro'yxatdan o'tkazgansiz!"

    dragon = await session.get(models.Dragon, dragon_id)
    if not dragon or dragon.user_id != user_id:
        return False, "Ajdar topilmadi yoki sizga tegishli emas."

    if dragon.stage == "egg":
        return False, "Tuxum jangga kira olmaydi! Avval tuxumni ochiring."

    part = models.DailyDragonTournamentParticipant(
        tournament_id=tourney_id,
        user_id=user_id,
        dragon_id=dragon.id,
        dragon_name=dragon.name,
        dragon_power=dragon.power or 100,
        dragon_stage=dragon.stage,
        is_npc=False,
        joined_at=datetime.utcnow()
    )
    session.add(part)
    await session.commit()
    return True, f"«{dragon.name}» bugungi kunlik ajdarlar turniriga muvaffaqiyatli ro'yxatdan o'tdi!"


async def resolve_daily_dragon_tourney(
    session: AsyncSession,
    bot_app=None
) -> Tuple[bool, str]:
    """Kunlik avtomatik ajdarlar turnirini o'tkazish va yakunlash"""
    from core.dragon_battle import simulate_dragon_battle, LEGENDARY_NPC_DRAGONS

    now_uzb = datetime.utcnow() + timedelta(hours=5)
    tourney_date = now_uzb.strftime("%Y-%m-%d")

    # Bugungi yoki ochiq turnirni topamiz
    stmt = (
        select(models.DailyDragonTournament)
        .options(
            selectinload(models.DailyDragonTournament.participants).selectinload(models.DailyDragonTournamentParticipant.user)
        )
        .where(models.DailyDragonTournament.status == "registration")
        .order_by(models.DailyDragonTournament.id.desc())
    )
    res = await session.execute(stmt)
    tourney = res.scalars().first()

    if not tourney:
        return False, "Ro'yxatga olish holatidagi kunlik ajdarlar turniri topilmadi."

    participants = list(tourney.participants or [])
    fighters = []

    for p in participants:
        d_obj = await session.get(models.Dragon, p.dragon_id)
        fighters.append({
            "id": p.dragon_id,
            "part_id": p.id,
            "name": p.dragon_name,
            "grade": getattr(d_obj, "grade", "B") if d_obj else "B",
            "stage": p.dragon_stage,
            "level": getattr(d_obj, "level", 5) if d_obj else 5,
            "power": p.dragon_power,
            "user_id": p.user_id,
            "user_name": p.user.username or p.user.full_name if p.user else "Lord",
            "is_npc": False,
        })

    # Setka hajmi (kamida 8 talik)
    k_size = 8 if len(fighters) <= 8 else 16

    # Bo'sh o'rinlarni afsonaviy NPC ajdarlari bilan to'ldirish
    existing_names = {f["name"] for f in fighters}
    npc_idx = 0
    for npc in LEGENDARY_NPC_DRAGONS:
        if len(fighters) >= k_size:
            break
        if npc["name"] in existing_names:
            continue
        fighters.append({
            "id": 9000 + npc_idx,
            "part_id": 9000 + npc_idx,
            "name": npc["name"],
            "grade": npc["grade"],
            "stage": npc["stage"],
            "level": npc["level"],
            "power": npc["power"],
            "user_id": 0,
            "user_name": npc["user_name"],
            "is_npc": True,
        })
        npc_idx += 1

    random.shuffle(fighters)
    current_round_fighters = fighters[:k_size]

    stages_names = [
        ("qf", "1/4 Chorak Final"),
        ("sf", "1/2 Yarim Final"),
        ("final", "Grand Final")
    ]
    if k_size == 16:
        stages_names.insert(0, ("r16", "1/8 Nimchorak Final"))

    chronicle = []
    bracket_stages = {}

    # Mukofotlar jadvali
    REWARDS_CONFIG = {
        "champion": {
            "label": "🥇 1-O'RIN (Turnir Chempioni)",
            "gold": 30000,
            "food": 2000,
            "iron": 2500,
            "prestige": 50,
            "xp": 1000,
        },
        "runner_up": {
            "label": "🥈 2-O'RIN (Grand Finalist)",
            "gold": 15000,
            "food": 1200,
            "iron": 1500,
            "prestige": 25,
            "xp": 500,
        },
        "semi_finalist": {
            "label": "🥉 3-O'RIN (Yarim Finalchi)",
            "gold": 8000,
            "food": 800,
            "iron": 800,
            "prestige": 10,
            "xp": 300,
        },
        "participant": {
            "label": "🎖️ Ishtirokchi (Mardonavor qatnashuv)",
            "gold": 2500,
            "food": 500,
            "iron": 300,
            "prestige": 2,
            "xp": 100,
        },
    }

    user_placements = {}
    for f in fighters:
        if not f.get("is_npc") and f.get("user_id"):
            user_placements[f["user_id"]] = "participant"

    for st_code, st_title in stages_names:
        chronicle.append(f"\n\n🌪️ **{st_title.upper()}:**")
        next_round_fighters = []
        stage_matches = []
        n_matches = len(current_round_fighters) // 2

        for i in range(n_matches):
            d1 = current_round_fighters[i * 2]
            d2 = current_round_fighters[i * 2 + 1]
            res_battle = simulate_dragon_battle(d1, d2)
            winner = res_battle["winner"]
            loser = res_battle["loser"]
            next_round_fighters.append(winner)

            if st_code == "sf":
                if not loser.get("is_npc") and loser.get("user_id"):
                    user_placements[loser["user_id"]] = "semi_finalist"
            elif st_code == "final":
                if not loser.get("is_npc") and loser.get("user_id"):
                    user_placements[loser["user_id"]] = "runner_up"
                if not winner.get("is_npc") and winner.get("user_id"):
                    user_placements[winner["user_id"]] = "champion"

            stage_matches.append({
                "match": i + 1,
                "d1_name": d1["name"],
                "d2_name": d2["name"],
                "winner_name": winner["name"],
                "score": f"{res_battle['winner_score']}:{res_battle['loser_score']}",
            })

            chronicle.append(
                f"\n🔥 **{d1['name']}** VS **{d2['name']}**\n"
                f"👑 G'olib: **{winner['name']}** ({winner['user_name']}) [{res_battle['winner_score']}:{res_battle['loser_score']}]"
            )

        bracket_stages[st_code] = stage_matches
        current_round_fighters = next_round_fighters

    champion = current_round_fighters[0]
    if not champion.get("is_npc") and champion.get("user_id"):
        user_placements[champion["user_id"]] = "champion"

    tourney.champion_dragon_id = champion["id"] if not champion.get("is_npc") else None
    tourney.champion_dragon_name = champion["name"]
    tourney.champion_user_id = champion["user_id"] if not champion.get("is_npc") else None
    tourney.champion_user_name = champion["user_name"]
    tourney.bracket_json = json.dumps(bracket_stages, ensure_ascii=False)
    tourney.status = "completed"
    tourney.concluded_at = datetime.utcnow()

    # Mukofotlarni database'ga yozish va o'yinchilar balansiga o'tkazish
    reward_lines = []
    for f in fighters:
        if f.get("is_npc") or not f.get("user_id"):
            continue
        uid = f["user_id"]
        place_role = user_placements.get(uid, "participant")
        rew = REWARDS_CONFIG[place_role]

        u_obj = await session.get(models.User, uid)
        if u_obj:
            from core.leveling import check_user_level_up
            u_obj.gold = (u_obj.gold or 0) + rew["gold"]
            u_obj.food = (u_obj.food or 0) + rew["food"]
            u_obj.iron = (u_obj.iron or 0) + rew["iron"]
            u_obj.prestige = (u_obj.prestige or 0) + rew["prestige"]
            u_obj.xp = (u_obj.xp or 0) + rew["xp"]
            check_user_level_up(u_obj)

            await log_player_activity(
                session=session,
                user_id=u_obj.id,
                action_type="dragon_tournament_reward",
                details=f"🐲 Ajdarlar turniri mukofoti: {rew['label']} (+{rew['gold']:,} oltin, +{rew['prestige']} prestige)",
                amount_gold=rew["gold"],
                amount_food=rew["food"],
                amount_iron=rew["iron"],
            )

            if place_role in ["champion", "runner_up", "semi_finalist"]:
                reward_lines.append(f"• {rew['label']}: **{escape_md(u_obj.full_name)}** (+{rew['gold']:,} 🪙, +{rew['iron']:,} ⛓️, +{rew['prestige']} 🏆)")

    recap_text = (
        f"🐉👑 **KUNLIK AJDARLAR TURNIRI YAKUNLANDI!**\n\n"
        f"🏆 **TURNIR CHEMPIONI:** **{champion['name']}**\n"
        f"👤 Sohibi: **{champion['user_name']}**\n"
        f"⚔️ Ishtirokchilar soni: {len(fighters)} ta ajdar\n"
        f"{''.join(chronicle)}\n\n"
        f"🎁 **G'OLIBLAR VA SOVRINLAR:**\n"
        f"{chr(10).join(reward_lines) if reward_lines else 'Barcha qatnashchilarga mukofotlar tarqatildi.'}\n\n"
        f"✨ Barcha ishtirokchilar mardonavor qatnashuv uchun +2,500 oltin, +500 oziq-ovqat va +100 XP mukofotiga ega bo'ldi!\n"
        f"Keyingi avtomatik turnir ertaga o'tkaziladi."
    )
    tourney.details = recap_text
    await session.commit()

    if bot_app:
        from config import COMMUNITY_CHANNEL_ID
        channel_msg = (
            f"🐉🏆 **KUNLIK AJDARLAR TURNIRI CHEMPIONI!**\n\n"
            f"👑 **Chempion Ajdar:** {champion['name']}\n"
            f"👤 **Hukmdori:** {champion['user_name']}\n"
            f"⚔️ **Ishtirokchilar:** {len(fighters)} ta ajdar\n\n"
            f"🎁 **Sovrinlar:**\n"
            f"🥇 1-o'rin: +30,000 🪙, +2,500 ⛓️, +50 Prestige\n"
            f"🥈 2-o'rin: +15,000 🪙, +1,500 ⛓️, +25 Prestige\n"
            f"🥉 3-o'rin: +8,000 🪙, +800 ⛓️, +10 Prestige\n"
            f"🎖️ Barcha ishtirokchilar: +2,500 🪙, +500 🌾 taqdirlandi!\n\n"
            f"Barcha janglar avtomatik tarzda shiddatli kurash ostida yakunlandi! ⚔️"
        )
        if COMMUNITY_CHANNEL_ID:
            try:
                bot = getattr(bot_app, "bot", bot_app)
                await bot.send_message(chat_id=COMMUNITY_CHANNEL_ID, text=channel_msg)
            except Exception as e:
                print(f"Kanalga ajdarlar turnirini yuborishda xatolik: {e}")

        # Qatnashchilarga shaxsiy aniq natija va olgan mukofotini yuborish
        for f in fighters:
            if not f.get("is_npc") and f.get("user_id"):
                uid = f["user_id"]
                place_role = user_placements.get(uid, "participant")
                rew = REWARDS_CONFIG[place_role]
                u_obj = await session.get(models.User, uid)
                if u_obj and u_obj.telegram_id:
                    personal_text = (
                        f"🐲🏆 **KUNLIK AJDARLAR TURNIRI YAKUNLANDI!**\n\n"
                        f"🛡️ Ishtirokchi ajdaringiz: **{escape_md(f['name'])}**\n"
                        f"📊 Turnirdagi natijangiz: **{rew['label']}**\n\n"
                        f"🎁 **Sizga topshirilgan mukofotlar:**\n"
                        f"• 🪙 Oltin: **+{rew['gold']:,}**\n"
                        f"• 🌾 Oziq-ovqat: **+{rew['food']:,}**\n"
                        f"• ⛓️ Temir: **+{rew['iron']:,}**\n"
                        f"• 🏆 Prestige: **+{rew['prestige']}**\n"
                        f"• ✨ Tajriba (XP): **+{rew['xp']}**\n\n"
                        f"💰 *Mukofotlar xazinangizga muvaffaqiyatli qo'shildi!*"
                    )
                    try:
                        bot = getattr(bot_app, "bot", bot_app)
                        await bot.send_message(
                            chat_id=u_obj.telegram_id,
                            text=personal_text,
                            parse_mode="Markdown"
                        )
                    except Exception as e_pm:
                        logger.warning(f"Ishtirokchi {u_obj.telegram_id} ga shaxsiy turnir xabarini yuborishda xatolik: {e_pm}")

    return True, recap_text


# ============================================================
# 34. HAR KUNLIK TASODIFIY VOQEALAR (DAILY EVENTS) CRUD
# ============================================================

DAILY_EVENTS_CONFIG = {
    "dragons_flight": {
        "title": "🐉 AJDARLAR PARVOZI",
        "description": "Vesteros osmonida qadimgi ajdarlar parvozi! Qatnashgan barcha lordlarga xazinadan 5,000 oltin mukofot beriladi.",
        "reward_type": "all_gold",
        "gold_amount": 5000,
    },
    "royal_treasury": {
        "title": "💰 QIROLLIK XAZINASI",
        "description": "Qirollik maxfiy xazinasi eshiklari ochildi! Qatnashuvchilar orasidan tasodifiy g'oliblar aniqlanib, ulkan xazina taqsimlanadi.",
        "reward_type": "random_gold",
    },
    "merchant_caravan": {
        "title": "🐫 SAVDOGARLAR KARVONI",
        "description": "Erkin Shaharlardan boy savdogarlar karvoni Westeros bo'ylab keldi! Barcha ishtirokchilar tasodifiy resurslar va oltin sovg'alar oladi.",
        "reward_type": "random_resources",
    },
    "northern_threat": {
        "title": "❄️ SHIMOLDAN XAVF (WHITE WALKERS)",
        "description": "Devor ortidan Oq Yuruvchilar xavfi yaqinlashmoqda! Shimol mudofaasiga qo'shilgan mard lordlar shon-sharaf va jangovar mukofotlarga ega bo'ladi.",
        "reward_type": "combat_rewards",
    },
}


async def get_or_create_daily_scheduled_event(
    session: AsyncSession,
    event_code: str,
    event_date: Optional[str] = None
) -> models.DailyScheduledEvent:
    """Belgilangan kunlik eventni olish yoki yaratish"""
    if not event_date:
        now_uzb = datetime.utcnow() + timedelta(hours=5)
        event_date = now_uzb.strftime("%Y-%m-%d")

    cfg = DAILY_EVENTS_CONFIG.get(event_code, {
        "title": "QIROLLIK VOQEASI",
        "description": "Westerosda yangi voqea boshlandi."
    })

    stmt = (
        select(models.DailyScheduledEvent)
        .options(selectinload(models.DailyScheduledEvent.participants))
        .where(
            models.DailyScheduledEvent.event_code == event_code,
            models.DailyScheduledEvent.event_date == event_date
        )
        .order_by(models.DailyScheduledEvent.id.desc())
    )
    res = await session.execute(stmt)
    event = res.scalars().first()

    if not event:
        event = models.DailyScheduledEvent(
            event_code=event_code,
            event_date=event_date,
            title=cfg["title"],
            status="active",
            participants_count=0,
            started_at=datetime.utcnow()
        )
        session.add(event)
        await session.commit()
        await session.refresh(event)

    return event


async def join_daily_scheduled_event(
    session: AsyncSession,
    event_id: int,
    user_id: int,
    telegram_id: int
) -> Tuple[bool, str]:
    """O'yinchini kunlik eventga ro'yxatdan o'tkazish (faqat bir marta)"""
    event = await session.get(models.DailyScheduledEvent, event_id)
    if not event:
        return False, "Voqea topilmadi."

    if event.status != "active":
        return False, "Ushbu voqea allaqachon yakunlangan!"

    # Tekshirish: o'yinchi allaqachon qatnashganmi?
    chk = await session.execute(
        select(models.DailyEventParticipant).where(
            models.DailyEventParticipant.event_id == event_id,
            models.DailyEventParticipant.user_id == user_id
        )
    )
    if chk.scalar_one_or_none():
        return False, "⚠️ Siz allaqachon ushbu voqeada qatnashgansiz! Har bir eventda faqat bir marta ishtirok etish mumkin."

    part = models.DailyEventParticipant(
        event_id=event_id,
        user_id=user_id,
        telegram_id=telegram_id,
        reward_given=False,
        joined_at=datetime.utcnow()
    )
    session.add(part)
    event.participants_count = (event.participants_count or 0) + 1
    await session.commit()
    return True, f"✅ Siz «{event.title}» voqeasiga muvaffaqiyatli qo'shildingiz! Natijalar va mukofotlar voqea yakunlangach beriladi."


async def resolve_daily_scheduled_event(
    session: AsyncSession,
    event_id: int,
    bot_app=None
) -> Tuple[bool, str]:
    """Kunlik eventni yakunlash va mukofotlarni barcha ishtirokchilarga xavfsiz tarqatish"""
    stmt = (
        select(models.DailyScheduledEvent)
        .options(
            selectinload(models.DailyScheduledEvent.participants).selectinload(models.DailyEventParticipant.user)
        )
        .where(models.DailyScheduledEvent.id == event_id)
    )
    res = await session.execute(stmt)
    event = res.scalar_one_or_none()

    if not event:
        return False, "Voqea topilmadi."

    if event.status != "active":
        return False, f"Voqea allaqachon yakunlangan (Holati: {event.status})."

    participants = list(event.participants or [])
    event_code = event.event_code
    winners_list = []
    payout_details = []

    # 1. AJDARLAR PARVOZI (Har bir qatnashgan o'yinchiga 5 000 gold)
    if event_code == "dragons_flight":
        for part in participants:
            if not part.reward_given and part.user:
                part.user.gold = (part.user.gold or 0) + 5000
                part.reward_given = True
                part.reward_details = "+5,000🪙 Oltin"
                session.add(models.Transaction(
                    user_id=part.user_id,
                    amount_gold=5000,
                    amount_food=0,
                    amount_iron=0,
                    action_type="daily_event_reward",
                    details=f"Ajdarlar Parvozi mukofoti: +5,000 oltin"
                ))
        summary_msg = f"Har bir qatnashgan {len(participants)} ta lordga **+5,000🪙 Oltin** mukofot berildi!"

    # 2. QIROLLIK XAZINASI (Tasodifiy g'oliblarga katta gold)
    elif event_code == "royal_treasury":
        if participants:
            n_winners = max(1, min(len(participants), 5))
            winners = random.sample(participants, n_winners)
            winner_ids = {w.id for w in winners}
            for part in participants:
                if not part.reward_given and part.user:
                    if part.id in winner_ids:
                        part.user.gold = (part.user.gold or 0) + 20000
                        part.reward_given = True
                        part.reward_details = "+20,000🪙 Bosh Oltin Xazinasi"
                        winners_list.append(part.user.username or part.user.full_name)
                    else:
                        part.user.gold = (part.user.gold or 0) + 2000
                        part.reward_given = True
                        part.reward_details = "+2,000🪙 Rag'batlantiruvchi Oltin"
            summary_msg = f"{len(winners)} ta bosh g'olibga **+20,000🪙 Oltin**, qolgan barcha ishtirokchilarga **+2,000🪙 Oltin** berildi!"
        else:
            summary_msg = "Hech kim qatnashmadi."

    # 3. SAVDOGARLAR KARVONI (Tasodifiy resurslar va gold)
    elif event_code == "merchant_caravan":
        for part in participants:
            if not part.reward_given and part.user:
                package = random.choice([
                    {"food": 10000, "iron": 0, "gold": 4000, "label": "+10,000🌾 Oziq va +4,000🪙 Oltin"},
                    {"food": 0, "iron": 6000, "gold": 4000, "label": "+6,000⛓️ Temir va +4,000🪙 Oltin"},
                    {"food": 5000, "iron": 3000, "gold": 5000, "label": "+5,000🌾 +3,000⛓️ +5,000🪙 Oltin"},
                    {"food": 0, "iron": 0, "gold": 10000, "label": "+10,000🪙 Oltin"},
                ])
                part.user.food = (part.user.food or 0) + package["food"]
                part.user.iron = (part.user.iron or 0) + package["iron"]
                part.user.gold = (part.user.gold or 0) + package["gold"]
                part.reward_given = True
                part.reward_details = package["label"]
        summary_msg = f"Barcha {len(participants)} ta qatnashuvchiga boy karvon resurslari va oltin taqsimlandi!"

    # 4. SHIMOLDAN XAVF (White Walkers hujumi: gold + prestige)
    elif event_code == "northern_threat":
        for part in participants:
            if not part.reward_given and part.user:
                part.user.gold = (part.user.gold or 0) + 8000
                part.user.prestige = (part.user.prestige or 0) + 20
                part.reward_given = True
                part.reward_details = "+8,000🪙 Oltin va +20⭐ Nufuz"
        summary_msg = f"Shimol mudofaasida qatnashgan {len(participants)} ta lordga **+8,000🪙 Oltin** va **+20⭐ Nufuz** berildi!"

    else:
        summary_msg = "Voqea muvaffaqiyatli yakunlandi."

    event.status = "concluded"
    event.concluded_at = datetime.utcnow()
    event.winners_json = json.dumps(winners_list, ensure_ascii=False)
    event.details = summary_msg

    await session.commit()

    recap_report = (
        f"🌟 **{event.title} YAKUNLANDI!**\n\n"
        f"📊 **Ishtirokchilar soni:** {len(participants)} ta lord\n"
        f"🎁 **Mukofotlar:** {summary_msg}\n\n"
        f"Barcha mukofotlar ishtirokchilarning shaxsiy hisobiga to'liq o'tkazildi! ⚔️"
    )

    if bot_app:
        from config import COMMUNITY_CHANNEL_ID
        if COMMUNITY_CHANNEL_ID:
            try:
                await bot_app.bot.send_message(
                    chat_id=COMMUNITY_CHANNEL_ID,
                    text=recap_report,
                    parse_mode="Markdown"
                )
            except Exception as e:
                print(f"Kanalga daily event xabarini yuborishda xatolik: {e}")

        # Ishtirokchilarga shaxsiy xabar
        for part in participants:
            if part.telegram_id:
                try:
                    await bot_app.bot.send_message(
                        chat_id=part.telegram_id,
                        text=(
                            f"🎁 **{event.title} NATIJASI!**\n\n"
                            f"Hurmatli Lord! Siz voqeada muvaffaqiyatli qatnashdingiz.\n"
                            f"Sizning mukofotingiz: **{part.reward_details}**!\n\n"
                            f"Boyliklar hisobingizga yuklandi. Vesteros taxti sari olg'a! ⚔️"
                        ),
                        parse_mode="Markdown"
                    )
                except Exception:
                    pass

    return True, recap_report


# ============================================================
# 35. AJDAR DUELCHILARI REYTINGI VA QALALARNI BALANSLASH
# ============================================================

async def get_top10_dragon_duelists(session: AsyncSession) -> List[Dict[str, Any]]:
    """Ajdarlar duelida eng faol va eng kuchli natija ko'rsatgan lordlar reytingi (TOP 10)"""
    stmt = (
        select(models.DragonDuel)
        .where(models.DragonDuel.status == "completed")
        .order_by(models.DragonDuel.completed_at.desc())
    )
    res = await session.execute(stmt)
    duels = res.scalars().all()

    user_stats: Dict[int, Dict[str, Any]] = {}

    for d in duels:
        c_uid = d.challenger_user_id
        d_uid = d.defender_user_id
        w_uid = d.winner_user_id

        for uid in [c_uid, d_uid]:
            if not uid:
                continue
            if uid not in user_stats:
                user_stats[uid] = {
                    "user_id": uid,
                    "total_duels": 0,
                    "wins": 0,
                    "losses": 0,
                    "points": 0,
                }
            user_stats[uid]["total_duels"] += 1
            if uid == w_uid:
                user_stats[uid]["wins"] += 1
                user_stats[uid]["points"] += 10  # Har bir g'alaba uchun 10 ochko
            else:
                user_stats[uid]["losses"] += 1
                user_stats[uid]["points"] += 2   # Mardonavor qatnashuv uchun 2 ochko

    if not user_stats:
        return []

    u_ids = list(user_stats.keys())
    users_res = await session.execute(
        select(models.User)
        .where(models.User.id.in_(u_ids))
        .options(selectinload(models.User.house), selectinload(models.User.characters))
    )
    users_dict = {u.id: u for u in users_res.scalars().all()}

    rank_list = []
    for uid, st in user_stats.items():
        u = users_dict.get(uid)
        if not u or u.is_banned:
            continue
        tot = st["total_duels"]
        w = st["wins"]
        l = st["losses"]
        winrate = round((w / tot * 100), 1) if tot > 0 else 0.0
        pts = st["points"]

        rank_list.append({
            "user": u,
            "total_duels": tot,
            "wins": w,
            "losses": l,
            "winrate": winrate,
            "points": pts,
        })

    # Ochkolar, g'alabalar va winrate bo'yicha saralash
    rank_list.sort(key=lambda x: (x["points"], x["wins"], x["winrate"]), reverse=True)
    return rank_list[:10]


async def sync_territories_canon_balance(session: AsyncSession) -> int:
    """Qal'alar daromadi va garnizonini bazadagi holatda saqlash (zaxiradan tiklangan ma'lumotlar o'zgarmaydi)"""
    logger.info("ℹ️ Qal'alar parametrlari va garnizonlari bazadagi asl zaxira holatida saqlanmoqda.")
    return 0


# ============================================================
# 36. TINCHLIK QALQONI (PEACE SHIELD) TEKSHIRUVI
# ============================================================

async def get_territory_shield_status(session: AsyncSession, territory: models.Territory) -> Tuple[bool, Optional[datetime], Optional[str]]:
    """Qal'aning Tinchlik Qalqoni (Peace Shield) himoyasida ekanligini aniqlash"""
    if not territory:
        return False, None, None

    now = datetime.utcnow()

    # 1. Agar qal'a biror o'yinchi tomonidan egallangan bo'lsa
    if getattr(territory, "conquered_by_user_id", None):
        c_user = await session.get(models.User, territory.conquered_by_user_id)
        if c_user and c_user.peace_shield_until and c_user.peace_shield_until > now:
            return True, c_user.peace_shield_until, c_user.full_name

    # 2. Qal'a egasi bo'lgan xonadon Lordining tinchlik qalqoni
    if territory.owner_house_id:
        house = await session.get(models.House, territory.owner_house_id)
        if house and house.lord_user_id:
            lord_user = await get_user_by_telegram_id(session, house.lord_user_id)
            if lord_user and lord_user.peace_shield_until and lord_user.peace_shield_until > now:
                return True, lord_user.peace_shield_until, lord_user.full_name

        # Agar xonadon a'zolaridan birida faol qalqon bo'lsa
        users_res = await session.execute(
            select(models.User).where(models.User.house_id == territory.owner_house_id)
        )
        for u in users_res.scalars().all():
            if u.peace_shield_until and u.peace_shield_until > now:
                return True, u.peace_shield_until, u.full_name

    return False, None, None


# ============================================================
# 37. TEMIR BANK QARZDORLARIGA "GOLDEN COMPANY" BOSQINI (50,000 BALL)
# ============================================================

GOLDEN_COMPANY_TROOPS = {
    "infantry": 10000,       # 10,000 ball
    "archers": 5000,         # 6,000 ball
    "cavalry": 6000,         # 15,000 ball
    "spearmen": 6000,        # 9,000 ball
    "special_troops": 2500,  # 10,000 ball (Jangovar fillar va Oltin Gala elitasi)
}
# Jami armiya kuchi: 10,000*1 + 5,000*1.2 + 6,000*2.5 + 6,000*1.5 + 2,500*4 = 50,000 ball!


async def execute_golden_company_debt_raid(
    session: AsyncSession,
    bank: models.IronBank,
    bot_app=None,
) -> Tuple[bool, str]:
    """Qarzi muddati o'tgan o'yinchining qal'asiga Temir Bank tomonidan 50,000 ballik Golden Company armiyasi hujumi"""
    user = await session.get(models.User, bank.user_id)
    if not user or (bank.loan_gold or 0) <= 0:
        return False, "Qarzdor topilmadi yoki qarz yo'q."

    now = datetime.utcnow()
    # 24 soatda ko'pi bilan 1 marta bosqin uyushtiriladi
    if bank.last_golden_company_raid_at:
        elapsed = (now - bank.last_golden_company_raid_at).total_seconds()
        if elapsed < 86400:
            return False, "Oxirgi 24 soat ichida Oltin Gala allaqachon hujum qilgan."

    # Qarzdorning qal'asini qidirish:
    target_terr = None
    # 1. Shaxsiy egallangan qal'asi
    t_res = await session.execute(
        select(models.Territory).where(models.Territory.conquered_by_user_id == user.id)
    )
    target_terr = t_res.scalars().first()

    # 2. Xonadoniga tegishli poytaxt yoki birinchi qal'a
    if not target_terr and user.house_id:
        t_res2 = await session.execute(
            select(models.Territory).where(models.Territory.owner_house_id == user.house_id)
            .order_by(models.Territory.is_capital.desc(), models.Territory.id.asc())
        )
        target_terr = t_res2.scalars().first()

    c_name = target_terr.name if target_terr else "Bosh qarorgoh / Shaxsiy Lager"
    initial_def = (target_terr.defense or 500) if target_terr else 500

    from core.battle_engine import calculate_battle
    def_garrison = {
        "infantry": (target_terr.garrison_infantry or 100) if target_terr else 100,
        "archers": (target_terr.garrison_archers or 50) if target_terr else 50,
        "cavalry": (target_terr.garrison_cavalry or 30) if target_terr else 30,
        "spearmen": (target_terr.garrison_spearmen or 30) if target_terr else 30,
        "special_troops": 0,
    }

    battle_res = calculate_battle(
        attacker_army=GOLDEN_COMPANY_TROOPS,
        defender_garrison=def_garrison,
        castle_defense=initial_def,
        attacker_champion="Harry Strickland",
    )

    winner = battle_res.get("winner", "attacker")
    def_losses = battle_res.get("defender_losses", {})

    # Qal'a garnizoni yo'qotishlarini qo'llash
    if target_terr:
        target_terr.garrison_infantry = max(0, (target_terr.garrison_infantry or 0) - def_losses.get("infantry", 0))
        target_terr.garrison_archers = max(0, (target_terr.garrison_archers or 0) - def_losses.get("archers", 0))
        target_terr.garrison_cavalry = max(0, (target_terr.garrison_cavalry or 0) - def_losses.get("cavalry", 0))
        target_terr.garrison_spearmen = max(0, (target_terr.garrison_spearmen or 0) - def_losses.get("spearmen", 0))
        target_terr.defense = max(100, (target_terr.defense or 500) - 350)

    total_debt = int(bank.loan_gold * (1.0 + (bank.loan_interest_rate or 0.10)))
    seized_gold = 0

    if winner == "attacker":
        # Temir Bank o'yinchining hamyonidan qarzni undiradi
        avail_gold = user.gold or 0
        seized_gold = min(avail_gold, total_debt)
        user.gold -= seized_gold

        rem_debt = total_debt - seized_gold
        if rem_debt <= 0:
            bank.loan_gold = 0
            bank.loan_due_at = None
            bank.is_defaulted = False
        else:
            bank.loan_gold = rem_debt

        user.prestige = max(0, (user.prestige or 0) - 20)
        result_desc = (
            f"❌ **QAL'A MUDOFAASI YORIB O'TILDI!**\n"
            f"Oltin Gala qal'a darvozalarini buzib kirdi, garnizonga og'ir talofat yetkazildi va istehkom mudofaasi zaiflashdi (-350 🛡️).\n"
            f"💰 **Temir Bank musodara qilgan oltin:** **-{seized_gold:,} 🪙**\n"
            f"Qolgan qarz: **{bank.loan_gold:,} 🪙**"
        )
    else:
        result_desc = (
            f"🛡️ **MARDONAVOR MUDOFAA!**\n"
            f"Qal'a garnizoni va armiyangiz Oltin Galaning 50,000 ballik shiddatli hujumini qaytarishga erishdi!\n"
            f"Biroq Temir Bank o'z haqidan kechmaydi. Qarz hali ham to'lanishi shart: **{total_debt:,} 🪙**!"
        )

    bank.last_golden_company_raid_at = now
    bank.is_defaulted = True
    await session.commit()

    raid_report = (
        f"🏛️ **BRAAVOS TEMIR BANKI: 'OLTIN GALA' QASRINGIZGA BOSTIRIB KIRDI!**\n\n"
        f"_«Temir Bank o'z haqini har doim oladi!»_\n\n"
        f"Siz olgan **{total_debt:,}🪙** qarz muddati o'tib ketgani sababli, bank sizning **{c_name}** qal'angizga qarshi **50,000 ballik «Golden Company» (Oltin Gala)** yollanma armiyasini jo'natdi!\n\n"
        f"⚔️ **JANG NATIJASI:**\n"
        f"{result_desc}\n\n"
        f"💀 **Yo'qotilgan garnizon:**\n"
        f"• Piyoda: -{def_losses.get('infantry', 0):,}\n"
        f"• Kamonchi: -{def_losses.get('archers', 0):,}\n"
        f"• Otliq: -{def_losses.get('cavalry', 0):,}\n"
        f"• Nayzachi: -{def_losses.get('spearmen', 0):,}\n\n"
        f"⚠️ _Eslatma: Agar qarzni tezda /bank orqali to'lamasangiz, Oltin Gala har 24 soatda yangi bosqin uyushtiradi!_"
    )

    if bot_app and user.telegram_id:
        try:
            await bot_app.bot.send_message(
                chat_id=user.telegram_id,
                text=raid_report,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning(f"Qarzdor {user.telegram_id} ga Oltin Gala xabarini yuborishda xatolik: {e}")

    return True, raid_report


async def check_and_trigger_all_golden_company_raids(session: AsyncSession, bot_app=None) -> int:
    """Muddati o'tib ketgan barcha qarzdorlarga 50,000 ballik Oltin Gala hujumlarini o'tkazish"""
    now = datetime.utcnow()
    res = await session.execute(
        select(models.IronBank)
        .where(
            models.IronBank.loan_gold > 0,
            models.IronBank.loan_due_at.isnot(None),
            models.IronBank.loan_due_at <= now,
        )
    )
    overdue_banks = res.scalars().all()
    raided_count = 0
    for b in overdue_banks:
        if b.last_golden_company_raid_at:
            elapsed = (now - b.last_golden_company_raid_at).total_seconds()
            if elapsed < 86400:
                continue
        try:
            ok, _ = await execute_golden_company_debt_raid(session, b, bot_app=bot_app)
            if ok:
                raided_count += 1
        except Exception as e:
            logger.error(f"Golden Company raid xatosi (Bank ID {b.id}): {e}")

    return raided_count


# ============================================================
# GUILD SYSTEM CRUD (STAGE 2)
# ============================================================

GUILD_CREATION_GOLD_COST = 25000
GUILD_CREATION_MIN_LEVEL = 10
GUILD_JOIN_MIN_LEVEL = 5
GUILD_REJOIN_COOLDOWN_HOURS = 24

ROLE_HIERARCHY = {
    "master": 4,
    "deputy": 3,
    "officer": 2,
    "member": 1,
}

ROLE_LABELS = {
    "master": "👑 Yetakchi (Guild Master)",
    "deputy": "⚔️ O'rinbosar (Deputy)",
    "officer": "🎖️ Ofitser (Officer)",
    "member": "🛡️ Birodar (Member)",
}


async def check_guild_cooldown(
    session: AsyncSession,
    user_internal_id: int
) -> Tuple[bool, Optional[datetime], int]:
    """O'yinchining gildiyaga qo'shilish cooldownini tekshirish"""
    now = datetime.utcnow()
    res = await session.execute(
        select(models.GuildCooldown)
        .where(
            models.GuildCooldown.user_id == user_internal_id,
            models.GuildCooldown.cooldown_type == "leave_rejoin",
            models.GuildCooldown.expires_at > now,
        )
        .order_by(models.GuildCooldown.expires_at.desc())
    )
    cd = res.scalars().first()
    if cd:
        rem_sec = int((cd.expires_at - now).total_seconds())
        return True, cd.expires_at, rem_sec
    return False, None, 0


async def get_user_guild_membership(
    session: AsyncSession,
    identifier: int
) -> Tuple[Optional[models.Guild], Optional[models.GuildMember]]:
    """Foydalanuvchining gildiyasi va a'zolik ma'lumotlarini olish (telegram_id yoki user.id qabul qiladi)"""
    user = await get_user_any(session, identifier)
    if not user:
        return None, None

    stmt = (
        select(models.GuildMember)
        .options(
            selectinload(models.GuildMember.guild).selectinload(models.Guild.members).selectinload(models.GuildMember.user),
            selectinload(models.GuildMember.guild).selectinload(models.Guild.leader),
            selectinload(models.GuildMember.user)
        )
        .where(models.GuildMember.user_id == user.id)
    )
    res = await session.execute(stmt)
    member = res.scalars().first()
    if not member or not member.guild or not member.guild.is_active:
        return None, None
    return member.guild, member


async def get_guild_by_id(
    session: AsyncSession,
    guild_id: int
) -> Optional[models.Guild]:
    """Gildiyani to'liq a'zolari va yetakchisi bilan olish"""
    stmt = (
        select(models.Guild)
        .options(
            selectinload(models.Guild.members).selectinload(models.GuildMember.user),
            selectinload(models.Guild.leader),
            selectinload(models.Guild.applications).selectinload(models.GuildApplication.user)
        )
        .where(models.Guild.id == guild_id, models.Guild.is_active == True)
    )
    res = await session.execute(stmt)
    return res.scalars().first()


async def get_active_guilds(
    session: AsyncSession,
    limit: int = 10,
    offset: int = 0,
    search: Optional[str] = None
) -> Tuple[List[models.Guild], int]:
    """Faol gildiyalar ro'yxatini va umumiy sonini olish"""
    base_filter = [models.Guild.is_active == True]
    if search:
        s = f"%{search.strip()}%"
        base_filter.append(or_(models.Guild.name.ilike(s), models.Guild.tag.ilike(s)))

    # Jami soni
    cnt_stmt = select(func.count(models.Guild.id)).where(*base_filter)
    total_cnt = (await session.execute(cnt_stmt)).scalar() or 0

    # Ro'yxat
    stmt = (
        select(models.Guild)
        .options(
            selectinload(models.Guild.members),
            selectinload(models.Guild.leader)
        )
        .where(*base_filter)
        .order_by(models.Guild.level.desc(), models.Guild.prestige.desc(), models.Guild.id.asc())
        .limit(limit)
        .offset(offset)
    )
    res = await session.execute(stmt)
    guilds = list(res.scalars().all())
    return guilds, total_cnt


async def create_guild(
    session: AsyncSession,
    telegram_id: int,
    name: str,
    tag: str,
    description: str = "",
    banner: str = "🛡️",
    recruiting_type: str = "open"
) -> Tuple[bool, str, Optional[models.Guild]]:
    """Yangi gildiya yaratish (Atomik tranzaksiya, balans va daraja tekshiruvi bilan)"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi.", None

    # 1. Daraja tekshiruvi
    if (user.level or 1) < GUILD_CREATION_MIN_LEVEL:
        return False, f"❌ Gildiya yaratish uchun kamida {GUILD_CREATION_MIN_LEVEL}-daraja (Oliy Qo'mondon) bo'lishingiz kerak! Sizning darajangiz: {user.level or 1}", None

    # 2. Oltin tekshiruvi
    if (user.gold or 0) < GUILD_CREATION_GOLD_COST:
        return False, f"❌ Gildiya yaratish uchun {GUILD_CREATION_GOLD_COST:,}🪙 oltin talab etiladi! Sizda: {user.gold:,}🪙", None

    # 3. Cooldown tekshiruvi
    has_cd, exp_at, rem_sec = await check_guild_cooldown(session, user.id)
    if has_cd:
        hrs = rem_sec // 3600
        mins = (rem_sec % 3600) // 60
        return False, f"⏳ Siz yaqinda gildiyani tark etgansiz! Yangi gildiya ochish uchun {hrs} soat {mins} daqiqa kuting.", None

    # 4. Mavjud a'zolik tekshiruvi
    curr_guild, _ = await get_user_guild_membership(session, user.id)
    if curr_guild:
        return False, f"❌ Siz allaqachon '{curr_guild.name}' {curr_guild.tag} gildiyasining a'zosisiz! Avval undan chiqishingiz kerak.", None

    # 5. Nom va Tegni tozalash va tekshirish
    clean_name = name.strip()
    if len(clean_name) < 3 or len(clean_name) > 32:
        return False, "❌ Gildiya nomi 3 tadan 32 tagacha belgidan iborat bo'lishi kerak!", None

    raw_tag = tag.strip().replace("[", "").replace("]", "").upper()
    if len(raw_tag) < 2 or len(raw_tag) > 6 or not raw_tag.isalnum():
        return False, "❌ Gildiya tegi 2 tadan 6 tagacha harf yoki sondan iborat bo'lishi kerak (masalan: WOLF, TITAN)!", None
    formatted_tag = f"[{raw_tag}]"

    # 6. Unikallik tekshiruvi (case-insensitive)
    existing_stmt = select(models.Guild).where(
        or_(
            func.lower(models.Guild.name) == clean_name.lower(),
            func.lower(models.Guild.tag) == formatted_tag.lower()
        ),
        models.Guild.is_active == True
    )
    existing = (await session.execute(existing_stmt)).scalars().first()
    if existing:
        return False, f"❌ '{clean_name}' nomi yoki '{formatted_tag}' tegi bilan boshqa gildiya allaqachon mavjud!", None

    # 7. Tranzaksiya: Oltinni yechish
    user.gold -= GUILD_CREATION_GOLD_COST
    tx = models.Transaction(
        user_id=user.id,
        action_type="guild_create",
        amount_gold=-GUILD_CREATION_GOLD_COST,
        details=f"Gildiya yaratildi: {clean_name} {formatted_tag}",
        created_at=datetime.utcnow()
    )
    session.add(tx)

    # 8. Gildiya va yetakchi yozuvini yaratish
    clean_banner = banner.strip() if banner else "🛡️"
    clean_desc = description.strip()[:250] if description else "Vesterosning shonli birodarligi."
    clean_rec = recruiting_type if recruiting_type in ["open", "apply", "closed"] else "open"

    guild = models.Guild(
        name=clean_name,
        tag=formatted_tag,
        description=clean_desc,
        banner=clean_banner,
        leader_id=user.id,
        level=1,
        xp=0,
        prestige=10,
        max_members=15,
        recruiting_type=clean_rec,
        is_active=True,
        created_at=datetime.utcnow()
    )
    session.add(guild)
    await session.flush()

    member = models.GuildMember(
        guild_id=guild.id,
        user_id=user.id,
        role="master",
        joined_at=datetime.utcnow()
    )
    session.add(member)

    log = models.GuildLog(
        guild_id=guild.id,
        user_id=user.id,
        action="create",
        details=f"Gildiya tashkil etildi. Asoschi va Yetakchi: {user.full_name}",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    logger.info(f"🏰 Yangi gildiya yaratildi: {guild.name} {guild.tag} (Leader ID {user.id})")
    return True, f"🎉 Tabriklaymiz! '{guild.name}' {guild.tag} gildiyasi muvaffaqiyatli tashkil etildi!", guild


async def join_or_apply_guild(
    session: AsyncSession,
    telegram_id: int,
    guild_id: int
) -> Tuple[bool, str]:
    """Gildiyaga qo'shilish yoki ariza yuborish (Rejoin cooldown va daraja tekshiruvi bilan)"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    # 1. Daraja tekshiruvi
    if (user.level or 1) < GUILD_JOIN_MIN_LEVEL:
        return False, f"❌ Gildiyaga a'zo bo'lish uchun kamida {GUILD_JOIN_MIN_LEVEL}-daraja bo'lishingiz kerak!"

    # 2. Cooldown tekshiruvi
    has_cd, exp_at, rem_sec = await check_guild_cooldown(session, user.id)
    if has_cd:
        hrs = rem_sec // 3600
        mins = (rem_sec % 3600) // 60
        return False, f"⏳ Siz yaqinda gildiyani tark etgansiz! Yangi gildiyaga kirish uchun {hrs} soat {mins} daqiqa kuting."

    # 3. Hozirda gildiyada emasligini tekshirish
    curr_guild, _ = await get_user_guild_membership(session, user.id)
    if curr_guild:
        return False, f"❌ Siz allaqachon '{curr_guild.name}' gildiyasi a'zosisiz!"

    # 4. Gildiyani olish
    guild = await get_guild_by_id(session, guild_id)
    if not guild or not guild.is_active:
        return False, "❌ Ushbu gildiya topilmadi yoki faoliyati to'xtatilgan."

    # 5. Sig'im tekshiruvi
    active_members_cnt = len(guild.members or [])
    if active_members_cnt >= guild.max_members:
        return False, f"❌ Ushbu gildiya to'lgan ({active_members_cnt}/{guild.max_members} a'zo)!"

    # 6. Qabul qilish rejimiga qarab harakat
    if guild.recruiting_type == "closed":
        return False, "❌ Ushbu gildiyaga a'zolar qabuli yopilgan."

    if guild.recruiting_type == "apply":
        # Ariza mavjudligini tekshirish
        app_stmt = select(models.GuildApplication).where(
            models.GuildApplication.guild_id == guild.id,
            models.GuildApplication.user_id == user.id,
            models.GuildApplication.status == "pending"
        )
        existing_app = (await session.execute(app_stmt)).scalars().first()
        if existing_app:
            return False, "⚠️ Siz allaqachon ushbu gildiyaga ariza yuborgansiz. Yetakchilar javobini kuting."

        new_app = models.GuildApplication(
            guild_id=guild.id,
            user_id=user.id,
            status="pending",
            created_at=datetime.utcnow()
        )
        session.add(new_app)
        log = models.GuildLog(
            guild_id=guild.id,
            user_id=user.id,
            action="apply",
            details=f"{user.full_name} a'zolikka ariza yubordi.",
            created_at=datetime.utcnow()
        )
        session.add(log)
        await session.commit()
        return True, f"📨 Arizangiz '{guild.name}' {guild.tag} yetakchilariga yuborildi! Arizangiz ma'qullangach, sizga xabar beriladi."

    # recruiting_type == "open" -> Darhol qo'shilish
    new_member = models.GuildMember(
        guild_id=guild.id,
        user_id=user.id,
        role="member",
        joined_at=datetime.utcnow()
    )
    session.add(new_member)
    log = models.GuildLog(
        guild_id=guild.id,
        user_id=user.id,
        action="join",
        details=f"{user.full_name} birodarlikka qo'shildi.",
        created_at=datetime.utcnow()
    )
    session.add(log)
    await session.commit()
    return True, f"🎉 Tabriklaymiz! Siz '{guild.name}' {guild.tag} gildiyasining mard a'zosi bo'ldingiz!"


async def leave_guild(
    session: AsyncSession,
    telegram_id: int
) -> Tuple[bool, str]:
    """Gildiyani tark etish (Yetakchi uchun cheklov va 24 soatlik cooldown)"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    curr_guild, member = await get_user_guild_membership(session, user.id)
    if not curr_guild or not member:
        return False, "❌ Siz hech qaysi gildiya a'zosi emassiz."

    if member.role == "master":
        return False, "❌ Siz Gildiya Yetakchisisiz! Gildiyadan chiqish uchun avval yetakchilikni boshqa a'zoga topshiring yoki gildiyani tarqatib yuboring."

    guild_id = curr_guild.id
    guild_name = curr_guild.name

    # A'zolikni o'chirish
    await session.delete(member)

    # 24 soatlik cooldown o'rnatish
    cooldown = models.GuildCooldown(
        user_id=user.id,
        cooldown_type="leave_rejoin",
        expires_at=datetime.utcnow() + timedelta(hours=GUILD_REJOIN_COOLDOWN_HOURS),
        created_at=datetime.utcnow()
    )
    session.add(cooldown)

    log = models.GuildLog(
        guild_id=guild_id,
        user_id=user.id,
        action="leave",
        details=f"{user.full_name} birodarlikni tark etdi.",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    return True, f"🚪 Siz '{guild_name}' gildiyasini tark etdingiz. Anti-hopping qoidasiga ko'ra 24 soat davomida yangi gildiyaga kira olmaysiz."


async def kick_guild_member(
    session: AsyncSession,
    actor_tg_id: int,
    target_member_id: int
) -> Tuple[bool, str]:
    """Gildiya a'zosini haydash (Ierarxiya tekshiruvi va 24 soat cooldown bilan)"""
    actor = await get_user_by_telegram_id(session, actor_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem:
        return False, "❌ Siz hech qaysi gildiyada emassiz."

    target_mem = await session.get(models.GuildMember, target_member_id)
    if not target_mem or target_mem.guild_id != actor_guild.id:
        return False, "❌ Ushbu a'zo sizning gildiyangizda topilmadi."

    target_user = await session.get(models.User, target_mem.user_id)
    target_name = target_user.full_name if target_user else "A'zo"

    # Ierarxiya tekshiruvi: Actor roli target roliga nisbatan yuqori bo'lishi shart!
    actor_level = ROLE_HIERARCHY.get(actor_mem.role, 0)
    target_level = ROLE_HIERARCHY.get(target_mem.role, 0)

    if actor_level <= 1:
        return False, "❌ Sizda a'zolarni haydash huquqi yo'q!"

    if actor_level <= target_level:
        return False, f"❌ Siz o'zingiz bilan teng yoki yuqori lavozimdagi a'zoni ({target_mem.role}) hayday olmaysiz!"

    # Haydash
    await session.delete(target_mem)

    # Nishonga 24 soatlik cooldown
    cd = models.GuildCooldown(
        user_id=target_mem.user_id,
        cooldown_type="leave_rejoin",
        expires_at=datetime.utcnow() + timedelta(hours=GUILD_REJOIN_COOLDOWN_HOURS),
        created_at=datetime.utcnow()
    )
    session.add(cd)

    log = models.GuildLog(
        guild_id=actor_guild.id,
        user_id=actor.id,
        action="kick",
        details=f"{actor.full_name} ({actor_mem.role}) tomonidan {target_name} haydaldi.",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    return True, f"👢 {target_name} gildiyadan muvaffaqiyatli chetlashtirildi."


async def set_guild_member_role(
    session: AsyncSession,
    actor_tg_id: int,
    target_member_id: int,
    new_role: str
) -> Tuple[bool, str]:
    """A'zo lavozimini o'zgartirish (Master va Deputy ruxsatlari)"""
    actor = await get_user_by_telegram_id(session, actor_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem:
        return False, "❌ Siz hech qaysi gildiyada emassiz."

    if new_role not in ["deputy", "officer", "member"]:
        return False, "❌ Noto'g'ri lavozim tanlandi."

    target_mem = await session.get(models.GuildMember, target_member_id)
    if not target_mem or target_mem.guild_id != actor_guild.id:
        return False, "❌ Ushbu a'zo topilmadi."

    target_user = await session.get(models.User, target_mem.user_id)
    target_name = target_user.full_name if target_user else "A'zo"

    # Faqat Yetakchi lavozimlarni erkin o'zgartira oladi
    # O'rinbosar faqat oddiy a'zoni Ofitser qila oladi
    if actor_mem.role != "master":
        if not (actor_mem.role == "deputy" and new_role == "officer" and target_mem.role == "member"):
            return False, "❌ Bu lavozimni tayinlash huquqi faqat Yetakchiga berilgan!"

    if target_mem.role == "master":
        return False, "❌ Yetakchi lavozimini bu yerdan o'zgartirib bo'lmaydi. 'Yetakchilikni topshirish' menyusidan foydalaning."

    old_role_label = ROLE_LABELS.get(target_mem.role, target_mem.role)
    new_role_label = ROLE_LABELS.get(new_role, new_role)
    target_mem.role = new_role

    log = models.GuildLog(
        guild_id=actor_guild.id,
        user_id=actor.id,
        action="promote" if ROLE_HIERARCHY[new_role] > ROLE_HIERARCHY.get(target_mem.role, 1) else "demote",
        details=f"{actor.full_name} tomonidan {target_name} lavozimi o'zgartirildi: {old_role_label} -> {new_role_label}",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    return True, f"🎖️ {target_name} lavozimi muvaffaqiyatli '{new_role_label}'ga o'zgartirildi!"


async def transfer_guild_leadership(
    session: AsyncSession,
    master_tg_id: int,
    new_leader_member_id: int
) -> Tuple[bool, str]:
    """Gildiya yetakchiligini topshirish (Faqat Yetakchi uchun)"""
    actor = await get_user_by_telegram_id(session, master_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem or actor_mem.role != "master":
        return False, "❌ Faqat Gildiya Yetakchisi yetakchilikni boshqa shaxsga topshira oladi!"

    target_mem = await session.get(models.GuildMember, new_leader_member_id)
    if not target_mem or target_mem.guild_id != actor_guild.id:
        return False, "❌ Belgilangan a'zo ushbu gildiyada topilmadi."

    if target_mem.id == actor_mem.id:
        return False, "❌ Siz allaqachon yetakchisiz."

    target_user = await session.get(models.User, target_mem.user_id)
    target_name = target_user.full_name if target_user else "Yangi Yetakchi"

    # Rollarni almashtirish
    target_mem.role = "master"
    actor_mem.role = "deputy"
    actor_guild.leader_id = target_mem.user_id

    log = models.GuildLog(
        guild_id=actor_guild.id,
        user_id=actor.id,
        action="transfer_master",
        details=f"Yetakchilik {actor.full_name} tomonidan {target_name}ga topshirildi.",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    return True, f"👑 Gildiya boshqaruv jilovi {target_name}ga tantanali ravishda topshirildi! Siz O'rinbosar lavozimiga o'tdingiz."


async def disband_guild(
    session: AsyncSession,
    master_tg_id: int,
    guild_id: int
) -> Tuple[bool, str]:
    """Gildiyani tarqatib yuborish (Faqat Yetakchi uchun)"""
    actor = await get_user_by_telegram_id(session, master_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem or actor_mem.role != "master" or actor_guild.id != guild_id:
        return False, "❌ Faqat ushbu gildiyaning Yetakchisi uni tarqatib yubora oladi!"

    guild_name = actor_guild.name

    # Barcha arizalarni bekor qilish
    apps_stmt = select(models.GuildApplication).where(models.GuildApplication.guild_id == guild_id)
    apps = (await session.execute(apps_stmt)).scalars().all()
    for a in apps:
        await session.delete(a)

    # Barcha a'zolarni tozalash
    mems_stmt = select(models.GuildMember).where(models.GuildMember.guild_id == guild_id)
    mems = (await session.execute(mems_stmt)).scalars().all()
    for m in mems:
        await session.delete(m)

    # Gildiyani nofaol qilish
    actor_guild.is_active = False

    log = models.GuildLog(
        guild_id=guild_id,
        user_id=actor.id,
        action="disband",
        details=f"Gildiya Yetakchi {actor.full_name} tomonidan tarqatib yuborildi.",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    logger.info(f"💥 Gildiya tarqatildi: {guild_name} (ID {guild_id})")
    return True, f"💥 '{guild_name}' gildiyasi butunlay tarqatib yuborildi."


async def handle_guild_application(
    session: AsyncSession,
    actor_tg_id: int,
    app_id: int,
    action: str
) -> Tuple[bool, str]:
    """Gildiya arizasini ko'rib chiqish: 'accept' yoki 'reject' (Officer, Deputy, Master uchun)"""
    actor = await get_user_by_telegram_id(session, actor_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem or actor_mem.role not in ["master", "deputy", "officer"]:
        return False, "❌ Sizda arizalarni ko'rib chiqish huquqi yo'q!"

    app = await session.get(models.GuildApplication, app_id)
    if not app or app.guild_id != actor_guild.id:
        return False, "❌ Ushbu ariza topilmadi."

    if app.status != "pending":
        return False, f"⚠️ Ushbu ariza allaqachon ko'rib chiqilgan ({app.status})."

    applicant = await session.get(models.User, app.user_id)
    app_name = applicant.full_name if applicant else "Nomzod"

    if action == "reject":
        app.status = "rejected"
        log = models.GuildLog(
            guild_id=actor_guild.id,
            user_id=actor.id,
            action="reject_app",
            details=f"{app_name} arizasi {actor.full_name} tomonidan rad etildi.",
            created_at=datetime.utcnow()
        )
        session.add(log)
        await session.commit()
        return True, f"🚫 {app_name} arizasi rad etildi."

    if action == "accept":
        # 1. Nomzod boshqa gildiyaga kirib ulgurmaganligini tekshirish
        other_guild, _ = await get_user_guild_membership(session, app.user_id)
        if other_guild:
            app.status = "cancelled"
            await session.commit()
            return False, f"⚠️ {app_name} allaqachon boshqa '{other_guild.name}' gildiyasiga a'zo bo'lib ulgurgan."

        # 2. Sig'imni tekshirish
        cur_mems_cnt = len(actor_guild.members or [])
        if cur_mems_cnt >= actor_guild.max_members:
            return False, f"❌ Gildiya a'zolari soni maksimal sig'imga yetgan ({cur_mems_cnt}/{actor_guild.max_members})!"

        # 3. Qabul qilish
        new_mem = models.GuildMember(
            guild_id=actor_guild.id,
            user_id=app.user_id,
            role="member",
            joined_at=datetime.utcnow()
        )
        session.add(new_mem)
        app.status = "accepted"

        log = models.GuildLog(
            guild_id=actor_guild.id,
            user_id=actor.id,
            action="accept_app",
            details=f"{app_name} arizasi {actor.full_name} tomonidan qabul qilindi.",
            created_at=datetime.utcnow()
        )
        session.add(log)
        await session.commit()
        return True, f"🎉 {app_name} arizasi muvaffaqiyatli qabul qilindi va gildiyaga a'zo bo'ldi!"

    return False, "❌ Noma'lum amal."


async def update_guild_settings(
    session: AsyncSession,
    actor_tg_id: int,
    guild_id: int,
    description: Optional[str] = None,
    banner: Optional[str] = None,
    recruiting_type: Optional[str] = None
) -> Tuple[bool, str]:
    """Gildiya sozlamalarini yangilash (Master va Deputy uchun)"""
    actor = await get_user_by_telegram_id(session, actor_tg_id)
    if not actor:
        return False, "❌ Foydalanuvchi topilmadi."

    actor_guild, actor_mem = await get_user_guild_membership(session, actor.id)
    if not actor_guild or not actor_mem or actor_mem.role not in ["master", "deputy"] or actor_guild.id != guild_id:
        return False, "❌ Sozlamalarni faqat Yetakchi va O'rinbosar o'zgartira oladi!"

    if description is not None:
        actor_guild.description = description.strip()[:250]
    if banner is not None:
        actor_guild.banner = banner.strip()
    if recruiting_type is not None and recruiting_type in ["open", "apply", "closed"]:
        actor_guild.recruiting_type = recruiting_type

    log = models.GuildLog(
        guild_id=actor_guild.id,
        user_id=actor.id,
        action="settings_update",
        details=f"{actor.full_name} sozlamalarni yangiladi.",
        created_at=datetime.utcnow()
    )
    session.add(log)

    await session.commit()
    return True, "⚙️ Gildiya sozlamalari muvaffaqiyatli saqlandi!"


async def get_user_pending_applications(
    session: AsyncSession,
    telegram_id: int
) -> List[models.GuildApplication]:
    """Foydalanuvchining ko'rib chiqilayotgan barcha arizalarini olish"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return []

    stmt = (
        select(models.GuildApplication)
        .options(selectinload(models.GuildApplication.guild))
        .where(
            models.GuildApplication.user_id == user.id,
            models.GuildApplication.status == "pending"
        )
        .order_by(models.GuildApplication.created_at.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def cancel_guild_application(
    session: AsyncSession,
    telegram_id: int,
    app_id: int
) -> Tuple[bool, str]:
    """Foydalanuvchi tomonidan yuborilgan arizani bekor qilish"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    app = await session.get(models.GuildApplication, app_id)
    if not app or app.user_id != user.id:
        return False, "❌ Ariza topilmadi."

    if app.status != "pending":
        return False, "❌ Faqat kutilayotgan arizani bekor qilish mumkin."

    app.status = "cancelled"
    await session.commit()
    return True, "🗑️ Arizangiz bekor qilindi."


# ============================================================
# GUILD QUESTS & RANKINGS CRUD (STAGE 3)
# ============================================================

GUILD_QUESTS_CONFIG = {
    "quiz": {
        "code": "quiz",
        "title": "📚 Maester Saboqlari (Viktorina)",
        "desc": "Gildiya a'zolari Tsitadel viktorinasi yoki Kengash savollariga javob berishi kerak.",
        "target_count": 12,
        "individual_cap": 4,
        "reward_guild_xp": 350,
        "reward_guild_prestige": 15,
        "reward_gold": 250,
        "reward_iron": 50,
        "reward_food": 0,
        "reward_user_xp": 60,
        "reward_user_prestige": 5,
    },
    "duel": {
        "code": "duel",
        "title": "⚔️ Arena Qahramonlari (Duellar)",
        "desc": "Gildiya a'zolari gladiatorlar maydonida 1v1 duellarda ishtirok etishi kerak.",
        "target_count": 8,
        "individual_cap": 3,
        "reward_guild_xp": 400,
        "reward_guild_prestige": 20,
        "reward_gold": 300,
        "reward_iron": 0,
        "reward_food": 100,
        "reward_user_xp": 75,
        "reward_user_prestige": 8,
    },
    "recruit": {
        "code": "recruit",
        "title": "🛡️ Temir Intizom (Askar Yollash)",
        "desc": "Gildiya a'zolari garnizon va armiyalarga yangi askarlar safarbar qilishi kerak.",
        "target_count": 50,
        "individual_cap": 20,
        "reward_guild_xp": 450,
        "reward_guild_prestige": 25,
        "reward_gold": 350,
        "reward_iron": 80,
        "reward_food": 0,
        "reward_user_xp": 90,
        "reward_user_prestige": 10,
    },
    "caravan": {
        "code": "caravan",
        "title": "🐪 Erkin Shaharlar Savdosi (Karvonlar)",
        "desc": "Gildiya a'zolari savdo karvonlarini manziliga xavfsiz jo'natishi kerak.",
        "target_count": 4,
        "individual_cap": 2,
        "reward_guild_xp": 300,
        "reward_guild_prestige": 15,
        "reward_gold": 250,
        "reward_iron": 40,
        "reward_food": 120,
        "reward_user_xp": 60,
        "reward_user_prestige": 5,
    },
}

GUILD_LEVEL_THRESHOLDS = {
    1: {"xp": 0, "max_members": 15, "title": "🌱 Yangi Birodarlik"},
    2: {"xp": 1500, "max_members": 18, "title": "⚔️ Qasamyodli Ritsarlar"},
    3: {"xp": 4000, "max_members": 21, "title": "🛡️ Po'lat Qalqonlar"},
    4: {"xp": 8000, "max_members": 25, "title": "🎖️ Buyuk Orden"},
    5: {"xp": 15000, "max_members": 30, "title": "👑 Afsonaviy Birodarlik (MAX)"},
}


async def get_or_create_daily_guild_quests(
    session: AsyncSession,
    guild_id: int,
    date_str: Optional[str] = None
) -> List[models.GuildQuest]:
    """Gildiyaning bugungi kunlik vazifalarini olish yoki yaratish"""
    if date_str is None:
        date_str = get_game_today_str()

    stmt = (
        select(models.GuildQuest)
        .options(selectinload(models.GuildQuest.progress))
        .where(
            models.GuildQuest.guild_id == guild_id,
            models.GuildQuest.reset_date == date_str
        )
        .order_by(models.GuildQuest.id.asc())
    )
    existing_quests = list((await session.execute(stmt)).scalars().all())

    existing_codes = {q.quest_code: q for q in existing_quests}
    created_any = False

    for q_code, q_info in GUILD_QUESTS_CONFIG.items():
        if q_code not in existing_codes:
            new_q = models.GuildQuest(
                guild_id=guild_id,
                quest_code=q_code,
                title=q_info["title"],
                target_count=q_info["target_count"],
                current_count=0,
                reward_xp=q_info["reward_guild_xp"],
                reward_prestige=q_info["reward_guild_prestige"],
                is_completed=False,
                reset_date=date_str,
                created_at=datetime.utcnow()
            )
            session.add(new_q)
            existing_quests.append(new_q)
            created_any = True

    if created_any:
        await session.commit()
        # Qayta yuklash
        res = await session.execute(stmt)
        existing_quests = list(res.scalars().all())

    return existing_quests


async def record_guild_quest_activity(
    session: AsyncSession,
    user_internal_id: int,
    activity_type: str,
    count: int = 1
) -> Tuple[bool, str]:
    """O'yinchi faolligini gildiya kunlik kvestiga qo'shish (Individual cap va server-side verification bilan)"""
    if count <= 0:
        return False, "Noto'g'ri son."

    # 1. Foydalanuvchining gildiyasi borligini tekshirish
    guild, member = await get_user_guild_membership(session, user_internal_id)
    if not guild or not member:
        return False, "Foydalanuvchi gildiyada emas."

    # 2. Bugungi sanani olish
    today_str = get_game_today_str()
    quests = await get_or_create_daily_guild_quests(session, guild.id, today_str)

    target_quest = None
    for q in quests:
        if q.quest_code == activity_type:
            target_quest = q
            break

    if not target_quest:
        return False, f"Vazifa kodi topilmadi: {activity_type}"

    q_cfg = GUILD_QUESTS_CONFIG.get(activity_type)
    if not q_cfg:
        return False, "Vazifa konfiguratsiyasi topilmadi."

    # 3. Individual progressni olish yoki yaratish
    prog_stmt = select(models.GuildQuestProgress).where(
        models.GuildQuestProgress.quest_id == target_quest.id,
        models.GuildQuestProgress.user_id == user_internal_id
    )
    prog = (await session.execute(prog_stmt)).scalars().first()
    if not prog:
        prog = models.GuildQuestProgress(
            quest_id=target_quest.id,
            user_id=user_internal_id,
            progress_count=0,
            reward_claimed=False,
            updated_at=datetime.utcnow()
        )
        session.add(prog)
        await session.flush()

    # 4. Individual cap tekshiruvi (kunlik bitta o'yinchi limiti)
    cap = q_cfg["individual_cap"]
    available_to_add = cap - prog.progress_count
    if available_to_add <= 0:
        return False, f"Ushbu vazifada bugungi shaxsiy hissa limitingizga yetgansiz ({prog.progress_count}/{cap})."

    actual_add = min(count, available_to_add)
    prog.progress_count += actual_add
    prog.updated_at = datetime.utcnow()

    # 5. Gildiya umumiy kvestini oshirish
    if not target_quest.is_completed:
        target_quest.current_count = min(target_quest.target_count, target_quest.current_count + actual_add)
        if target_quest.current_count >= target_quest.target_count:
            target_quest.is_completed = True
            guild.xp += target_quest.reward_xp
            guild.prestige += target_quest.reward_prestige

            # 6. Gildiya darajasi (Level Up) tekshiruvi
            for lvl in sorted(GUILD_LEVEL_THRESHOLDS.keys(), reverse=True):
                lvl_info = GUILD_LEVEL_THRESHOLDS[lvl]
                if guild.xp >= lvl_info["xp"] and guild.level < lvl:
                    guild.level = lvl
                    guild.max_members = lvl_info["max_members"]
                    log = models.GuildLog(
                        guild_id=guild.id,
                        user_id=user_internal_id,
                        action="level_up",
                        details=f"🎉 Gildiya Level {lvl} ({lvl_info['title']}) darajasiga ko'tarildi! Yangi a'zolar sig'imi: {guild.max_members} ta.",
                        created_at=datetime.utcnow()
                    )
                    session.add(log)
                    break

    # 7. A'zoning shaxsiy statistikasiga yozish
    member.daily_xp_contributed = (member.daily_xp_contributed or 0) + (actual_add * 10)
    member.total_xp_contributed = (member.total_xp_contributed or 0) + (actual_add * 10)

    await session.commit()
    return True, f"✅ Gildiya vazifasiga hissa qo'shildi: +{actual_add}"


async def claim_guild_quest_reward(
    session: AsyncSession,
    telegram_id: int,
    quest_id: int
) -> Tuple[bool, str]:
    """Gildiya vazifasi mukofotini olish (faqat hissa qo'shgan a'zolar uchun, takroriy olib bo'lmaydi)"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return False, "❌ Foydalanuvchi topilmadi."

    guild, member = await get_user_guild_membership(session, user.id)
    if not guild or not member:
        return False, "❌ Siz hech qaysi gildiya a'zosi emassiz."

    quest = await session.get(models.GuildQuest, quest_id)
    if not quest or quest.guild_id != guild.id:
        return False, "❌ Ushbu vazifa sizning gildiyangizga tegishli emas."

    if not quest.is_completed:
        return False, f"⏳ Ushbu vazifa hali to'liq bajarilmagan ({quest.current_count}/{quest.target_count})!"

    prog_stmt = select(models.GuildQuestProgress).where(
        models.GuildQuestProgress.quest_id == quest.id,
        models.GuildQuestProgress.user_id == user.id
    )
    prog = (await session.execute(prog_stmt)).scalars().first()

    if not prog or prog.progress_count <= 0:
        return False, "❌ Siz ushbu vazifaga hissa qo'shmagansiz! Mukofot faqat ishtirok etgan a'zolarga beriladi."

    if prog.reward_claimed:
        return False, "⚠️ Siz ushbu vazifa mukofotini allaqachon olgansiz!"

    # Mukofotni berish
    q_cfg = GUILD_QUESTS_CONFIG.get(quest.quest_code, {})
    r_gold = q_cfg.get("reward_gold", 250)
    r_iron = q_cfg.get("reward_iron", 50)
    r_food = q_cfg.get("reward_food", 0)
    r_xp = q_cfg.get("reward_user_xp", 60)
    r_prestige = q_cfg.get("reward_user_prestige", 5)

    # Faol gildiya buffini tekshirish
    now = datetime.utcnow()
    buff_note = ""
    if guild.active_buff_type == "bounty_boost" and guild.active_buff_expires_at and guild.active_buff_expires_at > now:
        r_xp = int(r_xp * 1.5)
        buff_note = " (+50% Kvest Bonusi)"
    elif guild.active_buff_type == "feast" and guild.active_buff_expires_at and guild.active_buff_expires_at > now:
        r_xp = int(r_xp * 1.1)
        buff_note = " (+10% Ziyofat Bonusi)"

    user.gold += r_gold
    user.iron += r_iron
    user.food += r_food
    user.xp += r_xp
    user.prestige += r_prestige

    prog.reward_claimed = True

    tx = models.Transaction(
        user_id=user.id,
        action_type="guild_quest_reward",
        amount_gold=r_gold,
        amount_iron=r_iron,
        amount_food=r_food,
        details=f"Gildiya vazifasi mukofoti: {quest.title}",
        created_at=datetime.utcnow()
    )
    session.add(tx)

    await session.commit()
    res_parts = [f"+{r_gold:,}🪙 Oltin"]
    if r_iron > 0:
        res_parts.append(f"+{r_iron:,}⛓️ Temir")
    if r_food > 0:
        res_parts.append(f"+{r_food:,}🌾 G'alla")
    res_parts.append(f"+{r_xp} XP{buff_note}")
    res_parts.append(f"+{r_prestige} Prestige")

    return True, f"🎉 Tabriklaymiz! Vazifa mukofoti berildi: {', '.join(res_parts)}!"


async def get_guild_quests_data(
    session: AsyncSession,
    guild_id: int,
    user_internal_id: int
) -> dict:
    """Gildiyaning barcha kvestlari va foydalanuvchining hissasini olish"""
    guild = await session.get(models.Guild, guild_id)
    today_str = get_game_today_str()
    quests = await get_or_create_daily_guild_quests(session, guild_id, today_str)

    res_quests = []
    for q in quests:
        q_cfg = GUILD_QUESTS_CONFIG.get(q.quest_code, {})
        cap = q_cfg.get("individual_cap", 5)

        # Foydalanuvchi hissasi
        prog_stmt = select(models.GuildQuestProgress).where(
            models.GuildQuestProgress.quest_id == q.id,
            models.GuildQuestProgress.user_id == user_internal_id
        )
        prog = (await session.execute(prog_stmt)).scalars().first()

        user_cnt = prog.progress_count if prog else 0
        is_claimed = prog.reward_claimed if prog else False
        can_claim = bool(q.is_completed and user_cnt > 0 and not is_claimed)

        res_quests.append({
            "id": q.id,
            "code": q.quest_code,
            "title": q.title,
            "desc": q_cfg.get("desc", ""),
            "target": q.target_count,
            "current": q.current_count,
            "is_completed": q.is_completed,
            "user_progress": user_cnt,
            "individual_cap": cap,
            "reward_claimed": is_claimed,
            "can_claim": can_claim,
            "rewards": {
                "gold": q_cfg.get("reward_gold", 250),
                "iron": q_cfg.get("reward_iron", 50),
                "food": q_cfg.get("reward_food", 0),
                "xp": q_cfg.get("reward_user_xp", 60),
                "prestige": q_cfg.get("reward_user_prestige", 5),
            }
        })

    # Gildiya darajasi ma'lumotlari
    cur_lvl = guild.level or 1
    cur_xp = guild.xp or 0
    next_lvl = min(5, cur_lvl + 1)
    next_xp = GUILD_LEVEL_THRESHOLDS[next_lvl]["xp"] if next_lvl > cur_lvl else cur_xp
    lvl_title = GUILD_LEVEL_THRESHOLDS.get(cur_lvl, {}).get("title", "Birodarlik")

    return {
        "guild": guild,
        "today_str": today_str,
        "quests": res_quests,
        "level": cur_lvl,
        "xp": cur_xp,
        "next_level_xp": next_xp,
        "title": lvl_title,
    }


async def get_guild_rankings(
    session: AsyncSession,
    limit: int = 10,
    offset: int = 0
) -> Tuple[List[dict], int]:
    """Mustaqil Gildiyalar Reytingi (Faollik, Nufuz va Daraja asosida, donorlik yoki shaxsiy boyliksiz)"""
    cnt_stmt = select(func.count(models.Guild.id)).where(models.Guild.is_active == True)
    total_cnt = (await session.execute(cnt_stmt)).scalar() or 0

    stmt = (
        select(models.Guild)
        .options(
            selectinload(models.Guild.members),
            selectinload(models.Guild.leader)
        )
        .where(models.Guild.is_active == True)
        .order_by(
            models.Guild.level.desc(),
            models.Guild.prestige.desc(),
            models.Guild.xp.desc(),
            models.Guild.created_at.asc()
        )
        .limit(limit)
        .offset(offset)
    )
    guilds = list((await session.execute(stmt)).scalars().all())

    items = []
    for idx, g in enumerate(guilds, start=offset + 1):
        leader_name = g.leader.full_name if g.leader else "Noma'lum"
        items.append({
            "rank": idx,
            "id": g.id,
            "banner": g.banner or "🛡️",
            "name": g.name,
            "tag": g.tag,
            "level": g.level,
            "xp": g.xp,
            "prestige": g.prestige,
            "members_count": len(g.members or []),
            "max_members": g.max_members,
            "leader_name": leader_name,
        })

    return items, total_cnt

















# ============================================================
# STAGE 4 — GUILD TREASURY (GILDIYA XAZINASI VA BUFFLAR)
# ============================================================

TREASURY_DAILY_GOLD_LIMIT = 5000
TREASURY_DAILY_IRON_LIMIT = 1000

GUILD_BUFFS_CONFIG = {
    "feast": {
        "code": "feast",
        "name": "🍗 Gildiya Ziyofati",
        "desc": "24 soat davomida barcha a'zolarga +10% XP bonusi",
        "gold_cost": 5000,
        "iron_cost": 0,
        "duration_hours": 24,
    },
    "armament": {
        "code": "armament",
        "name": "⚔️ Birodarlik Qurollanishi",
        "desc": "Gildiyaga darhol +50 Nufuz (Prestige) va +100 XP qo'shadi",
        "gold_cost": 8000,
        "iron_cost": 2000,
        "duration_hours": 0,  # Doimiy (XP va Nufuz)
    },
    "bounty_boost": {
        "code": "bounty_boost",
        "name": "📜 Kvest Mukofotlarini Kuchaytirish",
        "desc": "24 soat davomida gildiya kvestlaridan olinadigan shaxsiy XP +50%",
        "gold_cost": 4000,
        "iron_cost": 0,
        "duration_hours": 24,
    },
}


async def deposit_to_guild_treasury(
    session: AsyncSession,
    telegram_id: int,
    gold_amount: int = 0,
    iron_amount: int = 0
) -> Tuple[bool, str]:
    """
    Gildiya xazinasiga oltin yoki temir topshirish.
    - Kunlik limitlar: max 5,000 oltin, max 1,000 temir.
    - Shaxsiy balansdan xavfsiz va atomik ravishda yechiladi.
    - Manfiy qiymatlar va noqonuniy so'rovlar qat'iyan rad etiladi.
    """
    try:
        gold_amount = int(gold_amount)
        iron_amount = int(iron_amount)
    except (ValueError, TypeError):
        return False, "❌ Noto'g'ri miqdor kiritildi!"

    if gold_amount < 0 or iron_amount < 0:
        return False, "❌ Miqdor manfiy bo'lishi mumkin emas!"

    if gold_amount == 0 and iron_amount == 0:
        return False, "❌ Hech bo'lmaganda 1 ta resurs miqdorini kiritishingiz kerak!"

    # 1. Foydalanuvchini bloklash (row-level lock)
    user_stmt = select(models.User).where(models.User.telegram_id == telegram_id).with_for_update()
    user = (await session.execute(user_stmt)).scalar_one_or_none()
    if not user:
        return False, "❌ Foydalanuvchi topilmadi!"

    # 2. A'zolikni tekshirish
    mem_stmt = select(models.GuildMember).where(models.GuildMember.user_id == user.id)
    member = (await session.execute(mem_stmt)).scalar_one_or_none()
    if not member:
        return False, "❌ Siz biron bir gildiyaga a'zo emassiz!"

    # 3. Gildiyani bloklash
    guild_stmt = select(models.Guild).where(models.Guild.id == member.guild_id, models.Guild.is_active == True).with_for_update()
    guild = (await session.execute(guild_stmt)).scalar_one_or_none()
    if not guild:
        return False, "❌ Gildiya topilmadi yoki faol emas!"

    # 4. Kunlik depozit limitini tekshirish va yangilash
    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    if member.last_deposit_date != today_str:
        member.daily_deposited_gold = 0
        member.daily_deposited_iron = 0
        member.last_deposit_date = today_str

    if gold_amount > 0:
        if (member.daily_deposited_gold + gold_amount) > TREASURY_DAILY_GOLD_LIMIT:
            remaining_gold = max(0, TREASURY_DAILY_GOLD_LIMIT - member.daily_deposited_gold)
            return False, f"❌ Kunlik oltin limiti oshib ketdi! Bugun yana eng ko'pi bilan {remaining_gold:,}🪙 kiritishingiz mumkin."

    if iron_amount > 0:
        if (member.daily_deposited_iron + iron_amount) > TREASURY_DAILY_IRON_LIMIT:
            remaining_iron = max(0, TREASURY_DAILY_IRON_LIMIT - member.daily_deposited_iron)
            return False, f"❌ Kunlik temir limiti oshib ketdi! Bugun yana eng ko'pi bilan {remaining_iron:,}⛓️ kiritishingiz mumkin."

    # 5. Foydalanuvchi shaxsiy balansini tekshirish
    if (user.gold or 0) < gold_amount:
        return False, f"❌ Sizda yetarli oltin yo'q! (Sizda: {user.gold:,}🪙, Kerak: {gold_amount:,}🪙)"
    if (user.iron or 0) < iron_amount:
        return False, f"❌ Sizda yetarli temir yo'q! (Sizda: {user.iron:,}⛓️, Kerak: {iron_amount:,}⛓️)"

    # 6. Atomik balans o'zgarishlari
    user.gold = (user.gold or 0) - gold_amount
    user.iron = (user.iron or 0) - iron_amount

    guild.treasury_gold = (guild.treasury_gold or 0) + gold_amount
    guild.treasury_iron = (guild.treasury_iron or 0) + iron_amount

    member.daily_deposited_gold = (member.daily_deposited_gold or 0) + gold_amount
    member.daily_deposited_iron = (member.daily_deposited_iron or 0) + iron_amount
    member.total_deposited_gold = (member.total_deposited_gold or 0) + gold_amount
    member.total_deposited_iron = (member.total_deposited_iron or 0) + iron_amount

    # 7. Tranzaksiyalarni qayd etish
    tx = models.GuildTreasuryTransaction(
        guild_id=guild.id,
        user_id=user.id,
        tx_type="deposit",
        amount_gold=gold_amount,
        amount_iron=iron_amount,
        details=f"Depozit: {gold_amount}🪙 oltin, {iron_amount}⛓️ temir",
        created_at=datetime.utcnow()
    )
    session.add(tx)

    glog = models.GuildLog(
        guild_id=guild.id,
        user_id=user.id,
        action="treasury_deposit",
        details=f"{user.full_name} xazinaga {gold_amount:,}🪙 oltin va {iron_amount:,}⛓️ temir topshirdi.",
        created_at=datetime.utcnow()
    )
    session.add(glog)

    await session.commit()
    res_str = []
    if gold_amount > 0:
        res_str.append(f"{gold_amount:,}🪙 oltin")
    if iron_amount > 0:
        res_str.append(f"{iron_amount:,}⛓️ temir")

    return True, f"✅ Xazinaga muvaffaqiyatli topshirildi: {', '.join(res_str)}!"


async def spend_guild_treasury_buff(
    session: AsyncSession,
    telegram_id: int,
    buff_code: str
) -> Tuple[bool, str]:
    """
    Gildiya xazinasi mablag'laridan birodarlik buffini sotib olish.
    - Faqat Gildiya Yetakchisi (Master) yoki O'rinbosar (Deputy) bajara oladi.
    - Mablag' yetarli bo'lishi shart, manfiy balansga yo'l qo'yilmaydi.
    - Vaqtinchalik bufflar bir vaqtning o'zida bitta bo'ladi (ustma-ust tushmaydi).
    """
    if buff_code not in GUILD_BUFFS_CONFIG:
        return False, "❌ Noto'g'ri buff tanlandi!"

    buff = GUILD_BUFFS_CONFIG[buff_code]

    # 1. Foydalanuvchini olish
    user_stmt = select(models.User).where(models.User.telegram_id == telegram_id)
    user = (await session.execute(user_stmt)).scalar_one_or_none()
    if not user:
        return False, "❌ Foydalanuvchi topilmadi!"

    # 2. A'zolik va rolni tekshirish
    mem_stmt = select(models.GuildMember).where(models.GuildMember.user_id == user.id)
    member = (await session.execute(mem_stmt)).scalar_one_or_none()
    if not member:
        return False, "❌ Siz biron bir gildiyaga a'zo emassiz!"

    if member.role not in ("master", "deputy"):
        return False, "❌ Xazina mablag'larini faqat Gildiya Yetakchisi (Master) yoki O'rinbosar (Deputy) sarflay oladi!"

    # 3. Gildiyani bloklash
    guild_stmt = select(models.Guild).where(models.Guild.id == member.guild_id, models.Guild.is_active == True).with_for_update()
    guild = (await session.execute(guild_stmt)).scalar_one_or_none()
    if not guild:
        return False, "❌ Gildiya topilmadi yoki faol emas!"

    # 4. Hozirda faol vaqtinchalik buff borligini tekshirish
    now = datetime.utcnow()
    if buff["duration_hours"] > 0:
        if guild.active_buff_type and guild.active_buff_expires_at and guild.active_buff_expires_at > now:
            exp_str = guild.active_buff_expires_at.strftime("%H:%M %d.%m.%Y")
            cur_b = GUILD_BUFFS_CONFIG.get(guild.active_buff_type, {}).get("name", guild.active_buff_type)
            return False, f"❌ Hozirda allaqachon faol buff mavjud: {cur_b} ({exp_str} gacha). Yangi buff yoqish uchun avvalgisi tugashini kuting!"

    # 5. Xazina mablag'larini tekshirish
    gold_cost = buff["gold_cost"]
    iron_cost = buff["iron_cost"]

    if (guild.treasury_gold or 0) < gold_cost:
        return False, f"❌ Gildiya xazinasida yetarli oltin yo'q! (Xazinada: {guild.treasury_gold:,}🪙, Kerak: {gold_cost:,}🪙)"
    if (guild.treasury_iron or 0) < iron_cost:
        return False, f"❌ Gildiya xazinasida yetarli temir yo'q! (Xazinada: {guild.treasury_iron:,}⛓️, Kerak: {iron_cost:,}⛓️)"

    # 6. Xazinadan mablag'ni yechish
    guild.treasury_gold = (guild.treasury_gold or 0) - gold_cost
    guild.treasury_iron = (guild.treasury_iron or 0) - iron_cost

    # 7. Buff ta'sirini qo'llash
    if buff_code == "armament":
        guild.prestige = (guild.prestige or 0) + 50
        guild.xp = (guild.xp or 0) + 100
        # Level up tekshiruvi
        for lvl in sorted(GUILD_LEVEL_THRESHOLDS.keys(), reverse=True):
            lvl_info = GUILD_LEVEL_THRESHOLDS[lvl]
            if guild.xp >= lvl_info["xp"] and guild.level < lvl:
                guild.level = lvl
                guild.max_members = lvl_info["max_members"]
                lvl_log = models.GuildLog(
                    guild_id=guild.id,
                    user_id=user.id,
                    action="level_up",
                    details=f"🎉 Gildiya Level {lvl} ({lvl_info['title']}) darajasiga ko'tarildi! Yangi a'zolar sig'imi: {guild.max_members} ta.",
                    created_at=datetime.utcnow()
                )
                session.add(lvl_log)
                break
    else:
        guild.active_buff_type = buff_code
        guild.active_buff_expires_at = now + timedelta(hours=buff["duration_hours"])

    # 8. Tranzaksiya va log yozish
    tx = models.GuildTreasuryTransaction(
        guild_id=guild.id,
        user_id=user.id,
        tx_type="spend_buff",
        amount_gold=-gold_cost,
        amount_iron=-iron_cost,
        details=f"Buff faollashtirildi: {buff['name']}",
        created_at=datetime.utcnow()
    )
    session.add(tx)

    glog = models.GuildLog(
        guild_id=guild.id,
        user_id=user.id,
        action="treasury_spend",
        details=f"{user.full_name} ({member.role}) xazinadan {buff['name']} ni faollashtirdi (-{gold_cost:,}🪙, -{iron_cost:,}⛓️).",
        created_at=datetime.utcnow()
    )
    session.add(glog)

    await session.commit()
    return True, f"✅ {buff['name']} muvaffaqiyatli faollashtirildi!"


async def get_guild_treasury_data(
    session: AsyncSession,
    telegram_id: int
) -> Optional[dict]:
    """Gildiya xazinasi ma'lumotlari, faol buff va a'zoning kunlik limitlari holati"""
    user = await get_user_by_telegram_id(session, telegram_id)
    if not user:
        return None

    membership = await get_user_guild_membership(session, user.id)
    if not membership:
        return None

    guild, member = membership

    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    daily_gold = member.daily_deposited_gold if member.last_deposit_date == today_str else 0
    daily_iron = member.daily_deposited_iron if member.last_deposit_date == today_str else 0

    rem_gold = max(0, TREASURY_DAILY_GOLD_LIMIT - daily_gold)
    rem_iron = max(0, TREASURY_DAILY_IRON_LIMIT - daily_iron)

    # Faol buff tekshiruvi
    active_buff = None
    now = datetime.utcnow()
    if guild.active_buff_type and guild.active_buff_expires_at:
        if guild.active_buff_expires_at > now:
            time_left = guild.active_buff_expires_at - now
            hours = int(time_left.total_seconds() // 3600)
            minutes = int((time_left.total_seconds() % 3600) // 60)
            b_cfg = GUILD_BUFFS_CONFIG.get(guild.active_buff_type, {})
            active_buff = {
                "type": guild.active_buff_type,
                "name": b_cfg.get("name", guild.active_buff_type),
                "expires_at": guild.active_buff_expires_at,
                "remaining_str": f"{hours} soat {minutes} daqiqa",
            }
        else:
            # Muddati tugagan buffni tozalash
            guild.active_buff_type = None
            guild.active_buff_expires_at = None
            await session.commit()

    return {
        "guild_id": guild.id,
        "guild_name": guild.name,
        "guild_tag": guild.tag,
        "banner": guild.banner,
        "treasury_gold": guild.treasury_gold or 0,
        "treasury_iron": guild.treasury_iron or 0,
        "user_role": member.role,
        "user_gold": user.gold or 0,
        "user_iron": user.iron or 0,
        "daily_deposited_gold": daily_gold,
        "daily_deposited_iron": daily_iron,
        "remaining_daily_gold": rem_gold,
        "remaining_daily_iron": rem_iron,
        "total_deposited_gold": member.total_deposited_gold or 0,
        "total_deposited_iron": member.total_deposited_iron or 0,
        "active_buff": active_buff,
    }


async def get_guild_treasury_history(
    session: AsyncSession,
    guild_id: int,
    limit: int = 10,
    offset: int = 0
) -> Tuple[List[dict], int]:
    """Gildiya xazinasi amallari tarixi"""
    cnt_stmt = select(func.count(models.GuildTreasuryTransaction.id)).where(
        models.GuildTreasuryTransaction.guild_id == guild_id
    )
    total_cnt = (await session.execute(cnt_stmt)).scalar() or 0

    stmt = (
        select(models.GuildTreasuryTransaction, models.User.full_name)
        .outerjoin(models.User, models.GuildTreasuryTransaction.user_id == models.User.id)
        .where(models.GuildTreasuryTransaction.guild_id == guild_id)
        .order_by(models.GuildTreasuryTransaction.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).all()

    history = []
    for tx, user_name in rows:
        history.append({
            "id": tx.id,
            "user_id": tx.user_id,
            "user_name": user_name or "Noma'lum",
            "tx_type": tx.tx_type,
            "amount_gold": tx.amount_gold,
            "amount_iron": tx.amount_iron,
            "details": tx.details,
            "created_at": tx.created_at,
        })

    return history, total_cnt


async def get_tournament_guild_standings(
    session: AsyncSession,
    tourney_id: Optional[int] = None
) -> List[dict]:
    """Turnirdagi gildiyalar natijalari va jamlagan ochkolari (Stage 5)"""
    if tourney_id:
        tourney = await session.get(models.Tournament, tourney_id)
    else:
        tourney = await get_active_tournament(session)
        if not tourney:
            stmt = select(models.Tournament).where(models.Tournament.status == "completed").order_by(models.Tournament.id.desc()).limit(1)
            tourney = (await session.execute(stmt)).scalar_one_or_none()

    if not tourney or not tourney.bracket_json:
        return []

    try:
        bdata = json.loads(tourney.bracket_json)
        return bdata.get("guild_standings", [])
    except Exception:
        return []


async def audit_and_fix_castle_distribution(
    session: AsyncSession,
    dry_run: bool = True,
) -> Dict[str, Any]:
    """
    Mavjud o'yinchilar va qal'alar egaligini tekshirish va muvozanatlash:
    - Split/dublikat egalikni tozalaydi (conquered_by_user_id xonadon bilan mos kelmasa).
    - Har bir faol xonadon egasida START_CASTLES_PER_PLAYER dan ortiqcha bo'lib qolgan
      boshlang'ich/begona qal'alarni (urushda zabt etilmagan yoki ortiqcha) bo'sh ro'yxatga qaytaradi.
    - Qal'asi yetmayotgan faol xonadonlarga (masalan Free Folk) o'z xonadonidan/neytraldan biriktiradi.
    dry_run=True bo'lsa bazaga commit qilmaydi, faqat hisobot qaytaradi.
    """
    from config import START_CASTLES_PER_PLAYER
    from data.map_data import TERRITORIES_DATA

    target_cnt = max(1, int(START_CASTLES_PER_PLAYER))
    changes: List[str] = []

    users_res = await session.execute(
        select(models.User).where(models.User.house_id.isnot(None))
    )
    users = list(users_res.scalars().all())
    user_by_id = {u.id: u for u in users}

    terrs_res = await session.execute(select(models.Territory).order_by(models.Territory.id))
    all_terrs = list(terrs_res.scalars().all())

    # 1. Split/dublikat egalikni aniqlash
    split_fixed = 0
    for t in all_terrs:
        if t.conquered_by_user_id is not None:
            owner_u = user_by_id.get(t.conquered_by_user_id)
            if not owner_u or (t.owner_house_id is not None and owner_u.house_id != t.owner_house_id):
                changes.append(
                    f"Split egalik tozalandi: #{t.id} {t.name} (owner_house={t.owner_house_id}, conquered_by={t.conquered_by_user_id})"
                )
                split_fixed += 1
                if not dry_run:
                    t.conquered_by_user_id = None

    # 2. Har bir xonadon bo'yicha qal'alar soni va begona/ortiqcha qal'alarni tekshirish
    by_house: Dict[int, List[models.Territory]] = {}
    for t in all_terrs:
        if t.owner_house_id:
            by_house.setdefault(t.owner_house_id, []).append(t)

    released_count = 0
    assigned_count = 0

    for u in users:
        h_id = u.house_id
        h_terrs = sorted(
            by_house.get(h_id, []),
            key=lambda x: (0 if x.is_capital else 1, x.id),
        )
        # Ortiqcha qal'alar (zabt etilmagan yoki limitdan ortiqcha) bo'lsa, kuchaytirish va garnizonni qaytarib bo'shatish
        non_conquered = [t for t in h_terrs if not t.conquered_by_user_id]
        if len(non_conquered) > target_cnt:
            for extra_t in non_conquered[target_cnt:]:
                t_info = TERRITORIES_DATA.get(extra_t.code, {})
                init_def = t_info.get("defense", 500)
                init_inf = t_info.get("garrison_infantry", 200)
                init_arc = t_info.get("garrison_archers", 100)
                init_cav = t_info.get("garrison_cavalry", 50)
                init_sp = t_info.get("garrison_spearmen", 50)

                c_lvl = max(1, getattr(extra_t, "castle_level", 1) or 1)
                ref_gold = ref_iron = ref_food = 0
                for lvl_i in range(1, c_lvl):
                    g_c, i_c, f_c = get_castle_upgrade_cost(lvl_i)
                    ref_gold += g_c
                    ref_iron += i_c
                    ref_food += f_c

                # Devor kuchaytirishlarini qaytarish (har +200 ball = 400🪙, 500⛓️)
                expected_keep_def = init_def + (c_lvl - 1) * 300
                extra_wall_def = max(0, (extra_t.defense or 0) - expected_keep_def)
                wall_upgrades = extra_wall_def // 200
                ref_gold += wall_upgrades * 400
                ref_iron += wall_upgrades * 500

                # Garnizondagi ortiqcha askarlarni qaytarish
                ret_inf = max(0, (extra_t.garrison_infantry or 0) - init_inf)
                ret_arc = max(0, (extra_t.garrison_archers or 0) - init_arc)
                ret_cav = max(0, (extra_t.garrison_cavalry or 0) - init_cav)
                ret_sp = max(0, (extra_t.garrison_spearmen or 0) - init_sp)

                changes.append(
                    f"Ortiqcha qal'a bo'shatildi: #{extra_t.id} {extra_t.name} (house={h_id} -> None) | "
                    f"Qaytarildi: +{ref_gold:,}🪙, +{ref_iron:,}⛓️, +{ref_food:,}🌾 | "
                    f"Askar: +{ret_inf}/{ret_arc}/{ret_cav}/{ret_sp}"
                )
                released_count += 1
                if not dry_run:
                    u.gold = (u.gold or 0) + ref_gold
                    u.iron = (u.iron or 0) + ref_iron
                    u.food = (u.food or 0) + ref_food
                    if ret_inf + ret_arc + ret_cav + ret_sp > 0:
                        army = await get_user_army(session, u.id)
                        if army:
                            army.infantry = (army.infantry or 0) + ret_inf
                            army.archers = (army.archers or 0) + ret_arc
                            army.cavalry = (army.cavalry or 0) + ret_cav
                            army.spearmen = (army.spearmen or 0) + ret_sp
                    extra_t.owner_house_id = None
                    extra_t.conquered_by_user_id = None
                    extra_t.castle_level = 1
                    extra_t.defense = init_def
                    extra_t.wildfire_count = 0
                    extra_t.garrison_infantry = init_inf
                    extra_t.garrison_archers = init_arc
                    extra_t.garrison_cavalry = init_cav
                    extra_t.garrison_spearmen = init_sp
                    extra_t.reinforcements_json = "{}"

        # Yetishmayotgan bo'lsa (0 ta qal'a)
        if len(h_terrs) < target_cnt:
            changes.append(
                f"Yetishmayotgan qal'a to'ldiriladi: user={u.id} (house={h_id}, hozir={len(h_terrs)} -> {target_cnt})"
            )
            assigned_count += (target_cnt - len(h_terrs))
            if not dry_run:
                await assign_starter_castles_to_user(session, u)

    if not dry_run:
        await session.commit()

    return {
        "dry_run": dry_run,
        "start_castles_per_player": target_cnt,
        "split_fixed": split_fixed,
        "released_count": released_count,
        "assigned_count": assigned_count,
        "changes": changes,
    }


async def audit_and_trim_non_donor_troops(
    session: AsyncSession,
    dry_run: bool = True,
    keep_ratio: float = 0.20,
) -> Dict[str, Any]:
    """
    Qal'alari soni 2 tadan ko'p (> 2) VA hech qachon donat qilmagan o'yinchilarning
    armiyasi hamda qal'a garnizonlaridagi askarlarining 80% ini olib tashlaydi (20% qoldiradi).
    - Qal'alari o'chirilmaydi / olib qo'yilmaydi.
    - Donat qilganlar va qal'alari <= 2 bo'lganlar umuman o'zgartirilmaydi.
    """
    users_res = await session.execute(select(models.User).order_by(models.User.id))
    users = list(users_res.scalars().all())
    terrs_res = await session.execute(select(models.Territory).order_by(models.Territory.id))
    terrs = list(terrs_res.scalars().all())
    armies_res = await session.execute(select(models.Army))
    army_by_uid = {a.user_id: a for a in armies_res.scalars().all()}

    # Donatorlarni aniqlash (DonationRequest, PaymentTransaction, vip_tier, has_starter_pack)
    donor_user_ids = set()
    donor_tg_ids = set()
    dr_res = await session.execute(
        select(models.DonationRequest.user_id, models.DonationRequest.telegram_id).where(
            models.DonationRequest.status == "approved"
        )
    )
    for uid, tgid in dr_res.all():
        if uid:
            donor_user_ids.add(uid)
        if tgid:
            donor_tg_ids.add(tgid)

    try:
        pt_res = await session.execute(
            select(models.PaymentTransaction.user_id, models.PaymentTransaction.telegram_id).where(
                models.PaymentTransaction.status.in_(["approved", "completed", "paid", "success"])
            )
        )
        for uid, tgid in pt_res.all():
            if uid:
                donor_user_ids.add(uid)
            if tgid:
                donor_tg_ids.add(tgid)
    except Exception:
        pass

    affected: List[Dict[str, Any]] = []
    trimmed_terr_ids = set()
    backup_snapshot: List[Dict[str, Any]] = []

    for u in users:
        is_donor = (
            (u.id in donor_user_ids)
            or (u.telegram_id in donor_tg_ids)
            or bool(getattr(u, "vip_tier", None))
            or bool(getattr(u, "has_starter_pack", False))
        )
        if is_donor:
            continue

        u_terrs = [
            t for t in terrs
            if (u.house_id and t.owner_house_id == u.house_id) or (t.conquered_by_user_id == u.id)
        ]
        if len(u_terrs) <= 2:
            continue

        army = army_by_uid.get(u.id)
        army_before = 0
        army_after = 0
        army_snap = {}
        if army:
            for col in ("infantry", "archers", "cavalry", "spearmen", "special_troops"):
                val = getattr(army, col, 0) or 0
                army_before += val
                new_val = int(val * keep_ratio)
                army_after += new_val
                army_snap[col] = val
                if not dry_run:
                    setattr(army, col, new_val)

        garr_before = 0
        garr_after = 0
        garr_snaps = []
        for t in u_terrs:
            if t.id in trimmed_terr_ids:
                continue
            trimmed_terr_ids.add(t.id)
            t_snap = {"territory_id": t.id}
            for col in ("garrison_infantry", "garrison_archers", "garrison_cavalry", "garrison_spearmen"):
                val = getattr(t, col, 0) or 0
                garr_before += val
                new_val = int(val * keep_ratio)
                garr_after += new_val
                t_snap[col] = val
                if not dry_run:
                    setattr(t, col, new_val)
            garr_snaps.append(t_snap)

        affected.append({
            "user_id": u.id,
            "telegram_id": u.telegram_id,
            "name": u.full_name or u.username or f"Lord #{u.id}",
            "castles_count": len(u_terrs),
            "is_donor": False,
            "army_before": army_before,
            "army_after": army_after,
            "garrison_before": garr_before,
            "garrison_after": garr_after,
            "total_before": army_before + garr_before,
            "total_after": army_after + garr_after,
        })
        backup_snapshot.append({
            "user_id": u.id,
            "army": army_snap,
            "garrisons": garr_snaps,
        })

    if not dry_run:
        if backup_snapshot:
            ts_key = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            session.add(
                models.EventState(
                    event_name=f"pre_trim_backup_{ts_key}",
                    data_json=json.dumps(backup_snapshot),
                    is_active=False,
                )
            )
        await session.commit()

    return {
        "dry_run": dry_run,
        "keep_ratio": keep_ratio,
        "affected_count": len(affected),
        "affected": affected,
    }
