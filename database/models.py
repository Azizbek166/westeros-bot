from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    Index,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from database.db import Base


# ============================================================
# 1. USER (PLAYER)
# ============================================================
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(BigInteger, unique=True, nullable=False, index=True)
    username = Column(String(100), nullable=True)
    full_name = Column(String(200), nullable=False)

    house_id = Column(Integer, ForeignKey("houses.id"), nullable=True, index=True)
    rank = Column(String(50), default="member")  # king, commander, knight, captain, member
    title = Column(String(100), nullable=True)  # Faxriy / sharafli unvon (masalan: Shimol Najotkori, Qirol Qo'li)
    active_title_id = Column(Integer, ForeignKey("titles.id", ondelete="SET NULL"), nullable=True)
    level = Column(Integer, default=1)
    xp = Column(Integer, default=0)

    # VIP va Profil Sozlamalari
    vip_tier = Column(String(50), nullable=True)            # knight, lord, dragonlord, sovereign
    vip_until = Column(DateTime, nullable=True)
    custom_photo_file_id = Column(String(255), nullable=True) # Profil rasmi Telegram file_id
    custom_video_file_id = Column(String(255), nullable=True) # Profil videosi (25,000+ so'mlik VIP foydalanuvchilar uchun)
    custom_status = Column(String(255), nullable=True)        # Profil statusi / shiori
    custom_audio_file_id = Column(String(255), nullable=True) # Profil saundtreki Telegram file_id
    custom_audio_title = Column(String(255), nullable=True)   # Musiqa nomi
    royal_decree_count = Column(Integer, default=0)          # Qirollik farmonlari soni (Sovereign uchun)

    # Kosmetika va vizual sozlamalar (Pay-to-win bo'lmagan)
    avatar_frame = Column(String(50), nullable=True)           # Tanlangan profil ramkasi
    castle_skin = Column(String(50), nullable=True)            # Tanlangan qal'a skini
    dragon_skin = Column(String(50), nullable=True)            # Tanlangan ajdar ko'rinishi
    message_effect = Column(String(50), nullable=True)         # Xabar effekti
    has_starter_pack = Column(Boolean, default=False)          # Starter pack xarid qilinganligi

    # Shaxsiy resurslar
    gold = Column(BigInteger, default=500)
    food = Column(BigInteger, default=1000)
    iron = Column(BigInteger, default=300)
    prestige = Column(Integer, default=10)

    # Tinchlik qalqoni (yangi o'yinchilarni himoya qilish)
    peace_shield_until = Column(DateTime, nullable=True)

    # Bloklanganlik holati (Ban)
    is_banned = Column(Boolean, default=False)

    # Kunlik limitlar
    daily_quiz_count = Column(Integer, default=0)
    daily_council_count = Column(Integer, default=0)
    daily_secret_quest_count = Column(Integer, default=0)
    daily_donation_count = Column(Integer, default=0)      # Kunlik ehson (max 2)
    daily_story_quest_count = Column(Integer, default=0)   # Kunlik ssenariy (max 3)
    daily_rank_quest_count = Column(Integer, default=0)    # Kunlik lavozim (max 2)
    daily_ww_attack_count = Column(Integer, default=0)     # Oq yuruvchilarga hujum (max 3)
    daily_bandit_count = Column(Integer, default=0)        # Qaroqchilar pistirmasiga hujum (max 3)
    daily_plague_count = Column(Integer, default=0)        # Kunlik vabo chorasi (max 2)
    daily_duel_count = Column(Integer, default=0)          # Kunlik duel jangi (max 10)
    daily_recruit_count = Column(Integer, default=0)       # Kunlik yollangan askarlar soni
    daily_caravan_send_count = Column(Integer, default=0)  # Kunlik karvon jo'natish (max 2)
    daily_caravan_raid_count = Column(Integer, default=0)  # Kunlik karvonga pistirma/raid (max 2)
    daily_spy_scout_count = Column(Integer, default=0)     # Kunlik josuslik: Razvedka (max 2)
    daily_spy_sabotage_count = Column(Integer, default=0)  # Kunlik josuslik: Sabotaj (max 2)
    daily_spy_gates_count = Column(Integer, default=0)     # Kunlik josuslik: Darvoza ochish (max 2)
    daily_ai_requests_count = Column(Integer, default=0)   # Kengash maslahatchisiga kunlik so'rovlar soni
    equipped_artifact_id = Column(Integer, nullable=True)
    iron_mine_level = Column(Integer, default=1)           # Temir koni darajasi (1-10)
    grain_mill_level = Column(Integer, default=1)          # Don tegirmoni darajasi (1-10)
    castle_taxes_json = Column(Text, default="{}")         # Shaxsiy soliq olingan vaqtlar: {territory_id: iso_timestamp}
    daily_limit_date = Column(String(10), default="")  # YYYY-MM-DD
    weekly_limit_date = Column(String(10), default="")  # YYYY-Www

    # Reyting ko'rsatkichlari (Kunlik va Haftalik yutuqlar)
    daily_gold_earned = Column(BigInteger, default=0)
    daily_prestige_earned = Column(Integer, default=0)
    weekly_gold_earned = Column(BigInteger, default=0)
    weekly_prestige_earned = Column(Integer, default=0)

    # Kunlik bonus va taklif (Referral)
    last_daily_bonus = Column(DateTime, nullable=True)
    streak_count = Column(Integer, default=0)              # 7 kunlik uzluksiz kirish (1-7)
    last_streak_date = Column(String(10), default="")      # YYYY-MM-DD
    daily_chest_date = Column(String(10), default="")      # YYYY-MM-DD (Qirollik omad sandig'i)
    daily_quests_claimed_json = Column(Text, default="{}") # {quest_key: true} (Kunlik faollik mukofotlari)
    referred_by_id = Column(Integer, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow)
    last_active = Column(DateTime, default=datetime.utcnow)

    # Aloqalar
    house = relationship("House", back_populates="members")
    army = relationship("Army", back_populates="user", uselist=False, cascade="all, delete-orphan")
    characters = relationship("Character", back_populates="user", cascade="all, delete-orphan")
    dragons = relationship("Dragon", back_populates="user", cascade="all, delete-orphan")
    artifacts = relationship("Artifact", back_populates="user", cascade="all, delete-orphan")
    quest_progress = relationship("QuestProgress", back_populates="user", cascade="all, delete-orphan")
    guild_membership = relationship("GuildMember", back_populates="user", uselist=False, cascade="all, delete-orphan")


