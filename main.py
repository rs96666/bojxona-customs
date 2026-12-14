import os
import threading
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from flask import Flask
import telebot
from telebot import types

# ============================================================
# CUSTOMSUZ — prototype
# IMPORTANT:
# - General calculator retains the prototype formula: 30%, min $3/kg.
# - iPhone calculator does NOT ask for weight and currently calculates
#   30% of the amount above the selected duty-free limit.
# - These rates/limits must be legally verified before public launch.
# - iPhone prices use one common USD table for Dubai, China, and USA.
# ============================================================

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в Environment Variables")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

# State is kept per Telegram user, not per group chat.
# It is still in memory: a Render restart resets unfinished calculations.
users = {}

DUTY_FREE_LIMITS = {
    "air": Decimal("1000"),
    "rail": Decimal("500"),
    "road": Decimal("300"),
    "courier": Decimal("200"),
    "post": Decimal("100"),
}
DUTY_RATE = Decimal("0.30")
MIN_PAYMENT_PER_KG = Decimal("3.00")

IPHONE_MARKUP_USD = Decimal("100")

# Region is kept as a user-selected label only. The same USD price table
# is intentionally used for Dubai, China, and the USA.
REGIONS = {
    "uae": {"label": "🇦🇪 Дубай"},
    "china": {"label": "🇨🇳 Китай"},
    "usa": {"label": "🇺🇸 США"},
}

# Common reference prices in USD for all three selected regions.
# Only storage options that exist for each model are listed.
IPHONE_MODELS = {
    "17e": {
        "label": "iPhone 17e",
        "prices": {
            "256 GB": Decimal("699"),
            "512 GB": Decimal("899"),
        },
    },
    "17": {
        "label": "iPhone 17",
        "prices": {
            "256 GB": Decimal("899"),
            "512 GB": Decimal("1099"),
        },
    },
    "17pro": {
        "label": "iPhone 17 Pro",
        "prices": {
            "256 GB": Decimal("1099"),
            "512 GB": Decimal("1299"),
            "1 TB": Decimal("1499"),
        },
    },
    "17promax": {
        "label": "iPhone 17 Pro Max",
        "prices": {
            "256 GB": Decimal("1199"),
            "512 GB": Decimal("1399"),
            "1 TB": Decimal("1599"),
            "2 TB": Decimal("1999"),
        },
    },
    "18pro": {
        "label": "iPhone 18 Pro",
        "prices": {
            "256 GB": Decimal("1199"),
            "512 GB": Decimal("1399"),
            "1 TB": Decimal("1799"),
            "2 TB": Decimal("2399"),
        },
    },
    "18promax": {
        "label": "iPhone 18 Pro Max",
        "prices": {
            "256 GB": Decimal("1299"),
            "512 GB": Decimal("1499"),
            "1 TB": Decimal("1899"),
            "2 TB": Decimal("2499"),
        },
    },
}

METHODS = ["air", "rail", "road", "courier", "post"]

