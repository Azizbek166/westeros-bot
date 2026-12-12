import asyncio
import json
from typing import Tuple, Dict, Any, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from database import models
from config import (
    UPKEEP_FOOD_PER_INFANTRY,
    UPKEEP_FOOD_PER_ARCHER,
    UPKEEP_FOOD_PER_CAVALRY,
    UPKEEP_FOOD_PER_SPEARMAN,
    UPKEEP_FOOD_PER_SPECIAL,
)
from core.balance import ECONOMY

_hourly_tick_lock = asyncio.Lock()


def calculate_army_upkeep(army: models.Army, weather_type: str = "normal") -> float:
    """Armiyaning soatlik oziq-ovqat iste'moli (Ob-havo hisobi bilan)"""
    if not army:
        return 0.0
    base = (
        (army.infantry * UPKEEP_FOOD_PER_INFANTRY)
        + (army.archers * UPKEEP_FOOD_PER_ARCHER)
        + (army.cavalry * UPKEEP_FOOD_PER_CAVALRY)
        + (army.spearmen * UPKEEP_FOOD_PER_SPEARMAN)
        + (army.special_troops * UPKEEP_FOOD_PER_SPECIAL)
    )
    if weather_type == "severe_winter":
        base *= ECONOMY.severe_winter_food_upkeep_mult
    return base


