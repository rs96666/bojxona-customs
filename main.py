



import os
import threading
from datetime import date
from flask import Flask
import telebot
from telebot import types

# =====================================
# CUSTOMS RULES — UZBEKISTAN
# Данные для версии на 15.12.2026
# =====================================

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

# Минимум за кг пока рассчитывается от полного веса.
# Эту основу необходимо дополнительно подтвердить
# по официальному порядку применения ставки.

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в Environment Variables")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

users = {}

METHODS = ["air", "rail", "road", "courier", "post"]

TEXT = {
    "ru": {
        "welcome": "Добро пожаловать в CustomsUZ!\n\nВыберите язык:",
        "method": "Выберите способ ввоза:",
        "air": "✈️ Самолёт — в багаже",
        "rail": "🚆 Поезд / водный транспорт",
        "road": "🚗 Автомобиль / пешком",
        "courier": "📦 Международный курьер",
        "post": "✉️ Международная почта",
        "price": "Введите таможенную стоимость товара в долларах США.\n\nДля почты и курьера учитывайте доставку, если она включается в таможенную стоимость.",
        "weight": "Введите общий вес товара в килограммах:",
        "invalid": "Введите корректное число больше нуля.",
        "cancel": "Расчёт отменён. Для нового расчёта отправьте /start",
        "limit": "Беспошлинный лимит: ${limit:.2f}",
        "excess": "Сумма превышения: ${excess:.2f}",
        "rate": "Ставка: 30%, минимум $3 за кг",
        "payment": "Предварительный таможенный платёж: ${payment:.2f}",
        "no_payment": "По введённым данным превышения лимита нет.",
        "result_title": "РЕЗУЛЬТАТ CUSTOMSUZ",
        "warning_air": "⚠️ Для авиабагажа лимит может не применяться, если пребывание за границей было менее 3 календарных дней.",
        "warning_land": "⚠️ Для поездного, речного и автомобильного ввоза лимит может не применяться, если пребывание за границей было менее 2 календарных дней.",
        "warning_courier": "⚠️ Лимит $200 общий на одного получателя за календарный месяц. В расчёте предполагается, что он ещё не использован.",
        "warning_post": "⚠️ В расчёте предполагается, что лимит международной почты $100 доступен полностью.",
        "warning_general": "⚠️ Результат ориентировочный. Фактическую сумму определяет таможенный орган. Расчёт предполагает личное некоммерческое использование товара.",
        "again": "Для нового расчёта отправьте /start",
        "date": "Правила расчёта: {date}",
    },
    "uz": {
        "welcome": "CustomsUZ xizmatiga xush kelibsiz!\n\nTilni tanlang:",
        "method": "Olib kirish usulini tanlang:",
        "air": "✈️ Samolyot — bagajda",
        "rail": "🚆 Poyezd / suv transporti",
        "road": "🚗 Avtomobil / piyoda",
        "courier": "📦 Xalqaro kuryer",
        "post": "✉️ Xalqaro pochta",
        "price": "Tovarning bojxona qiymatini AQSh dollarida kiriting.\n\nPochta va kuryer uchun yetkazib berish xarajati bojxona qiymatiga kiritilsa, uni ham hisobga oling.",
        "weight": "Tovarning umumiy og‘irligini kilogrammda kiriting:",
        "invalid": "Noldan katta to‘g‘ri son kiriting.",
        "cancel": "Hisoblash bekor qilindi. Yangi hisoblash uchun /start yuboring.",
        "limit": "Bojsiz limit: ${limit:.2f}",
        "excess": "Limitdan oshgan summa: ${excess:.2f}",
        "rate": "Stavka: 30%, kamida har kg uchun $3",
        "payment": "Dastlabki bojxona to‘lovi: ${payment:.2f}",
        "no_payment": "Kiritilgan ma’lumotlar bo‘yicha limitdan oshmagan.",
        "result_title": "CUSTOMSUZ NATIJASI",
        "warning_air": "⚠️ Chet elda 3 kalendar kundan kam bo‘linganda samolyot bagaji uchun limit qo‘llanmasligi mumkin.",
        "warning_land": "⚠️ Chet elda 2 kalendar kundan kam bo‘linganda poyezd, suv yoki avtomobil orqali olib kirishda limit qo‘llanmasligi mumkin.",
        "warning_courier": "⚠️ $200 limit bir kalendar oyida bir oluvchiga umumiy qo‘llanadi. Hisobda limit hali ishlatilmagan deb olinadi.",
        "warning_post": "⚠️ Hisobda xalqaro pochta uchun $100 limit to‘liq mavjud deb olinadi.",
        "warning_general": "⚠️ Natija taxminiy. Yakuniy summani bojxona organi belgilaydi. Hisob tovar shaxsiy, notijorat maqsadida olib kirilayotgan deb hisoblaydi.",
        "again": "Yangi hisoblash uchun /start yuboring.",
        "date": "Hisoblash qoidalari: {date}",
    }
}


