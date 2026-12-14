"""Backend (Webhook) навыка Алисы «Системный информатор».

Навык отвечает на вопросы о состоянии Linux-сервера, на котором он запущен:
оперативная память, место на диске, нагрузка, время работы системы.

Данные собирает shell-скрипт sysinfo.sh, вызываемый через subprocess.
Если скрипт недоступен, используются средства стандартной библиотеки Python.
"""
import os
import re
import shutil
import subprocess
import time

from flask import Flask, jsonify, request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("SYSINFO_SCRIPT", os.path.join(BASE_DIR, "sysinfo.sh"))
SCRIPT_TIMEOUT = 2  # Яндекс.Диалоги ждут ответ не более 4,5 секунды
STARTED = time.time()

app = Flask(__name__)
app.json.ensure_ascii = False  # читаемый русский текст в JSON-ответе

# Белый список тем: только эти значения передаются в shell-скрипт.
TOPICS = ("memory", "disk", "load", "uptime")

# Ключевые основы слов для определения намерения (интента).
KEYWORDS = {
    "memory": ("памят", "озу", "оператив"),
    "disk": ("диск", "место", "места", "накопител"),
    "load": ("нагрузк", "процессор", "загруж", "загрузк"),
    "uptime": ("аптайм", "uptime", "работаешь", "работает", "включен", "включён"),
    "help": ("помощ", "умеешь", "что ты", "команды"),
    "exit": ("хватит", "выход", "стоп", "пока", "до свидания"),
    "hello": ("привет", "здравствуй", "добрый"),
}
PRIORITY = ("exit", "memory", "disk", "load", "uptime", "help", "hello")

BUTTONS = [{"title": t, "hide": True}
           for t in ("Сколько памяти", "Сколько места на диске",
                     "Какая нагрузка", "Сколько работает система")]


def ru_plural(n, forms):
    """Склонение существительного после числа: (1, 2-4, 5-0)."""
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return forms[2]
    if n % 10 == 1:
        return forms[0]
    if 2 <= n % 10 <= 4:
        return forms[1]
    return forms[2]


def num_ru(value):
    """Число с десятичной запятой: 2.5 -> '2,5'."""
    return str(value).replace(".", ",")


def load_ru(value):
    """Нагрузка с двумя знаками после запятой: 0.5 -> '0,50'."""
    return f"{float(value):.2f}".replace(".", ",")


def normalize(text):
    text = (text or "").lower().replace("ё", "е")
    return re.sub(r"[^\w\s]", " ", text)


def detect_intent(text):
    """Определяет намерение пользователя по ключевым основам слов.

    Основа должна совпадать с началом слова (чтобы «пока» не находилось
    внутри слова «покажи»); для команды выхода нужно слово целиком.
    """
    text = normalize(text)
    tokens = text.split()
    for intent in PRIORITY:
        for key in KEYWORDS[intent]:
            key = normalize(key).strip()
            if " " in key:
                if key in text:
                    return intent
            elif intent == "exit":
                if key in tokens:
                    return intent
            elif any(tok.startswith(key) for tok in tokens):
                return intent
    return "unknown"


# ---------- получение данных ----------