# ============================================================
# 2. HOUSE (XONADON)
# ============================================================
class House(Base):
    __tablename__ = "houses"

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)  # masalan: stark, lannister
    name = Column(String(100), nullable=False)
    emoji = Column(String(10), default="🏰")
    region = Column(String(100), nullable=False)  # The North, Westerlands, etc.
    description = Column(Text, default="")

    lord_user_id = Column(BigInteger, nullable=True)  # Xonadon yetakchisi
    lord_elected_at = Column(DateTime, nullable=True)  # Lord saylangan vaqt (har 10 kunda saylov yangilanadi)
    group_chat_id = Column(BigInteger, nullable=True)  # Xonadonning Telegram guruh chat ID si
    group_title = Column(String(200), nullable=True)   # Telegram guruh nomi
    gold = Column(BigInteger, default=5000)
    food = Column(BigInteger, default=10000)
    iron = Column(BigInteger, default=2000)
    prestige = Column(Integer, default=100)

    defense_bonus = Column(Float, default=1.0)
    special_troop_name = Column(String(100), default="Special Guard")
    is_npc = Column(Boolean, default=False)

    # Aloqalar
    members = relationship("User", back_populates="house")
    territories = relationship("Territory", back_populates="owner_house")


# ============================================================
# 3. HOUSE MEMBER (QO'SHIMCHA A'ZOLIK TARIXI)
# ============================================================
class HouseMember(Base):
    __tablename__ = "house_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    house_id = Column(Integer, ForeignKey("houses.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    rank = Column(String(50), default="member")
    contribution_gold = Column(BigInteger, default=0)
    contribution_food = Column(BigInteger, default=0)
    contribution_iron = Column(BigInteger, default=0)
    joined_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 4. ARMY (HAR BIR O'YINCHI ARMIYASI)
# ============================================================
class Army(Base):
    __tablename__ = "armies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)

    # Tosh-Qaychi-Qog'oz askarlar
    infantry = Column(Integer, default=100)      # Piyodalar
    archers = Column(Integer, default=50)        # Kamonchilar
    cavalry = Column(Integer, default=25)        # Otliqlar
    spearmen = Column(Integer, default=25)       # Nayzachilar
    special_troops = Column(Integer, default=0)  # Xonadon maxsus askari
    catapults = Column(Integer, default=0)       # Qamal katapultalari (devor yemiruvchi, max 20)
    siege_towers = Column(Integer, default=0)    # Qamal minoralari (piyodalarni asrovchi, max 10)
    champion = Column(String(50), nullable=True) # Afsonaviy qahramon (jon_snow, jaime, arya, oberyn, brienne)

    updated_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="army")


# ============================================================
# 5. CHARACTER / HERO (QAHRAMONLAR)
# ============================================================
class Character(Base):
    __tablename__ = "characters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    house_id = Column(Integer, ForeignKey("houses.id"), nullable=False)

    name = Column(String(100), nullable=False)  # Masalan: Jon Snow, Jaime Lannister
    level = Column(Integer, default=1)
    attack = Column(Integer, default=50)
    defense = Column(Integer, default=50)
    leadership = Column(Integer, default=50)  # Qo'shinga bonus beradi (%)
    special_ability = Column(String(200), default="Jasorat")
    loyalty = Column(Integer, default=100)
    is_alive = Column(Boolean, default=True)

    user = relationship("User", back_populates="characters")


# ============================================================
# 6. TERRITORY (WESTEROS HUDUDLARI VA QAL'ALARI)
# ============================================================
class Territory(Base):
    __tablename__ = "territories"

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    region = Column(String(100), nullable=False)
    castle_name = Column(String(100), nullable=False)

    owner_house_id = Column(Integer, ForeignKey("houses.id"), nullable=True)
    conquered_by_user_id = Column(Integer, nullable=True, index=True)
    population = Column(Integer, default=50000)

    # Soatlik daromadlar
    gold_income = Column(Integer, default=20)
    food_income = Column(Integer, default=50)
    iron_income = Column(Integer, default=15)

    defense = Column(Integer, default=500)  # Qal'a mustahkamligi
    garrison_infantry = Column(Integer, default=200)
    garrison_archers = Column(Integer, default=100)
    garrison_cavalry = Column(Integer, default=50)
    garrison_spearmen = Column(Integer, default=50)

    is_capital = Column(Boolean, default=False)  # King's Landing, Winterfell va h.k.
    castle_tier = Column(Integer, default=2)     # Qal'a toifasi (1: Oliy/Poytaxt, 2: Strategik, 3: Mahalliy/Chegara)
    castle_level = Column(Integer, default=1)  # Qal'a istehkom darajasi (Tier 1-5)
    wildfire_count = Column(Integer, default=0) # Alkimyogarlar Yovvoyi Olovi (Wildfire, max 5)
    gates_compromised_until = Column(DateTime, nullable=True) # Josus tomonidan darvoza ochilgan vaqt muddati
    last_tax_collected_at = Column(DateTime, default=datetime.utcnow)  # Oxirgi o'lpon yig'ilgan vaqt
    reinforcements_json = Column(Text, default="{}")  # Ittifoqchilar mudofaasi: {house_name: {infantry: N, ...}}

    owner_house = relationship("House", back_populates="territories")
    buildings = relationship("Building", back_populates="territory", cascade="all, delete-orphan")


# ============================================================
# 7. BUILDING (QAL'A ICHIDAGI BINOLAR)
# ============================================================
class Building(Base):
    __tablename__ = "buildings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False)
    type = Column(String(50), nullable=False)  # farm, mine, barracks, walls, market
    level = Column(Integer, default=1)

    territory = relationship("Territory", back_populates="buildings")


# ============================================================
# 8. BATTLE MARCH (YURISH VAQTI VA ARMIYA HARAKATI)
# ============================================================
class BattleMarch(Base):
    __tablename__ = "battle_marches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    attacker_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    source_territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False)
    target_territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False)

    # Yuborilgan qo'shin
    infantry = Column(Integer, default=0)
    archers = Column(Integer, default=0)
    cavalry = Column(Integer, default=0)
    spearmen = Column(Integer, default=0)
    special_troops = Column(Integer, default=0)
    catapults = Column(Integer, default=0)
    siege_towers = Column(Integer, default=0)
    champion = Column(String(50), nullable=True) # Hujumga yetakchilik qilayotgan qahramon
    character_id = Column(Integer, nullable=True)
    has_dragon = Column(Boolean, default=False)
    dragon_id = Column(Integer, nullable=True)  # Hujumda ishtirok etayotgan aniq ajdar ID si
    dragon_tactic = Column(String(50), default="none")  # none, walls, ranged, frontline, balanced

    departure_time = Column(DateTime, default=datetime.utcnow)
    arrival_time = Column(DateTime, nullable=False, index=True)
    status = Column(String(30), default="marching")  # marching, resolved, recalled