TEXT = {
    "ru": {
        "welcome": "Добро пожаловать в CustomsUZ!\n\nВыберите язык:",
        "main_menu": "Выберите раздел:",
        "general": "🧮 Общий расчёт",
        "iphone": "📱 Расчёт iPhone",
        "language": "🌐 Сменить язык",
        "method": "Выберите способ ввоза:",
        "air": "✈️ Самолёт — в багаже",
        "rail": "🚆 Поезд / водный транспорт",
        "road": "🚗 Автомобиль / пешком",
        "courier": "📦 Международный курьер",
        "post": "✉️ Международная почта",
        "price": "Введите таможенную стоимость товара в долларах США:",
        "weight": "Введите общий вес товара в килограммах:",
        "region": "Выберите регион покупки iPhone:",
        "model": "Выберите модель iPhone:",
        "storage": "Выберите объём памяти:",
        "invalid": "Введите корректное число больше нуля.",
        "cancel": "Расчёт отменён. Отправьте /start, чтобы начать заново.",
        "again": "Выберите действие кнопками ниже.",
        "new_calc": "Новый расчёт 🔄",
        "back_menu": "Главное меню 🏠",
        "limit": "Беспошлинный лимит: {value} $",
        "excess": "Сумма превышения: {value} $",
        "rate": "Расчётная ставка прототипа: 30%",
        "general_rate": "Расчётная ставка прототипа: 30%, минимум 3 $ за кг",
        "payment": "Предварительный таможенный платёж: {value} $",
        "no_payment": "Превышения беспошлинного лимита нет.",
        "result_title": "РЕЗУЛЬТАТ CUSTOMSUZ",
        "warning_air": "Важно: для авиабагажа могут действовать условия по сроку пребывания за границей.",
        "warning_land": "Важно: для наземного и железнодорожного ввоза могут действовать условия по сроку пребывания за границей.",
        "warning_courier": "Расчёт предполагает, что месячный лимит получателя не использован.",
        "warning_post": "Расчёт предполагает, что лимит международной почты доступен полностью.",
        "warning_general": "Расчёт предварительный. Итоговую сумму определяет таможня.",
        "iphone_value": "Таможенная стоимость: {value} $",
        "iphone_not_available": "Для этой модели пока нет настроенных цен. Выберите другую модель.",
        "not_number": "Не удалось распознать число. Например: 0,5",
        "language_prompt": "Выберите язык:",
    },
    "uz": {
        "welcome": "CustomsUZ xizmatiga xush kelibsiz!\n\nTilni tanlang:",
        "main_menu": "Bo‘limni tanlang:",
        "general": "🧮 Umumiy hisob",
        "iphone": "📱 iPhone hisobi",
        "language": "🌐 Tilni o‘zgartirish",
        "method": "Olib kirish usulini tanlang:",
        "air": "✈️ Samolyot — bagajda",
        "rail": "🚆 Poyezd / suv transporti",
        "road": "🚗 Avtomobil / piyoda",
        "courier": "📦 Xalqaro kuryer",
        "post": "✉️ Xalqaro pochta",
        "price": "Tovarning bojxona qiymatini AQSh dollarida kiriting:",
        "weight": "Tovarning umumiy og‘irligini kilogrammda kiriting:",
        "region": "iPhone xarid qilingan hududni tanlang:",
        "model": "iPhone modelini tanlang:",
        "storage": "Xotira hajmini tanlang:",
        "invalid": "Noldan katta to‘g‘ri son kiriting.",
        "cancel": "Hisoblash bekor qilindi. Qayta boshlash uchun /start yuboring.",
        "again": "Quyidagi tugmalardan birini tanlang.",
        "new_calc": "Yangi hisoblash 🔄",
        "back_menu": "Bosh menyu 🏠",
        "limit": "Bojsiz limit: {value} $",
        "excess": "Limitdan oshgan summa: {value} $",
        "rate": "Hisoblash stavkasi (prototip): 30%",
        "general_rate": "Hisoblash stavkasi (prototip): 30%, har kg uchun kamida 3 $",
        "payment": "Dastlabki bojxona to‘lovi: {value} $",
        "no_payment": "Bojsiz limitdan oshmagan.",
        "result_title": "CUSTOMSUZ NATIJASI",
        "warning_air": "Muhim: samolyot bagaji uchun chet elda bo‘lish muddatiga oid shartlar qo‘llanishi mumkin.",
        "warning_land": "Muhim: quruqlik va temiryo‘l orqali olib kirishda chet elda bo‘lish muddatiga oid shartlar qo‘llanishi mumkin.",
        "warning_courier": "Hisobda oluvchining oylik limiti ishlatilmagan deb olinadi.",
        "warning_post": "Hisobda xalqaro pochta limiti to‘liq mavjud deb olinadi.",
        "warning_general": "Hisob-kitob dastlabki. Yakuniy summani bojxona organi belgilaydi.",
        "iphone_value": "Bojxona qiymati: {value} $",
        "iphone_not_available": "Bu model uchun narx hali sozlanmagan. Boshqa modelni tanlang.",
        "not_number": "Sonni aniqlab bo‘lmadi. Masalan: 0,5",
        "language_prompt": "Tilni tanlang:",
    },
}

def D(value):
    return Decimal(str(value))

