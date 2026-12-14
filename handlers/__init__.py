from handlers.start_handler import register_start_handlers
from handlers.profile_handler import register_profile_handlers
from handlers.house_handler import register_house_handlers
from handlers.army_handler import register_army_handlers
from handlers.map_handler import register_map_handlers
from handlers.battle_handler import register_battle_handlers
from handlers.quest_handler import register_quest_handlers
from handlers.diplomacy_handler import register_diplomacy_handlers
from handlers.events_handler import register_events_handlers
from handlers.ranking_handler import register_ranking_handlers
from handlers.admin_handler import register_admin_handlers
from handlers.dragon_handler import register_dragon_handlers
from handlers.dragon_duel_handler import register_dragon_duel_handlers
from handlers.duel_handler import register_duel_handlers
from handlers.raven_handler import register_raven_handlers
from handlers.trade_handler import register_trade_handlers
from handlers.bank_handler import register_bank_handlers
from handlers.champion_handler import register_champion_handlers
from handlers.season_handler import register_season_handlers
from handlers.espionage_handler import register_espionage_handlers
from handlers.tourney_handler import register_tourney_handlers
from handlers.caravan_handler import register_caravan_handlers
from handlers.weather_handler import register_weather_handlers
from handlers.daily_handler import register_daily_handlers
from handlers.daily_events_handler import register_daily_events_handlers
from handlers.donate_handler import register_donate_handlers
from handlers.community_handler import register_community_handlers
from handlers.support_handler import register_support_handlers
from handlers.guild_handler import register_guild_handlers
from handlers.ai_handler import register_ai_handlers
from handlers.referral_handler import register_referral_handlers
from handlers.achievement_handler import register_achievement_handlers
from handlers.promo_handler import register_promo_handlers
from handlers.mission_handler import register_mission_handlers
from handlers.profile_extras_handler import register_profile_extras_handlers
from handlers.naval_handler import register_naval_handlers
from handlers.campaign_handler import register_campaign_handlers
from handlers.title_handler import register_title_handlers
from handlers.kings_tournament_handler import register_kings_tournament_handlers

def register_all_handlers(app):
    """Barcha bot handlerlarini Application ga ro'yxatdan o'tkazish"""
    register_start_handlers(app)
    register_guild_handlers(app)
    register_daily_handlers(app)
    register_daily_events_handlers(app)
    register_donate_handlers(app)
    register_community_handlers(app)
    register_support_handlers(app)
    register_profile_handlers(app)
    register_house_handlers(app)
    register_army_handlers(app)
    register_map_handlers(app)
    register_battle_handlers(app)
    register_quest_handlers(app)
    register_diplomacy_handlers(app)
    register_events_handlers(app)
    register_ranking_handlers(app)
    register_admin_handlers(app)
    register_dragon_handlers(app)
    register_dragon_duel_handlers(app)
    register_duel_handlers(app)
    register_raven_handlers(app)
    register_trade_handlers(app)
    register_bank_handlers(app)
    register_champion_handlers(app)
    register_season_handlers(app)
    register_espionage_handlers(app)
    register_tourney_handlers(app)
    register_caravan_handlers(app)
    register_weather_handlers(app)
    register_ai_handlers(app)
    register_referral_handlers(app)
    register_achievement_handlers(app)
    register_promo_handlers(app)
    register_mission_handlers(app)
    register_profile_extras_handlers(app)
    register_naval_handlers(app)
    register_campaign_handlers(app)
    register_title_handlers(app)
    register_kings_tournament_handlers(app)