# ============================================================
# 9. BATTLE REPORT (JANG HISOBOTLARI)
# ============================================================
class BattleReport(Base):
    __tablename__ = "battle_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    attacker_user_id = Column(Integer, nullable=False)
    defender_user_id = Column(Integer, nullable=True)
    territory_id = Column(Integer, nullable=False)

    attacker_house_name = Column(String(100), default="")
    defender_house_name = Column(String(100), default="")

    attacker_losses_json = Column(Text, default="{}")
    defender_losses_json = Column(Text, default="{}")
    loot_gold = Column(BigInteger, default=0)
    loot_food = Column(BigInteger, default=0)
    loot_iron = Column(BigInteger, default=0)

    result = Column(String(50), default="attacker_won")  # attacker_won, defender_won
    details = Column(Text, default="")
    timestamp = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 10. QUEST PROGRESS (VAZIFALAR VA TANLOVLAR)
# ============================================================
class QuestProgress(Base):
    __tablename__ = "quest_progress"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    quest_code = Column(String(100), nullable=False)
    quest_type = Column(String(50), default="main")  # main, house, daily, secret
    step = Column(Integer, default=0)
    status = Column(String(30), default="active")  # active, completed, failed
    completed_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="quest_progress")


# ============================================================
# 11. ALLIANCE & DIPLOMACY (ITTIFOQ VA SULHLAR)
# ============================================================
class Alliance(Base):
    __tablename__ = "alliances"

    id = Column(Integer, primary_key=True, autoincrement=True)
    house_a_id = Column(Integer, ForeignKey("houses.id"), nullable=False)
    house_b_id = Column(Integer, ForeignKey("houses.id"), nullable=False)
    type = Column(String(50), default="military")  # military, marriage
    status = Column(String(30), default="pending")  # pending, active, broken
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 12. WAR (URUSHLAR)
# ============================================================
class War(Base):
    __tablename__ = "wars"

    id = Column(Integer, primary_key=True, autoincrement=True)
    attacker_house_id = Column(Integer, ForeignKey("houses.id"), nullable=False)
    defender_house_id = Column(Integer, ForeignKey("houses.id"), nullable=False)
    status = Column(String(30), default="active")  # active, peace, surrendered
    declared_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)


# ============================================================
# 13. EVENT STATE (WHITE WALKERS & IRON THRONE)
# ============================================================
class EventState(Base):
    __tablename__ = "event_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_name = Column(String(100), unique=True, nullable=False)  # white_walkers, iron_throne
    data_json = Column(Text, default="{}")
    is_active = Column(Boolean, default=True)
    started_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 14. TRANSACTION / LOGS (AUDIT VA ANTI-CHEAT)
# ============================================================
class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    amount_gold = Column(BigInteger, default=0)
    amount_food = Column(BigInteger, default=0)
    amount_iron = Column(BigInteger, default=0)
    action_type = Column(String(100), nullable=False)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 15. HOUSE VOTE / ELECTION (XONADON LORDI SAYLOVI)
# ============================================================
class HouseVote(Base):
    __tablename__ = "house_votes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    house_id = Column(Integer, ForeignKey("houses.id"), nullable=False, index=True)
    voter_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    candidate_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    voted_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 16. DRAGON (AFSONAVIY AJDARLAR)
# ============================================================
class Dragon(Base):
    __tablename__ = "dragons"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    grade = Column(String(10), default="C")  # A (Qora), B (Yashil), C (Oltin)
    stage = Column(String(30), default="egg")  # egg, baby, adult
    level = Column(Integer, default=1)
    hunger = Column(Integer, default=50)  # 0 to 100 (100 is full)
    power = Column(Integer, default=100)
    artifact_code = Column(String(50), nullable=True)  # Ajdarga taqilgan artefakt
    has_laid_egg = Column(Boolean, default=False)
    last_fed = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="dragons")


# ============================================================
# 17. DUEL (QAHRAMONLARARO 1V1 DUEL)
# ============================================================
class Duel(Base):
    __tablename__ = "duels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    challenger_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    opponent_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    bet_gold = Column(Integer, default=100)  # 100, 250, 500
    challenger_tactic = Column(String(50), default="heavy")  # heavy, parry, agile
    opponent_tactic = Column(String(50), nullable=True)
    status = Column(String(30), default="pending")  # pending, completed, cancelled
    winner_id = Column(Integer, nullable=True)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 18. RAVEN MESSAGE (QARG'ALAR POCHTASI)
# ============================================================
class RavenMessage(Base):
    __tablename__ = "raven_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    recipient_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    message_text = Column(Text, nullable=False)
    gold_attached = Column(Integer, default=0)
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 19. ARTIFACT (AFSONAVIY VALYRIA QUROLLARI VA RELIKLARI)
# ============================================================
class Artifact(Base):
    __tablename__ = "artifacts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    code = Column(String(50), nullable=False)
    name = Column(String(100), nullable=False)
    type = Column(String(30), default="weapon")
    is_equipped = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", back_populates="artifacts")


# ============================================================
# 20. NIGHT KING RAID CONTRIBUTION (ZIYON REYTINGI)
# ============================================================
class NightKingContribution(Base):
    __tablename__ = "night_king_contributions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False, index=True)
    damage_dealt = Column(BigInteger, default=0)
    attacks_count = Column(Integer, default=0)
    last_attack = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 21. HOUSE TRADE (XONADONLARARO SAVDO-SOTIQ BIRJASI)
# ============================================================
class HouseTrade(Base):
    __tablename__ = "house_trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    seller_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    seller_house_id = Column(Integer, ForeignKey("houses.id"), nullable=False, index=True)

    offer_resource = Column(String(20), nullable=False)    # "food", "iron", "gold"
    offer_amount = Column(BigInteger, nullable=False)

    request_resource = Column(String(20), nullable=False)  # "gold", "food", "iron"
    request_amount = Column(BigInteger, nullable=False)

    buyer_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    buyer_house_id = Column(Integer, ForeignKey("houses.id"), nullable=True)

    status = Column(String(20), default="active", index=True)  # "active", "completed", "cancelled"
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    seller = relationship("User", foreign_keys=[seller_user_id])
    seller_house = relationship("House", foreign_keys=[seller_house_id])
    buyer = relationship("User", foreign_keys=[buyer_user_id])
    buyer_house = relationship("House", foreign_keys=[buyer_house_id])


# ============================================================
# 22. BRAAVOS TEMIR BANKI (IRON BANK OF BRAAVOS)
# ============================================================
class IronBank(Base):
    __tablename__ = "iron_bank"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False, index=True)

    # Omonat (Deposit)
    deposit_gold = Column(BigInteger, default=0)
    deposit_updated_at = Column(DateTime, default=datetime.utcnow)
    last_interest_claimed_at = Column(DateTime, default=datetime.utcnow)

    # Qarz (Loan)
    loan_gold = Column(BigInteger, default=0)              # Asosiy qarz miqdori
    loan_due_at = Column(DateTime, nullable=True)          # Qarz qaytarish oxirgi muddati (5 kun)
    loan_interest_rate = Column(Float, default=0.10)       # 10% foiz
    is_defaulted = Column(Boolean, default=False)          # Qarz muddati o'tib ketgan
    last_golden_company_raid_at = Column(DateTime, nullable=True) # Oxirgi Oltin Gala bosqini vaqti

    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User")


