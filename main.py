




import os
import threading
from flask import Flask
import telebot
from telebot import types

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
RULES_DATE = "15.12.2026"

users = {}

TEXT = {
    "ru": {
        "welcome": "Добро пожаловать в CustomsUZ!\n\nВыберите язык:",
        "method": "Выберите способ ввоза:",
        "air": "Самолёт — в багаже ✈️",
        "rail": "Поезд / водный транспорт 🚆",
        "road": "Автомобиль / пешком 🚗",
        "courier": "Международный курьер 📦",
        "post": "Международная почта ✉️",
        "price": "Введите стоимость товара в долларах США 💵",
        "weight": "Введите общий вес товара в килограммах ⚖️",
        "invalid": "Введите корректное число больше нуля.",
        "again": "Новый расчёт 🔄",
        "choose_again": "Для нового расчёта нажмите кнопку ниже.",
        "result": "РЕЗУЛЬТАТ РАСЧЁТА 🧾",
        "method_label": "Способ ввоза",
        "price_label": "Стоимость товара",
        "weight_label": "Вес",
        "limit_label": "Беспошлинный лимит",
        "excess_label": "Сумма превышения",
        "rate": "Ставка: 30%, минимум $3 за кг",
        "payment_label": "Таможенный платёж",
        "no_payment": "Превышения беспошлинного лимита нет ✅",
        "date": "Правила расчёта",
        "warning_air": "Лимит для авиабагажа может не применяться при пребывании за границей менее 3 календарных дней ⚠️",
        "warning_land": "Лимит для поездного, водного и автомобильного ввоза может не применяться при пребывании за границей менее 2 календарных дней ⚠️",
        "warning_courier": "В расчёте предполагается, что месячный лимит $200 доступен полностью ⚠️",
        "warning_post": "В расчёте предполагается, что лимит международной почты $100 доступен полностью ⚠️",
        "disclaimer": "Расчёт ориентировочный. Итоговую сумму определяет таможенный орган.",
        "cancel": "Расчёт отменён. Для начала отправьте /start.",
        "start_again": "Отправьте /start для начала работы.",
    },
    "uz": {
        "welcome": "CustomsUZ xizmatiga xush kelibsiz!\n\nTilni tanlang:",
        "method": "Olib kirish usulini tanlang:",
        "air": "Samolyot — bagajda ✈️",
        "rail": "Poyezd / suv transporti 🚆",
        "road": "Avtomobil / piyoda 🚗",
        "courier": "Xalqaro kuryer 📦",
        "post": "Xalqaro pochta ✉️",
        "price": "Tovar qiymatini AQSh dollarida kiriting 💵",
        "weight": "Tovarning umumiy og‘irligini kilogrammda kiriting ⚖️",
        "invalid": "Noldan katta to‘g‘ri son kiriting.",
        "again": "Yangi hisob-kitob 🔄",
        "choose_again": "Yangi hisob-kitob uchun quyidagi tugmani bosing.",
        "result": "HISOB-KITOB NATIJASI 🧾",
        "method_label": "Olib kirish usuli",
        "price_label": "Tovar qiymati",
        "weight_label": "Og‘irligi",
        "limit_label": "Bojsiz limit",
        "excess_label": "Limitdan oshgan summa",
        "rate": "Stavka: 30%, kamida har kg uchun $3",
        "payment_label": "Bojxona to‘lovi",
        "no_payment": "Bojsiz limitdan oshmagan ✅",
        "date": "Hisob-kitob qoidalari sanasi",
        "warning_air": "Chet elda 3 kalendar kundan kam bo‘linganda samolyot bagaji limiti qo‘llanmasligi mumkin ⚠️",
        "warning_land": "Chet elda 2 kalendar kundan kam bo‘linganda poyezd, suv yoki avtomobil limiti qo‘llanmasligi mumkin ⚠️",
        "warning_courier": "Hisobda oylik $200 limit to‘liq mavjud deb olinadi ⚠️",
        "warning_post": "Hisobda xalqaro pochta uchun $100 limit to‘liq mavjud deb olinadi ⚠️",
        "disclaimer": "Hisob taxminiy. Yakuniy summani bojxona organi belgilaydi.",
        "cancel": "Hisoblash bekor qilindi. Boshlash uchun /start yuboring.",
        "start_again": "Ishni boshlash uchun /start yuboring.",
    }
}

METHODS = ["air", "rail", "road", "courier", "post"]


