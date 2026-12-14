





import os
import threading
from flask import Flask
import telebot
from telebot import types

# =====================================
# CUSTOMSUZ
# =====================================

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в Render")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

DUTY_FREE_LIMITS = {
    "air": 1000,
    "rail": 500,
    "road": 300,
    "courier": 200,
    "post": 100,
}

DUTY_RATE = 0.30
MIN_PAYMENT_PER_KG = 3.00

users = {}

METHODS = ["air", "rail", "road", "courier", "post"]

TEXT = {
    "ru": {
        "welcome": "Добро пожаловать в CustomsUZ!\n\nВыберите язык:",
        "method": "Выберите способ ввоза:",
        "air": "Самолёт — багаж ✈️",
        "rail": "Поезд / водный транспорт 🚆",
        "road": "Автомобиль / пешком 🚗",
        "courier": "Международный курьер 📦",
        "post": "Международная почта ✉️",

        "price": "Введите стоимость товара в долларах США 💵",
        "weight": "Введите общий вес товара в килограммах ⚖️",
        "invalid": "Пожалуйста, введите корректное число больше нуля.",

        "result": "РЕЗУЛЬТАТ РАСЧЁТА 🧾",
        "method_label": "Способ ввоза",
        "price_label": "Стоимость товара",
        "weight_label": "Вес",
        "limit_label": "Беспошлинный лимит",
        "excess_label": "Сумма превышения",
        "rate_label": "Ставка",
        "payment_label": "Таможенный платёж",

        "rate": "30%, минимум $3 за кг",
        "no_payment": "Превышения беспошлинного лимита нет ✅",

        "info_title": "Важная информация ℹ️",
        "warning_air": "При пребывании за границей менее 3 календарных дней беспошлинный лимит может не применяться.",
        "warning_land": "При пребывании за границей менее 2 календарных дней беспошлинный лимит может не применяться.",
        "warning_courier": "Учитывается месячный лимит $200 на одного получателя. Расчёт предполагает, что он доступен полностью.",
        "warning_post": "Расчёт предполагает, что лимит международной почты $100 доступен полностью.",

        "disclaimer": "Расчёт предварительный. Окончательную сумму определяет таможня.",
        "again": "Новый расчёт 🔄",
        "choose_again": "Чтобы выполнить новый расчёт, нажмите кнопку ниже.",
        "cancel": "Расчёт отменён. Для начала отправьте /start.",
        "start_again": "Для начала работы отправьте /start.",
    },

    "uz": {
        "welcome": "CustomsUZ xizmatiga xush kelibsiz!\n\nTilni tanlang:",
        "method": "Olib kirish usulini tanlang:",
        "air": "Samolyot — bagaj ✈️",
        "rail": "Poyezd / suv transporti 🚆",
        "road": "Avtomobil / piyoda 🚗",
        "courier": "Xalqaro kuryer 📦",
        "post": "Xalqaro pochta ✉️",

        "price": "Tovar qiymatini AQSh dollarida kiriting 💵",
        "weight": "Tovarning umumiy og‘irligini kilogrammda kiriting ⚖️",
        "invalid": "Noldan katta to‘g‘ri son kiriting.",

        "result": "HISOB-KITOB NATIJASI 🧾",
        "method_label": "Olib kirish usuli",
        "price_label": "Tovar qiymati",
        "weight_label": "Og‘irligi",
        "limit_label": "Bojsiz limit",
        "excess_label": "Limitdan oshgan summa",
        "rate_label": "Stavka",
        "payment_label": "Bojxona to‘lovi",

        "rate": "30%, kamida har kg uchun $3",
        "no_payment": "Bojsiz limitdan oshmagan ✅",

        "info_title": "Muhim ma’lumot ℹ️",
        "warning_air": "Chet elda 3 kalendar kundan kam bo‘linganda bojsiz limit qo‘llanmasligi mumkin.",
        "warning_land": "Chet elda 2 kalendar kundan kam bo‘linganda bojsiz limit qo‘llanmasligi mumkin.",
        "warning_courier": "Bir oluvchi uchun oylik $200 limit hisobga olinadi. Hisobda limit to‘liq mavjud deb olinadi.",
        "warning_post": "Hisobda xalqaro pochta uchun $100 limit to‘liq mavjud deb olinadi.",

        "disclaimer": "Hisob-kitob taxminiy. Yakuniy summani bojxona belgilaydi.",
        "again": "Yangi hisob-kitob 🔄",
        "choose_again": "Yangi hisob-kitob uchun quyidagi tugmani bosing.",
        "cancel": "Hisoblash bekor qilindi. Boshlash uchun /start yuboring.",
        "start_again": "Ishni boshlash uchun /start yuboring.",
    }
}


# =====================================
# KEYBOARDS
# =====================================

def make_keyboard(items):
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        one_time_keyboard=True
    )

    for item in items:
        kb.add(item)

    return kb


def show_methods(chat_id, lang):
    bot.send_message(
        chat_id,
        TEXT[lang]["method"],
        reply_markup=make_keyboard(
            [TEXT[lang][method] for method in METHODS]
        )
    )


# =====================================
# CALCULATION
# =====================================

