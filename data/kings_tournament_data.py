"""
KING'S TOURNAMENT — 7 kunlik intellektual chempionat ma'lumotlari va savollar bazasi.
40 ishtirokchi • 7 kun (Dushanba -> Yakshanba) • 1 chempion.
"""
import re
from typing import Any, Dict, List, Optional, Tuple


KT_SCHEDULE: Dict[int, Dict[str, Any]] = {
    1: {
        "day": 1,
        "weekday": "Dushanba",
        "code": "grand_quiz",
        "name": "GRAND QUIZ",
        "emoji": "📝",
        "start_count": 40,
        "advance_count": 32,
        "advance_bonus_gold": 100_000,
        "advance_bonus_prestige": 100,
        "time_limit_minutes": 15,
        "question_count": 20,
        "description": (
            "20 ta Game of Thrones savoli (qiyinlik darajasi bo'yicha aralashtirilgan).\n"
            "Tavsiya etilgan vaqt: 15 daqiqa. Eng yuqori natija ko'rsatgan 32 ishtirokchi keyingi bosqichga o'tadi."
        ),
    },
    2: {
        "day": 2,
        "weekday": "Seshanba",
        "code": "character_hunt",
        "name": "CHARACTER HUNT",
        "emoji": "🕵️",
        "start_count": 32,
        "advance_count": 24,
        "advance_bonus_gold": 200_000,
        "advance_bonus_prestige": 200,
        "time_limit_minutes": 15,
        "question_count": 5,
        "description": (
            "Ishtirokchilarga personaj haqida bosqichma-bosqich ma'lumot beriladi.\n"
            "Har bir personajni imkon qadar kam ma'lumot bilan topish kerak. Eng yaxshi 24 ishtirokchi saralanadi."
        ),
    },
    3: {
        "day": 3,
        "weekday": "Chorshanba",
        "code": "quick_questions",
        "name": "QUICK QUESTIONS",
        "emoji": "⚡",
        "start_count": 24,
        "advance_count": 20,
        "advance_bonus_gold": 300_000,
        "advance_bonus_prestige": 300,
        "per_question_seconds": 15,
        "question_count": 20,
        "description": (
            "20 ta qisqa va tezkor savol. Har bir savol uchun 15 soniya ajratiladi.\n"
            "Javobning to'g'riligi va yuborilgan vaqti hisobga olinadi. Eng yaxshi 20 ishtirokchi davom etadi."
        ),
    },
    4: {
        "day": 4,
        "weekday": "Payshanba",
        "code": "riddle_chain",
        "name": "RIDDLE CHAIN",
        "emoji": "🧩",
        "start_count": 20,
        "advance_count": 12,
        "advance_bonus_gold": 450_000,
        "advance_bonus_prestige": 450,
        "time_limit_minutes": 20,
        "question_count": 7,
        "description": (
            "7 ta ketma-ket jumboqdan iborat sinov.\n"
            "Keyingi jumboq faqat oldingi savolga to'g'ri javob berilgandan keyin yuboriladi.\n"
            "Eng yaxshi 12 ishtirokchi keyingi bosqichga o'tadi."
        ),
    },
    5: {
        "day": 5,
        "weekday": "Juma",
        "code": "who_am_i",
        "name": "WHO AM I?",
        "emoji": "🎭",
        "start_count": 12,
        "advance_count": 8,
        "advance_bonus_gold": 600_000,
        "advance_bonus_prestige": 600,
        "time_limit_minutes": 20,
        "question_count": 3,
        "description": (
            "Har bir ishtirokchiga maxfiy Game of Thrones personaji belgilanadi.\n"
            "Faqat «ha» yoki «yo'q» javobli savollar berish mumkin. Kamroq savol bilan topish ustunlik beradi.\n"
            "Eng yaxshi 8 ishtirokchi saralanadi."
        ),
    },
    6: {
        "day": 6,
        "weekday": "Shanba",
        "code": "survival_challenge",
        "name": "SURVIVAL CHALLENGE",
        "emoji": "🔥",
        "start_count": 8,
        "advance_count": 4,
        "advance_bonus_gold": 800_000,
        "advance_bonus_prestige": 800,
        "max_lives": 3,
        "wrong_penalty": 15,
        "question_count": 12,
        "description": (
            "8 ishtirokchi murakkab savollar seriyasida bellashadi.\n"
            "Noto'g'ri javob uchun jarima (-15 ball) va hayot yo'qotiladi (3 ta hayotdan so'ng raunddan chiqish).\n"
            "Eng yaxshi 4 ishtirokchi Yakshanba Grand Finaliga yo'l oladi."
        ),
    },
    7: {
        "day": 7,
        "weekday": "Yakshanba",
        "code": "grand_final",
        "name": "GRAND FINAL",
        "emoji": "👑",
        "start_count": 4,
        "advance_count": 1,
        "time_limit_minutes": 30,
        "rounds": [
            {"round": 1, "code": "kings_quiz", "name": "1-raund — King's Quiz", "count": 10},
            {"round": 2, "code": "mystery_character", "name": "2-raund — Mystery Character", "count": 3},
            {"round": 3, "code": "logic_trial", "name": "3-raund — Logic Trial", "count": 3},
            {"round": 4, "code": "kings_last_question", "name": "4-raund — King's Last Question", "count": 1},
        ],
        "description": (
            "Finalda saralangan 4 nafar ishtirokchi 4 raundda bellashadi:\n"
            "• 1-raund — King's Quiz (10 ta murakkab savol)\n"
            "• 2-raund — Mystery Character (sirli personaj)\n"
            "• 3-raund — Logic Trial (mantiqiy jumboq va fikrlash)\n"
            "• 4-raund — King's Last Question (hal qiluvchi maxsus savol)"
        ),
    },
}


KT_RATING_BY_RANK = {
    1: 100,
    2: 80,
    3: 65,
}
# 4-10 o'rin -> 50 ball, qolganlar natijaga qarab 10-40 ball


