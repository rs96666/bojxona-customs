"""CustomsUZ — Telegram-бот расчёта таможенных платежей (Узбекистан).

Запуск на Render:  python main.py
Токен: только переменная окружения BOT_TOKEN.

ВАЖНО (не подтверждено официально — проверить перед публичным запуском):
- Цены iPhone (особенно 17e, 18 Pro, 18 Pro Max) — справочные, из вашей таблицы.
- Ставки по автомобилям (CAR_DUTY, CAR_UTIL_BRV, CAR_FEE_SCALE) взяты из
  открытых источников, официальным документом не заверены. Ячейки, где
  источники расходятся (None), бот не считает и пишет "ставка не подтверждена".
"""

import html as html_lib
import json
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urljoin, urlparse

import requests
import telebot
from flask import Flask
from telebot import types
from telebot.apihelper import ApiTelegramException

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("customsuz")

# ============================================================
# НАСТРОЙКИ
# ============================================================

TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("BOT_TOKEN не найден в Environment Variables")

DB_PATH = os.getenv("DB_PATH", "customsuz.db")
LOCK_PATH = os.getenv("POLLING_LOCK_PATH", "/tmp/customsuz_polling.lock")

bot = telebot.TeleBot(TOKEN, threaded=True)
app = Flask(__name__)

TASHKENT = timezone(timedelta(hours=5))

# Беспошлинные лимиты (USD) — подтверждены источниками (с 1 мая 2025).
DUTY_FREE_LIMITS = {
    "air": Decimal("1000"),
    "rail": Decimal("500"),
    "road": Decimal("300"),
    "courier": Decimal("200"),
    "post": Decimal("100"),
}
METHODS = ["air", "rail", "road", "courier", "post"]

# Единый таможенный платёж физлиц: до 31.12.2026 — 30%, не менее $3/кг;
# с 01.01.2027 — 20%, не менее $2/кг (указ УП-174 от 27.08.2026).
RATE_CHANGE_DATE = date(2027, 1, 1)


def current_rates(today=None):
    today = today or datetime.now(TASHKENT).date()
    if today >= RATE_CHANGE_DATE:
        return Decimal("0.20"), Decimal("2.00")
    return Decimal("0.30"), Decimal("3.00")


IPHONE_MARKUP_USD = Decimal("100")  # внутренняя прибавка, клиенту не показывается

REGIONS = ["uae", "china", "usa"]
REGION_LABELS = {
    "ru": {"uae": "Дубай 🇦🇪", "china": "Китай 🇨🇳", "usa": "США 🇺🇸"},
    "uz": {"uae": "Дубай 🇦🇪", "china": "Хитой 🇨🇳", "usa": "АҚШ 🇺🇸"},
}

