
import os
import telebot
from telebot import types

TOKEN = os.environ.get("BOT_TOKEN")
bot = telebot.TeleBot(TOKEN)

user_data = {}

@bot.message_handler(commands=["start"])
def start(message):
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add("🇷🇺 Русский", "🇺🇿 O‘zbekcha")
    bot.send_message(
        message.chat.id,
        "Добро пожаловать в CustomsUZ!\n\n"
        "Помогаем предварительно рассчитать таможенные платежи в Узбекистане.\n\n"
        "Выберите язык:",
        reply_markup=keyboard
    )

@bot.message_handler(func=lambda m: m.text in ["🇷🇺 Русский", "🇺🇿 O‘zbekcha"])
def choose_language(message):
    user_data[message.chat.id] = {"language": message.text}
    keyboard = types.ReplyKeyboardMarkup(resize_keyboard=True)
    keyboard.add("Международный курьер", "Международная почта")
    bot.send_message(message.chat.id, "Выберите способ доставки:", reply_markup=keyboard)

@bot.message_handler(func=lambda m: m.text in ["Международный курьер", "Международная почта"])
def choose_delivery(message):
    user_data.setdefault(message.chat.id, {})["delivery"] = message.text
    msg = bot.send_message(message.chat.id, "Введите стоимость товара в USD:")
    bot.register_next_step_handler(msg, get_price)

def get_price(message):
    try:
        price = float(message.text.replace(",", "."))
        user_data[message.chat.id]["price"] = price
        msg = bot.send_message(message.chat.id, "Введите вес посылки в килограммах:")
        bot.register_next_step_handler(msg, get_weight)
    except ValueError:
        msg = bot.send_message(message.chat.id, "Введите число, например 150 или 99.50:")
        bot.register_next_step_handler(msg, get_price)

def get_weight(message):
    try:
        weight = float(message.text.replace(",", "."))
        data = user_data[message.chat.id]
        data["weight"] = weight
        bot.send_message(
            message.chat.id,
            "Данные приняты!\n\n"
            f"Доставка: {data['delivery']}\n"
            f"Стоимость: ${data['price']:.2f}\n"
            f"Вес: {weight:.2f} кг\n\n"
            "Это тестовая версия CustomsUZ. Расчёт пошлины пока не подключён. "
            "Мы добавим проверенные действующие таможенные правила Узбекистана."
        )
    except ValueError:
        msg = bot.send_message(message.chat.id, "Введите вес числом, например 2.5:")
        bot.register_next_step_handler(msg, get_weight)

@bot.message_handler(func=lambda m: True)
def fallback(message):
    bot.send_message(message.chat.id, "Напишите /start, чтобы начать заново.")

bot.infinity_polling()
