

import os
import threading
from flask import Flask
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("BOT_TOKEN is not set")

bot = telebot.TeleBot(TOKEN)
app = Flask(__name__)
user_data = {}

@app.route("/")
def home():
    return "CustomsUZ bot is running!"

@app.route("/health")
def health():
    return {"status": "ok"}

@bot.message_handler(commands=["start"])
def start(message):
    keyboard = types.ReplyKeyboardMarkup(
        resize_keyboard=True
    )
    keyboard.add("🇷🇺 Русский", "🇺🇿 O‘zbekcha")

    bot.send_message(
        message.chat.id,
        "Добро пожаловать в CustomsUZ!\n\n"
        "Предварительный помощник по таможенным "
        "платежам в Узбекистане.\n\n"
        "Выберите язык:",
        reply_markup=keyboard
    )

@bot.message_handler(
    func=lambda m: m.text in ["🇷🇺 Русский", "🇺🇿 O‘zbekcha"]
)
def choose_language(message):
    user_data[message.chat.id] = {
        "language": message.text
    }

    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add("Международный курьер", "Международная почта")

    bot.send_message(
        message.chat.id,
        "Выберите способ доставки:",
        reply_markup=keyboard
    )

@bot.message_handler(
    func=lambda m: m.text in [
        "Международный курьер",
        "Международная почта"
    ]
)
def choose_delivery(message):
    user_data.setdefault(message.chat.id, {})[
        "delivery"
    ] = message.text

    msg = bot.send_message(
        message.chat.id,
        "Введите стоимость товара в USD:"
    )
    bot.register_next_step_handler(msg, get_price)

def get_price(message):
    try:
        price = float(message.text.replace(",", "."))
        if price <= 0:
            raise ValueError

        user_data[message.chat.id]["price"] = price

        msg = bot.send_message(
            message.chat.id,
            "Введите вес посылки в килограммах:"
        )
        bot.register_next_step_handler(msg, get_weight)

    except ValueError:
        msg = bot.send_message(
            message.chat.id,
            "Введите положительное число, например 150:"
        )
        bot.register_next_step_handler(msg, get_price)

def get_weight(message):
    try:
        weight = float(message.text.replace(",", "."))
        if weight <= 0:
            raise ValueError

        data = user_data[message.chat.id]
        data["weight"] = weight

        bot.send_message(
            message.chat.id,
            "Данные приняты!\n\n"
            f"Доставка: {data['delivery']}\n"
            f"Стоимость: ${data['price']:.2f}\n"
            f"Вес: {weight:.2f} кг\n\n"
            "Это тестовая версия CustomsUZ. "
            "Точный расчёт пошлины пока не подключён. "
            "Мы добавим проверенные таможенные правила."
        )

    except ValueError:
        msg = bot.send_message(
            message.chat.id,
            "Введите положительный вес, например 2.5:"
        )
        bot.register_next_step_handler(msg, get_weight)

def run_bot():
    bot.infinity_polling(skip_pending=True)

if __name__ == "__main__":
    threading.Thread(
        target=run_bot,
        daemon=True
    ).start()

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
