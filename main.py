





import os
import threading
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from flask import Flask
import telebot
from telebot import types

# ============================================================
# CUSTOMSUZ — test version with general calculator + iPhone
# Price reference date: 15.12.2026
#
# iPhone prices: official Apple regional starting prices,
# converted to USD using the reference rates below, then +$100.
# These are BASE-CONFIGURATION estimates, not live prices.
# ============================================================

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в Environment Variables")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
users = {}

# General calculator settings retained from the previous prototype.
# These values are configurable and should be rechecked before public launch.
DUTY_FREE_LIMITS = {
    "air": Decimal("1000"),
    "rail": Decimal("500"),
    "road": Decimal("300"),
    "courier": Decimal("200"),
    "post": Decimal("100"),
}
DUTY_RATE = Decimal("0.30")
MIN_PAYMENT_PER_KG = Decimal("3.00")

# Reference FX rates, dated 14.12.2026:
# 1 USD = 3.673 AED
# 1 USD = 6.680 CNY
# Rates are fixed in this prototype; update them when refreshing Apple prices.
FX = {
    "USD": Decimal("1"),
    "AED": Decimal("3.673"),
    "CNY": Decimal("6.680"),
}
FX_DATE = "14.12.2026"
PRICE_DATE = "15.12.2026"
IPHONE_MARKUP_USD = Decimal("100")

REGIONS = {
    "uae": {"label": "🇦🇪 Дубай", "currency": "AED"},
    "china": {"label": "🇨🇳 Китай", "currency": "CNY"},
    "usa": {"label": "🇺🇸 Америка", "currency": "USD"},
}