# Общая таблица цен USD для всех трёх регионов. Не подтверждено официально.
IPHONE_MODELS = {
    "17": {
        "label": "iPhone 17",
        "prices": {"256 GB": Decimal("899"), "512 GB": Decimal("1099")},
    },
    "17e": {
        "label": "iPhone 17e",
        "prices": {"256 GB": Decimal("699"), "512 GB": Decimal("899")},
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
MODEL_ORDER = ["17", "17e", "17pro", "17promax", "18pro", "18promax"]

# ------------------------------------------------------------
# АВТОМОБИЛИ. Ставки из открытых источников (справочные сайты, СМИ):
# официальным документом не заверены. Ячейки, по которым источники
# расходятся или данных нет, оставлены None — бот не выдумывает их.
# Акциз на легковые авто отменён с 01.08.2020, в расчёте его нет.
# ------------------------------------------------------------
BRV_UZS_DEFAULT = Decimal("440000")  # БРВ с 01.09.2026, сум
CAR_VAT_RATE = Decimal("0.12")       # НДС от (стоимость + пошлина)

# Пошлина: процент от стоимости + $ за 1 см³ (по объёму; граница — в меньшую
# ставку). Для бензина, дизеля, газа и гибрида (ДВС) — общая таблица.
# Электро: 0%.
CAR_DUTY = {
    "new": {  # до 1 года
        "percent": Decimal("0.15"),
        "per_cc": [
            (Decimal("1000"), Decimal("0.4")),
            (Decimal("1500"), Decimal("0.6")),
            (Decimal("1800"), Decimal("0.8")),
            (Decimal("3000"), Decimal("1.0")),
            (None, None),  # свыше 3000 см³: ставка не подтверждена
        ],
    },
    "mid": {  # от 1 до 3 лет
        "percent": Decimal("0.30"),
        "per_cc": [
            (Decimal("1000"), Decimal("1.8")),
            (Decimal("1500"), Decimal("2.0")),
            (Decimal("3000"), Decimal("2.5")),
            (None, Decimal("3.0")),
        ],
    },
    "old": {  # старше 3 лет
        "percent": Decimal("0.40"),
        "per_cc": [(None, Decimal("3.0"))],
    },
}
# Утильсбор в БРВ: (верхняя граница см³, БРВ). None = не подтверждено.
CAR_UTIL_BRV = {
    "young": [  # до 3 лет
        (Decimal("1000"), Decimal("30")),
        (Decimal("2000"), Decimal("120")),
        (Decimal("3000"), Decimal("180")),
        (Decimal("3500"), None),  # источники расходятся (180 / 240)
        (None, Decimal("300")),
    ],
    "old": [  # старше 3 лет
        (Decimal("1000"), Decimal("90")),
        (Decimal("2000"), Decimal("210")),
        (Decimal("3000"), Decimal("330")),
        (Decimal("3500"), Decimal("390")),
        (None, Decimal("480")),
    ],
}
CAR_UTIL_BRV_EV = {"young": Decimal("120"), "old": Decimal("210")}
# Сбор за таможенное оформление в БРВ по заявленной стоимости, $.
CAR_FEE_SCALE = [
    (Decimal("10000"), Decimal("1")),
    (Decimal("20000"), Decimal("1.5")),
    (Decimal("40000"), Decimal("2.5")),
    (Decimal("60000"), Decimal("4")),
    (Decimal("100000"), Decimal("7")),
    (Decimal("200000"), Decimal("10")),
    (Decimal("500000"), Decimal("15")),
    (Decimal("1000000"), Decimal("20")),
    (None, Decimal("25")),
]

# ============================================================
# ТЕКСТЫ
# ============================================================

TEXT = {
    "ru": {
        "welcome": "Добро пожаловать в CustomsUZ! 👋\n\nЯ помогу рассчитать предварительные таможенные платежи при ввозе товаров в Узбекистан.\n\nВыберите язык:",
        "lang_prompt": "Выберите язык:",
        "main_menu": "Главное меню 🏠\nВыберите нужный раздел:",
        "btn_general": "Общий расчёт 🧮",
        "btn_link": "Товар по ссылке 🔗",
        "btn_iphone": "iPhone 📱",
        "btn_cars": "Автомобили 🚗",
        "btn_lang": "Язык 🌐",
        "btn_cancel": "Отмена ❌",
        "btn_new": "Новый расчёт 🔄",
        "btn_menu": "Главное меню 🏠",
        "cancelled": "Расчёт отменён.",
        "method_prompt": "Выберите способ ввоза товара:",
        "air": "Самолёт ✈️",
        "rail": "Поезд / вода 🚆",
        "road": "Авто / пешком 🚗",
        "courier": "Курьер 📦",
        "post": "Почта ✉️",
        "air_full": "Способ ввоза: самолёт (в багаже) ✈️",
        "rail_full": "Способ ввоза: поезд / водный транспорт 🚆",
        "road_full": "Способ ввоза: автомобиль / пешком 🚗",
        "courier_full": "Способ ввоза: международный курьер 📦",
        "post_full": "Способ ввоза: международная почта ✉️",
        "price_prompt": "Введите таможенную стоимость товара в долларах США.\nНапример: 250",
        "weight_prompt": "Введите общий вес товара в килограммах.\nНапример: 1,5",
        "invalid_number": "Не удалось распознать число. Введите число больше нуля, например: 150 или 0,5",
        "use_buttons": "Пожалуйста, выберите вариант с помощью кнопок.",
        "send_text": "Пожалуйста, отправьте текстовое сообщение.",
        "error": "Что-то пошло не так. Возвращаю вас в главное меню.",
        "result_title": "РЕЗУЛЬТАТ CUSTOMSUZ 📊",
        "goods_value": "Стоимость товара: {value} $ 💵",
        "weight_label": "Вес: {value} кг ⚖️",
        "kg": "кг",
        "limit": "Беспошлинный лимит: {value} $",
        "excess": "Превышение лимита: {value} $",
        "rate_kg": "Ставка: {pct}%, минимум {min} $ за кг",
        "rate": "Ставка: {pct}%",
        "payment": "Предварительный платёж: {value} $ 💰",
        "no_payment": "Лимит не превышен — платёж не требуется. ✅",
        "warn_air": "При ввозе самолётом могут действовать условия по сроку пребывания за границей. ℹ️",
        "warn_land": "При наземном и железнодорожном ввозе могут действовать условия по сроку пребывания за границей. ℹ️",
        "warn_courier": "Расчёт исходит из того, что месячный лимит получателя ещё не использован. ℹ️",
        "warn_post": "Расчёт исходит из того, что лимит международной почты доступен полностью. ℹ️",
        "warn_general": "Расчёт предварительный. Итоговую сумму определяет таможня. ⚠️",
        "link_prompt": "Отправьте ссылку на товар с Alibaba, AliExpress или Amazon. 🔗",
        "link_invalid": "Не удалось распознать ссылку. Отправьте полную ссылку на страницу товара.",
        "link_unsupported": "Поддерживаются только Alibaba, AliExpress и Amazon. Отправьте ссылку с одной из этих площадок.",
        "link_fetching": "Получаю данные о товаре… ⏳",
        "link_platform": "Площадка: {value} 🛒",
        "link_title": "Товар: {value} 📦",
        "link_found_price": "Найдена цена: {value} $ 💵\nИспользовать её для расчёта?",
        "link_manual": "Не удалось получить цену автоматически: сайт ограничивает доступ или цена указана не в долларах.\n\nВведите цену товара в долларах США вручную:",
        "btn_price_ok": "Да, верно ✅",
        "btn_price_manual": "Ввести вручную ✏️",
        "region_prompt": "Где покупается iPhone? 📱\nВыберите регион:",
        "model_prompt": "Выберите модель iPhone:",
        "storage_prompt": "Выберите объём памяти:",
        "customs_value": "Таможенная стоимость: {value} $ 💵",
        "car_type_prompt": "Выберите тип двигателя: 🚗",
        "car_petrol": "Бензин ⛽",
        "car_diesel": "Дизель 🛢",
        "car_hybrid": "Гибрид 🔋",
        "car_electric": "Электро ⚡",
        "car_volume_prompt": "Введите объём двигателя в см³.\nНапример: 2000",
        "car_year_prompt": "Введите год выпуска автомобиля.\nНапример: 2021",
        "car_price_prompt": "Введите стоимость автомобиля в долларах США.\nНапример: 15000",
        "car_invalid_volume": "Введите объём двигателя в см³ числом от 50 до 10000. Например: 2000",
        "car_invalid_year": "Введите год выпуска четырьмя цифрами, не позднее {year}. Например: 2021",
        "car_title": "РЕЗУЛЬТАТ CUSTOMSUZ — АВТОМОБИЛЬ 🚗",
        "car_type_line": "Двигатель: {value}",
        "car_volume_line": "Объём: {value} см³",
        "car_year_line": "Год выпуска: {year} ({age_label})",
        "car_price_line": "Стоимость: {value} $ 💵",
        "age_new": "до 1 года",
        "age_mid": "от 1 до 3 лет",
        "age_old": "старше 3 лет",
        "car_duty": "Таможенная пошлина",
        "car_duty_pct": "• {pct}% от стоимости: {value} $",
        "car_duty_cc": "• {volume} см³ × {rate} $ за 1 см³: {value} $",
        "car_vat": "НДС 12%",
        "car_util": "Утилизационный сбор ({brv} БРВ)",
        "car_fee": "Таможенный сбор ({brv} БРВ)",
        "car_unconfirmed_item": "ставка не подтверждена",
        "car_total": "Итого (только подтверждённые части): {value} 💰",
        "car_total_all": "Итого: {value} 💰",
        "car_missing": "Не вошло в итог: {items}.",
        "car_unverified": "Расчёт выполнен по ставкам из открытых источников, официально они не заверены. Сумма ориентировочная: точный расчёт сделает таможня по коду ТН ВЭД (tarif.customs.uz). ⚠️",
        "car_brv_note": "БРВ: {brv} сум · Курс: {rate}",
        "car_rate_unknown": "Курс доллара недоступен, поэтому суммы в БРВ показаны в сумах.",
        "sum": "сум",
    },
    "uz": {
        "welcome": "CustomsUZ хизматига хуш келибсиз! 👋\n\nМен Ўзбекистонга товар олиб киришда божхона тўловларини дастлабки ҳисоблашга ёрдам бераман.\n\nТилни танланг:",
        "lang_prompt": "Тилни танланг:",
        "main_menu": "Бош меню 🏠\nКеракли бўлимни танланг:",
        "btn_general": "Умумий ҳисоб 🧮",
        "btn_link": "Ҳавола орқали 🔗",
        "btn_iphone": "iPhone 📱",
        "btn_cars": "Автомобиллар 🚗",
        "btn_lang": "Тил 🌐",
        "btn_cancel": "Бекор қилиш ❌",
        "btn_new": "Янги ҳисоб 🔄",
        "btn_menu": "Бош меню 🏠",
        "cancelled": "Ҳисоб бекор қилинди.",
        "method_prompt": "Товарни олиб кириш усулини танланг:",
        "air": "Самолёт ✈️",
        "rail": "Поезд / сув 🚆",
        "road": "Авто / пиёда 🚗",
        "courier": "Курьер 📦",
        "post": "Почта ✉️",
        "air_full": "Олиб кириш усули: самолёт (багажда) ✈️",
        "rail_full": "Олиб кириш усули: поезд / сув транспорти 🚆",
        "road_full": "Олиб кириш усули: автомобиль / пиёда 🚗",
        "courier_full": "Олиб кириш усули: халқаро курьер 📦",
        "post_full": "Олиб кириш усули: халқаро почта ✉️",
        "price_prompt": "Товарнинг божхона қийматини АҚШ долларида киритинг.\nМасалан: 250",
        "weight_prompt": "Товарнинг умумий оғирлигини килограммда киритинг.\nМасалан: 1,5",
        "invalid_number": "Сонни аниқлаб бўлмади. Нолдан катта сон киритинг, масалан: 150 ёки 0,5",
        "use_buttons": "Илтимос, тугмалар ёрдамида вариантни танланг.",
        "send_text": "Илтимос, матнли хабар юборинг.",
        "error": "Нимадир нотўғри кетди. Бош менюга қайтаман.",
        "result_title": "CUSTOMSUZ НАТИЖАСИ 📊",
        "goods_value": "Товар қиймати: {value} $ 💵",
        "weight_label": "Оғирлиги: {value} кг ⚖️",
        "kg": "кг",
        "limit": "Божсиз лимит: {value} $",
        "excess": "Лимитдан ошган қисм: {value} $",
        "rate_kg": "Ставка: {pct}%, ҳар кг учун камида {min} $",
        "rate": "Ставка: {pct}%",
        "payment": "Дастлабки тўлов: {value} $ 💰",
        "no_payment": "Лимитдан ошмаган — тўлов талаб этилмайди. ✅",
        "warn_air": "Самолётда олиб киришда чет элда бўлиш муддатига оид шартлар қўлланиши мумкин. ℹ️",
        "warn_land": "Қуруқлик ва темирйўл орқали олиб киришда чет элда бўлиш муддатига оид шартлар қўлланиши мумкин. ℹ️",
        "warn_courier": "Ҳисоб олувчининг ойлик лимити ҳали ишлатилмаган деб олинади. ℹ️",
        "warn_post": "Ҳисоб халқаро почта лимити тўлиқ мавжуд деб олинади. ℹ️",
        "warn_general": "Ҳисоб дастлабки. Якуний суммани божхона органи белгилайди. ⚠️",
        "link_prompt": "Alibaba, AliExpress ёки Amazon сайтидаги товар ҳаволасини юборинг. 🔗",
        "link_invalid": "Ҳаволани аниқлаб бўлмади. Товар саҳифасининг тўлиқ ҳаволасини юборинг.",
        "link_unsupported": "Фақат Alibaba, AliExpress ва Amazon қўллаб-қувватланади. Шу сайтлардан бирининг ҳаволасини юборинг.",
        "link_fetching": "Товар маълумотлари олинмоқда… ⏳",
        "link_platform": "Платформа: {value} 🛒",
        "link_title": "Товар: {value} 📦",
        "link_found_price": "Нарх топилди: {value} $ 💵\nҲисоб учун шу нархдан фойдаланамизми?",
        "link_manual": "Нархни автоматик олиб бўлмади: сайт киришни чеклайди ёки нарх долларда эмас.\n\nТовар нархини АҚШ долларида қўлда киритинг:",
        "btn_price_ok": "Ҳа, тўғри ✅",
        "btn_price_manual": "Қўлда киритиш ✏️",
        "region_prompt": "iPhone қаердан харид қилинади? 📱\nҲудудни танланг:",
        "model_prompt": "iPhone моделини танланг:",
        "storage_prompt": "Хотира ҳажмини танланг:",
        "customs_value": "Божхона қиймати: {value} $ 💵",
        "car_type_prompt": "Двигатель турини танланг: 🚗",
        "car_petrol": "Бензин ⛽",
        "car_diesel": "Дизель 🛢",
        "car_hybrid": "Гибрид 🔋",
        "car_electric": "Электр ⚡",
        "car_volume_prompt": "Двигатель ҳажмини см³ да киритинг.\nМасалан: 2000",
        "car_year_prompt": "Автомобиль ишлаб чиқарилган йилни киритинг.\nМасалан: 2021",
        "car_price_prompt": "Автомобиль нархини АҚШ долларида киритинг.\nМасалан: 15000",
        "car_invalid_volume": "Двигатель ҳажмини см³ да 50 дан 10000 гача сон билан киритинг. Масалан: 2000",
        "car_invalid_year": "Йилни тўрт хонали сон билан, {year} дан кечиктирмай киритинг. Масалан: 2021",
        "car_title": "CUSTOMSUZ НАТИЖАСИ — АВТОМОБИЛЬ 🚗",
        "car_type_line": "Двигатель: {value}",
        "car_volume_line": "Ҳажми: {value} см³",
        "car_year_line": "Ишлаб чиқарилган йил: {year} ({age_label})",
        "car_price_line": "Нархи: {value} $ 💵",
        "age_new": "1 йилгача",
        "age_mid": "1 йилдан 3 йилгача",
        "age_old": "3 йилдан катта",
        "car_duty": "Божхона божи",
        "car_duty_pct": "• Қийматнинг {pct}%: {value} $",
        "car_duty_cc": "• {volume} см³ × {rate} $ (1 см³ учун): {value} $",
        "car_vat": "ҚҚС 12%",
        "car_util": "Утилизация йиғими ({brv} БҲМ)",
        "car_fee": "Божхона йиғими ({brv} БҲМ)",
        "car_unconfirmed_item": "ставка тасдиқланмаган",
        "car_total": "Жами (фақат тасдиқланган қисмлар): {value} 💰",
        "car_total_all": "Жами: {value} 💰",
        "car_missing": "Жамига кирмаган: {items}.",
        "car_unverified": "Ҳисоб очиқ манбалардаги ставкалар бўйича бажарилган, улар расмий тасдиқланмаган. Сумма тахминий: аниқ ҳисобни божхона ТИФ ТН коди бўйича қилади (tarif.customs.uz). ⚠️",
        "car_brv_note": "БҲМ: {brv} сўм · Курс: {rate}",
        "car_rate_unknown": "Доллар курси мавжуд эмас, шунинг учун БҲМ бўйича суммалар сўмда кўрсатилган.",
        "sum": "сўм",
    },
}

LANG_BUTTONS = {"Русский": "ru", "Ўзбекча": "uz"}
CAR_TYPES = ["petrol", "diesel", "hybrid", "electric"]


def t(lang, key, **kw):
    text = TEXT.get(lang, TEXT["ru"])[key]
    return text.format(**kw) if kw else text


# ============================================================
# ЧИСЛА
# ============================================================


def D(value):
    return Decimal(str(value))


def format_number(value):
    value = D(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    raw = f"{abs(value):.2f}".rstrip("0").rstrip(".").replace(".", ",")
    whole, sep, frac = raw.partition(",")
    whole = f"{int(whole):,}".replace(",", " ")
    sign = "-" if value < 0 else ""
    return sign + whole + (sep + frac if sep else "")


_NUM_RE = re.compile(r"^\d+(\.\d+)?$")


def parse_decimal(value, maximum=None):
    """Разбор числа из текста. Бросает InvalidOperation при любой ошибке."""
    if not isinstance(value, str):
        raise InvalidOperation
    cleaned = value.strip().replace(" ", "").replace("\u00a0", "").replace("_", "")
    if "," in cleaned and "." in cleaned:
        # последний разделитель — десятичный, остальные — тысячные
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    else:
        cleaned = cleaned.replace(",", ".")
    if not _NUM_RE.match(cleaned):
        raise InvalidOperation
    number = Decimal(cleaned)
    if number <= 0 or (maximum is not None and number > maximum):
        raise InvalidOperation
    return number


# ============================================================
# ХРАНЕНИЕ СОСТОЯНИЯ (SQLite)
# ============================================================

_db_lock = threading.Lock()
_user_locks = {}
_user_locks_guard = threading.Lock()


def init_db():
    with _db_lock, closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS states ("
            "user_id INTEGER PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL)"
        )
        conn.commit()


def load_state(uid):
    try:
        with _db_lock, closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
            row = conn.execute(
                "SELECT data FROM states WHERE user_id = ?", (uid,)
            ).fetchone()
        if row:
            data = json.loads(row[0])
            if isinstance(data, dict):
                return data
    except Exception:
        log.exception("load_state failed for %s", uid)
    return {}


def save_state(uid, state):
    try:
        with _db_lock, closing(sqlite3.connect(DB_PATH, timeout=10)) as conn:
            conn.execute(
                "INSERT INTO states (user_id, data, updated) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, "
                "updated = excluded.updated",
                (uid, json.dumps(state, ensure_ascii=False), time.time()),
            )
            conn.commit()
    except Exception:
        log.exception("save_state failed for %s", uid)


def user_lock(uid):
    with _user_locks_guard:
        lock = _user_locks.get(uid)
        if lock is None:
            lock = _user_locks[uid] = threading.Lock()
        return lock


# ============================================================
# КЛАВИАТУРЫ И ОТПРАВКА
# ============================================================


def keyboard(items, columns=1, cancel_lang=None):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    row = []
    for item in items:
        row.append(item)
        if len(row) >= columns:
            kb.row(*row)
            row = []
    if row:
        kb.row(*row)
    if cancel_lang:
        kb.row(t(cancel_lang, "btn_cancel"))
    return kb


def send(chat_id, text, markup=None):
    try:
        bot.send_message(chat_id, text, reply_markup=markup)
    except ApiTelegramException:
        log.exception("send_message failed")


def ask_language(chat_id, first=False):
    send(
        chat_id,
        t("ru", "welcome") if first else t("ru", "lang_prompt"),
        keyboard(list(LANG_BUTTONS), 2),
    )


def go_menu(chat_id, st, lang, note=None):
    st.clear()
    st.update({"lang": lang, "step": "main_menu"})
    text = t(lang, "main_menu")
    if note:
        text = note + "\n\n" + text
    send(
        chat_id,
        text,
        keyboard(
            [
                t(lang, "btn_general"),
                t(lang, "btn_link"),
                t(lang, "btn_iphone"),
                t(lang, "btn_cars"),
                t(lang, "btn_lang"),
            ],
            2,
        ),
    )


def ask_method(chat_id, st, step):
    lang = st["lang"]
    st["step"] = step
    send(
        chat_id,
        t(lang, "method_prompt"),
        keyboard([t(lang, m) for m in METHODS], 2, lang),
    )


def ask_text(chat_id, st, step, key):
    lang = st["lang"]
    st["step"] = step
    send(chat_id, t(lang, key), keyboard([], cancel_lang=lang))


def method_from_text(value, lang):
    for m in METHODS:
        if value == t(lang, m):
            return m
    return None


# ============================================================
# РАСЧЁТЫ
# ============================================================


def calculate_general(method, price, weight, today=None):
    """Возвращает (limit, excess, payment, rate, min_per_kg)."""
    rate, min_kg = current_rates(today)
    limit = DUTY_FREE_LIMITS[method]
    excess = max(Decimal("0"), price - limit)
    if excess <= 0:
        return limit, excess, Decimal("0"), rate, min_kg
    payment = max(excess * rate, weight * min_kg)
    return limit, excess, payment, rate, min_kg


def calculate_iphone(method, customs_value, today=None):
    """Вес не запрашивается — только процентная часть."""
    rate, _ = current_rates(today)
    limit = DUTY_FREE_LIMITS[method]
    excess = max(Decimal("0"), customs_value - limit)
    return limit, excess, excess * rate, rate


def get_iphone_price_usd(model_key, storage):
    return IPHONE_MODELS[model_key]["prices"][storage]


def warning_text(lang, method):
    key = {
        "air": "warn_air",
        "rail": "warn_land",
        "road": "warn_land",
        "courier": "warn_courier",
        "post": "warn_post",
    }[method]
    return t(lang, key)


SEP = "━━━━━━━━━━━━━━"


def pct(rate):
    return format_number(rate * 100)


# --- автомобили ---

_rate_cache = {"value": None, "time": 0.0}


def get_usd_rate():
    env = os.getenv("USD_UZS_RATE")
    if env:
        try:
            return parse_decimal(env)
        except InvalidOperation:
            log.warning("USD_UZS_RATE некорректен")
    if _rate_cache["value"] and time.time() - _rate_cache["time"] < 3600:
        return _rate_cache["value"]
    try:
        r = requests.get(
            "https://cbu.uz/ru/arkhiv-kursov-valyut/json/USD/", timeout=5
        )
        value = D(r.json()[0]["Rate"])
        if value > 1000:
            _rate_cache.update(value=value, time=time.time())
            return value
    except Exception:
        log.warning("Не удалось получить курс USD")
    return _rate_cache["value"]


def get_brv():
    env = os.getenv("BRV_UZS")
    if env:
        try:
            return parse_decimal(env)
        except InvalidOperation:
            log.warning("BRV_UZS некорректен")
    return BRV_UZS_DEFAULT


def car_age_group(year, current_year):
    age = current_year - year
    if age <= 0:
        return "new"
    if age <= 2:
        return "mid"
    return "old"


def _bracket(table, volume):
    for upper, value in table:
        if upper is None or volume <= upper:
            return value
    return None


def calculate_car(kind, volume, year, price, current_year, brv, usd_rate):
    """Возвращает словарь компонентов. None = ставка не подтверждена."""
    group = car_age_group(year, current_year)

    # Пошлина = процент от стоимости + (объём, см³ × ставка $ за 1 см³)
    duty_pct = duty_cc = duty_percent = duty_per_cc = None
    if kind == "electric":
        duty = Decimal("0")
    else:
        rule = CAR_DUTY[group]
        per_cc = _bracket(rule["per_cc"], volume)
        if per_cc is None:
            duty = None
        else:
            duty_pct = price * rule["percent"]
            duty_cc = volume * per_cc
            duty_percent = rule["percent"]
            duty_per_cc = per_cc
            duty = duty_pct + duty_cc

    # НДС 12% от (стоимость + пошлина). Утильсбор и сбор в базу не входят.
    vat = None if duty is None else (price + duty) * CAR_VAT_RATE

    # Утильсбор (БРВ)
    young_old = "old" if group == "old" else "young"
    if kind == "electric":
        util_brv = CAR_UTIL_BRV_EV[young_old]
    else:
        util_brv = _bracket(CAR_UTIL_BRV[young_old], volume)

    # Сбор за таможенное оформление (БРВ)
    fee_brv = _bracket(CAR_FEE_SCALE, price)

    def conv(brv_count):
        if brv_count is None:
            return None, None
        uzs = brv_count * brv
        usd = (uzs / usd_rate) if usd_rate else None
        return uzs, usd

    util_uzs, util_usd = conv(util_brv)
    fee_uzs, fee_usd = conv(fee_brv)
    return {
        "group": group,
        "duty": duty,
        "duty_pct": duty_pct,
        "duty_cc": duty_cc,
        "duty_percent": duty_percent,
        "duty_per_cc": duty_per_cc,
        "vat": vat,
        "util_brv": util_brv,
        "util_uzs": util_uzs,
        "util_usd": util_usd,
        "fee_brv": fee_brv,
        "fee_uzs": fee_uzs,
        "fee_usd": fee_usd,
    }


# ============================================================
# ССЫЛКИ (Alibaba / AliExpress / Amazon)
# ============================================================

PLATFORM_DOMAINS = {
    "Alibaba": ("alibaba.com",),
    "AliExpress": ("aliexpress.com", "aliexpress.ru", "aliexpress.us"),
    "Amazon": ("amzn.to", "amzn.com", "amzn.eu", "a.co"),
}
_AMAZON_RE = re.compile(r"(^|\.)amazon\.[a-z]{2,3}(\.[a-z]{2})?$")
_URL_RE = re.compile(r"(https?://[^\s<>\"']+)", re.I)
_BARE_RE = re.compile(
    r"\b((?:[a-z0-9-]+\.)+(?:com|ru|us|ae|eu|to|de|co\.uk|co\.jp|in|sa)/[^\s<>\"']*)",
    re.I,
)
BLOCK_MARKERS = (
    "captcha", "robot check", "access denied", "just a moment",
    "verify you are", "punish", "security check", "are you a human",
)
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def extract_url(text):
    m = _URL_RE.search(text)
    if m:
        return m.group(1).rstrip(".,);")
    m = _BARE_RE.search(text)
    if m:
        return "https://" + m.group(1).rstrip(".,);")
    return None


def detect_platform(url):
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    for name, domains in PLATFORM_DOMAINS.items():
        for d in domains:
            if host == d or host.endswith("." + d):
                return name
    if _AMAZON_RE.search(host):
        return "Amazon"
    return None


def _meta_values(page):
    result = {}
    for tag in re.findall(r"<meta\b[^>]*>", page, re.I):
        attrs = {
            k.lower(): v
            for k, v in re.findall(r'([\w:.-]+)\s*=\s*["\']([^"\']*)["\']', tag)
        }
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        if key and "content" in attrs:
            result.setdefault(key, attrs["content"])
    return result


def parse_product_html(page):
    """Достаёт название и цену в USD. Ничего не выдумывает."""
    if not page:
        return None
    meta = _meta_values(page)
    title = meta.get("og:title") or meta.get("twitter:title")
    if not title:
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
        title = m.group(1) if m else None
    if title:
        title = re.sub(r"\s+", " ", html_lib.unescape(title)).strip()[:150]
        if any(b in title.lower() for b in BLOCK_MARKERS):
            return None
    price_raw = (
        meta.get("product:price:amount")
        or meta.get("og:price:amount")
        or meta.get("price")
    )
    currency = (
        meta.get("product:price:currency")
        or meta.get("og:price:currency")
        or meta.get("pricecurrency")
    )
    if not price_raw:
        pm = re.search(r'"price"\s*:\s*"?(\d+(?:[.,]\d+)?)"?', page)
        cm = re.search(r'"priceCurrency"\s*:\s*"([A-Za-z]{3})"', page)
        if pm:
            price_raw = pm.group(1)
            currency = cm.group(1) if cm else currency
    price = None
    if price_raw and currency and currency.strip().upper() == "USD":
        try:
            price = parse_decimal(price_raw, Decimal("100000000"))
        except InvalidOperation:
            price = None
    if not title and price is None:
        return None
    return {"title": title, "price": price}


def fetch_product(url):
    """Безопасная загрузка страницы: только разрешённые площадки на каждом редиректе."""
    current = url
    try:
        for _ in range(5):
            if not detect_platform(current):
                return None
            resp = requests.get(
                current, headers=HTTP_HEADERS, timeout=8,
                allow_redirects=False, stream=True,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("Location")
                resp.close()
                if not location:
                    return None
                current = urljoin(current, location)
                continue
            if resp.status_code != 200:
                resp.close()
                return None
            raw = resp.raw.read(600_000, decode_content=True)
            encoding = resp.encoding or "utf-8"
            resp.close()
            return parse_product_html(raw.decode(encoding, "ignore"))
    except Exception:
        log.info("fetch_product failed", exc_info=True)
    return None


# ============================================================
# ВЫВОД РЕЗУЛЬТАТОВ
# ============================================================


def finish_goods(chat_id, st, head_lines):
    """Общий результат для разделов 'Общий расчёт' и 'По ссылке'."""
    lang = st["lang"]
    method = st["method"]
    price = D(st["price"])
    weight = D(st["weight"])
    limit, excess, payment, rate, min_kg = calculate_general(method, price, weight)
    lines = [t(lang, "result_title"), SEP] + head_lines + [
        t(lang, method + "_full"),
        t(lang, "goods_value", value=format_number(price)),
        t(lang, "weight_label", value=format_number(weight)),
        "",
        t(lang, "limit", value=format_number(limit)),
    ]
    if excess > 0:
        lines += [
            t(lang, "excess", value=format_number(excess)),
            t(lang, "rate_kg", pct=pct(rate), min=format_number(min_kg)),
            t(lang, "payment", value=format_number(payment)),
        ]
    else:
        lines.append(t(lang, "no_payment"))
    lines += ["", warning_text(lang, method), "", t(lang, "warn_general")]
    send_result(chat_id, st, "\n".join(lines))


def send_result(chat_id, st, text):
    lang = st["lang"]
    send(chat_id, text, keyboard([t(lang, "btn_new"), t(lang, "btn_menu")]))
    st.clear()
    st.update({"lang": lang, "step": "after_result"})


def finish_iphone(chat_id, st):
    lang = st["lang"]
    method = st["method"]
    value = D(st["iphone_value"])
    limit, excess, payment, rate = calculate_iphone(method, value)
    model = IPHONE_MODELS[st["model"]]
    lines = [
        t(lang, "result_title"),
        SEP,
        f"{model['label']} — {st['storage']} 📱",
        REGION_LABELS[lang][st["region"]],
        t(lang, method + "_full"),
        t(lang, "customs_value", value=format_number(value)),
        "",
        t(lang, "limit", value=format_number(limit)),
    ]
    if excess > 0:
        lines += [
            t(lang, "excess", value=format_number(excess)),
            t(lang, "rate", pct=pct(rate)),
            t(lang, "payment", value=format_number(payment)),
        ]
    else:
        lines.append(t(lang, "no_payment"))
    lines += ["", warning_text(lang, method), "", t(lang, "warn_general")]
    send_result(chat_id, st, "\n".join(lines))


def finish_car(chat_id, st):
    lang = st["lang"]
    kind = st["car_type"]
    volume = D(st["car_volume"]) if st.get("car_volume") else None
    year = int(st["car_year"])
    price = D(st["car_price"])
    current_year = datetime.now(TASHKENT).year
    rate = get_usd_rate()
    brv = get_brv()
    res = calculate_car(kind, volume, year, price, current_year, brv, rate)
    age_label = t(lang, "age_" + res["group"])
    unconf = t(lang, "car_unconfirmed_item")
    s = t(lang, "sum")

    def usd_line(label_key, value):
        label = t(lang, label_key)
        if value is None:
            return f"{label}: {unconf}"
        return f"{label}: {format_number(value)} $"

    def brv_line(label_key, brv_count, uzs, usd):
        if brv_count is None:
            return f"{t(lang, label_key, brv='?').split(' (')[0]}: {unconf}"
        label = t(lang, label_key, brv=format_number(brv_count))
        if usd is not None:
            return f"{label}: {format_number(uzs)} {s} (≈ {format_number(usd)} $)"
        return f"{label}: {format_number(uzs)} {s}"

    duty_detail = []
    if res["duty_cc"] is not None:
        duty_detail = [
            t(lang, "car_duty_pct", pct=pct(res["duty_percent"]),
              value=format_number(res["duty_pct"])),
            t(lang, "car_duty_cc", volume=format_number(volume),
              rate=format_number(res["duty_per_cc"]),
              value=format_number(res["duty_cc"])),
        ]
    lines = [t(lang, "car_title"), SEP, t(lang, "car_type_line", value=t(lang, "car_" + kind))]
    if volume is not None:
        lines.append(t(lang, "car_volume_line", value=format_number(volume)))
    lines += [
        t(lang, "car_year_line", year=year, age_label=age_label),
        t(lang, "car_price_line", value=format_number(price)),
        "",
        usd_line("car_duty", res["duty"]),
        *duty_detail,
        usd_line("car_vat", res["vat"]),
        brv_line("car_util", res["util_brv"], res["util_uzs"], res["util_usd"]),
        brv_line("car_fee", res["fee_brv"], res["fee_uzs"], res["fee_usd"]),
    ]

    total_usd = Decimal("0")
    total_uzs = Decimal("0")
    missing = []
    for key, label in (("duty", "car_duty"), ("vat", "car_vat")):
        if res[key] is None:
            missing.append(t(lang, label))
        else:
            total_usd += res[key]
    for brv_key, label in (("util", "car_util"), ("fee", "car_fee")):
        if res[brv_key + "_brv"] is None:
            missing.append(t(lang, label, brv="?").split(" (")[0])
        elif res[brv_key + "_usd"] is not None:
            total_usd += res[brv_key + "_usd"]
        else:
            total_uzs += res[brv_key + "_uzs"]
    total_text = f"{format_number(total_usd)} $"
    if total_uzs > 0:
        total_text += f" + {format_number(total_uzs)} {s}"
    total_key = "car_total" if missing else "car_total_all"
    lines += ["", t(lang, total_key, value=total_text)]
    if missing:
        lines.append(t(lang, "car_missing", items=", ".join(missing)))
    rate_text = format_number(rate) if rate else "—"
    lines.append(t(lang, "car_brv_note", brv=format_number(brv), rate=rate_text))
    if not rate:
        lines.append(t(lang, "car_rate_unknown"))
    lines += ["", t(lang, "car_unverified")]
    send_result(chat_id, st, "\n".join(lines))


# ============================================================
# ОБРАБОТЧИКИ ШАГОВ
# ============================================================


def step_language(chat_id, st, text):
    lang = LANG_BUTTONS.get(text)
    if not lang:
        ask_language(chat_id)
        return
    go_menu(chat_id, st, lang)


def step_main_menu(chat_id, st, text):
    lang = st["lang"]
    if text == t(lang, "btn_general"):
        ask_method(chat_id, st, "g_method")
    elif text == t(lang, "btn_link"):
        ask_text(chat_id, st, "l_link", "link_prompt")
    elif text == t(lang, "btn_iphone"):
        ask_region(chat_id, st)
    elif text == t(lang, "btn_cars"):
        ask_car_type(chat_id, st)
    elif text == t(lang, "btn_lang"):
        st["step"] = "language"
        ask_language(chat_id)
    else:
        go_menu(chat_id, st, lang)


def step_after_result(chat_id, st, text):
    lang = st["lang"]
    if text in (t(lang, "btn_new"), t(lang, "btn_menu")):
        go_menu(chat_id, st, lang)
    else:
        send(chat_id, t(lang, "use_buttons"),
             keyboard([t(lang, "btn_new"), t(lang, "btn_menu")]))


# --- общий расчёт ---

def step_g_method(chat_id, st, text):
    lang = st["lang"]
    method = method_from_text(text, lang)
    if not method:
        ask_method(chat_id, st, "g_method")
        return
    st["method"] = method
    ask_text(chat_id, st, "g_price", "price_prompt")


def step_g_price(chat_id, st, text):
    lang = st["lang"]
    try:
        price = parse_decimal(text, Decimal("100000000"))
    except InvalidOperation:
        send(chat_id, t(lang, "invalid_number"), keyboard([], cancel_lang=lang))
        return
    st["price"] = str(price)
    ask_text(chat_id, st, "g_weight", "weight_prompt")


def step_g_weight(chat_id, st, text):
    lang = st["lang"]
    try:
        weight = parse_decimal(text, Decimal("100000"))
    except InvalidOperation:
        send(chat_id, t(lang, "invalid_number"), keyboard([], cancel_lang=lang))
        return
    st["weight"] = str(weight)
    finish_goods(chat_id, st, [])


# --- по ссылке ---

def step_l_link(chat_id, st, text):
    lang = st["lang"]
    url = extract_url(text)
    if not url:
        send(chat_id, t(lang, "link_invalid"), keyboard([], cancel_lang=lang))
        return
    platform = detect_platform(url)
    if not platform:
        send(chat_id, t(lang, "link_unsupported"), keyboard([], cancel_lang=lang))
        return
    st["platform"] = platform
    send(chat_id, t(lang, "link_fetching"))
    info = fetch_product(url)
    lines = [t(lang, "link_platform", value=platform)]
    st.pop("title", None)
    st.pop("found_price", None)
    if info and info.get("title"):
        st["title"] = info["title"]
        lines.append(t(lang, "link_title", value=info["title"]))
    if info and info.get("price") is not None:
        st["found_price"] = str(info["price"])
        st["step"] = "l_confirm"
        lines.append(t(lang, "link_found_price", value=format_number(info["price"])))
        send(
            chat_id, "\n".join(lines),
            keyboard([t(lang, "btn_price_ok"), t(lang, "btn_price_manual")], 2, lang),
        )
        return
    lines.append(t(lang, "link_manual"))
    st["step"] = "l_price"
    send(chat_id, "\n".join(lines), keyboard([], cancel_lang=lang))


def step_l_confirm(chat_id, st, text):
    lang = st["lang"]
    if text == t(lang, "btn_price_ok") and st.get("found_price"):
        st["price"] = st["found_price"]
        ask_method(chat_id, st, "l_method")
    elif text == t(lang, "btn_price_manual"):
        ask_text(chat_id, st, "l_price", "price_prompt")
    else:
        send(
            chat_id, t(lang, "use_buttons"),
            keyboard([t(lang, "btn_price_ok"), t(lang, "btn_price_manual")], 2, lang),
        )


def step_l_price(chat_id, st, text):
    lang = st["lang"]
    try:
        price = parse_decimal(text, Decimal("100000000"))
    except InvalidOperation:
        send(chat_id, t(lang, "invalid_number"), keyboard([], cancel_lang=lang))
        return
    st["price"] = str(price)
    ask_method(chat_id, st, "l_method")


def step_l_method(chat_id, st, text):
    lang = st["lang"]
    method = method_from_text(text, lang)
    if not method:
        ask_method(chat_id, st, "l_method")
        return
    st["method"] = method
    ask_text(chat_id, st, "l_weight", "weight_prompt")


def step_l_weight(chat_id, st, text):
    lang = st["lang"]
    try:
        weight = parse_decimal(text, Decimal("100000"))
    except InvalidOperation:
        send(chat_id, t(lang, "invalid_number"), keyboard([], cancel_lang=lang))
        return
    st["weight"] = str(weight)
    head = [t(lang, "link_platform", value=st.get("platform", ""))]
    if st.get("title"):
        head.append(t(lang, "link_title", value=st["title"]))
    finish_goods(chat_id, st, head)


# --- iPhone ---

def ask_region(chat_id, st):
    lang = st["lang"]
    st["step"] = "i_region"
    send(
        chat_id, t(lang, "region_prompt"),
        keyboard([REGION_LABELS[lang][k] for k in REGIONS], 3, lang),
    )


def ask_model(chat_id, st):
    lang = st["lang"]
    st["step"] = "i_model"
    send(
        chat_id, t(lang, "model_prompt"),
        keyboard([IPHONE_MODELS[k]["label"] for k in MODEL_ORDER], 2, lang),
    )


def ask_storage(chat_id, st):
    lang = st["lang"]
    st["step"] = "i_storage"
    options = list(IPHONE_MODELS[st["model"]]["prices"].keys())
    send(chat_id, t(lang, "storage_prompt"), keyboard(options, 2, lang))


def step_i_region(chat_id, st, text):
    lang = st["lang"]
    key = next((k for k, v in REGION_LABELS[lang].items() if v == text), None)
    if not key:
        ask_region(chat_id, st)
        return
    st["region"] = key
    ask_model(chat_id, st)


def step_i_model(chat_id, st, text):
    key = next((k for k, m in IPHONE_MODELS.items() if m["label"] == text), None)
    if not key:
        ask_model(chat_id, st)
        return
    st["model"] = key
    ask_storage(chat_id, st)


def step_i_storage(chat_id, st, text):
    prices = IPHONE_MODELS[st["model"]]["prices"]
    if text not in prices:
        ask_storage(chat_id, st)
        return
    st["storage"] = text
    # +$100 учитывается во внутренней таможенной стоимости и не показывается клиенту
    st["iphone_value"] = str(get_iphone_price_usd(st["model"], text) + IPHONE_MARKUP_USD)
    ask_method(chat_id, st, "i_method")


def step_i_method(chat_id, st, text):
    lang = st["lang"]
    method = method_from_text(text, lang)
    if not method:
        ask_method(chat_id, st, "i_method")
        return
    st["method"] = method
    finish_iphone(chat_id, st)


# --- автомобили ---

def ask_car_type(chat_id, st):
    lang = st["lang"]
    st["step"] = "c_type"
    send(
        chat_id, t(lang, "car_type_prompt"),
        keyboard([t(lang, "car_" + k) for k in CAR_TYPES], 2, lang),
    )


def step_c_type(chat_id, st, text):
    lang = st["lang"]
    kind = next((k for k in CAR_TYPES if text == t(lang, "car_" + k)), None)
    if not kind:
        ask_car_type(chat_id, st)
        return
    st["car_type"] = kind
    if kind == "electric":
        st["car_volume"] = ""
        ask_text(chat_id, st, "c_year", "car_year_prompt")
    else:
        ask_text(chat_id, st, "c_volume", "car_volume_prompt")


def step_c_volume(chat_id, st, text):
    lang = st["lang"]
    try:
        volume = parse_decimal(text)
        if not (Decimal("50") <= volume <= Decimal("10000")):
            raise InvalidOperation
    except InvalidOperation:
        send(chat_id, t(lang, "car_invalid_volume"), keyboard([], cancel_lang=lang))
        return
    st["car_volume"] = str(volume)
    ask_text(chat_id, st, "c_year", "car_year_prompt")


def step_c_year(chat_id, st, text):
    lang = st["lang"]
    current_year = datetime.now(TASHKENT).year
    if not re.fullmatch(r"\d{4}", text) or not (1980 <= int(text) <= current_year):
        send(
            chat_id, t(lang, "car_invalid_year", year=current_year),
            keyboard([], cancel_lang=lang),
        )
        return
    st["car_year"] = text
    ask_text(chat_id, st, "c_price", "car_price_prompt")


def step_c_price(chat_id, st, text):
    lang = st["lang"]
    try:
        price = parse_decimal(text, Decimal("100000000"))
    except InvalidOperation:
        send(chat_id, t(lang, "invalid_number"), keyboard([], cancel_lang=lang))
        return
    st["car_price"] = str(price)
    finish_car(chat_id, st)


STEPS = {
    "language": step_language,
    "main_menu": step_main_menu,
    "after_result": step_after_result,
    "g_method": step_g_method,
    "g_price": step_g_price,
    "g_weight": step_g_weight,
    "l_link": step_l_link,
    "l_confirm": step_l_confirm,
    "l_price": step_l_price,
    "l_method": step_l_method,
    "l_weight": step_l_weight,
    "i_region": step_i_region,
    "i_model": step_i_model,
    "i_storage": step_i_storage,
    "i_method": step_i_method,
    "c_type": step_c_type,
    "c_volume": step_c_volume,
    "c_year": step_c_year,
    "c_price": step_c_price,
}


def process(chat_id, st, text):
    lang = st.get("lang")
    step = st.get("step")

    # Новый пользователь или повреждённое состояние — выбор языка
    if lang not in TEXT or step not in STEPS:
        st.clear()
        st["step"] = "language"
        if text in LANG_BUTTONS:
            step_language(chat_id, st, text)
        else:
            ask_language(chat_id, first=True)
        return

    # Выбор языка возможен только на шаге "language" (то есть из главного меню)
    if step == "language":
        step_language(chat_id, st, text)
        return

    if text == t(lang, "btn_cancel"):
        go_menu(chat_id, st, lang, note=t(lang, "cancelled"))
        return
    if step != "main_menu" and text in (t(lang, "btn_new"), t(lang, "btn_menu")):
        go_menu(chat_id, st, lang)
        return

    STEPS[step](chat_id, st, text)


# ============================================================
# TELEGRAM-ХЭНДЛЕРЫ
# ============================================================


def run_locked(message, command=None):
    uid = message.from_user.id
    chat_id = message.chat.id
    text = (message.text or "").strip()
    with user_lock(uid):
        st = load_state(uid)
        try:
            if command == "start":
                if st.get("lang") in TEXT:
                    go_menu(chat_id, st, st["lang"])
                else:
                    st.clear()
                    st["step"] = "language"
                    ask_language(chat_id, first=True)
            elif command == "cancel":
                if st.get("lang") in TEXT:
                    go_menu(chat_id, st, st["lang"], note=t(st["lang"], "cancelled"))
                else:
                    st.clear()
                    st["step"] = "language"
                    ask_language(chat_id, first=True)
            else:
                process(chat_id, st, text)
        except Exception:
            log.exception("handler error")
            lang = st.get("lang") if st.get("lang") in TEXT else "ru"
            go_menu(chat_id, st, lang, note=t(lang, "error"))
        finally:
            save_state(uid, st)


@bot.message_handler(commands=["start"])
def cmd_start(message):
    run_locked(message, "start")


@bot.message_handler(commands=["cancel", "menu"])
def cmd_cancel(message):
    run_locked(message, "cancel")


@bot.message_handler(content_types=["text"])
def on_text(message):
    run_locked(message)


@bot.message_handler(
    content_types=["photo", "document", "audio", "voice", "video", "sticker",
                   "location", "contact", "video_note"]
)
def on_other(message):
    uid = message.from_user.id
    with user_lock(uid):
        st = load_state(uid)
    lang = st.get("lang") if st.get("lang") in TEXT else "ru"
    send(message.chat.id, t(lang, "send_text"))


# ============================================================
# FLASK + POLLING
# ============================================================


@app.route("/")
def home():
    return "CustomsUZ is running!"


@app.route("/health")
def health():
    return "ok"


_lock_file = None


def acquire_polling_lock():
    """Только один polling-процесс в контейнере."""
    global _lock_file
    try:
        import fcntl

        _lock_file = open(LOCK_PATH, "w")
        fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except ImportError:
        return True
    except OSError:
        return False


def run_polling():
    if not acquire_polling_lock():
        log.warning("Polling уже запущен в другом процессе — этот экземпляр только health-check")
        return
    while True:
        try:
            bot.remove_webhook()
            log.info("Polling запущен")
            bot.infinity_polling(
                skip_pending=True, timeout=20, long_polling_timeout=20,
                logger_level=logging.WARNING,
            )
        except ApiTelegramException as exc:
            if getattr(exc, "error_code", None) == 409:
                log.warning("409: второй экземпляр бота, ждём 15 с")
                time.sleep(15)
            else:
                log.exception("Telegram API error")
                time.sleep(5)
        except Exception:
            log.exception("Polling упал, перезапуск через 5 с")
            time.sleep(5)
        else:
            time.sleep(3)


init_db()

if __name__ == "__main__":
    threading.Thread(target=run_polling, name="polling", daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)), threaded=True)