def calculate(method, price, weight):
    limit = DUTY_FREE_LIMITS[method]
    excess = max(0, price - limit)

    if excess <= 0:
        return limit, excess, 0.0

    percent_payment = excess * DUTY_RATE
    minimum_payment = weight * MIN_PAYMENT_PER_KG

    payment = max(percent_payment, minimum_payment)

    return limit, excess, payment


# =====================================
# START
# =====================================

@bot.message_handler(commands=["start"])
def start(message):
    users[message.chat.id] = {
        "step": "language"
    }

    bot.send_message(
        message.chat.id,
        TEXT["ru"]["welcome"],
        reply_markup=make_keyboard([
            "Русский",
            "O‘zbekcha"
        ])
    )


# =====================================
# CANCEL
# =====================================

@bot.message_handler(commands=["cancel"])
def cancel(message):
    users.pop(message.chat.id, None)

    bot.send_message(
        message.chat.id,
        "Расчёт отменён. Отправьте /start для начала.",
        reply_markup=types.ReplyKeyboardRemove()
    )


# =====================================
# LANGUAGE
# =====================================

@bot.message_handler(
    func=lambda m: m.text in ["Русский", "O‘zbekcha"]
)
def choose_language(message):
    lang = "ru" if message.text == "Русский" else "uz"

    users[message.chat.id] = {
        "lang": lang,
        "step": "method"
    }

    show_methods(message.chat.id, lang)


# =====================================
# MAIN HANDLER
# =====================================

@bot.message_handler(func=lambda m: True)
def handle_message(message):
    chat_id = message.chat.id
    user = users.get(chat_id)

    if not user:
        bot.send_message(
            chat_id,
            "Отправьте /start"
        )
        return

    lang = user.get("lang", "ru")
    text = (message.text or "").strip()

    # Новый расчёт
    if user["step"] == "again":

        if text == TEXT[lang]["again"]:
            user["step"] = "method"
            show_methods(chat_id, lang)

        else:
            bot.send_message(
                chat_id,
                TEXT[lang]["choose_again"],
                reply_markup=make_keyboard([
                    TEXT[lang]["again"]
                ])
            )

        return

    # Выбор способа ввоза
    if user["step"] == "method":

        selected = None

        for method in METHODS:
            if text == TEXT[lang][method]:
                selected = method
                break

        if not selected:
            show_methods(chat_id, lang)
            return

        user["method"] = selected
        user["step"] = "price"

        bot.send_message(
            chat_id,
            TEXT[lang]["price"],
            reply_markup=types.ReplyKeyboardRemove()
        )

        return

    # Ввод стоимости
    if user["step"] == "price":

        try:
            price = float(text.replace(",", "."))

            if price <= 0:
                raise ValueError

        except ValueError:
            bot.send_message(
                chat_id,
                TEXT[lang]["invalid"]
            )
            return

        user["price"] = price
        user["step"] = "weight"

        bot.send_message(
            chat_id,
            TEXT[lang]["weight"]
        )

        return

    # Ввод веса и результат
    if user["step"] == "weight":

        try:
            weight = float(text.replace(",", "."))

            if weight <= 0:
                raise ValueError

        except ValueError:
            bot.send_message(
                chat_id,
                TEXT[lang]["invalid"]
            )
            return

        method = user["method"]
        price = user["price"]

        limit, excess, payment = calculate(
            method,
            price,
            weight
        )

        # ЕДИНЫЙ ШАБЛОН ДЛЯ ВСЕХ СПОСОБОВ

        result = (
            f"{TEXT[lang]['result']}\n\n"
            f"{TEXT[lang]['method_label']}: "
            f"{TEXT[lang][method]}\n"
            f"{TEXT[lang]['price_label']}: "
            f"${price:.2f} 💵\n"
            f"{TEXT[lang]['weight_label']}: "
            f"{weight:.2f} кг ⚖️\n\n"
            f"{TEXT[lang]['limit_label']}: "
            f"${limit:.2f} 📦\n"
        )

        if excess > 0:
            result += (
                f"{TEXT[lang]['excess_label']}: "
                f"${excess:.2f}\n"
                f"{TEXT[lang]['rate_label']}: "
                f"{TEXT[lang]['rate']}\n"
                f"{TEXT[lang]['payment_label']}: "
                f"${payment:.2f} 💰\n"
            )

        else:
            result += (
                f"{TEXT[lang]['no_payment']}\n"
            )

        # Предупреждение для выбранного способа

        if method == "air":
            warning = TEXT[lang]["warning_air"]

        elif method in ["rail", "road"]:
            warning = TEXT[lang]["warning_land"]

        elif method == "courier":
            warning = TEXT[lang]["warning_courier"]

        else:
            warning = TEXT[lang]["warning_post"]

        result += (
            f"\n{TEXT[lang]['info_title']}\n"
            f"{warning}\n\n"
            f"{TEXT[lang]['disclaimer']}"
        )

        bot.send_message(
            chat_id,
            result
        )

        # Ожидание нажатия кнопки

        user["step"] = "again"

        bot.send_message(
            chat_id,
            TEXT[lang]["choose_again"],
            reply_markup=make_keyboard([
                TEXT[lang]["again"]
            ])
        )

        return


# =====================================
# RENDER HEALTH CHECK
# =====================================

@app.route("/")
def home():
    return "CustomsUZ is running!"


# =====================================
# RUN
# =====================================

if __name__ == "__main__":

    threading.Thread(
        target=bot.infinity_polling,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