def make_keyboard(items):
    keyboard = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        one_time_keyboard=True
    )
    for item in items:
        keyboard.add(item)
    return keyboard


def show_methods(chat_id, lang):
    bot.send_message(
        chat_id,
        TEXT[lang]["method"],
        reply_markup=make_keyboard(
            [TEXT[lang][m] for m in METHODS]
        )
    )


def calculate(method, price, weight):
    limit = DUTY_FREE_LIMITS[method]
    excess = max(0, price - limit)

    if excess <= 0:
        return limit, excess, 0.0

    percent_payment = excess * DUTY_RATE
    minimum_payment = weight * MIN_PAYMENT_PER_KG

    return limit, excess, max(percent_payment, minimum_payment)


@bot.message_handler(commands=["start"])
def start(message):
    users[message.chat.id] = {"step": "language"}

    bot.send_message(
        message.chat.id,
        TEXT["ru"]["welcome"],
        reply_markup=make_keyboard(["Русский", "O‘zbekcha"])
    )


@bot.message_handler(commands=["cancel"])
def cancel(message):
    users.pop(message.chat.id, None)

    bot.send_message(
        message.chat.id,
        "Расчёт отменён. Отправьте /start для начала.",
        reply_markup=types.ReplyKeyboardRemove()
    )


@bot.message_handler(func=lambda m: m.text in ["Русский", "O‘zbekcha"])
def choose_language(message):
    lang = "ru" if message.text == "Русский" else "uz"

    users[message.chat.id] = {
        "lang": lang,
        "step": "method"
    }

    show_methods(message.chat.id, lang)


@bot.message_handler(func=lambda m: True)
def handle_message(message):
    chat_id = message.chat.id
    user = users.get(chat_id)

    if not user:
        bot.send_message(chat_id, "Отправьте /start")
        return

    lang = user.get("lang", "ru")
    text = (message.text or "").strip()

    if user["step"] == "again":
        if text == TEXT[lang]["again"]:
            user["step"] = "method"
            show_methods(chat_id, lang)
        else:
            bot.send_message(
                chat_id,
                TEXT[lang]["choose_again"],
                reply_markup=make_keyboard([TEXT[lang]["again"]])
            )
        return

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

    if user["step"] == "price":
        try:
            price = float(text.replace(",", "."))
            if price <= 0:
                raise ValueError
        except ValueError:
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        user["price"] = price
        user["step"] = "weight"

        bot.send_message(chat_id, TEXT[lang]["weight"])
        return

    if user["step"] == "weight":
        try:
            weight = float(text.replace(",", "."))
            if weight <= 0:
                raise ValueError
        except ValueError:
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        method = user["method"]
        price = user["price"]

        limit, excess, payment = calculate(method, price, weight)

        result = (
            f"{TEXT[lang]['result']}\n\n"
            f"{TEXT[lang]['method_label']}: {TEXT[lang][method]}\n"
            f"{TEXT[lang]['price_label']}: ${price:.2f} 💵\n"
            f"{TEXT[lang]['weight_label']}: {weight:.2f} кг ⚖️\n\n"
            f"{TEXT[lang]['limit_label']}: ${limit:.2f} 📦\n"
        )

        if excess > 0:
            result += (
                f"{TEXT[lang]['excess_label']}: ${excess:.2f} 📊\n"
                f"{TEXT[lang]['rate']}\n"
                f"{TEXT[lang]['payment_label']}: ${payment:.2f} 💰\n"
            )
        else:
            result += TEXT[lang]["no_payment"] + "\n"

        result += f"\n{TEXT[lang]['date']}: {RULES_DATE} 📅"

        if method == "air":
            result += "\n\n" + TEXT[lang]["warning_air"]
        elif method in ["rail", "road"]:
            result += "\n\n" + TEXT[lang]["warning_land"]
        elif method == "courier":
            result += "\n\n" + TEXT[lang]["warning_courier"]
        elif method == "post":
            result += "\n\n" + TEXT[lang]["warning_post"]

        result += "\n\n" + TEXT[lang]["disclaimer"]

        bot.send_message(chat_id, result)

        # Ждём, пока пользователь сам нажмёт кнопку
        user["step"] = "again"

        bot.send_message(
            chat_id,
            TEXT[lang]["choose_again"],
            reply_markup=make_keyboard([TEXT[lang]["again"]])
        )
        return


@app.route("/")
def home():
    return "CustomsUZ is running!"


if __name__ == "__main__":
    threading.Thread(
        target=bot.infinity_polling,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