# ============================================================
# 23. MAVSUMLAR TIZIMI (42-DAY SEASONS & SEASON PASS)
# ============================================================
class SeasonState(Base):
    __tablename__ = "season_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    season_number = Column(Integer, default=1, unique=True)
    title = Column(String(150), default="1-Mavsum: Temir Taxt Qadami")
    theme_description = Column(Text, default="Vesterosda hukmronlik uchun yangi kurash davri.")
    start_date = Column(DateTime, default=datetime.utcnow)
    end_date = Column(DateTime, nullable=False)
    is_active = Column(Boolean, default=True)
    is_concluded = Column(Boolean, default=False)
    snapshot_data = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 23.1 MAVSUMIY O'YINCHI HOLATI VA SEASON PASS
# ============================================================
class SeasonPlayerState(Base):
    __tablename__ = "season_player_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    season_number = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    season_points = Column(Integer, default=0, index=True)      # SO (Season Ochkolari)
    season_xp = Column(Integer, default=0)                      # Season Pass XP
    pass_tier = Column(Integer, default=1)                      # Erishilgan tier (1..20)
    has_premium_pass = Column(Boolean, default=False)           # Pullik Pass olinganmi
    claimed_free_tiers_json = Column(Text, default="[]")        # Olingan bepul tierlar ro'yxati
    claimed_premium_tiers_json = Column(Text, default="[]")     # Olingan pullik tierlar ro'yxati
    duels_won = Column(Integer, default=0)
    marches_won = Column(Integer, default=0)
    quests_completed = Column(Integer, default=0)
    guild_contribution_points = Column(Integer, default=0)
    active_days_count = Column(Integer, default=0)
    rewards_granted = Column(Boolean, default=False)            # Mavsum yakunida mukofot berildimi
    final_rank = Column(Integer, nullable=True)                 # Yakuniy reyting o'rni
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User")


# ============================================================
# 23.2 MAVSUMIY MUKOFOTLARNI BIR MARTALIK (IDEMPOTENT) TOPSHIRISH
# ============================================================
class SeasonRewardClaim(Base):
    __tablename__ = "season_reward_claims"

    id = Column(Integer, primary_key=True, autoincrement=True)
    season_number = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reward_type = Column(String(50), nullable=False)            # top_1, top_3, top_10, top_100, participant, guild_top1
    reward_details_json = Column(Text, default="{}")
    granted_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")


# ============================================================
# 24. SHON-SHARAF ZALI (HALL OF FAME)
# ============================================================
class HallOfFame(Base):
    __tablename__ = "hall_of_fame"

    id = Column(Integer, primary_key=True, autoincrement=True)
    season_number = Column(Integer, nullable=False)
    winner_house_id = Column(Integer, ForeignKey("houses.id"), nullable=True)
    winner_house_name = Column(String(100), nullable=False)
    king_user_id = Column(Integer, nullable=True, index=True)
    king_name = Column(String(100), nullable=True)
    top_warrior_name = Column(String(100), nullable=True)
    top_warrior_prestige = Column(Integer, default=0)
    top_so_user_id = Column(Integer, nullable=True, index=True)
    top_so_player_name = Column(String(100), nullable=True)
    top_so_points = Column(Integer, default=0)
    top_guild_name = Column(String(100), nullable=True)
    snapshot_json = Column(Text, default="{}")
    concluded_at = Column(DateTime, default=datetime.utcnow)

    winner_house = relationship("House", foreign_keys=[winner_house_id])


# ============================================================
# 24.1 MAVSUMIY TOP-3 BONUSLARI (SEASON TOP BONUSES)
# ============================================================
class SeasonTopBonus(Base):
    __tablename__ = "season_top_bonuses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    season_number = Column(Integer, nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    character_name = Column(String(100), nullable=True)
    rank_position = Column(Integer, nullable=False)  # 1, 2, 3
    prestige = Column(Integer, default=0)
    is_claimed = Column(Boolean, default=False)
    claimed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 25. JOSUSLIK VA QIZIL TO'Y (ESPIONAGE & INFILTRATION)
# ============================================================
class SpyMission(Base):
    __tablename__ = "spy_missions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    target_territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False, index=True)
    mission_type = Column(String(50), nullable=False)  # scout, sabotage, open_gates
    cost_gold = Column(Integer, default=1000)
    status = Column(String(30), default="success")    # success, caught
    report_text = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")
    target_territory = relationship("Territory")


# ============================================================
# 26. RITSARLAR TURNIRI VA STAVKALAR (TOURNAMENT & BETS)
# ============================================================
class Tournament(Base):
    __tablename__ = "tournaments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), default="Qirol Qo'li Turniri")
    status = Column(String(30), default="active", index=True)  # active, completed
    prize_pool = Column(BigInteger, default=2500)
    winner_user_id = Column(Integer, nullable=True, index=True)
    winner_name = Column(String(100), nullable=True)
    details = Column(Text, default="")
    bracket_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    concluded_at = Column(DateTime, nullable=True)

    participants = relationship("TournamentParticipant", back_populates="tournament", cascade="all, delete-orphan")
    bets = relationship("TournamentBet", back_populates="tournament", cascade="all, delete-orphan")


class TournamentParticipant(Base):
    __tablename__ = "tournament_participants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("tournaments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=True, index=True)
    fighter_name = Column(String(100), nullable=False)
    fighter_power = Column(Integer, default=100)
    tactic = Column(String(30), default="rock")  # rock (tosh), scissors (qaychi), paper (qog'oz), random
    tactics_seq = Column(String(100), default="rock,scissors,paper")  # 3-round sequence e.g. "rock,scissors,paper"
    score = Column(Integer, default=0)
    is_eliminated = Column(Boolean, default=False)
    joined_at = Column(DateTime, default=datetime.utcnow)

    tournament = relationship("Tournament", back_populates="participants")
    user = relationship("User")
    guild = relationship("Guild")


class TournamentBet(Base):
    __tablename__ = "tournament_bets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("tournaments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    participant_id = Column(Integer, ForeignKey("tournament_participants.id"), nullable=False, index=True)
    bet_gold = Column(Integer, nullable=False)
    payout_gold = Column(Integer, default=0)
    status = Column(String(30), default="placed")  # placed, won, lost
    created_at = Column(DateTime, default=datetime.utcnow)

    tournament = relationship("Tournament", back_populates="bets")
    user = relationship("User")
    participant = relationship("TournamentParticipant")