KT_FINAL_TITLES: Dict[int, Dict[str, Any]] = {
    1: {
        "code": "kt_kings_champion",
        "name": "KING'S CHAMPION",
        "icon": "👑",
        "gold_reward": 5_000_000,
        "prestige_reward": 5000,
    },
    2: {
        "code": "kt_kings_hand",
        "name": "KING'S HAND",
        "icon": "✋",
        "gold_reward": 3_000_000,
        "prestige_reward": 3000,
    },
    3: {
        "code": "kt_master_of_whispers",
        "name": "MASTER OF WHISPERS",
        "icon": "🕷️",
        "gold_reward": 2_000_000,
        "prestige_reward": 2000,
    },
    4: {
        "code": "kt_royal_finalist",
        "name": "ROYAL FINALIST",
        "icon": "🏅",
        "gold_reward": 1_000_000,
        "prestige_reward": 1000,
    },
}


def normalize_answer(text: str) -> str:
    """Foydalanuvchi matnli javobini taqqoslash uchun normallashtirish."""
    s = (text or "").strip().lower()
    for ch in ("'", "‘", "’", "`", '"', "-", "_", ".", ",", "!", "?", "—"):
        s = s.replace(ch, " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def matches_aliases(user_text: str, aliases: List[str]) -> bool:
    norm = normalize_answer(user_text)
    if not norm:
        return False
    norm_compact = norm.replace(" ", "")
    for a in aliases:
        na = normalize_answer(a)
        if not na:
            continue
        if norm == na or norm_compact == na.replace(" ", ""):
            return True
        if len(na) >= 4 and (na in norm and len(norm) <= len(na) + 12):
            return True
    return False


# ============================================================
# 1-KUN: GRAND QUIZ (ARALASH QIYINLIKDAGI SAVOLLAR)
# ============================================================
# Format: (savol, variantlar, togri_index, difficulty: easy|medium|hard)
GRAND_QUIZ_EXTRA_QUESTIONS: List[Tuple[str, List[str], int, str]] = [
    ("Targaryenlar shiori qaysi so'zlardan iborat?", ["Olov va Qon", "Qish Kelmoqda", "Qarzlarimizni Doim To'laymiz"], 0, "easy"),
    ("Lannisterlarning rasmiy shiori qaysi?", ["Sherdek Bo'kir", "Qarzimni Doim To'layman", "Oltin va Qon"], 0, "hard"),
    ("Valar Morghulis iborasining ma'nosi nima?", ["Barcha insonlar o'lishi kerak", "Barcha insonlar xizmat qilishi kerak", "Olov hech qachon so'nmaydi"], 0, "medium"),
    ("Valar Dohaeris iborasi nimani anglatadi?", ["Barcha insonlar xizmat qilishi kerak", "Barcha qirollar qulaydi", "Shimol eslab qoladi"], 0, "medium"),
    ("Red Wedding qaysi qal'ada bo'lib o'tgan?", ["The Twins", "Harrenhal", "Riverrun"], 0, "easy"),
    ("Purple Weddingda kim zaharlangan?", ["Joffrey Baratheon", "Tommen Baratheon", "Tywin Lannister"], 0, "easy"),
    ("Robert Baratheon isyonini qo'zg'atgan asosiy voqea nima edi?", ["Lyanna Starkning o'g'irlanishi", "Casterly Rock qamali", "Balon Greyjoy isyoni"], 0, "medium"),
    ("Blackwater jangida Tyrion Lannister Stannis flotiga qarshi nimadan foydalangan?", ["Wildfire (Yovvoyi olov)", "Ajdarlar", "Temir zanjirli minora"], 0, "easy"),
    ("Qaysi xonadon qizil quyosh va nayzani o'z ramzi sifatida tanlagan?", ["Martell", "Dayne", "Tarth"], 0, "easy"),
    ("Qishloq va ritsarlik musobaqalarisiz tanilgan Braavosdagi qotillar jamiyati nima deb ataladi?", ["Faceless Men", "Golden Company", "Second Sons"], 0, "medium"),
    ("Aegonning Westerosni zabt etishidagi ikki singlisi-rafiqasi kimlar edi?", ["Visenya va Rhaenys", "Rhaenyra va Helaena", "Daenerys va Alyssa"], 0, "hard"),
    ("Harrenhal qal'asini kim va qaysi ajdar bilan kuydirib yuborgan?", ["Aegon I va Balerion", "Daemon va Caraxes", "Daenerys va Drogon"], 0, "hard"),
    ("Night's Watch qasamyodi qaysi so'zlar bilan boshlanadi?", ["Night gathers, and now my watch begins", "Winter is coming for all men", "For the Wall and the Realm"], 0, "hard"),
    ("Yettita Qirollikning Temir Taxtini kim va nimadan yasagan?", ["Aegon I — mag'lub dushman qilichlaridan", "Jaehaerys I — Valyriya po'latidan", "Maegor I — ajdar suyaklaridan"], 0, "medium"),
    ("Arya Stark har kecha uxlashdan oldin o'qiydigan ro'yxat nima edi?", ["Qasos ro'yxati (O'ldirmoqchi bo'lganlar)", "Qilich zarbalari", "Oila a'zolari duosi"], 0, "easy"),
    ("Bran Starkni minoradan kim itarib yuborgan?", ["Jaime Lannister", "Sandor Clegane", "Littlefinger"], 0, "easy"),
    ("Jon Snow qo'mondonlik qilgan Night's Watch qo'riqxonasi qayerda joylashgan?", ["Castle Black", "Eastwatch-by-the-Sea", "Shadow Tower"], 0, "medium"),
    ("Rhaegar Targaryen Trident jangida kim tomonidan o'ldirilgan?", ["Robert Baratheon", "Ned Stark", "Jaime Lannister"], 0, "medium"),
    ("Daenerys Targaryenga uchta ajdar tuxumini to'y sovg'asi sifatida kim bergan?", ["Illyrio Mopatis", "Jorah Mormont", "Varys"], 0, "hard"),
    ("Oberyn Martell duelda kimga qarshi jang qilgan?", ["Gregor Clegane (The Mountain)", "Sandor Clegane", "Jaime Lannister"], 0, "easy"),
    ("Sobiq Qirollik qo'riqchisi Barristan Selmyning mashhur laqabi nima?", ["Barristan the Bold", "The White Bull", "Sword of the Morning"], 0, "hard"),
    ("Arthur Dayne ning afsonaviy qilichi nima deb ataladi?", ["Dawn", "Ice", "Blackfyre"], 0, "hard"),
    ("Tyrion Lannister otasi Tywinni qanday qurol bilan o'ldirgan?", ["Arbalet (Crossbow)", "Xanjar", "Zahar"], 0, "medium"),
    ("Stannis Baratheonning qal'asi qaysi orolda joylashgan?", ["Dragonstone", "Tarth", "Driftmark"], 0, "easy"),
]


# ============================================================
# 2-KUN: CHARACTER HUNT (5 TA BOSQICHMA-BOSQICH MA'LUMOT)
# ============================================================
CHARACTER_HUNT_POOL: List[Dict[str, Any]] = [
    {
        "id": "jon_snow",
        "name": "Jon Snow",
        "aliases": ["jon snow", "jon snou", "aegon targaryen", "jon"],
        "clues": [
            "1-ishora: Men bolaligimdan Shimoldagi eng ulug' qal'ada o'sganman, ammo familiyam boshqa bolalarnikidan farq qilardi.",
            "2-ishora: Qora kiyim kiyib, qadimiy qasamyod qildim va muz devori ortidagi xavfni ko'rdim.",
            "3-ishora: Oq yungli sadoqatli qo'riqchi bo'rim bor va menga o'gay opamga berilgan ingichka qilichning sovg'achisiman.",
            "4-ishora: Lord Qo'mondon bo'lganimda xiyonat qurboni bo'ldim, ammo Olov Xudosi kuchi bilan qayta tirildim.",
            "5-ishora: Longclaw qilichi egasi, Shimol Qiroli va aslida Rhaegar Targaryenning o'g'liman.",
        ],
    },
    {
        "id": "tyrion_lannister",
        "name": "Tyrion Lannister",
        "aliases": ["tyrion", "tyrion lannister", "imp", "tirion", "tirion lannister"],
        "clues": [
            "1-ishora: Mening tug'ilishim onamning hayotiga zomin bo'lgani uchun otam meni bir umr yoqtirmadi.",
            "2-ishora: Qilichdan ko'ra kitob va aql-idrokni qurol sifatida afzal ko'raman.",
            "3-ishora: Blackwater jangida King's Landingni yovvoyi olov bilan qutqarib qoldim, yuzimda chandiq qoldi.",
            "4-ishora: Joffrey o'limida ayblanib qochdim va otamni arbalet bilan o'ldirdim.",
            "5-ishora: 'Imp' laqabli bo'yi past Lannister va Daenerys Targaryenning Qirol Qo'li.",
        ],
    },
    {
        "id": "daenerys_targaryen",
        "name": "Daenerys Targaryen",
        "aliases": ["daenerys", "daenerys targaryen", "khaleesi", "deyneris", "dany", "mother of dragons"],
        "clues": [
            "1-ishora: Men bo'ronli tunda orol qal'asida tug'ildim va bolaligimdan qochqinlikda yashadim.",
            "2-ishora: Akam meni qudratli dasht sardoriga turmushga berdi.",
            "3-ishora: Olov ichidan tirik chiqib, dunyoga uzoq asrlar ko'rilmagan uch jonzotni qaytardim.",
            "4-ishora: Astapor va Meereen shaharlarida qullarni ozod qildim — 'Mhysa' deb chaqirishdi.",
            "5-ishora: Drogon, Rhaegal va Viserionning onasi, Zanjirlarni Buzuvchi, 'Dracarys!' egasi.",
        ],
    },
    {
        "id": "arya_stark",
        "name": "Arya Stark",
        "aliases": ["arya", "arya stark", "no one"],
        "clues": [
            "1-ishora: Men tikish-bichishni emas, kamon otish va qilichbozlikni yaxshi ko'rardim.",
            "2-ishora: Ilk ustozim Braavosdan kelgan 'Suv raqsi' ustasi edi.",
            "3-ishora: Qochib yurganimda har kecha dushmanlarim ismlarini yoddan sanardim.",
            "4-ishora: Qora va Oq Uyda ko'r bo'lib, 'Hech kim' bo'lishni o'rgandim.",
            "5-ishora: Needle qilichi sohibasi, Winterfell jangida Tun Qirolini yo'q qilgan Stark qizi.",
        ],
    },
    {
        "id": "varys",
        "name": "Varys (Lord Varys)",
        "aliases": ["varys", "lord varys", "the spider", "spider", "varis"],
        "clues": [
            "1-ishora: Men Essosda tug'ilganman, bolaligimda sehrgarga sotilib, og'ir jarohat olganman.",
            "2-ishora: Mening qushinim ham, qilichim ham yo'q, lekin butun qit'ada 'kichik qushchalarim' bor.",
            "3-ishora: Bir necha qirol davrida Kichik Kengashda 'Shivirlar Ustasi' bo'ldim.",
            "4-ishora: Petyr Baelish bilan aql va fitna o'yinida doimiy raqib edim.",
            "5-ishora: Sochsiz, ipak libosli 'The Spider' laqabli josuslar boshlig'i.",
        ],
    },
    {
        "id": "jaime_lannister",
        "name": "Jaime Lannister",
        "aliases": ["jaime", "jaime lannister", "kingslayer", "jeymi", "jeymi lannister"],
        "clues": [
            "1-ishora: Men juda yosh paytimda oq plash kiygan Qirollik Qo'riqchisi bo'ldim.",
            "2-ishora: Bir umr qal'a va oilam obro'sini emas, yuragimdagi bir insonni hammadan ustun qo'ydim.",
            "3-ishora: Poytaxt aholisini yovvoyi olovdan saqlab qolish uchun o'zim qo'riqlashim kerak bo'lgan qirolni o'ldirdim.",
            "4-ishora: Asirlikda o'ng qo'limdan ayrilib, keyinroq oltin qo'l taqdim va Brienne bilan do'stlashdim.",
            "5-ishora: Cersei ning egizak akasi va 'Kingslayer' (Qirol qotili) laqabli ritsar.",
        ],
    },
    {
        "id": "petyr_baelish",
        "name": "Petyr Baelish (Littlefinger)",
        "aliases": ["petyr baelish", "littlefinger", "baelish", "petir beylish", "beylish"],
        "clues": [
            "1-ishora: Mening oilam kichik va unchalik mashhur emas, ammo yoshligimda Tully xonadoni qal'asida o'sganman.",
            "2-ishora: 'Xaos — bu narvon' degan mashhur gap menga tegishli.",
            "3-ishora: Qirollik xazinachisi (Master of Coin) lavozimida poytaxtda boylik to'pladim.",
            "4-ishora: Lysa Arrynni Oy Darvozasidan itarib yubordim va Sansani Shimolga olib ketdim.",
            "5-ishora: 'Littlefinger' laqabli, qushcha nishonli ayyor siyosatchi.",
        ],
    },
    {
        "id": "stannis_baratheon",
        "name": "Stannis Baratheon",
        "aliases": ["stannis", "stannis baratheon", "stanis"],
        "clues": [
            "1-ishora: Men Robert isyonida Storm's End qal'asini deyarli bir yil ochlikda ushlab turdim.",
            "2-ishora: Menga ishongan sobiq kontrabandachini eng yaqin maslahatchim qildim.",
            "3-ishora: Dragonstone orolida qizil libosli kohinaning maslahatiga quloq soldim.",
            "4-ishora: Blackwater jangida mag'lub bo'ldim, ammo keyinchalik Devorda Night's Watchga yordam berdim.",
            "5-ishora: 'Temir Taxtning qonuniy vorisi' deb kurashgan o'rtancha Baratheon akasi.",
        ],
    },
    {
        "id": "sandor_clegane",
        "name": "Sandor Clegane (The Hound)",
        "aliases": ["sandor clegane", "the hound", "hound", "sandor", "pes"],
        "clues": [
            "1-ishora: Bolaligimda katta akam sabab yuzimning yarmi og'ir kuyib qolgan, shuning uchun olovdan qo'rqaman.",
            "2-ishora: Men ritsar emasman va ritsarlik unvonidan nafratlanaman.",
            "3-ishora: Joffreyning shaxsiy qo'riqchisi bo'lganman, ammo Blackwater jangida qochib ketganman.",
            "4-ishora: Stark opa-singillarining ikkalasini ham qiyin vaziyatlarda himoya qilganman.",
            "5-ishora: 'The Hound' (It) laqabli, 'The Mountain'ning ukasi.",
        ],
    },
    {
        "id": "olenna_tyrell",
        "name": "Olenna Tyrell",
        "aliases": ["olenna", "olenna tyrell", "queen of thorns", "olenna tayrell"],
        "clues": [
            "1-ishora: Men Highgarden xonadonining eng aqlli va keskin tilli boshqaruvchisiman.",
            "2-ishora: Yoshligimda Targaryen shahzodasi bilan unashtirilganimni bekor qilganman.",
            "3-ishora: Nevaram Margaeryni qirolicha qilish uchun Littlefinger bilan yashirin til biriktirdim.",
            "4-ishora: O'limimdan oldin Jaime Lannisterga Joffrey zaharlanishini tan olganman.",
            "5-ishora: 'Queen of Thorns' (Tikanlar Qirolichasi) laqabli Tyrell buvisi.",
        ],
    },
]


# ============================================================
# 3-KUN: QUICK QUESTIONS (TEZKOR 15 SONIYALIK SAVOLLAR)
# ============================================================
QUICK_QUESTIONS_POOL: List[Tuple[str, List[str], int]] = [
    ("Winterfell qaysi mintaqaning poytaxti?", ["The North", "The Vale", "Dorne"], 0),
    ("Ned Starkning qilichi nomi nima?", ["Ice", "Longclaw", "Oathkeeper"], 0),
    ("Daenerysning qora ajdari kim?", ["Drogon", "Rhaegal", "Viserion"], 0),
    ("Tyrion Lannisterning ukasi/akasi kim?", ["Jaime Lannister", "Kevan Lannister", "Lancel Lannister"], 0),
    ("Starklarning oilaviy shiori nima?", ["Winter is Coming", "Fire and Blood", "Ours is the Fury"], 0),
    ("Night's Watch a'zolari qanday rangda kiyinadi?", ["Qora", "Oq", "Qizil"], 0),
    ("Westerosdagi eng katta kutubxona qayerda?", ["Citadel (Oldtown)", "Winterfell", "Dragonstone"], 0),
    ("Brienne of Tarthga Jaime bergan qilich nomi nima?", ["Oathkeeper", "Widow's Wail", "Needle"], 0),
    ("Oq Yuruvchilarni qaysi tosh o'ldira oladi?", ["Dragonglass (Obsidian)", "Granit", "Ruby"], 0),
    ("Robert Baratheonning sevimli quroli nima edi?", ["Urush bolg'asi (Warhammer)", "Kamon", "Nayza"], 0),
    ("Highgarden qaysi xonadon qal'asi?", ["Tyrell", "Martell", "Tully"], 0),
    ("Targaryenlar qaysi qadimiy imperiyadan kelib chiqqan?", ["Valyria", "Ghiscar", "Yi Ti"], 0),
    ("Braavosda joylashgan eng qudratli moliya markazi nima?", ["Temir Bank (Iron Bank)", "Oltin Bozor", "Sunspear Xazinasi"], 0),
    ("Robb Stark jangda qanday laqab olgan?", ["Young Wolf", "White Wolf", "King Slayer"], 0),
    ("Joffreyning to'yida uni zaharlagan marjonni kim olib kirgan?", ["Sansa Stark", "Arya Stark", "Cersei Lannister"], 0),
    ("Bran Starkning uch ko'zli qushi nima?", ["Three-Eyed Raven", "Blood Falcon", "White Crow"], 0),
    ("Greyjoylar yashaydigan hudud qaysi?", ["Iron Islands", "Stormlands", "The Reach"], 0),
    ("Unsullied jangchilari qaysi shaharda tayyorlangan?", ["Astapor", "Yunkai", "Meereen"], 0),
    ("Hodor aslida qaysi iborani qisqartirib aytgan?", ["Hold the door", "Help the lord", "Hide the sword"], 0),
    ("Podrick Payne kimga eng sodiq xizmatkor bo'lgan?", ["Tyrion va Brienne", "Stannis va Davos", "Ramsay va Roose"], 0),
    ("Sunspear qaysi hudud markazi?", ["Dorne", "Crownlands", "Westerlands"], 0),
    ("The Wall balandligi taxminan necha fut (kitob/serialda)?", ["700 fut", "100 fut", "3000 fut"], 0),
    ("Margaery Tyrell jami nechta qirolga turmushga chiqqan?", ["3 ta (Renly, Joffrey, Tommen)", "2 ta", "1 ta"], 0),
    ("Bronnga oxirida qaysi ulug' qal'a beriladi?", ["Highgarden", "Casterly Rock", "Riverrun"], 0),
    ("Jaime Lannister qaysi qo'lini yo'qotgan?", ["O'ng qo'lini", "Chap qo'lini", "Ikkalasini ham"], 0),
]


# ============================================================
# 4-KUN: RIDDLE CHAIN (7 TA KETMA-KET JUMBOQ)
# ============================================================
RIDDLE_CHAIN_POOL: List[Dict[str, Any]] = [
    {
        "id": "r1_king_death",
        "riddle": (
            "1-jumboq: Men to'ng'iz ovida jarohatlanib o'lgan qirolman, ammo isyonim bilan uch yuz yillik ajdarlar sulolasini taxtdan ag'darganman. Men kimman?"
        ),
        "aliases": ["robert baratheon", "robert", "qirol robert"],
        "hint": "Uning quroli — ulkan urush bolg'asi, xotini esa Cersei Lannister.",
    },
    {
        "id": "r2_city_of_gates",
        "riddle": (
            "2-jumboq: Mening qal'am ulkan oq toshdan tiklangan emas, balki tog' cho'qqisida bulutlar ustida joylashgan. U yerga chiqish uchun 'Oy Darvozasi' dan o'tish va 'Qon Darvozasi' ni yengish kerak. Bu qal'aning nomi nima?"
        ),
        "aliases": ["eyrie", "the eyrie", "ayri", "oy qalasi"],
        "hint": "Arryn xonadonining The Vale dagi qarorgohi.",
    },
    {
        "id": "r3_sword_pair",
        "riddle": (
            "3-jumboq: Men bir paytlar Shimolning buyuk Valyriya qilichi edim, ammo Tywin Lannister buyrug'i bilan eritilib, ikkita yangi qilichga aylantirildim. Mening asl nomim nima edi?"
        ),
        "aliases": ["ice", "muz", "ice qilichi"],
        "hint": "Ned Stark ishlatgan ikki qo'lli ulkan qilich (inglizcha 3 harfli so'z).",
    },
    {
        "id": "r4_dragon_ancient",
        "riddle": (
            "4-jumboq: Mening soyam butun shaharlarni qoplagan, nafasim Harrenhal toshlarini eritgan. Aegon I bilan Westerosni zabt etgan eng ulkan qora ajdarman. Mening ismim nima?"
        ),
        "aliases": ["balerion", "balerion the black dread", "qora dahshat"],
        "hint": "'The Black Dread' laqabli Targaryen ajdari.",
    },
    {
        "id": "r5_poison",
        "riddle": (
            "5-jumboq: Men chiroyli binafsharang qimmatbaho toshga o'xshayman, Sansaning soch to'rida yashiringan edim va qirol to'yida sharobga tushib bir qirolning nafasini to'xtatdim. Mening nomim nima?"
        ),
        "aliases": ["the strangler", "strangler", "bo'g'uvchi", "zahar"],
        "hint": "Inglizchada 'Bo'g'uvchi' ma'nosini beradi (The S...).",
    },
    {
        "id": "r6_three_words",
        "riddle": (
            "6-jumboq: Faceless Men ikki kishi uchrashganda bir-biriga aytadigan: 'Barcha insonlar o'lishi kerak' degan Valyriya iborasi qaysi?"
        ),
        "aliases": ["valar morghulis", "valar morgulis"],
        "hint": "Bunga javob sifatida 'Valar Dohaeris' deyiladi.",
    },
    {
        "id": "r7_three_heads",
        "riddle": (
            "7-jumboq: Qaysi ulkan inshoot Bran the Builder tomonidan qurilgan, uzunligi 300 mil va u Westerosni shimoldagi qish zulmatidan ajratib turadi?"
        ),
        "aliases": ["the wall", "wall", "devor", "qora devor"],
        "hint": "Night's Watch qo'riqlaydigan muz devor (inglizcha yoki o'zbekcha).",
    },
    {
        "id": "r8_shadow_tower",
        "riddle": (
            "8-jumboq: Varys qaysi qit'adagi shahardan kichik qushchalarni yig'adi va Tyrion bilan Jon Connington o'tgan sirli shaharlar qaysi qit'ada?"
        ),
        "aliases": ["essos", "essos qitasi"],
        "hint": "Westerosning sharqidagi ulkan qit'a.",
    },
]


# ============================================================
# 5-KUN: WHO AM I? (MAXFIY PERSONAJLAR VA HA/YO'Q XUSUSIYATLARI)
# ============================================================
WHO_AM_I_CHARACTERS: List[Dict[str, Any]] = [
    {
        "id": "wai_tyrion",
        "name": "Tyrion Lannister",
        "aliases": ["tyrion", "tyrion lannister", "tirion"],
        "traits": {
            "male": True, "female": False, "stark": False, "lannister": True,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": True,
            "dragon": False, "king_queen": False, "warrior": False, "small_council": True,
            "essos": True, "direwolf": False, "blonde": True, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_jon",
        "name": "Jon Snow",
        "aliases": ["jon snow", "jon snou", "aegon targaryen", "jon"],
        "traits": {
            "male": True, "female": False, "stark": True, "lannister": False,
            "targaryen": True, "baratheon": False, "north": True, "alive_end": True,
            "dragon": True, "king_queen": True, "warrior": True, "small_council": False,
            "essos": False, "direwolf": True, "blonde": False, "magic": True, "nights_watch": True,
        },
    },
    {
        "id": "wai_daenerys",
        "name": "Daenerys Targaryen",
        "aliases": ["daenerys", "daenerys targaryen", "khaleesi", "deyneris"],
        "traits": {
            "male": False, "female": True, "stark": False, "lannister": False,
            "targaryen": True, "baratheon": False, "north": False, "alive_end": False,
            "dragon": True, "king_queen": True, "warrior": False, "small_council": False,
            "essos": True, "direwolf": False, "blonde": True, "magic": True, "nights_watch": False,
        },
    },
    {
        "id": "wai_arya",
        "name": "Arya Stark",
        "aliases": ["arya", "arya stark"],
        "traits": {
            "male": False, "female": True, "stark": True, "lannister": False,
            "targaryen": False, "baratheon": False, "north": True, "alive_end": True,
            "dragon": False, "king_queen": False, "warrior": True, "small_council": False,
            "essos": True, "direwolf": True, "blonde": False, "magic": True, "nights_watch": False,
        },
    },
    {
        "id": "wai_cersei",
        "name": "Cersei Lannister",
        "aliases": ["cersei", "cersei lannister", "serseya"],
        "traits": {
            "male": False, "female": True, "stark": False, "lannister": True,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": False,
            "dragon": False, "king_queen": True, "warrior": False, "small_council": True,
            "essos": False, "direwolf": False, "blonde": True, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_jaime",
        "name": "Jaime Lannister",
        "aliases": ["jaime", "jaime lannister", "kingslayer", "jeymi"],
        "traits": {
            "male": True, "female": False, "stark": False, "lannister": True,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": False,
            "dragon": False, "king_queen": False, "warrior": True, "small_council": True,
            "essos": False, "direwolf": False, "blonde": True, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_sansa",
        "name": "Sansa Stark",
        "aliases": ["sansa", "sansa stark"],
        "traits": {
            "male": False, "female": True, "stark": True, "lannister": False,
            "targaryen": False, "baratheon": False, "north": True, "alive_end": True,
            "dragon": False, "king_queen": True, "warrior": False, "small_council": False,
            "essos": False, "direwolf": True, "blonde": False, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_ned",
        "name": "Eddard (Ned) Stark",
        "aliases": ["ned stark", "eddard stark", "ned", "eddard"],
        "traits": {
            "male": True, "female": False, "stark": True, "lannister": False,
            "targaryen": False, "baratheon": False, "north": True, "alive_end": False,
            "dragon": False, "king_queen": False, "warrior": True, "small_council": True,
            "essos": False, "direwolf": False, "blonde": False, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_bran",
        "name": "Bran Stark",
        "aliases": ["bran", "bran stark", "bran the broken"],
        "traits": {
            "male": True, "female": False, "stark": True, "lannister": False,
            "targaryen": False, "baratheon": False, "north": True, "alive_end": True,
            "dragon": False, "king_queen": True, "warrior": False, "small_council": False,
            "essos": False, "direwolf": True, "blonde": False, "magic": True, "nights_watch": False,
        },
    },
    {
        "id": "wai_stannis",
        "name": "Stannis Baratheon",
        "aliases": ["stannis", "stannis baratheon", "stanis"],
        "traits": {
            "male": True, "female": False, "stark": False, "lannister": False,
            "targaryen": False, "baratheon": True, "north": False, "alive_end": False,
            "dragon": False, "king_queen": True, "warrior": True, "small_council": True,
            "essos": True, "direwolf": False, "blonde": False, "magic": True, "nights_watch": False,
        },
    },
    {
        "id": "wai_samwell",
        "name": "Samwell Tarly",
        "aliases": ["samwell", "samwell tarly", "sam", "semvell"],
        "traits": {
            "male": True, "female": False, "stark": False, "lannister": False,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": True,
            "dragon": False, "king_queen": False, "warrior": False, "small_council": True,
            "essos": True, "direwolf": False, "blonde": False, "magic": False, "nights_watch": True,
        },
    },
    {
        "id": "wai_brienne",
        "name": "Brienne of Tarth",
        "aliases": ["brienne", "brienne of tarth", "brienna"],
        "traits": {
            "male": False, "female": True, "stark": False, "lannister": False,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": True,
            "dragon": False, "king_queen": False, "warrior": True, "small_council": True,
            "essos": False, "direwolf": False, "blonde": True, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_varys",
        "name": "Lord Varys",
        "aliases": ["varys", "lord varys", "the spider", "varis"],
        "traits": {
            "male": True, "female": False, "stark": False, "lannister": False,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": False,
            "dragon": False, "king_queen": False, "warrior": False, "small_council": True,
            "essos": True, "direwolf": False, "blonde": False, "magic": False, "nights_watch": False,
        },
    },
    {
        "id": "wai_melisandre",
        "name": "Melisandre",
        "aliases": ["melisandre", "red woman", "melisandra"],
        "traits": {
            "male": False, "female": True, "stark": False, "lannister": False,
            "targaryen": False, "baratheon": False, "north": False, "alive_end": False,
            "dragon": False, "king_queen": False, "warrior": False, "small_council": False,
            "essos": True, "direwolf": False, "blonde": False, "magic": True, "nights_watch": False,
        },
    },
]

WHO_AM_I_PRESET_QUESTIONS: List[Tuple[str, str]] = [
    ("male", "Erkakmi?"),
    ("female", "Ayolmi?"),
    ("stark", "Stark xonadoniga mansubmi?"),
    ("lannister", "Lannister xonadonidanmi?"),
    ("targaryen", "Targaryen qoni bormi?"),
    ("baratheon", "Baratheon xonadonidanmi?"),
    ("north", "Shimolda o'sganmi / shimollikmi?"),
    ("alive_end", "Serial oxirigacha tirik qolganmi?"),
    ("dragon", "Ajdarlar bilan bevosita bog'liqmi?"),
    ("king_queen", "Qirol yoki Qirolicha bo'lganmi?"),
    ("warrior", "Qilichboz / jangchimi?"),
    ("small_council", "Kichik Kengashda xizmat qilganmi?"),
    ("essos", "Essos qit'asida bo'lganmi?"),
    ("direwolf", "Shaxsiy bo'risi (Direwolf) bo'lganmi?"),
    ("blonde", "Sariq/och sochlimi?"),
    ("magic", "Sehr yoki g'ayritabiiy kuchga bog'liqmi?"),
    ("nights_watch", "Tungi Qorovulda xizmat qilganmi?"),
]

_KEYWORD_TO_TRAIT: List[Tuple[List[str], str]] = [
    (["erkak", "yigit", "bola", "o'g'il", "male", "man"], "male"),
    (["ayol", "qiz", "xotin", "malika", "female", "woman"], "female"),
    (["stark"], "stark"),
    (["lannister", "lanister"], "lannister"),
    (["targaryen", "targariyen"], "targaryen"),
    (["baratheon", "barateon"], "baratheon"),
    (["shimol", "winterfell", "north"], "north"),
    (["tirik", "omon", "yashab", "alive", "survive"], "alive_end"),
    (["ajdar", "dragon", "dracarys"], "dragon"),
    (["qirol", "qirolicha", "taxt", "king", "queen", "monarch"], "king_queen"),
    (["jangchi", "ritsar", "qilich", "warrior", "knight", "sword"], "warrior"),
    (["kengash", "qo'l", "council", "hand", "maester"], "small_council"),
    (["essos", "braavos", "meereen", "dothraki", "sharq"], "essos"),
    (["bo'ri", "direwolf", "wolf"], "direwolf"),
    (["sariq", "oq soch", "kumush", "blonde"], "blonde"),
    (["sehr", "jodu", "olov xudosi", "magic", "warg"], "magic"),
    (["qorovul", "devor", "night's watch", "nights watch", "wall"], "nights_watch"),
]


def evaluate_who_am_i_question(char_dict: Dict[str, Any], question_key_or_text: str) -> Tuple[Optional[bool], str]:
    """
    Who Am I bosqichida berilgan Ha/Yo'q savoliga javob qaytaradi.
    Qaytaradi: (True=HA / False=YO'Q / None=Aniq emas, izoh_matni)
    """
    traits = char_dict.get("traits", {})
    raw = (question_key_or_text or "").strip().lower()
    if raw in traits:
        val = bool(traits[raw])
        return val, "✅ HA!" if val else "❌ YO'Q!"

    for keywords, trait_key in _KEYWORD_TO_TRAIT:
        if any(kw in raw for kw in keywords):
            val = bool(traits.get(trait_key, False))
            return val, "✅ HA!" if val else "❌ YO'Q!"

    # O'lganmi teskari savol
    if any(w in raw for w in ["o'lgan", "olgan", "vafot", "halok", "dead", "died"]):
        val = not bool(traits.get("alive_end", False))
        return val, "✅ HA (vafot etgan)!" if val else "❌ YO'Q (tirik qolgan)!"

    return None, "🤷 Bu savolga aniq «Ha» yoki «Yo'q» deb javob berib bo'lmadi (urinish sanalmadi). Quyidagi tugmalardan yoki aniqroq «Ha/Yo'q» savolidan foydalaning."


# ============================================================
# 6-KUN: SURVIVAL CHALLENGE (12 TA MURAKKAB SAVOL)
# ============================================================
SURVIVAL_CHALLENGE_POOL: List[Tuple[str, List[str], int]] = [
    ("Tywin Lannisterning singlisi va Kevan Lannisterning singlisi bo'lgan, Riverrunni bosib olishda qatnashgan ayol kim?", ["Genna Lannister", "Joanna Lannister", "Myranda Royce"], 0),
    ("Night's Watch tarkibida 997-chi Lord Qo'mondon kim bo'lgan?", ["Jeor Mormont", "Qhorin Halfhand", "Brynden Rivers"], 0),
    ("Valyriya qulaganidan oldin Westerosga ko'chib o'tgan yagona ajdar minuvchi xonadon qaysi?", ["Targaryen", "Velaryon", "Celtigar"], 0),
    ("Rhaenyra Targaryenning birinchi ajdarining ismi nima edi?", ["Syrax", "Caraxes", "Meleys"], 0),
    ("Daemon Targaryen minadigan qizil ajdar qanday ataladi?", ["Caraxes", "Vhagar", "Sunfyre"], 0),
    ("Westerosda 'Qirollik Qo'riqchilari Oq Kitobi'ga ismini yozdirmagan, ammo Brienne tomonidan to'ldirilgan ritsar kim?", ["Jaime Lannister", "Barristan Selmy", "Loras Tyrell"], 0),
    ("Braavos Temir Bankining elchisi sifatida Stannis va Cersei bilan muzokara olib borgan shaxs kim?", ["Tycho Nestoris", "Illyrio Mopatis", "Xaro Xhoan Daxos"], 0),
    ("Aegonning Fathidan oldin Reach qiroli bo'lgan va olov dalasida halok bo'lgan xonadon qaysi?", ["Gardener", "Hightower", "Redwyne"], 0),
    ("Dornening qonunlariga ko'ra taxt va mulk merosi kimga o'tadi?", ["Eng katta farzandga (jinsidan qat'i nazar)", "Faqat eng katta o'g'ilga", "Faqat qirol tayinlagan kishiga"], 0),
    ("Meereen shahrida qullar xo'jayinlari tashkil qilgan niqobli isyonchilar guruhi nima deb atalardi?", ["Sons of the Harpy", "Second Sons", "Golden Company"], 0),
    ("Qaysi qal'a qadimda Blackwater daryosi quyilishida emas, balki God's Eye ko'li bo'yida qirol Harren Hoare tomonidan qurilgan?", ["Harrenhal", "Storm's End", "Moat Cailin"], 0),
    ("Robb Starkni Red Weddingda pichoqlagan va 'Lannisterlar salomini yetkazing' degan lord kim?", ["Roose Bolton", "Walder Frey", "Ramsay Bolton"], 0),
    ("Samwell Tarly Citadelda Maesterlik ta'limini boshlaganda otasidan olib ketgan Valyriya qilichi qaysi?", ["Heartsbane", "Lady Forlorn", "Blackfyre"], 0),
    ("Daenerys Targaryenni qutqarish uchun Jorah Mormontga qaysi kasallik yuqib qolgan?", ["Greyscale (Kulrang toshma)", "Bloody Flux", "Winter Fever"], 0),
    ("Theon Greyjoyga qanday haqoratli laqab berilgan edi?", ["Reek", "Worm", "Broken"], 0),
]


# ============================================================
# 7-KUN: YAKSHANBA GRAND FINAL (4 RAUND)
# ============================================================
GRAND_FINAL_QUIZ_POOL: List[Tuple[str, List[str], int]] = [
    ("Valyriya qilichi 'Blackfyre'ni birinchi bo'lib qo'lga olgan noqonuniy shahzoda kim?", ["Daemon I Blackfyre", "Aegor Rivers", "Brynden Rivers"], 0),
    ("Three-Eyed Raven (kitoblarda Bloodraven) ning asl ismi nima?", ["Brynden Rivers", "Aemon Targaryen", "Duncan the Tall"], 0),
    ("Robert isyonida Trident daryosi jangida Rhaegardan tashqari yana qaysi mashhur qo'mondon yaralangan?", ["Barristan Selmy", "Randyll Tarly", "Jon Arryn"], 0),
    ("Qaysi xonadon shiori 'Growing Strong' (Kuchayib Bormoqda)?", ["Tyrell", "Mormont", "Baratheon"], 0),
    ("Qaysi xonadon shiori 'Unbowed, Unbent, Unbroken'?", ["Martell", "Greyjoy", "Tully"], 0),
    ("Qaysi xonadon shiori 'We Do Not Sow'?", ["Greyjoy", "Bolton", "Frey"], 0),
    ("Qaysi xonadon shiori 'As High as Honor'?", ["Arryn", "Stark", "Hightower"], 0),
    ("Storm's End qal'asini qurishda afsonaga ko'ra yosh Bran Starkka yordam bergan shaxs kim?", ["Brandon the Builder", "Lann the Clever", "Durran Godsgrief"], 0),
    ("Targaryenlar qaysi yilda King's Landingni poytaxt qilib Conquest yakunini nishonlagan (AC = After Conquest)?", ["1 AC (Aegon toj kiygan yil)", "50 AC", "100 AC"], 0),
    ("Jon Connington qaysi yashirin shahzodani tarbiyalab Westerosga qaytarmoqchi bo'lgan (kitob versiyasi)?", ["Young Griff (Aegon)", "Viserys III", "Gendry"], 0),
]

GRAND_FINAL_MYSTERY_CHARACTERS: List[Dict[str, Any]] = [
    {
        "id": "gf_tywin",
        "name": "Tywin Lannister",
        "aliases": ["tywin", "tywin lannister", "tayvin"],
        "clues": [
            "1-ishora: Men yigirma yoshimdayoq Reyne va Tarbeck xonadonlarini butunlay yer bilan yakson qildim.",
            "2-ishora: Aerys II ning yigirma yillik Qirol Qo'li bo'ldim, so'ngra undan yuz o'girdim.",
            "3-ishora: Casterly Rock hukmdori, 'Rains of Castamere' qo'shig'ining sababchisi va Joffreyning bobosiman.",
        ],
    },
    {
        "id": "gf_oberyn",
        "name": "Oberyn Martell",
        "aliases": ["oberyn", "oberyn martell", "red viper", "oberin"],
        "clues": [
            "1-ishora: Men Citadelda bir necha zanjir halqasini yig'ganman, zaharlar bo'yicha mutaxassisman.",
            "2-ishora: Singlim Elia va uning farzandlari qasosini olish uchun poytaxtga keldim.",
            "3-ishora: 'Red Viper' laqabli Dorne shahzodasiman, nayza bilan The Mountainga qarshi duelga chiqdim.",
        ],
    },
    {
        "id": "gf_aemon",
        "name": "Maester Aemon",
        "aliases": ["maester aemon", "aemon", "aemon targaryen", "eymon"],
        "clues": [
            "1-ishora: Menga qirollik toji taklif qilingan, ammo ukam Aegon foydasiga undan voz kechganman.",
            "2-ishora: Qasamyod bilan zanjir taqdim va hayotimning so'nggigacha Shimol chegarasida xizmat qildim.",
            "3-ishora: Ko'r bo'lib qolgan Castle Black maesteri, Jon Snowga qarindosh Targaryen.",
        ],
    },
]

GRAND_FINAL_LOGIC_TRIALS: List[Dict[str, Any]] = [
    {
        "id": "lt1",
        "question": (
            "1-mantiq sinovi: Qora Kengash stolida uch lord o'tiribdi — Stark, Lannister va Martell. "
            "Har birining oldida bittadan xat bor: 'Oltin', 'Temir', 'Don'.\n"
            "• Starkda 'Oltin' yo'q.\n"
            "• Lannister 'Don' ham, 'Temir' ham olmagan.\n"
            "• Martellning xati 'Temir' emas.\n"
            "Savol: Starkda qaysi xat bor? (1 ta so'z yozing)"
        ),
        "aliases": ["temir", "iron"],
    },
    {
        "id": "lt2",
        "question": (
            "2-mantiq sinovi: Uchta qal'a qo'mondoni gaplashmoqda:\n"
            "• 1-qo'mondon: 'Darvozani men ochmadim.'\n"
            "• 2-qo'mondon: 'Darvozani 3-qo'mondon ochdi.'\n"
            "• 3-qo'mondon: '2-qo'mondon yolg'on gapiryapti.'\n"
            "Agar faqat BITTA qo'mondon rost gapirayotgan bo'lsa, darvozani kim ochgan? (Raqam: 1, 2 yoki 3)"
        ),
        "aliases": ["1", "1-qomondon", "bir", "birinchi"],
    },
    {
        "id": "lt3",
        "question": (
            "3-mantiq sinovi: Siz ikki eshik oldida turibsiz — biri Temir Taxtga, biri zindonga olib boradi. "
            "Har bir eshikda qo'riqchi bor: biri doim rost, biri doim yolg'on gapiradi (lekin qay biri rostgo'yligi noma'lum). "
            "Agar siz 1-qo'riqchidan: '2-qo'riqchi Temir Taxt qaysi eshikda desa, nimani ko'rsatadi?' deb so'rasangiz va u Chap eshikni ko'rsatsa, "
            "Temir Taxtga olib boradigan HAQIQIY eshik qaysi? (Chap yoki O'ng deb yozing)"
        ),
        "aliases": ["o'ng", "ong", "right"],
    },
]

KINGS_LAST_QUESTION: Dict[str, Any] = {
    "id": "klq_final",
    "question": (
        "👑 **4-RAUND — KING'S LAST QUESTION (CHEMPIONLIK SAVOLI):**\n\n"
        "Westeros tarixida eng ko'p tilga olinadigan asosiy maqol:\n"
        "«Agar sen Taxtlar O'yinini o'ynasang, yo ___ qozonasan, yo ___ qolasan — o'rtada boshqa yo'l yo'q!»\n"
        "*(Cersei Lannister Eddard Starkka aytgan mashhur jumlani yakunlovchi ikki so'zni yozing, masalan: `g'alaba o'lim` yoki `win die`)*"
    ),
    "aliases": ["g'alaba o'lim", "galaba olim", "yutasiz olasiz", "win die", "you win or you die", "win or die"],
}


TIEBREAKER_QUESTIONS: List[Tuple[str, List[str], int]] = [
    ("Hal qiluvchi savol: Aegonning Fathi qaysi yilda boshlangan deb hisoblanadi?", ["1 AC", "100 BC", "283 AC"], 0),
    ("Hal qiluvchi savol: Robb Stark qaysi qizga uylangani sabab Frey xonadoni bilan kelishuvni buzgan?", ["Talisa (kitoblarda Jeyne Westerling)", "Roslin Frey", "Ygritte"], 0),
    ("Hal qiluvchi savol: Daenerysning viseryon ajdari keyinchalik kimning boshqaruviga o'tgan?", ["Tun Qiroli (Night King)", "Jon Snow", "Euron Greyjoy"], 0),
]