# Official Apple starting prices for the base storage configuration.
# UAE: Apple UAE; China: Apple China; USA: Apple US.
# iPhone 17 Pro prices use Apple's official launch pricing where the
# models are no longer listed in the current buy-iphone catalogue.
# 18 standard and 18e are not listed because Apple has not published
# official prices for those models as of the reference date.
IPHONE_MODELS = {
    "17e": {
        "label": "iPhone 17e",
        "storage": "256 GB",
        "prices": {"uae": Decimal("2999"), "china": Decimal("5299"), "usa": Decimal("699")},
        "sources": {
            "uae": "https://www.apple.com/ae/shop/buy-iphone",
            "china": "https://www.apple.com.cn/shop/buy-iphone",
            "usa": "https://www.apple.com/shop/buy-iphone",
        },
    },
    "17": {
        "label": "iPhone 17",
        "storage": "256 GB",
        "prices": {"uae": Decimal("3799"), "china": Decimal("6799"), "usa": Decimal("899")},
        "sources": {
            "uae": "https://www.apple.com/ae/shop/buy-iphone/iphone-17",
            "china": "https://www.apple.com.cn/shop/buy-iphone",
            "usa": "https://www.apple.com/shop/buy-iphone",
        },
    },
    "17pro": {
        "label": "iPhone 17 Pro",
        "storage": "256 GB",
        "prices": {"uae": Decimal("4699"), "china": Decimal("8999"), "usa": Decimal("1099")},
        "sources": {
            "uae": "https://www.apple.com/ae/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max/",
            "china": "https://www.apple.com.cn/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max-cn/",
            "usa": "https://www.apple.com/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max/",
        },
    },
    "17promax": {
        "label": "iPhone 17 Pro Max",
        "storage": "256 GB",
        "prices": {"uae": Decimal("5099"), "china": Decimal("9999"), "usa": Decimal("1199")},
        "sources": {
            "uae": "https://www.apple.com/ae/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max/",
            "china": "https://www.apple.com.cn/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max-cn/",
            "usa": "https://www.apple.com/newsroom/2025/09/apple-unveils-iphone-17-pro-and-iphone-17-pro-max/",
        },
    },
    "18pro": {
        "label": "iPhone 18 Pro",
        "storage": "256 GB",
        "prices": {"uae": Decimal("5099"), "china": Decimal("9999"), "usa": Decimal("1199")},
        "sources": {
            "uae": "https://www.apple.com/ae/shop/buy-iphone/iphone-18-pro",
            "china": "https://www.apple.com.cn/shop/buy-iphone/iphone-18-pro",
            "usa": "https://www.apple.com/shop/buy-iphone/iphone-18-pro",
        },
    },
    "18promax": {
        "label": "iPhone 18 Pro Max",
        "storage": "256 GB",
        "prices": {"uae": Decimal("5499"), "china": Decimal("10999"), "usa": Decimal("1299")},
        "sources": {
            "uae": "https://www.apple.com/ae/newsroom/2026/09/apple-debuts-iphone-18-pro-and-iphone-18-pro-max/",
            "china": "https://www.apple.com.cn/shop/buy-iphone/iphone-18-pro",
            "usa": "https://www.apple.com/shop/buy-iphone/iphone-18-pro",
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
        "iphone_weight": "Введите вес телефона вместе с упаковкой в килограммах (например, 0,5):",
        "invalid": "Введите корректное число больше нуля.",
        "cancel": "Расчёт отменён. Отправьте /start, чтобы начать заново.",
        "again": "Нажмите «Новый расчёт 🔄», чтобы начать следующий расчёт.",
        "new_calc": "Новый расчёт 🔄",
        "back_menu": "Главное меню 🏠",
        "limit": "Беспошлинный лимит: {value} $ 📦",
        "excess": "Сумма превышения: {value} $",
        "rate": "Ставка прототипа: 30%, минимум 3 $ за кг",
        "payment": "Предварительный таможенный платёж: {value} $ 💰",
        "no_payment": "По введённым данным превышения лимита нет.",
        "result_title": "РЕЗУЛЬТАТ CUSTOMSUZ 🧾",
        "warning_air": "Для авиабагажа лимит может не применяться, если пребывание за границей было менее 3 календарных дней.",
        "warning_land": "Для поездного, речного и автомобильного ввоза лимит может не применяться, если пребывание за границей было менее 2 календарных дней.",
        "warning_courier": "Лимит 200 $ общий на одного получателя за календарный месяц. В расчёте предполагается, что он ещё не использован.",
        "warning_post": "В расчёте предполагается, что лимит международной почты 100 $ доступен полностью.",
        "warning_general": "Расчёт предварительный. Окончательную сумму определяет таможня.",
        "iphone_price_line": "Цена Apple в регионе: {value} $",
        "iphone_markup": "Добавлено к цене: 100 $",
        "iphone_estimated": "Расчётная стоимость для калькулятора: {value} $",
        "iphone_note": "Цена взята из официального прайс-листа Apple для базовой памяти {storage}, переведена в доллары по справочному курсу от {fx_date}. К цене добавлено 100 $. Это ориентир, не официальная таможенная оценка.",
        "iphone_not_available": "Официальная цена этой модели пока не опубликована Apple. Выберите доступную модель.",
        "source": "Источник цены: {url}",
        "fx_note": "Курс для перевода: 1 USD = {rate} {currency}.",
        "not_number": "Не удалось распознать число. Пример: 0,5",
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
        "iphone_weight": "Telefon qadoq bilan birga og‘irligini kg da kiriting (masalan, 0,5):",
        "region": "iPhone xarid qilingan hududni tanlang:",
        "model": "iPhone modelini tanlang:",
        "invalid": "Noldan katta to‘g‘ri son kiriting.",
        "cancel": "Hisoblash bekor qilindi. Qayta boshlash uchun /start yuboring.",
        "again": "Yangi hisoblash uchun «Yangi hisoblash 🔄» tugmasini bosing.",
        "new_calc": "Yangi hisoblash 🔄",
        "back_menu": "Bosh menyu 🏠",
        "limit": "Bojsiz limit: {value} $ 📦",
        "excess": "Limitdan oshgan summa: {value} $",
        "rate": "Prototip stavkasi: 30%, har kg uchun kamida 3 $",
        "payment": "Dastlabki bojxona to‘lovi: {value} $ 💰",
        "no_payment": "Kiritilgan ma’lumotlar bo‘yicha limitdan oshmagan.",
        "result_title": "CUSTOMSUZ NATIJASI 🧾",
        "warning_air": "Chet elda 3 kalendar kundan kam bo‘linganda samolyot bagaji uchun limit qo‘llanmasligi mumkin.",
        "warning_land": "Chet elda 2 kalendar kundan kam bo‘linganda poyezd, suv yoki avtomobil orqali olib kirishda limit qo‘llanmasligi mumkin.",
        "warning_courier": "200 $ limit bir kalendar oyida bir oluvchiga umumiy qo‘llanadi. Hisobda limit hali ishlatilmagan deb olinadi.",
        "warning_post": "Hisobda xalqaro pochta uchun 100 $ limit to‘liq mavjud deb olinadi.",
        "warning_general": "Hisob-kitob dastlabki. Yakuniy summani bojxona organi belgilaydi.",
        "iphone_price_line": "Apple hududidagi narx: {value} $",
        "iphone_markup": "Narxga qo‘shildi: 100 $",
        "iphone_estimated": "Hisoblash uchun qiymat: {value} $",
        "iphone_note": "Narx Apple rasmiy sahifasidagi {storage} xotirali boshlang‘ich konfiguratsiyadan olindi, {fx_date} kungi ma’lumot kursida dollarga aylantirildi. Ustiga 100 $ qo‘shildi. Bu taxminiy ko‘rsatkich, rasmiy bojxona bahosi emas.",
        "iphone_not_available": "Apple ushbu model uchun rasmiy narxni hali e’lon qilmagan. Mavjud modelni tanlang.",
        "source": "Narx manbasi: {url}",
        "fx_note": "Konvertatsiya kursi: 1 USD = {rate} {currency}.",
        "not_number": "Sonni aniqlab bo‘lmadi. Masalan: 0,5",
        "language_prompt": "Tilni tanlang:",
    },
}

def D(value):
    return Decimal(str(value))

def format_number(value):
    value = D(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value == value.to_integral():
        raw = str(int(value))
    else:
        raw = f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    if "," in raw:
        whole, frac = raw.split(",", 1)
    else:
        whole, frac = raw, None
    sign = ""
    if whole.startswith("-"):
        sign, whole = "-", whole[1:]
    whole = f"{int(whole):,}".replace(",", " ")
    return sign + whole + ("," + frac if frac else "")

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

def show_language(chat_id):
    bot.send_message(
        chat_id,
        TEXT["ru"]["welcome"],
        reply_markup=keyboard(["Русский", "O‘zbekcha"], columns=2)
    )

def show_main_menu(chat_id, lang):
    kb = keyboard([
        TEXT[lang]["general"],
        TEXT[lang]["iphone"],
        TEXT[lang]["language"],
    ])
    bot.send_message(chat_id, TEXT[lang]["main_menu"], reply_markup=kb)

def show_methods(chat_id, lang, step):
    user = users[chat_id]
    user["step"] = step
    bot.send_message(
        chat_id,
        TEXT[lang]["method"],
        reply_markup=keyboard([TEXT[lang][m] for m in METHODS])
    )

def method_from_text(text, lang):
    for method in METHODS:
        if text == TEXT[lang][method]:
            return method
    return None

def calculate(method, price, weight):
    limit = DUTY_FREE_LIMITS[method]
    excess = max(Decimal("0"), price - limit)
    if excess <= 0:
        return limit, excess, Decimal("0")
    percent_payment = excess * DUTY_RATE
    minimum_payment = weight * MIN_PAYMENT_PER_KG
    return limit, excess, max(percent_payment, minimum_payment)

def get_iphone_price_usd(region_key, model_key):
    model = IPHONE_MODELS[model_key]
    currency = REGIONS[region_key]["currency"]
    local_price = model["prices"][region_key]
    if currency == "USD":
        base_usd = local_price
    else:
        base_usd = local_price / FX[currency]
    return base_usd.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), local_price, currency

def show_regions(chat_id, lang):
    buttons = [REGIONS[key]["label"] for key in REGIONS]
    bot.send_message(chat_id, TEXT[lang]["region"], reply_markup=keyboard(buttons, columns=2))
    users[chat_id]["step"] = "iphone_region"

def show_models(chat_id, lang):
    model_keys = ["17e", "17", "17pro", "17promax", "18pro", "18promax"]
    labels = [IPHONE_MODELS[k]["label"] for k in model_keys]
    bot.send_message(
        chat_id,
        TEXT[lang]["model"] + "\n\nВ каталоге пока нет официальных цен на обычные iPhone 18 и 18e."
        if lang == "ru" else
        TEXT[lang]["model"] + "\n\nOddiy iPhone 18 va 18e uchun hozircha rasmiy narx yo‘q.",
        reply_markup=keyboard(labels, columns=2)
    )
    users[chat_id]["step"] = "iphone_model"

def show_iphone_methods(chat_id, lang):
    show_methods(chat_id, lang, "iphone_method")

def finish_result(chat_id, lang, result):
    kb = keyboard([TEXT[lang]["new_calc"], TEXT[lang]["back_menu"]], columns=1)
    bot.send_message(chat_id, result, reply_markup=kb)
    users[chat_id] = {"lang": lang, "step": "after_result"}

def add_method_warning(result, method, lang):
    if method == "air":
        result += "\n\n" + TEXT[lang]["warning_air"]
    elif method in ("rail", "road"):
        result += "\n\n" + TEXT[lang]["warning_land"]
    elif method == "courier":
        result += "\n\n" + TEXT[lang]["warning_courier"]
    elif method == "post":
        result += "\n\n" + TEXT[lang]["warning_post"]
    return result

@bot.message_handler(commands=["start"])
def start(message):
    users[message.chat.id] = {"step": "language"}
    show_language(message.chat.id)

@bot.message_handler(commands=["cancel"])
def cancel(message):
    users.pop(message.chat.id, None)
    bot.send_message(
        message.chat.id,
        "Расчёт отменён. Отправьте /start, чтобы начать заново.",
        reply_markup=types.ReplyKeyboardRemove()
    )

@bot.message_handler(func=lambda m: m.text in ["Русский", "O‘zbekcha"])
def choose_language(message):
    lang = "ru" if message.text == "Русский" else "uz"
    users[message.chat.id] = {"lang": lang, "step": "main_menu"}
    show_main_menu(message.chat.id, lang)

@bot.message_handler(func=lambda m: True)
def handle_message(message):
    chat_id = message.chat.id
    if not message.text:
        return
    text = message.text.strip()
    user = users.get(chat_id)

    if not user:
        bot.send_message(chat_id, "Отправьте /start")
        return

    lang = user.get("lang", "ru")

    if text == "/start":
        start(message)
        return
    if text == "/cancel":
        cancel(message)
        return

    if user["step"] == "language":
        bot.send_message(chat_id, TEXT["ru"]["language_prompt"], reply_markup=keyboard(["Русский", "O‘zbekcha"], columns=2))
        return

    if user["step"] == "main_menu":
        if text == TEXT[lang]["general"]:
            show_methods(chat_id, lang, "general_method")
            return
        if text == TEXT[lang]["iphone"]:
            show_regions(chat_id, lang)
            return
        if text == TEXT[lang]["language"]:
            users[chat_id] = {"step": "language"}
            show_language(chat_id)
            return
        show_main_menu(chat_id, lang)
        return

    if user["step"] == "after_result":
        if text == TEXT[lang]["new_calc"]:
            show_main_menu(chat_id, lang)
            users[chat_id]["step"] = "main_menu"
            return
        if text == TEXT[lang]["back_menu"]:
            show_main_menu(chat_id, lang)
            users[chat_id]["step"] = "main_menu"
            return
        bot.send_message(chat_id, TEXT[lang]["again"])
        return

    if user["step"] in ("general_method", "iphone_method"):
        method = method_from_text(text, lang)
        if not method:
            bot.send_message(chat_id, TEXT[lang]["method"], reply_markup=keyboard([TEXT[lang][m] for m in METHODS]))
            return
        user["method"] = method
        if user["step"] == "general_method":
            user["step"] = "general_price"
            bot.send_message(chat_id, TEXT[lang]["price"])
        else:
            user["step"] = "iphone_weight"
            bot.send_message(chat_id, TEXT[lang]["iphone_weight"])
        return

    if user["step"] == "general_price":
        try:
            price = parse_decimal(text)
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
            weight = parse_decimal(text)
            if weight > Decimal("100000"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        method = user["method"]
        price = user["price"]
        limit, excess, payment = calculate(method, price, weight)

        if lang == "ru":
            result = (
                f"{TEXT[lang]['result_title']}\n\n"
                f"Способ ввоза: {TEXT[lang][method]}\n"
                f"Стоимость товара: {format_number(price)} $ 💵\n"
                f"Вес: {format_number(weight)} кг ⚖️\n\n"
                f"Беспошлинный лимит: {format_number(limit)} $ 📦\n"
            )
        else:
            result = (
                f"{TEXT[lang]['result_title']}\n\n"
                f"Olib kirish usuli: {TEXT[lang][method]}\n"
                f"Tovar qiymati: {format_number(price)} $ 💵\n"
                f"Og‘irligi: {format_number(weight)} kg ⚖️\n\n"
                f"Bojsiz limit: {format_number(limit)} $ 📦\n"
            )

        if excess > 0:
            result += (
                f"{TEXT[lang]['excess'].format(value=format_number(excess))}\n"
                f"{TEXT[lang]['rate']}\n"
                f"{TEXT[lang]['payment'].format(value=format_number(payment))}\n"
            )
        else:
            result += TEXT[lang]["no_payment"] + "\n"

        result = add_method_warning(result, method, lang)
        result += "\n\n" + TEXT[lang]["warning_general"]
        finish_result(chat_id, lang, result)
        return

    if user["step"] == "iphone_region":
        region_key = None
        for key, region in REGIONS.items():
            if text == region["label"]:
                region_key = key
                break
        if not region_key:
            show_regions(chat_id, lang)
            return
        user["region"] = region_key
        show_models(chat_id, lang)
        return

    if user["step"] == "iphone_model":
        model_key = None
        for key, model in IPHONE_MODELS.items():
            if text == model["label"]:
                model_key = key
                break
        if not model_key:
            bot.send_message(chat_id, TEXT[lang]["iphone_not_available"])
            show_models(chat_id, lang)
            return
        user["model"] = model_key
        base_usd, local_price, currency = get_iphone_price_usd(user["region"], model_key)
        estimated_price = base_usd + IPHONE_MARKUP_USD
        user["iphone_base_usd"] = base_usd
        user["iphone_price"] = estimated_price
        user["iphone_local_price"] = local_price
        user["iphone_currency"] = currency
        user["step"] = "iphone_method"
        bot.send_message(
            chat_id,
            (
                f"{IPHONE_MODELS[model_key]['label']} — {IPHONE_MODELS[model_key]['storage']}\n"
                f"{TEXT[lang]['iphone_price_line'].format(value=format_number(base_usd))}\n"
                f"{TEXT[lang]['iphone_markup']}\n"
                f"{TEXT[lang]['iphone_estimated'].format(value=format_number(estimated_price))}\n\n"
                f"{TEXT[lang]['iphone_note'].format(storage=IPHONE_MODELS[model_key]['storage'], fx_date=FX_DATE)}\n"
                f"{TEXT[lang]['fx_note'].format(rate=format_number(FX[currency]), currency=currency)}\n"
                f"{TEXT[lang]['source'].format(url=IPHONE_MODELS[model_key]['sources'][user['region']])}"
            )
        )
        show_iphone_methods(chat_id, lang)
        return

    if user["step"] == "iphone_weight":
        try:
            weight = parse_decimal(text)
            if weight > Decimal("100"):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        method = user["method"]
        price = user["iphone_price"]
        limit, excess, payment = calculate(method, price, weight)
        model = IPHONE_MODELS[user["model"]]
        region = REGIONS[user["region"]]["label"]

        if lang == "ru":
            result = (
                f"{TEXT[lang]['result_title']}\n\n"
                f"Раздел: iPhone 📱\n"
                f"Модель: {model['label']} ({model['storage']})\n"
                f"Регион покупки: {region}\n"
                f"Способ ввоза: {TEXT[lang][method]}\n"
                f"Цена Apple в USD: {format_number(user['iphone_base_usd'])} $\n"
                f"Добавлено: 100 $\n"
                f"Расчётная стоимость: {format_number(price)} $ 💵\n"
                f"Вес с упаковкой: {format_number(weight)} кг ⚖️\n\n"
                f"Беспошлинный лимит: {format_number(limit)} $ 📦\n"
            )
        else:
            result = (
                f"{TEXT[lang]['result_title']}\n\n"
                f"Bo‘lim: iPhone 📱\n"
                f"Model: {model['label']} ({model['storage']})\n"
                f"Xarid hududi: {region}\n"
                f"Olib kirish usuli: {TEXT[lang][method]}\n"
                f"Apple narxi USD: {format_number(user['iphone_base_usd'])} $\n"
                f"Qo‘shildi: 100 $\n"
                f"Hisoblash qiymati: {format_number(price)} $ 💵\n"
                f"Qadoq bilan og‘irligi: {format_number(weight)} kg ⚖️\n\n"
                f"Bojsiz limit: {format_number(limit)} $ 📦\n"
            )

        if excess > 0:
            result += (
                f"{TEXT[lang]['excess'].format(value=format_number(excess))}\n"
                f"{TEXT[lang]['rate']}\n"
                f"{TEXT[lang]['payment'].format(value=format_number(payment))}\n"
            )
        else:
            result += TEXT[lang]["no_payment"] + "\n"

        result = add_method_warning(result, method, lang)
        result += "\n\n" + TEXT[lang]["warning_general"]
        finish_result(chat_id, lang, result)
        return

    bot.send_message(chat_id, "Отправьте /start")

@app.route("/")
def home():
    return "CustomsUZ is running!"

if __name__ == "__main__":
    threading.Thread(target=bot.infinity_polling, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