def format_number(value):
    value = D(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    raw = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    whole, sep, frac = raw.partition(",")
    sign = ""
    if whole.startswith("-"):
        sign, whole = "-", whole[1:]
    whole = f"{int(whole):,}".replace(",", " ")
    return sign + whole + (sep + frac if sep else "")

def parse_decimal(value):
    cleaned = value.strip().replace(" ", "").replace(",", ".")
    number = Decimal(cleaned)
    if not number.is_finite() or number <= 0:
        raise InvalidOperation
    return number

def keyboard(items, columns=1):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    row = []
    for item in items:
        row.append(item)
        if len(row) >= columns:
            kb.row(*row)
            row = []
    if row:
        kb.row(*row)
    return kb

def get_user(message):
    return users.get(message.from_user.id)

def send_language(chat_id):
    bot.send_message(
        chat_id, TEXT["ru"]["welcome"],
        reply_markup=keyboard(["Русский", "O‘zbekcha"], columns=2)
    )

def show_main_menu(chat_id, user):
    lang = user["lang"]
    user["step"] = "main_menu"
    bot.send_message(
        chat_id, TEXT[lang]["main_menu"],
        reply_markup=keyboard([
            TEXT[lang]["general"], TEXT[lang]["iphone"], TEXT[lang]["language"]
        ])
    )

def show_methods(chat_id, user, step):
    lang = user["lang"]
    user["step"] = step
    bot.send_message(
        chat_id, TEXT[lang]["method"],
        reply_markup=keyboard([TEXT[lang][m] for m in METHODS])
    )

def method_from_text(value, lang):
    for method in METHODS:
        if value == TEXT[lang][method]:
            return method
    return None

def calculate_general(method, price, weight):
    limit = DUTY_FREE_LIMITS[method]
    excess = max(Decimal("0"), price - limit)
    if excess <= 0:
        return limit, excess, Decimal("0")
    return limit, excess, max(excess * DUTY_RATE, weight * MIN_PAYMENT_PER_KG)

def calculate_iphone(method, customs_value):
    # No weight prompt in the iPhone flow. This prototype therefore
    # applies the percentage calculation only. Verify legal treatment
    # of any per-kg minimum before public launch.
    limit = DUTY_FREE_LIMITS[method]
    excess = max(Decimal("0"), customs_value - limit)
    return limit, excess, excess * DUTY_RATE

def get_iphone_price_usd(region_key, model_key, storage):
    # region_key is intentionally not used for pricing: all regions share
    # the same USD reference price, as requested.
    return IPHONE_MODELS[model_key]["prices"][storage]

def show_regions(chat_id, user):
    lang = user["lang"]
    user["step"] = "iphone_region"
    bot.send_message(
        chat_id, TEXT[lang]["region"],
        reply_markup=keyboard([REGIONS[k]["label"] for k in REGIONS], columns=2)
    )

def show_models(chat_id, user):
    lang = user["lang"]
    user["step"] = "iphone_model"
    model_keys = ["17e", "17", "17pro", "17promax", "18pro", "18promax"]
    labels = [IPHONE_MODELS[k]["label"] for k in model_keys]
    note = (
        "\n\nОбычные iPhone 18 и 18e пока не добавлены."
        if lang == "ru" else
        "\n\nOddiy iPhone 18 va 18e hozircha qo‘shilmagan."
    )
    bot.send_message(chat_id, TEXT[lang]["model"] + note, reply_markup=keyboard(labels, 2))

def show_storage(chat_id, user):
    lang = user["lang"]
    model = IPHONE_MODELS[user["model"]]
    user["step"] = "iphone_storage"
    storage_options = list(model["prices"].keys())
    bot.send_message(
        chat_id,
        TEXT[lang]["storage"],
        reply_markup=keyboard(storage_options, columns=2)
    )

def show_iphone_result(chat_id, user):
    lang = user["lang"]
    method = user["method"]
    price = user["iphone_price"]
    limit, excess, payment = calculate_iphone(method, price)
    model = IPHONE_MODELS[user["model"]]
    region = REGIONS[user["region"]]["label"]

    lines = [
        f"{TEXT[lang]['result_title']}",
        "",
        f"{model['label']} — {user['storage']}",
        f"{region}",
        TEXT[lang][method],
        TEXT[lang]["iphone_value"].format(value=format_number(price)),
        "",
        TEXT[lang]["limit"].format(value=format_number(limit)),
    ]
    if excess > 0:
        lines.extend([
            TEXT[lang]["excess"].format(value=format_number(excess)),
            TEXT[lang]["rate"],
            TEXT[lang]["payment"].format(value=format_number(payment)),
        ])
    else:
        lines.append(TEXT[lang]["no_payment"])

    lines.extend(["", TEXT[lang]["warning_general"]])
    bot.send_message(
        chat_id, "\n".join(lines),
        reply_markup=keyboard([TEXT[lang]["new_calc"], TEXT[lang]["back_menu"]])
    )
    user.clear()
    user.update({"lang": lang, "step": "after_result"})

def add_method_warning(result, method, lang):
    warning_key = {
        "air": "warning_air",
        "rail": "warning_land",
        "road": "warning_land",
        "courier": "warning_courier",
        "post": "warning_post",
    }[method]
    return result + "\n\n" + TEXT[lang][warning_key]

@bot.message_handler(commands=["start"])
def start(message):
    users[message.from_user.id] = {"step": "language"}
    send_language(message.chat.id)

@bot.message_handler(commands=["cancel"])
def cancel(message):
    user = users.get(message.from_user.id)
    lang = user.get("lang", "ru") if user else "ru"
    users.pop(message.from_user.id, None)
    bot.send_message(
        message.chat.id, TEXT[lang]["cancel"],
        reply_markup=types.ReplyKeyboardRemove()
    )

@bot.message_handler(func=lambda m: bool(m.text) and m.text.strip() in ["Русский", "O‘zbekcha"] and users.get(m.from_user.id, {}).get("step") == "language")
def choose_language(message):
    lang = "ru" if message.text.strip() == "Русский" else "uz"
    users[message.from_user.id] = {"lang": lang, "step": "main_menu"}
    show_main_menu(message.chat.id, users[message.from_user.id])

@bot.message_handler(func=lambda m: True)
def handle_message(message):
    if not message.text:
        return

    chat_id = message.chat.id
    user_id = message.from_user.id
    value = message.text.strip()
    user = users.get(user_id)

    if not user:
        bot.send_message(chat_id, "Отправьте /start")
        return

    lang = user.get("lang", "ru")

    if value == "/start":
        start(message)
        return
    if value == "/cancel":
        cancel(message)
        return

    if user["step"] == "language":
        bot.send_message(
            chat_id, TEXT["ru"]["language_prompt"],
            reply_markup=keyboard(["Русский", "O‘zbekcha"], 2)
        )
        return

    if user["step"] == "main_menu":
        if value == TEXT[lang]["general"]:
            show_methods(chat_id, user, "general_method")
        elif value == TEXT[lang]["iphone"]:
            show_regions(chat_id, user)
        elif value == TEXT[lang]["language"]:
            user.clear()
            user["step"] = "language"
            send_language(chat_id)
        else:
            show_main_menu(chat_id, user)
        return

    if user["step"] == "after_result":
        if value in (TEXT[lang]["new_calc"], TEXT[lang]["back_menu"]):
            show_main_menu(chat_id, user)
        else:
            bot.send_message(chat_id, TEXT[lang]["again"])
        return

    if user["step"] in ("general_method", "iphone_method"):
        method = method_from_text(value, lang)
        if not method:
            show_methods(chat_id, user, user["step"])
            return
        user["method"] = method
        if user["step"] == "general_method":
            user["step"] = "general_price"
            bot.send_message(chat_id, TEXT[lang]["price"])
        else:
            show_iphone_result(chat_id, user)
        return

    if user["step"] == "general_price":
        try:
            price = parse_decimal(value)
            if price > Decimal("100000000"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return
        user["price"] = price
        user["step"] = "general_weight"
        bot.send_message(chat_id, TEXT[lang]["weight"])
        return

    if user["step"] == "general_weight":
        try:
            weight = parse_decimal(value)
            if weight > Decimal("100000"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        method = user["method"]
        price = user["price"]
        limit, excess, payment = calculate_general(method, price, weight)
        lines = [
            TEXT[lang]["result_title"], "",
            f"{TEXT[lang][method]}",
            f"{'Стоимость товара' if lang == 'ru' else 'Tovar qiymati'}: {format_number(price)} $",
            f"{'Вес' if lang == 'ru' else 'Og‘irligi'}: {format_number(weight)} {'кг' if lang == 'ru' else 'kg'}",
            "",
            TEXT[lang]["limit"].format(value=format_number(limit)),
        ]
        if excess > 0:
            lines.extend([
                TEXT[lang]["excess"].format(value=format_number(excess)),
                TEXT[lang]["general_rate"],
                TEXT[lang]["payment"].format(value=format_number(payment)),
            ])
        else:
            lines.append(TEXT[lang]["no_payment"])
        result = add_method_warning("\n".join(lines), method, lang)
        result += "\n\n" + TEXT[lang]["warning_general"]
        bot.send_message(
            chat_id, result,
            reply_markup=keyboard([TEXT[lang]["new_calc"], TEXT[lang]["back_menu"]])
        )
        user.clear()
        user.update({"lang": lang, "step": "after_result"})
        return

    if user["step"] == "iphone_region":
        region_key = next((k for k, r in REGIONS.items() if value == r["label"]), None)
        if not region_key:
            show_regions(chat_id, user)
            return
        user["region"] = region_key
        show_models(chat_id, user)
        return

    if user["step"] == "iphone_model":
        model_key = next((k for k, m in IPHONE_MODELS.items() if value == m["label"]), None)
        if not model_key:
            show_models(chat_id, user)
            return
        user["model"] = model_key
        show_storage(chat_id, user)
        return

    if user["step"] == "iphone_storage":
        model = IPHONE_MODELS[user["model"]]
        if value not in model["prices"]:
            show_storage(chat_id, user)
            return
        user["storage"] = value
        base_usd = get_iphone_price_usd(user["region"], user["model"], value)
        # Internal +$100 adjustment is included in customs value and is
        # deliberately not disclosed as a separate line to the customer.
        user["iphone_price"] = base_usd + IPHONE_MARKUP_USD
        user["step"] = "iphone_method"
        show_methods(chat_id, user, "iphone_method")
        return

    bot.send_message(chat_id, "Отправьте /start")

@app.route("/")
def home():
    return "CustomsUZ is running!"

if __name__ == "__main__":
    threading.Thread(target=bot.infinity_polling, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