def _compute_income_totals(
    user: models.User,
    house_terr_income: Tuple[int, int, int],
    weather_type: str = "normal",
) -> Dict[str, int]:
    """O'yinchining bazaviy, bino va xonadon hududlari daromadini hisoblash."""
    mine_lvl = getattr(user, "iron_mine_level", 1) or 1
    mine_iron = mine_lvl * ECONOMY.mine_iron_per_level

    mill_lvl = getattr(user, "grain_mill_level", 1) or 1
    mill_food = mill_lvl * ECONOMY.mill_food_per_level

    base_gold = ECONOMY.base_hourly_gold
    base_food = ECONOMY.base_hourly_food + mill_food
    base_iron = ECONOMY.base_hourly_iron + mine_iron

    if not user.house_id:
        total_gold = base_gold
        total_food = base_food
        total_iron = base_iron
    else:
        raw_g, raw_f, raw_i = house_terr_income
        divisor = ECONOMY.house_territory_share_divisor
        total_gold = base_gold + (raw_g // divisor)
        total_food = base_food + (raw_f // divisor)
        total_iron = base_iron + (raw_i // divisor)

    # Yozgi mo'l-ko'llik: Oltin va oziq-ovqat daromadiga bonus
    if weather_type == "summer_abundance":
        total_gold = int(total_gold * ECONOMY.summer_gold_mult)
        total_food = int(total_food * ECONOMY.summer_food_mult)

    # VIP Temir Taxt Sohibi (Sovereign): Imperatorlik doimiy daromad bonusi
    if getattr(user, "vip_tier", None) == "sovereign":
        total_gold = int(total_gold * ECONOMY.sovereign_vip_income_mult)
        total_food = int(total_food * ECONOMY.sovereign_vip_income_mult)
        total_iron = int(total_iron * ECONOMY.sovereign_vip_income_mult)

    return {
        "gold": total_gold,
        "food": total_food,
        "iron": total_iron,
    }


def _sum_house_territory_income(territories) -> Tuple[int, int, int]:
    tier_bonus = ECONOMY.castle_level_income_bonus_per_tier
    terr_gold = sum(int((t.gold_income or 0) * (1.0 + (max(1, getattr(t, 'castle_level', 1) or 1) - 1) * tier_bonus)) for t in territories)
    terr_food = sum(int((t.food_income or 0) * (1.0 + (max(1, getattr(t, 'castle_level', 1) or 1) - 1) * tier_bonus)) for t in territories)
    terr_iron = sum(int((t.iron_income or 0) * (1.0 + (max(1, getattr(t, 'castle_level', 1) or 1) - 1) * tier_bonus)) for t in territories)
    return terr_gold, terr_food, terr_iron


async def calculate_hourly_income(session: AsyncSession, user: models.User, weather_type: str = "normal") -> Dict[str, int]:
    """O'yinchining hududlari, temir koni, don tegirmoni va bazaviy soatlik daromadlari"""
    house_income = (0, 0, 0)
    if user.house_id:
        res = await session.execute(
            select(models.Territory).where(models.Territory.owner_house_id == user.house_id)
        )
        house_income = _sum_house_territory_income(res.scalars().all())
    return _compute_income_totals(user, house_income, weather_type=weather_type)


async def process_hourly_tick(session: AsyncSession):
    """
    Barcha o'yinchilar uchun soatlik iqtisodiy tick (race-condition va N+1 xavfsiz):
    - Resurslar qo'shiladi (ob-havo inobatga olingan)
    - Oziq-ovqat iste'moli yechiladi
    - Agar Food = 0 bo'lsa, armiyada 5% askarlar ochlikdan qochib ketadi (Desertion)
    - Kichik partiyalar va qator blokirovkasi (FOR UPDATE) orqali yurish/garnizon bilan to'qnashmaydi
    """
    async with _hourly_tick_lock:
        # Ob-havoni aniqlash
        weather_type = "normal"
        try:
            w_res = await session.execute(
                select(models.EventState).where(models.EventState.event_name == "world_weather")
            )
            w_ev = w_res.scalar_one_or_none()
            if w_ev and w_ev.data_json:
                w_data = json.loads(w_ev.data_json)
                weather_type = w_data.get("weather_type", "normal")
        except Exception:
            pass

        # Barcha hudud daromadlarini xonadon bo'yicha bir so'rovda oldindan hisoblash
        terr_res = await session.execute(
            select(models.Territory).where(models.Territory.owner_house_id.isnot(None))
        )
        house_terrs: Dict[int, list] = {}
        for t in terr_res.scalars().all():
            house_terrs.setdefault(t.owner_house_id, []).append(t)
        house_income_map: Dict[int, Tuple[int, int, int]] = {
            h_id: _sum_house_territory_income(t_list)
            for h_id, t_list in house_terrs.items()
        }

        id_res = await session.execute(select(models.User.id).order_by(models.User.id))
        user_ids = [uid for (uid,) in id_res.all()]

        batch_size = 25
        for idx in range(0, len(user_ids), batch_size):
            batch_ids = user_ids[idx : idx + batch_size]
            users_res = await session.execute(
                select(models.User)
                .where(models.User.id.in_(batch_ids))
                .order_by(models.User.id)
                .with_for_update()
            )
            batch_users = users_res.scalars().all()

            armies_res = await session.execute(
                select(models.Army)
                .where(models.Army.user_id.in_(batch_ids))
                .order_by(models.Army.user_id)
                .with_for_update()
            )
            armies_by_uid: Dict[int, models.Army] = {a.user_id: a for a in armies_res.scalars().all()}

            for user in batch_users:
                army = armies_by_uid.get(user.id)
                house_inc = house_income_map.get(user.house_id, (0, 0, 0)) if user.house_id else (0, 0, 0)
                income = _compute_income_totals(user, house_inc, weather_type=weather_type)
                upkeep = calculate_army_upkeep(army, weather_type=weather_type)

                user.gold = (user.gold or 0) + income["gold"]
                user.iron = (user.iron or 0) + income["iron"]

                net_food = income["food"] - int(upkeep)
                if (user.food or 0) + net_food >= 0:
                    user.food = (user.food or 0) + net_food
                else:
                    # Ocharchilik! Food = 0 va askarlar qochishi
                    user.food = 0
                    if army:
                        army.infantry = int((army.infantry or 0) * 0.95)
                        army.archers = int((army.archers or 0) * 0.95)
                        army.cavalry = int((army.cavalry or 0) * 0.95)
                        army.spearmen = int((army.spearmen or 0) * 0.95)
                        army.special_troops = int((army.special_troops or 0) * 0.95)

            await session.commit()

