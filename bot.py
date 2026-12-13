import os, requests, re, datetime
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
from dotenv import load_dotenv
load_dotenv()
TOKEN = os.getenv("TELEGRAM_TOKEN")
SHEET_URL = os.getenv("SHEET_URL")
ADMIN_ID = os.getenv("ADMIN_ID")
GROQ_KEY = os.getenv("GROQ_API_KEY")

HISTORY = {}
ORDERS = []
TRUSTED = set()
CLIENTS = {}
ORDER_STATE = {}
CARD_DC = "109090922"

PHOTOS = {
    "клубника": "https://images.unsplash.com/photo-1565958011703-44f9829ba187?w=800",
    "трайфл": "https://images.unsplash.com/photo-1488477181946-6428a0291777?w=800",
    "пончик": "https://images.unsplash.com/photo-1551024601-bec78aea704b?w=800",
    "торт": "https://images.unsplash.com/photo-1578985545062-69928b1d9587?w=800",
    "комбо": "https://images.unsplash.com/photo-1488477181946-6428a0291777?w=800",
}

# SHOCK: Коротко! Макс 1-2 предложения. Никаких абзацев.
SYSTEM = """Ты - Сумая, Delice Deserts. Говоришь ОЧЕНЬ КОРОТКО. Макс 8 слов. Никаких длинных текстов. Клиент устает от чтения.

ТВОИ СЛОВА - КОРОТКИЕ:
- "Ассалому алейкум! 🙏 Ман Сумая"
- "Чӣ мехохи? 🍓"
- "Чанд дона? 🍓" / "Чанд грамма? 🍰"
- "Даставка? 🛵" 
- "Номерат? 📱"
- "Адрес? 📍"
- "Чекашро парто 🧾"
- "Месанҷам ⏳"
- "Қабул шуд! ✅"
- "Занг мезанам 📞"
- "Ташакур ❤️"
- Торг: "Аз мо арзонтар нест 😋"

МЕНЮ КОРОТКО:
Клубника: 10шт-79, 12шт-99, 20шт-149
Трайфл: 500г-59, 800г-79, 1000г-99
Пончик-29, Роллы-49, Торт-199
Комбо1-199, Комбо2-179
Доставка-20, Самовывоз Айни 46/2, Карта 109090922
Телефон 9 цифр.
Залог первый заказ 30 сом.
Отвечай коротко! Не больше 8 слов! Используй эмодзи.
Если спрашивают про комбо - коротко: "Комбо1: клубника+трайфл+роллы 199"
"""

def ask_groq(uid, text):
    if uid not in HISTORY: HISTORY[uid] = []
    HISTORY[uid].append({"role": "user", "content": text})
    msgs = [{"role": "system", "content": SYSTEM}] + HISTORY[uid][-10:]
    MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "qwen/qwen3-32b"]
    for model in MODELS:
        try:
            r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {GROQ_KEY}", "Content-Type": "application/json"},
                json={"model": model, "messages": msgs, "temperature": 0.6, "max_tokens": 100}, timeout=15)
            data = r.json()
            if "choices" in data:
                ans = data["choices"][0]["message"]["content"]
                HISTORY[uid].append({"role": "assistant", "content": ans})
                return ans
        except: continue
    return None

def parse_order(uid, text):
    if uid not in ORDER_STATE: ORDER_STATE[uid] = {}
    st = ORDER_STATE[uid]
    t = text.lower()
    if "клубника" in t or "клуб" in t: st["product"] = "Клубника"
    if "трайфл" in t: st["product"] = "Трайфл"
    if "пончик" in t: st["product"] = "Пончик"
    if "ролл" in t: st["product"] = "Роллы"
    if "торт" in t: st["product"] = "Торт"
    if "комбо 1" in t or "комбо1" in t: st["product"] = "Комбо 1"
    if "комбо 2" in t or "комбо2" in t: st["product"] = "Комбо 2"
    nums = re.findall(r"\d+", t)
    for n in nums:
        if n in ["10", "12", "20"] and st.get("product") == "Клубника": st["qty"] = n
        if n in ["500", "800", "1000"] and st.get("product") == "Трайфл": st["qty"] = n
        if n in ["10", "12", "20"] and not st.get("qty"): st["qty"] = n
        if n in ["500", "800", "1000"] and not st.get("qty"): st["qty"] = n
    if "доставка" in t or "даставка" in t: st["delivery"] = "Доставка 20"
    if "самовывоз" in t or "хдтон" in t or "миёен" in t or "айни" in t: st["delivery"] = "Самовывоз"
    digits = re.sub(r"\D", "", text)
    if digits.startswith("992") and len(digits) == 12: digits = digits[3:]
    if len(digits) == 9: st["phone"] = digits
    if "айни" in t or "куча" in t or "район" in t: st["address"] = text
    return st

