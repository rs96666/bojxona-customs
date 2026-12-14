


import os
import threading
from flask import Flask
import telebot
from telebot import types

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)

users = {}

TEXT = {
    "ru": {
        "language": "Выберите язык / Tilni tanlang:",
        "method": "Выберите способ ввоза:",
        "air": "✈️ Самолёт — в багаже",
        "rail": "🚆 Поезд / водный транспорт",
        "road": "🚗 Автомобиль / пешком",
        "courier": "📦 Международный курьер",
        "post": "✉️ Международная почта",
        "price": "Введите стоимость товара в долларах США:",
        "weight": "Введите общий вес посылки в килограммах:",
        "invalid": "Введите число больше нуля.",
        "result": (
            "Данные приняты!\n\n"
            "Способ ввоза: {method}\n"
            "Стоимость: ${price:.2f}\n"
            "Вес: {weight:.2f} кг\n\n"
            "⚠️ Это предварительная версия CustomsUZ.\n"
            "Точный расчёт таможенных платежей пока подключается. "
            "Не используйте этот результат для оплаты или оформления."
        ),
        "again": "Чтобы выполнить новый расчёт, отправьте /start",
        "warning": "Важно: для авиабагажа льгота может зависеть от условий поездки.",
    },
    "uz": {
        "language": "Tilni tanlang:",
        "method": "Tovarni olib kirish usulini tanlang:",
        "air": "✈️ Samolyot — bagajda",
        "rail": "🚆 Poyezd / suv transporti",
        "road": "🚗 Avtomobil / piyoda",
        "courier": "📦 Xalqaro kuryer",
        "post": "✉️ Xalqaro pochta",
        "price": "Tovar qiymatini AQSh dollarida kiriting:",
        "weight": "Jo‘natmaning umumiy og‘irligini kilogrammda kiriting:",
        "invalid": "Noldan katta son kiriting.",
        "result": (
            "Ma’lumotlar qabul qilindi!\n\n"
            "Olib kirish usuli: {method}\n"
            "Qiymati: ${price:.2f}\n"
            "Og‘irligi: {weight:.2f} kg\n\n"
            "⚠️ Bu CustomsUZ xizmatining dastlabki versiyasi.\n"
            "Bojxona to‘lovlarining aniq hisobi hali ulanmoqda. "
            "Ushbu natijadan to‘lov yoki rasmiylashtirish uchun foydalanmang."
        ),
        "again": "Yangi hisob-kitob uchun /start buyrug‘ini yuboring.",
        "warning": "Muhim: samolyot bagaji uchun imtiyoz safar shartlariga bog‘liq bo‘lishi mumkin.",
    }
}

METHODS = ["air", "rail", "road", "courier", "post"]


def show_methods(chat_id, lang):
    keyboard = types.ReplyKeyboardMarkup(
        resize_keyboard=True, one_time_keyboard=True
    )
    for method in METHODS:
        keyboard.add(TEXT[lang][method])
    bot.send_message(chat_id, TEXT[lang]["method"], reply_markup=keyboard)


@bot.message_handler(commands=["start"])
def start(message):
    users[message.chat.id] = {}
    keyboard = types.ReplyKeyboardMarkup(
        resize_keyboard=True, one_time_keyboard=True
    )
    keyboard.add("Русский", "O‘zbekcha")
    bot.send_message(
        message.chat.id,
        "Добро пожаловать в CustomsUZ!\n\n" + TEXT["ru"]["language"],
        reply_markup=keyboard
    )


@bot.message_handler(func=lambda message: message.text in ["Русский", "O‘zbekcha"])
def choose_language(message):
    lang = "ru" if message.text == "Русский" else "uz"
    users.setdefault(message.chat.id, {})["lang"] = lang
    show_methods(message.chat.id, lang)


@bot.message_handler(func=lambda message: True)
def handle_message(message):
    chat_id = message.chat.id
    user = users.setdefault(chat_id, {})
    lang = user.get("lang", "ru")
    text = message.text.strip()

    if "method" not in user:
        selected = None
        for method in METHODS:
            if text == TEXT[lang][method]:
                selected = method
                break

        if not selected:
            bot.send_message(chat_id, TEXT[lang]["method"])
            return

        user["method"] = selected
        bot.send_message(chat_id, TEXT[lang]["price"])
        return

    if "price" not in user:
        try:
            price = float(text.replace(",", "."))
            if price <= 0:
                raise ValueError()
        except ValueError:
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        user["price"] = price
        bot.send_message(chat_id, TEXT[lang]["weight"])
        return

    if "weight" not in user:
        try:
            weight = float(text.replace(",", "."))
            if weight <= 0:
                raise ValueError()
        except ValueError:
            bot.send_message(chat_id, TEXT[lang]["invalid"])
            return

        user["weight"] = weight
        method_name = TEXT[lang][user["method"]]

        result = TEXT[lang]["result"].format(
            method=method_name,
            price=user["price"],
            weight=weight
        )

        if user["method"] == "air":
            result += "\n\n" + TEXT[lang]["warning"]

        bot.send_message(chat_id, result)
        bot.send_message(chat_id, TEXT[lang]["again"])

        users[chat_id] = {"lang": lang}


@app.route("/")
def home():
    return "CustomsUZ is running!"


if __name__ == "__main__":
    threading.Thread(target=bot.infinity_polling, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