# ============================================================
# 27. SAVDO KARVONLARI VA PISTIRMALAR (TRADE CARAVANS & RAIDS)
# ============================================================
class TradeCaravan(Base):
    __tablename__ = "trade_caravans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    owner_house_id = Column(Integer, ForeignKey("houses.id"), nullable=False, index=True)
    origin_territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False)
    destination_territory_id = Column(Integer, ForeignKey("territories.id"), nullable=False)

    resource_type = Column(String(20), nullable=False)      # food, iron
    resource_amount = Column(Integer, nullable=False)      # e.g. 5000, 10000, 20000
    expected_gold_reward = Column(Integer, default=0)

    escort_cavalry = Column(Integer, default=0)
    escort_infantry = Column(Integer, default=0)

    departure_time = Column(DateTime, default=datetime.utcnow)
    arrival_time = Column(DateTime, nullable=False, index=True)
    status = Column(String(30), default="moving", index=True)  # moving, arrived, raided, looted

    raider_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    raid_report = Column(Text, default="")

    owner = relationship("User", foreign_keys=[owner_user_id])
    owner_house = relationship("House", foreign_keys=[owner_house_id])
    origin_territory = relationship("Territory", foreign_keys=[origin_territory_id])
    destination_territory = relationship("Territory", foreign_keys=[destination_territory_id])
    raider = relationship("User", foreign_keys=[raider_user_id])


# ============================================================
# 28. DONATION REQUESTS (DONAT VA VIP SO'ROVLARI)
# ============================================================
class DonationRequest(Base):
    __tablename__ = "donation_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    user_full_name = Column(String(150), default="")
    user_username = Column(String(100), default="")
    tier_id = Column(String(50), nullable=False)
    tier_name = Column(String(100), nullable=False)
    price_uzs = Column(Integer, default=0)
    price_label = Column(String(50), default="")
    receipt_file_id = Column(String(255), nullable=True)
    status = Column(String(20), default="pending", index=True)  # pending, approved, rejected
    reviewed_by_admin_id = Column(BigInteger, nullable=True)
    admin_notes = Column(Text, nullable=True)
    request_type = Column(String(50), default="tier")  # tier or troops
    troop_type = Column(String(50), nullable=True)      # infantry, archers, cavalry, spearmen
    troop_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    reviewed_at = Column(DateTime, nullable=True)

    @property
    def package(self) -> str:
        return self.tier_id

    @package.setter
    def package(self, val: str):
        self.tier_id = val

    @property
    def amount(self) -> int:
        return self.price_uzs or 0

    @amount.setter
    def amount(self, val: int):
        self.price_uzs = val

    @property
    def reviewed_by(self) -> Optional[int]:
        return self.reviewed_by_admin_id

    @reviewed_by.setter
    def reviewed_by(self, val: Optional[int]):
        self.reviewed_by_admin_id = val


# ============================================================
# 29. DRAGON DUELS (ERKIN AJDARLAR DUELI)
# ============================================================
class DragonDuel(Base):
    __tablename__ = "dragon_duels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    challenger_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    challenger_dragon_id = Column(Integer, ForeignKey("dragons.id"), nullable=False)
    defender_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    defender_dragon_id = Column(Integer, ForeignKey("dragons.id"), nullable=True)
    status = Column(String(30), default="pending", index=True)  # pending, completed, rejected, cancelled, open_lobby
    winner_dragon_id = Column(Integer, nullable=True)
    winner_user_id = Column(Integer, nullable=True)
    duel_log = Column(Text, default="")
    is_open_lobby = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    challenger = relationship("User", foreign_keys=[challenger_user_id])
    defender = relationship("User", foreign_keys=[defender_user_id])
    challenger_dragon = relationship("Dragon", foreign_keys=[challenger_dragon_id])
    defender_dragon = relationship("Dragon", foreign_keys=[defender_dragon_id])


# ============================================================
# 30. DAILY DRAGON TOURNAMENTS (KUNLIK AVTOMATIK AJDARLAR TURNIRI)
# ============================================================
class DailyDragonTournament(Base):
    __tablename__ = "daily_dragon_tournaments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tourney_date = Column(String(20), nullable=False, index=True)
    status = Column(String(30), default="registration", index=True)  # registration, in_progress, completed
    bracket_json = Column(Text, default="{}")
    champion_dragon_id = Column(Integer, nullable=True)
    champion_dragon_name = Column(String(100), nullable=True)
    champion_user_id = Column(Integer, nullable=True)
    champion_user_name = Column(String(100), nullable=True)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    concluded_at = Column(DateTime, nullable=True)

    participants = relationship("DailyDragonTournamentParticipant", back_populates="tournament", cascade="all, delete-orphan")


class DailyDragonTournamentParticipant(Base):
    __tablename__ = "daily_dragon_tournament_participants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("daily_dragon_tournaments.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    dragon_id = Column(Integer, nullable=False)
    dragon_name = Column(String(100), nullable=False)
    dragon_power = Column(Integer, default=100)
    dragon_stage = Column(String(30), default="adult")
    is_npc = Column(Boolean, default=False)
    joined_at = Column(DateTime, default=datetime.utcnow)

    tournament = relationship("DailyDragonTournament", back_populates="participants")
    user = relationship("User")


# ============================================================
# 31. DAILY SCHEDULED EVENTS (HAR KUNLIK VOQEALAR)
# ============================================================
class DailyScheduledEvent(Base):
    __tablename__ = "daily_scheduled_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_code = Column(String(50), nullable=False, index=True)  # dragons_flight, royal_treasury, merchant_caravan, northern_threat
    event_date = Column(String(20), nullable=False, index=True)
    title = Column(String(150), nullable=False)
    status = Column(String(30), default="active", index=True)  # active, concluded
    participants_count = Column(Integer, default=0)
    winners_json = Column(Text, default="[]")
    details = Column(Text, default="")
    started_at = Column(DateTime, default=datetime.utcnow)
    concluded_at = Column(DateTime, nullable=True)

    participants = relationship("DailyEventParticipant", back_populates="event", cascade="all, delete-orphan")


class DailyEventParticipant(Base):
    __tablename__ = "daily_event_participants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(Integer, ForeignKey("daily_scheduled_events.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    reward_given = Column(Boolean, default=False)
    reward_details = Column(Text, default="")
    joined_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_daily_event_user"),
    )

    event = relationship("DailyScheduledEvent", back_populates="participants")
    user = relationship("User")