def from_script(topic):
    """Запускает sysinfo.sh и разбирает строки вида ключ=значение."""
    if topic not in TOPICS:  # защита от инъекции: только белый список
        return None
    try:
        result = subprocess.run(
            ["bash", SCRIPT, topic],  # список аргументов, shell=False
            capture_output=True, text=True, timeout=SCRIPT_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    data = {}
    for line in result.stdout.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            try:
                data[key] = float(value) if "." in value else int(value)
            except ValueError:
                return None
    return data or None


def from_python(topic):
    """Запасной вариант на стандартной библиотеке Python."""
    try:
        if topic == "memory":
            page = os.sysconf("SC_PAGE_SIZE")
            total = os.sysconf("SC_PHYS_PAGES") * page // 1048576
            free = os.sysconf("SC_AVPHYS_PAGES") * page // 1048576
            return {"total_mb": total, "free_mb": free, "used_mb": total - free}
        if topic == "disk":
            du = shutil.disk_usage("/")
            return {"total_mb": du.total // 1048576, "used_mb": du.used // 1048576,
                    "free_mb": du.free // 1048576,
                    "percent": round(du.used * 100 / du.total)}
        if topic == "load":
            one, five, fifteen = os.getloadavg()
            return {"load1": round(one, 2), "load5": round(five, 2),
                    "load15": round(fifteen, 2)}
        if topic == "uptime":
            with open("/proc/uptime", encoding="utf-8") as f:
                return {"seconds": int(float(f.read().split()[0]))}
    except (OSError, ValueError, AttributeError, ZeroDivisionError):
        return None
    return None


def get_data(topic):
    return from_script(topic) or from_python(topic)


# ---------- формирование ответов ----------

def mb_phrase(mb):
    return f"{mb} {ru_plural(mb, ('мегабайт', 'мегабайта', 'мегабайт'))}"


def gb_phrase(mb):
    gb = round(mb / 1024, 1)
    if gb == int(gb):
        gb = int(gb)
        return f"{gb} {ru_plural(gb, ('гигабайт', 'гигабайта', 'гигабайт'))}"
    return f"{num_ru(gb)} гигабайта"


def answer_memory():
    d = get_data("memory")
    if not d:
        return "Не удалось получить данные об оперативной памяти."
    return (f"Всего памяти {mb_phrase(d['total_mb'])}. "
            f"Занято {mb_phrase(d['used_mb'])}. "
            f"Свободно {mb_phrase(d['free_mb'])}.")


def answer_disk():
    d = get_data("disk")
    if not d:
        return "Не удалось получить данные о диске."
    return (f"Объём диска {gb_phrase(d['total_mb'])}. "
            f"Занято {gb_phrase(d['used_mb'])}, это {d['percent']} "
            f"{ru_plural(d['percent'], ('процент', 'процента', 'процентов'))}. "
            f"Свободно {gb_phrase(d['free_mb'])}.")


def answer_load():
    d = get_data("load")
    if not d:
        return "Не удалось получить данные о нагрузке."
    return (f"Средняя нагрузка за минуту {load_ru(d['load1'])}, "
            f"за пять минут {load_ru(d['load5'])}, "
            f"за пятнадцать минут {load_ru(d['load15'])}.")


def answer_uptime():
    d = get_data("uptime")
    if d:
        prefix, seconds = "Система работает", d["seconds"]
    else:  # /proc/uptime недоступен: сообщаем время работы самого навыка
        prefix, seconds = ("Время работы системы недоступно. "
                           "Сервер навыка работает"), int(time.time() - STARTED)
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    parts = []
    if days:
        parts.append(f"{days} {ru_plural(days, ('день', 'дня', 'дней'))}")
    if hours:
        parts.append(f"{hours} {ru_plural(hours, ('час', 'часа', 'часов'))}")
    parts.append(f"{minutes} {ru_plural(minutes, ('минуту', 'минуты', 'минут'))}")
    return f"{prefix} {' '.join(parts)}."


HELP = ("Я умею рассказывать о состоянии сервера. Спросите: сколько памяти, "
        "сколько места на диске, какая нагрузка или сколько работает система.")


def build_text(intent):
    if intent == "memory":
        return answer_memory(), False
    if intent == "disk":
        return answer_disk(), False
    if intent == "load":
        return answer_load(), False
    if intent == "uptime":
        return answer_uptime(), False
    if intent == "help":
        return HELP, False
    if intent == "hello":
        return "Здравствуйте! Я Системный информатор. " + HELP, False
    if intent == "exit":
        return "Хорошо, до встречи!", True
    return "Не поняла вопрос. " + HELP, False


# ---------- маршруты ----------

@app.route("/", methods=["GET"])
@app.route("/health", methods=["GET"])
def health():
    return "OK", 200


@app.route("/alice", methods=["POST"])
def alice():
    data = request.get_json(force=True, silent=True) or {}
    req = data.get("request") or {}
    command = str(req.get("command") or "")
    original = str(req.get("original_utterance") or "")
    text_all = f"{command} {original}".strip()
    if original.strip().lower() == "ping":  # проверочный запрос Диалогов
        text, end = "Pong", False
    elif not text_all:  # пустая команда: навык только что активирован
        text, end = build_text("hello")
    else:
        text, end = build_text(detect_intent(text_all))
    response = {"text": text, "tts": text, "end_session": end}
    if not end:
        response["buttons"] = BUTTONS
    return jsonify({"response": response, "version": data.get("version", "1.0")})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