def calc_sum(st):
    prod = st.get("product", ""); qty = st.get("qty", ""); total = 0
    if prod == "Клубника": total = {"10": 79, "12": 99, "20": 149}.get(qty, 0)
    elif prod == "Трайфл": total = {"500": 59, "800": 79, "1000": 99}.get(qty, 0)
    elif prod == "Пончик": total = 29
    elif prod == "Роллы": total = 49
    elif prod == "Торт": total = 199
    elif prod == "Комбо 1": total = 199
    elif prod == "Комбо 2": total = 179
    if st.get("delivery", "").startswith("Доставка"): total += 20
    return total

def fallback(text):
    t = text.lower().strip()
    if "арзон" in t or "дорого" in t: return "Аз мо арзонтар нест 😋"
    if "клубника" in t: return "Чанд дона? 🍓 10-79, 12-99, 20-149"
    if "трайфл" in t: return "Чанд грамма? 🍰 500-59, 800-79, 1000-99"
    if "комбо" in t: return "Комбо1-199 🔥 Комбо2-179 🔥"
    return "Ассалому алейкум! 🙏 Ман Сумая. Чӣ мехохи? 🍓"

async def start(update, context):
    kb = [[KeyboardButton("🍓 Клубника"), KeyboardButton("🍰 Трайфл")],[KeyboardButton("🔥 Комбо"), KeyboardButton("📸 Меню")],[KeyboardButton("👩‍💼 Менеджер")]]
    await update.message.reply_text("Ассалому алейкум! 🙏 Ман Сумая 😍\n\n🍓 10-79 | 12-99 | 20-149\n🍰 500-59 | 800-79 | 1000-99\n🔥 Комбо 199 / 179\n🚀 Доставка 20", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def confirm_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not context.args: return
    uid = int(context.args[0]); TRUSTED.add(uid)
    await update.message.reply_text(f"✅ Чек ок {uid}")
    try: await context.bot.send_message(chat_id=uid, text="Қабул шуд! ✅ Чек ок. Занг мезанам 📞❤️")
    except: pass

async def reject_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not context.args: return
    uid = int(context.args[0])
    try: await context.bot.send_message(chat_id=uid, text="Чек нест 😔 Чекашро парто 🧾")
    except: pass

async def reply_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if len(context.args) < 2: return
    uid = int(context.args[0]); txt = " ".join(context.args[1:])
    try: await context.bot.send_message(chat_id=uid, text=f"Сумая: {txt}")
    except: pass

async def clients_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    txt = "👥 Клиенты:\n\n"
    for uid, info in list(CLIENTS.items())[-15:]:
        txt += f"{info['name']} @{info['username']} ID:{uid} 📱{info.get('phone','-')}\n/reply {uid} текст\n\n"
    await update.message.reply_text(txt or "Нет клиентов")

async def handle(update, context):
    uid = update.message.from_user.id
    txt = update.message.text or ""
    username = update.message.from_user.username or "-"
    name = update.message.from_user.first_name or "Клиент"
    if uid not in CLIENTS: CLIENTS[uid] = {"name": name, "username": username, "phone": "-"}
    if update.message.photo:
        photo = update.message.photo[-1].file_id
        await update.message.reply_text("Месанҷам ⏳")
        try: await context.bot.send_photo(chat_id=int(ADMIN_ID), photo=photo, caption=f"🧾 ЧЕК!\n{name} @{username} ID:{uid}\nТел: {CLIENTS[uid].get('phone','-')}\nЗаказ: {ORDER_STATE.get(uid, {})}\n109090922 - 30 сом?\n/confirm {uid} /reject {uid}")
        except: pass
        return
    # Кнопки - коротко + фото
    if txt == "🍓 Клубника":
        try: await update.message.reply_photo(photo=PHOTOS["клубника"], caption="🍓 Клубника\n10-79 | 12-99 | 20-149\nЧанд дона?")
        except: await update.message.reply_text("🍓 Клубника\n10-79 | 12-99 | 20-149\nЧанд дона?")
        return
    if txt == "🍰 Трайфл":
        try: await update.message.reply_photo(photo=PHOTOS["трайфл"], caption="🍰 Трайфл\n500-59 | 800-79 | 1000-99\nЧанд грамма?")
        except: await update.message.reply_text("🍰 Трайфл\n500-59 | 800-79 | 1000-99")
        return
    if txt == "🔥 Комбо":
        try: await update.message.reply_photo(photo=PHOTOS["комбо"], caption="🔥 Комбо1-199: клубника+трайфл+роллы\n🔥 Комбо2-179: клубника+трайфл\n1 ё 2?")
        except: await update.message.reply_text("🔥 Комбо1-199 | Комбо2-179\n1 ё 2?")
        return
    if txt == "📸 Меню":
        await update.message.reply_text("📸 Меню:")
        for k, cap in [("клубника", "🍓 10-79 | 12-99 | 20-149"), ("трайфл", "🍰 500-59 | 800-79 | 1000-99"), ("пончик", "🍩 29"), ("торт", "🎂 199")]:
            try: await update.message.reply_photo(photo=PHOTOS[k], caption=cap)
            except: pass
        return
    if txt == "👩‍💼 Менеджер":
        await update.message.reply_text("Хуб, нависад 🙏")
        try: await context.bot.send_message(chat_id=int(ADMIN_ID), text=f"🔔 Менеджер!\n{name} @{username} ID:{uid}\n/reply {uid} текст")
        except: pass
        return
    # Если написал название - фото сразу, без текста
    low = txt.lower()
    if "клубника" in low and len(txt) < 25:
        try: await update.message.reply_photo(photo=PHOTOS["клубника"], caption="🍓 Чанд дона? 10-79 | 12-99 | 20-149")
        except: pass
        return
    if "трайфл" in low and len(txt) < 25:
        try: await update.message.reply_photo(photo=PHOTOS["трайфл"], caption="🍰 Чанд грамма? 500-59 | 800-79 | 1000-99")
        except: pass
        return
    st = parse_order(uid, txt)
    ans = ask_groq(uid, txt)
    if not ans: ans = fallback(txt)
    # Режем длинные ответы Грока - максимум 2 строчки
    if len(ans) > 120:
        ans = ans[:120] + "..."
    await update.message.reply_text(ans)
    if st.get("product") and st.get("qty") and st.get("delivery") and st.get("phone"):
        total = calc_sum(st)
        if total == 0: return
        CLIENTS[uid]["phone"] = st["phone"]
        is_new = uid not in TRUSTED
        # Короткий чек
        msg = f"✅ {st['product']} {st.get('qty')} - {total} сом\n{st['delivery']} | {st['phone']}\nҚабул шуд! ✅"
        if is_new:
            msg += f"\n\nЗалог 30 сом → {CARD_DC}\nЧекашро парто 🧾\nМонд: {total-30} сом"
        await update.message.reply_text(msg)
        full = f"{datetime.datetime.now().strftime('%d.%m %H:%M')} | {name} @{username} ID:{uid} | {st['product']} {st.get('qty')} | {total} сом | {st['phone']} | {st['delivery']}"
        ORDERS.append(full)
        try: requests.post(SHEET_URL, json={"name": name, "phone": st["phone"], "order": f"{st['product']} {st.get('qty')}", "sum": str(total), "delivery": st["delivery"], "address": st.get("address",""), "datetime": datetime.datetime.now().isoformat()}, timeout=10)
        except: pass
        try: await context.bot.send_message(chat_id=int(ADMIN_ID), text=f"🔥 ЗАКАЗ v6.8!\n{full}\n{'⚠️ НОВЫЙ - ЖДИ ЗАЛОГ 30 + ЧЕК' if is_new else '✅ Свой'}")
        except: pass
        ORDER_STATE[uid] = {}

app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("confirm", confirm_cmd))
app.add_handler(CommandHandler("reject", reject_cmd))
app.add_handler(CommandHandler("reply", reply_cmd))
app.add_handler(CommandHandler("clients", clients_cmd))
app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO, handle))
print("Бот v6.8 SHOCK запущен...")
app.run_polling()