# ============================================================
# 32. GUILDS (GILDIYALAR / BIRODARLIKLAR)
# ============================================================
class Guild(Base):
    __tablename__ = "guilds"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(64), unique=True, nullable=False, index=True)
    tag = Column(String(10), unique=True, nullable=False, index=True)  # masalan: [TITAN], [WOLF]
    description = Column(String(255), default="")
    banner = Column(String(30), default="🛡️")
    leader_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    level = Column(Integer, default=1)
    xp = Column(Integer, default=0)
    prestige = Column(Integer, default=0)
    max_members = Column(Integer, default=15)
    recruiting_type = Column(String(20), default="open")  # 'open', 'apply', 'closed'
    is_active = Column(Boolean, default=True, index=True)
    treasury_gold = Column(BigInteger, default=0)
    treasury_iron = Column(BigInteger, default=0)
    active_buff_type = Column(String(50), nullable=True)  # feast, armament, quest_boost
    active_buff_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    # Aloqalar
    leader = relationship("User", foreign_keys=[leader_id])
    members = relationship("GuildMember", back_populates="guild", cascade="all, delete-orphan")
    applications = relationship("GuildApplication", back_populates="guild", cascade="all, delete-orphan")
    logs = relationship("GuildLog", back_populates="guild", cascade="all, delete-orphan")
    quests = relationship("GuildQuest", back_populates="guild", cascade="all, delete-orphan")


class GuildMember(Base):
    __tablename__ = "guild_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False, index=True)
    role = Column(String(20), default="member", nullable=False, index=True)  # master, deputy, officer, member
    daily_xp_contributed = Column(Integer, default=0)
    total_xp_contributed = Column(Integer, default=0)
    daily_deposited_gold = Column(BigInteger, default=0)
    daily_deposited_iron = Column(BigInteger, default=0)
    last_deposit_date = Column(String(10), default="")
    total_deposited_gold = Column(BigInteger, default=0)
    total_deposited_iron = Column(BigInteger, default=0)
    joined_at = Column(DateTime, default=datetime.utcnow)

    guild = relationship("Guild", back_populates="members")
    user = relationship("User", back_populates="guild_membership")


class GuildApplication(Base):
    __tablename__ = "guild_applications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    status = Column(String(20), default="pending", nullable=False, index=True)  # pending, accepted, rejected, cancelled
    created_at = Column(DateTime, default=datetime.utcnow)

    guild = relationship("Guild", back_populates="applications")
    user = relationship("User")


class GuildCooldown(Base):
    __tablename__ = "guild_cooldowns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    cooldown_type = Column(String(30), default="leave_rejoin", nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")


class GuildLog(Base):
    __tablename__ = "guild_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action = Column(String(50), nullable=False)  # create, join, leave, kick, promote, demote, transfer_master, disband, settings
    details = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    guild = relationship("Guild", back_populates="logs")
    user = relationship("User")


class GuildQuest(Base):
    __tablename__ = "guild_quests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=False, index=True)
    quest_code = Column(String(50), nullable=False)
    title = Column(String(100), default="")
    target_count = Column(Integer, default=10)
    current_count = Column(Integer, default=0)
    reward_xp = Column(Integer, default=500)
    reward_prestige = Column(Integer, default=20)
    is_completed = Column(Boolean, default=False)
    reset_date = Column(String(10), nullable=False)  # YYYY-MM-DD
    created_at = Column(DateTime, default=datetime.utcnow)

    guild = relationship("Guild", back_populates="quests")
    progress = relationship("GuildQuestProgress", back_populates="quest", cascade="all, delete-orphan")


class GuildQuestProgress(Base):
    __tablename__ = "guild_quest_progress"

    id = Column(Integer, primary_key=True, autoincrement=True)
    quest_id = Column(Integer, ForeignKey("guild_quests.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    progress_count = Column(Integer, default=0)
    reward_claimed = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("quest_id", "user_id", name="uq_guild_quest_user"),
    )

    quest = relationship("GuildQuest", back_populates="progress")
    user = relationship("User")


class GuildTreasuryTransaction(Base):
    __tablename__ = "guild_treasury_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guild_id = Column(Integer, ForeignKey("guilds.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    tx_type = Column(String(50), nullable=False, index=True)  # deposit_gold, deposit_iron, spend_feast, spend_armament, spend_bounty
    amount_gold = Column(BigInteger, default=0)
    amount_iron = Column(BigInteger, default=0)
    details = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    guild = relationship("Guild")
    user = relationship("User")


# ============================================================
# 36. SYSTEM ERROR LOGS & AUDIT (XATOLIKLAR VA BAGLAR JURNALI)
# ============================================================
class SystemErrorLog(Base):
    __tablename__ = "system_error_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    fingerprint = Column(String(64), index=True, nullable=False)
    source = Column(String(20), default="bot", index=True)  # bot, miniapp, api, support
    error_type = Column(String(100), default="UnknownError", index=True)
    error_message = Column(Text, default="")
    handler_name = Column(String(100), default="unknown")
    user_telegram_id = Column(BigInteger, nullable=True, index=True)  # Strictly user ID only, never name
    stack_trace = Column(Text, default="")
    occurrence_count = Column(Integer, default=1)

    first_seen_at = Column(DateTime, default=datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.utcnow, index=True)
    last_notified_at = Column(DateTime, nullable=True)

    is_resolved = Column(Boolean, default=False, index=True)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by = Column(BigInteger, nullable=True)


# ============================================================
# 37. USER COSMETICS (FOYDALANUVCHI KOSMETIKA INVENTARI)
# ============================================================
class UserCosmetic(Base):
    __tablename__ = "user_cosmetics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    item_id = Column(String(50), nullable=False, index=True)  # castle_ice, dragon_shadow va h.k.
    category = Column(String(50), nullable=False, index=True) # castle_skin, dragon_skin, avatar_frame, title, effect
    is_equipped = Column(Boolean, default=False)
    acquired_at = Column(DateTime, default=datetime.utcnow)
    is_gift = Column(Boolean, default=False)
    gifted_by_telegram_id = Column(BigInteger, nullable=True)

    user = relationship("User", foreign_keys=[user_id])


# ============================================================
# 38. PAYMENT TRANSACTIONS (TO'LOVLAR VA XARIDLAR JURNALI)
# ============================================================
class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    item_id = Column(String(50), nullable=False)
    item_name = Column(String(100), nullable=False)
    provider = Column(String(30), default="telegram_stars")  # telegram_stars, manual_uzs, click, payme
    amount_stars = Column(Integer, default=0)
    amount_uzs = Column(Integer, default=0)
    status = Column(String(30), default="completed", index=True)  # completed, pending, refunded, cancelled
    idempotency_key = Column(String(100), unique=True, index=True, nullable=False)
    is_gift = Column(Boolean, default=False)
    recipient_telegram_id = Column(BigInteger, nullable=True)
    admin_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    refunded_at = Column(DateTime, nullable=True)


# ============================================================
# 39. AI MODERATION LOGS (KENGASH MASLAHATCHISI XAVFSIZLIK JURNALI)
# ============================================================
class AIModerationLog(Base):
    __tablename__ = "ai_moderation_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=True, index=True)
    query_text = Column(Text, nullable=False)
    category = Column(String(50), default="profanity")  # profanity, injection, abuse
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User", foreign_keys=[user_id])


# ============================================================
# 40. USER ACHIEVEMENTS (YUTUQLAR TIZIMI)
# ============================================================
class UserAchievement(Base):
    __tablename__ = "user_achievements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=True, index=True)
    achievement_code = Column(String(50), nullable=False, index=True)
    title = Column(String(100), nullable=False)
    reward_gold = Column(Integer, default=0)
    reward_iron = Column(Integer, default=0)
    reward_food = Column(Integer, default=0)
    reward_prestige = Column(Integer, default=0)
    unlocked_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "achievement_code", name="uq_user_achievement"),
    )

    user = relationship("User", foreign_keys=[user_id])