def keyboard(items):
    kb = types.ReplyKeyboardMarkup(
        resize_keyboard=True,
        one_time_keyboard=True
    )
    for item in items:
        kb.add(item)
    return kb


def show_methods(chat_id, lang):
    kb = keyboard([TEXT[lang][m] for m in METHODS])
    bot.send_message(chat_id, TEXT[lang]["method"], reply_markup=kb)


def calculate(method, price, weight):
    limit = DUTY_FREE_LIMITS[method]
    excess = max(0, price - limit)

    if excess <= 0:
        return limit, excess, 0.0

    percentage_payment = excess * DUTY_RATE
    minimum_payment = weight * MIN_PAYMENT_PER_KG

    payment = max(percentage_payment, minimum_payment)

    return limit, excess, payment


@bot.message_handler(commands=["start"])
def start(message):
    users[message.chat.id] = {"step": "language"}

    kb = keyboard(["Русский", "O‘zbekcha"])

    bot.send_message(
        message.chat.id,
        TEXT["ru"]["welcome"],
        reply_markup=kb
    )


@bot.message_handler(commands=["cancel"])
def cancel(message):
    users.pop(message.chat.id, None)
    bot.send_message(
        message.chat.id,
        "Расчёт отменён. Отправьте /start для нового расчёта.",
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
    text = message.text.strip()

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

        bot.send_message(chat_id, TEXT[lang]["price"])
        return

    if user["step"] == "price":
        try:
            price = float(text.replace(",", "."))
            if price <= 0 or price > 100000000:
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
            if weight <= 0 or weight > 100000:
                raise ValueError
        except ValueError:
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        method = user["method"]
        price = user["price"]

        limit, excess, payment = calculate(
            method,
            price,
            weight
        )

        method_name = TEXT[lang][method]

        result = (
            f"🧾 {TEXT[lang]['result_title']}\n\n"
            f"Способ ввоза: {method_name}\n"
            f"Стоимость: ${price:.2f}\n"
            f"Вес: {weight:.2f} кг\n\n"
            f"{TEXT[lang]['limit'].format(limit=limit)}\n"
        )

        if excess > 0:
            result += (
                f"{TEXT[lang]['excess'].format(excess=excess)}\n"
                f"{TEXT[lang]['rate']}\n"
                f"{TEXT[lang]['payment'].format(payment=payment)}\n"
            )
        else:
            result += TEXT[lang]["no_payment"] + "\n"

        result += "\n" + TEXT[lang]["date"].format(date=RULES_DATE)

        if method == "air":
            result += "\n\n" + TEXT[lang]["warning_air"]

        elif method in ["rail", "road"]:
            result += "\n\n" + TEXT[lang]["warning_land"]

        elif method == "courier":
            result += "\n\n" + TEXT[lang]["warning_courier"]

        elif method == "post":
            result += "\n\n" + TEXT[lang]["warning_post"]

        result += "\n\n" + TEXT[lang]["warning_general"]

        bot.send_message(chat_id, result)
        bot.send_message(chat_id, TEXT[lang]["again"])

        users[chat_id] = {
            "lang": lang,
            "step": "method"
        }

        show_methods(chat_id, lang)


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