# ============================================================
# 41. PROMO CODES (PROMO-KODLAR TIZIMI)
# ============================================================
class PromoCode(Base):
    __tablename__ = "promo_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), unique=True, nullable=False, index=True)
    reward_type = Column(String(50), default="resources")  # resources, vip, pass
    reward_gold = Column(Integer, default=0)
    reward_food = Column(Integer, default=0)
    reward_iron = Column(Integer, default=0)
    reward_prestige = Column(Integer, default=0)
    reward_vip_days = Column(Integer, default=0)
    max_uses = Column(Integer, default=100)
    current_uses = Column(Integer, default=0)
    expires_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class PromoCodeUsage(Base):
    __tablename__ = "promo_code_usages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    promo_code_id = Column(Integer, ForeignKey("promo_codes.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    used_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("promo_code_id", "user_id", name="uq_promo_code_user"),
    )

    promo = relationship("PromoCode", foreign_keys=[promo_code_id])
    user = relationship("User", foreign_keys=[user_id])


# ============================================================
# 42. MISSION CLAIMS & PROGRESS (HAFTALIK VA AJDAHO MISSIYALARI)
# ============================================================
class MissionClaim(Base):
    __tablename__ = "mission_claims"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mission_code = Column(String(64), nullable=False, index=True)
    period_key = Column(String(32), nullable=False, index=True)
    claimed_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "mission_code", "period_key", name="uq_mission_claim_period"),
    )


class MissionProgress(Base):
    __tablename__ = "mission_progress"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mission_code = Column(String(64), nullable=False, index=True)
    period_key = Column(String(32), nullable=False, index=True)
    progress = Column(Integer, default=0)

    __table_args__ = (
        UniqueConstraint("user_id", "mission_code", "period_key", name="uq_mission_progress_period"),
    )


# ============================================================
# 43. USER PROFILE EXTRAS (PROFIL STUDIYASI BEZAKLARI)
# ============================================================
class UserProfileExtra(Base):
    __tablename__ = "user_profile_extras"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    theme = Column(String(32), nullable=True)
    crest = Column(String(16), nullable=True)
    castle_name = Column(String(32), nullable=True)
    victory_message = Column(String(100), nullable=True)
    badges = Column(Text, default="[]")
    updated_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# 44. USER SECTION MEDIA (VIP BO'LIMLAR MEDIA: AJDAR, QAL'A, ARMIYA, XONADON)
# ============================================================
class UserSectionMedia(Base):
    __tablename__ = "user_section_media"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    section_key = Column(String(32), nullable=False, index=True)  # dragon, castle, army, house
    media_type = Column(String(16), nullable=False)  # photo, video, animation
    file_id = Column(String(256), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "section_key", name="uq_user_section_media"),
    )


# ============================================================
# 45. NAVAL FLEETS & BATTLES (DENGIZ JANGLARI VA FLOT)
# ============================================================
class UserFleet(Base):
    __tablename__ = "user_fleets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    sloops = Column(Integer, default=0)
    galleys = Column(Integer, default=0)
    warships = Column(Integer, default=0)
    flagships = Column(Integer, default=0)
    naval_wins = Column(Integer, default=0)
    naval_losses = Column(Integer, default=0)
    pirate_wins = Column(Integer, default=0)
    sea_plunder_gold = Column(BigInteger, default=0)
    daily_pve_date = Column(String(16), default="")
    daily_pve_count = Column(Integer, default=0)
    daily_pvp_date = Column(String(16), default="")
    daily_pvp_count = Column(Integer, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow)


class NavalBattleReport(Base):
    __tablename__ = "naval_battle_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    attacker_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    defender_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    sea_zone = Column(String(64), nullable=False)
    battle_type = Column(String(16), default="pve")  # pve | pvp
    outcome = Column(String(16), nullable=False)  # win | loss
    gold_looted = Column(Integer, default=0)
    food_looted = Column(Integer, default=0)
    iron_looted = Column(Integer, default=0)
    ships_lost_json = Column(Text, default="{}")
    summary = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


# ============================================================
# CAMPAIGN MISSIONS (VAQT LIMITLI KAMPANIYA TIZIMI — 0 P2W)
# ============================================================
class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    slug = Column(String(80), unique=True, nullable=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, default="")
    banner_image = Column(String(300), nullable=True)  # Optional Telegram file_id or URL
    status = Column(String(20), default="draft", index=True)  # draft | published | archived
    min_level = Column(Integer, default=1)
    order_index = Column(Integer, default=0)
    completion_rewards_json = Column(Text, default="{}")  # {gold, food, iron, xp, title, achievement_code, achievement_name}
    unlock_mode = Column(String(20), default="cooldown")  # cooldown | calendar
    default_cooldown_hours = Column(Integer, default=24)
    default_daily_attempts = Column(Integer, default=3)
    default_choice_cooldown_minutes = Column(Integer, default=30)
    created_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)

    missions = relationship(
        "CampaignMission",
        back_populates="campaign",
        cascade="all, delete-orphan",
        order_by="CampaignMission.order_index",
    )


class CampaignMission(Base):
    __tablename__ = "campaign_missions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    order_index = Column(Integer, nullable=False)  # 1-based
    title = Column(String(200), nullable=False)
    story_text = Column(Text, default="")
    mission_type = Column(String(30), default="story")  # story | quiz | narrative_choice | branch | riddle | combat | tribute
    options_json = Column(Text, default="[]")  # JSON list of {key, text, is_correct, outcome, gold_penalty}
    task_data_json = Column(Text, default="{}")  # JSON config for combat/tribute/riddle clues
    success_text = Column(Text, default="")  # Atmospheric conclusion on stage clear
    correct_answer = Column(String(255), nullable=True)
    cooldown_hours_override = Column(Integer, nullable=True)  # None => campaign.default_cooldown_hours
    calendar_unlock_at = Column(DateTime, nullable=True)  # UTC naive datetime (calendar mode)
    daily_attempts_override = Column(Integer, nullable=True)  # None => campaign.default_daily_attempts
    choice_cooldown_minutes_override = Column(Integer, nullable=True)  # None => campaign.default_choice_cooldown_minutes
    reward_gold = Column(Integer, default=0)
    reward_food = Column(Integer, default=0)
    reward_iron = Column(Integer, default=0)
    reward_xp = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

    campaign = relationship("Campaign", back_populates="missions")

    __table_args__ = (
        UniqueConstraint("campaign_id", "order_index", name="uq_campaign_mission_order"),
    )


class UserCampaignProgress(Base):
    __tablename__ = "user_campaign_progress"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    campaign_id = Column(Integer, ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False, index=True)
    current_mission_order = Column(Integer, default=1)
    completed_missions_count = Column(Integer, default=0)
    is_completed = Column(Boolean, default=False, index=True)
    completion_reward_claimed = Column(Boolean, default=False)
    unlock_at = Column(DateTime, nullable=True, index=True)  # UTC naive datetime when current_mission_order unlocks
    unlock_notified_for_order = Column(Integer, default=0)  # Prevents duplicate unlock notifications
    daily_wrong_attempts = Column(Integer, default=0)
    daily_attempts_date = Column(String(10), default="")  # YYYY-MM-DD in Asia/Tashkent
    choice_cooldown_until = Column(DateTime, nullable=True)  # UTC naive datetime after wrong choice
    branch_choices_json = Column(Text, default="{}")
    notify_enabled = Column(Boolean, default=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    last_completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "campaign_id", name="uq_user_campaign_progress"),
        Index("ix_ucp_notify_scan", "is_completed", "notify_enabled", "unlock_at"),
    )


# ============================================================
# PLAYER TITLES (UNVONLAR KATALOGI VA O'YINCHI UNVONLARI)
# ============================================================
class Title(Base):
    __tablename__ = "titles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    icon = Column(String(16), default="🏅")
    description = Column(Text, default="")
    rarity = Column(String(20), default="ODDIY")  # ODDIY | NOYOB | AFSONAVIY
    stat_bonus_json = Column(Text, nullable=True)  # Optional JSON e.g. {"attack": 2} or None
    created_at = Column(DateTime, default=datetime.utcnow)


class UserTitle(Base):
    __tablename__ = "user_titles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title_id = Column(Integer, ForeignKey("titles.id", ondelete="CASCADE"), nullable=False, index=True)
    unlocked_at = Column(DateTime, default=datetime.utcnow)

    title = relationship("Title", lazy="joined")

    __table_args__ = (
        UniqueConstraint("user_id", "title_id", name="uq_user_title"),
    )


# ============================================================
# 36. KING'S TOURNAMENT (7 KUNLIK INTELLEKTUAL CHEMPIONAT)
# ============================================================
class KingsTournament(Base):
    __tablename__ = "kings_tournaments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(150), default="👑 KING'S TOURNAMENT")
    status = Column(String(30), default="registration", index=True)  # registration, active, completed
    start_date = Column(String(20), nullable=False)  # YYYY-MM-DD (Dushanba)
    final_date = Column(String(20), nullable=False)  # YYYY-MM-DD (Yakshanba)
    organizer_user_id = Column(BigInteger, nullable=True)
    organizer_name = Column(String(120), default="Tashkilotchi")
    max_participants = Column(Integer, default=40)
    current_day = Column(Integer, default=0)  # 0=registration, 1..7=Mon..Sun
    current_stage_status = Column(String(20), default="pending")  # pending, open, closed
    auto_schedule = Column(Boolean, default=True)
    daily_open_hour_uzt = Column(Integer, default=19)  # 19:00 UTC+5
    daily_close_hour_uzt = Column(Integer, default=23)  # 23:00 UTC+5
    stage_started_at = Column(DateTime, nullable=True)
    stage_ends_at = Column(DateTime, nullable=True)
    tiebreaker_active = Column(Boolean, default=False)
    tiebreaker_question_json = Column(Text, default="{}")
    settings_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

    participants = relationship(
        "KingsTournamentParticipant",
        back_populates="tournament",
        cascade="all, delete-orphan",
    )


class KingsTournamentParticipant(Base):
    __tablename__ = "kings_tournament_participants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("kings_tournaments.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    telegram_id = Column(BigInteger, nullable=False, index=True)
    display_name = Column(String(150), default="")
    username = Column(String(100), nullable=True)
    status = Column(String(30), default="active", index=True)  # active, eliminated, finalist, champion
    eliminated_day = Column(Integer, nullable=True)
    total_rating_points = Column(Integer, default=0)
    total_raw_score = Column(Integer, default=0)
    total_time_seconds = Column(Float, default=0.0)
    final_rank = Column(Integer, nullable=True)  # 1..4
    awarded_title_code = Column(String(64), nullable=True)
    joined_at = Column(DateTime, default=datetime.utcnow)

    tournament = relationship("KingsTournament", back_populates="participants")
    user = relationship("User")

    __table_args__ = (
        UniqueConstraint("tournament_id", "user_id", name="uq_kt_tournament_user"),
    )


class KingsTournamentDayProgress(Base):
    __tablename__ = "kings_tournament_day_progress"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("kings_tournaments.id", ondelete="CASCADE"), nullable=False, index=True)
    participant_id = Column(Integer, ForeignKey("kings_tournament_participants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    day_number = Column(Integer, nullable=False, index=True)  # 1..7
    stage_code = Column(String(40), nullable=False)
    raw_score = Column(Integer, default=0)
    correct_count = Column(Integer, default=0)
    wrong_count = Column(Integer, default=0)
    questions_answered = Column(Integer, default=0)
    time_spent_seconds = Column(Float, default=0.0)
    rating_points = Column(Integer, default=0)
    daily_rank = Column(Integer, nullable=True)
    advanced = Column(Boolean, default=False)
    completed = Column(Boolean, default=False)
    tiebreaker_score = Column(Integer, default=0)
    tiebreaker_time = Column(Float, default=0.0)
    state_json = Column(Text, default="{}")
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("tournament_id", "participant_id", "day_number", name="uq_kt_participant_day"),
    )


class KingsTournamentSubmission(Base):
    __tablename__ = "kings_tournament_submissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tournament_id = Column(Integer, ForeignKey("kings_tournaments.id", ondelete="CASCADE"), nullable=False, index=True)
    participant_id = Column(Integer, ForeignKey("kings_tournament_participants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    day_number = Column(Integer, nullable=False, index=True)
    round_number = Column(Integer, default=1)
    question_index = Column(Integer, default=0)
    answer_text = Column(Text, default="")
    is_correct = Column(Boolean, default=False)
    points_earned = Column(Integer, default=0)
    response_time_seconds = Column(Float, default=0.0)
    submitted_at = Column(DateTime, default=datetime.utcnow)












