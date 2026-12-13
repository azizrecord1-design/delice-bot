import os, requests, re, datetime, asyncio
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
STATS = {"today": 0, "total": 0}
TRUSTED = set()
CLIENTS = {}
ORDER_STATE = {}
# --- НОВОЕ: с кем сейчас говорит менеджер ---
TALK_WITH = None

CARD_DC = "109090922"

PHOTOS = {
    "клубника": "https://images.unsplash.com/photo-1565958011703-44f9829ba187?w=800",
    "трайфл": "https://images.unsplash.com/photo-1488477181946-6428a0291777?w=800",
    "пончик": "https://images.unsplash.com/photo-1551024601-bec78aea704b?w=800",
    "торт": "https://images.unsplash.com/photo-1578985545062-69928b1d9587?w=800",
    "роллы": "https://images.unsplash.com/photo-1551024506-0bccd828d307?w=800",
    "комбо": "https://images.unsplash.com/photo-1488477181946-6428a0291777?w=800",
}

SYSTEM = """Ты - Сумая, продавец Delice Deserts, Душанбе. Теплая, с эмодзи, на языке клиента.
ТВОИ СЛОВА:
- "Ассалому алейкум! 🙏😍 Ман Сумая"
- "Имрӯз чӣ фармоиш медиҳи? 🍓😋"
- "Чанд дона? 🍓" / "Чанд грамма? 🍰"
- "Даставка ё Хдтон миёен? 🛵"
- "Номерҳои даститон 📱"
- "Адрес ва Вақт 📍🕐"
- "Чекашро парто 🧾🙏"
- "Чекро месанҷад, ози ҷавобша мега ⏳😊"
- "Заказтона қабул кардем! ✅🎉"
- "Сумая камтар пас занг мезанад 📞❤️"
- "Ташакур! ❤️😘"
- ЕСЛИ ТОРГУЮТСЯ: "Аз мо, аз ҳама арзон, ҳам бамазаҳай 😋"
МЕНЮ:
- Клубника: ТОЛЬКО ШТУКИ! 10шт-79, 12шт-99, 20шт-149
- Трайфл: ТОЛЬКО ГРАММЫ! 500г-59, 800г-79, 1000г-99
- Пончик-29, Роллы-49, Торт-199
- Комбо 1-199 = Клубника 10 дона + Трайфл 800г + Роллы. Комбо 2-179 = Клубника 12 дона + Трайфл 1000г
- Доставка-20, Самовывоз Айни 46/2, Карта 109090922 (Сумая)
ТЕЛЕФОН: Ровно 9 цифр, пример 90 123 45 67.
ЗАЛОГ: Первый заказ - залог 30 сом на 109090922. Залог входит в сумму.
ФОТО: Если клиент спрашивает про товар, скажи "Мана, бубин 😍📸" - бот сам отправит фото. Ты только болтай.
ДИАЛОГ: По одному вопросу. Не говори "нажми /start".
"""

def _call_groq(model, msgs):
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {GROQ_KEY}", "Content-Type": "application/json"},
            json={"model": model, "messages": msgs, "temperature": 0.6, "max_tokens": 400}, timeout=10)
        return r.json()
    except:
        return None

async def ask_groq(uid, text):
    if uid not in HISTORY: HISTORY[uid] = []
    HISTORY[uid].append({"role": "user", "content": text})
    msgs = [{"role": "system", "content": SYSTEM}] + HISTORY[uid][-14:]
    MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile", "qwen/qwen3-32b"]
    for model in MODELS:
        data = await asyncio.to_thread(_call_groq, model, msgs)
        if data and "choices" in data:
            ans = data["choices"][0]["message"]["content"]
            HISTORY[uid].append({"role": "assistant", "content": ans})
            print(f"✅ Groq: {model}")
            return ans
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
    if "доставка" in t or "даставка" in t: st["delivery"] = "Доставка 20 сом"
    if "самовывоз" in t or "хдтон" in t or "миёен" in t or "айни" in t: st["delivery"] = "Самовывоз Айни 46/2"
    digits = re.sub(r"\D", "", text)
    if digits.startswith("992") and len(digits) == 12: digits = digits[3:]
    if len(digits) == 9: st["phone"] = digits
    if "айни" in t or "куча" in t or "район" in t or "мкр" in t or "дом" in t: st["address"] = text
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
    if "арзон" in t or "дорого" in t: return "Аз мо, аз ҳама арзон, ҳам бамазаҳай 😋"
    if "клубника" in t: return "Клубника 🍓 Чанд дона? 10шт-79, 12шт-99, 20шт-149"
    if "трайфл" in t: return "Трайфл 🍰 Чанд грамма? 500г-59, 800г-79, 1000г-99"
    if "комбо" in t: return "🔥 Комбо 1-199: Клубника 10 + Трайфл 800г + Роллы\n🔥 Комбо 2-179: Клубника 12 + Трайфл 1000г"
    return "Ассалому алейкум! 🙏😍 Ман Сумая. Имрӯз чӣ фармоиш медиҳи? 🍓😋"

async def send_photo_for(update, key, caption):
    url = PHOTOS.get(key)
    if url:
        try: await update.message.reply_photo(photo=url, caption=caption)
        except: pass

async def start(update, context):
    kb = [[KeyboardButton("🍓 Клубника 📸"), KeyboardButton("🍰 Трайфл 📸")],[KeyboardButton("🍩 Пончик 📸"), KeyboardButton("🎂 Торт 📸")],[KeyboardButton("🔥 Комбо чи дорад? 📸"), KeyboardButton("📸 Хамаи меню")],[KeyboardButton("👩‍💼 Менеджерро даъват кун")]]
    await update.message.reply_text(f"Ассалому алейкум! 🙏😍 Ман Сумая\nИмрӯз чӣ фармоиш медиҳи? 🍓😋\n\nНапиши название - я покажу фото! 📸\n🍓 Клубника 10шт-79, 12шт-99, 20шт-149\n🍰 Трайфл 500г-59, 800г-79, 1000г-99\n🍩 Пончик-29, 🌯 Роллы-49, 🎂 Торт-199\n🔥 Комбо 1-199, Комбо 2-179\nДоставка 20 сом 🛵, Самовывоз Айни 46/2\nЗалог 30 сом на DC/Alif {CARD_DC} (Сумая)\n\nАз мо, аз ҳама арзон, ҳам бамазаҳай 😋", reply_markup=ReplyKeyboardMarkup(kb, resize_keyboard=True))

async def confirm_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not context.args: await update.message.reply_text("Напиши: /confirm ID"); return
    uid = int(context.args[0]); TRUSTED.add(uid)
    await update.message.reply_text(f"✅ Чек тасдик шуд для {uid}!")
    try: await context.bot.send_message(chat_id=uid, text="Заказтона қабул кардем! ✅🎉 Чек тасдик шуд. Сумая камтар пас занг мезанад 📞❤️ Ташакур! ❤️😘")
    except: pass

async def reject_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not context.args: return
    uid = int(context.args[0])
    await update.message.reply_text(f"❌ Чек отклонён {uid}")
    try: await context.bot.send_message(chat_id=uid, text="Чек тасдик нашуд 😔 Чекашро парто 🧾🙏 ё занг зан +992908995551")
    except: pass

async def reply_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if len(context.args) < 2: await update.message.reply_text("Напиши: /reply ID текст"); return
    uid = int(context.args[0]); txt = " ".join(context.args[1:])
    try: await context.bot.send_message(chat_id=uid, text=f"👩‍💼 Сумая: {txt}"); await update.message.reply_text("✅ Отправил")
    except: await update.message.reply_text("Не смог")

async def clients_cmd(update, context):
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not CLIENTS: await update.message.reply_text("Пока никто не писал."); return
    txt = "👥 Кто писал:\n\n"
    for uid, info in list(CLIENTS.items())[-15:]:
        txt += f"• {info['name']} @{info['username']} ID:{uid} Тел:{info.get('phone','-')}\n/reply {uid} текст\n/talk {uid} - диалог\n\n"
    await update.message.reply_text(txt)

# --- НОВЫЕ КОМАНДЫ: /talk и /end ---
async def talk_cmd(update, context):
    global TALK_WITH
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if not context.args:
        await update.message.reply_text("Напиши: /talk ID\nНапример: /talk 7760311210")
        return
    TALK_WITH = int(context.args[0])
    await update.message.reply_text(f"💬 Диалог начат с {TALK_WITH}!\nТеперь пиши просто текст, без /reply - всё уйдёт клиенту.\nЧтобы закончить - напиши /end")
    try: await context.bot.send_message(chat_id=TALK_WITH, text="👩‍💼 Сумая подключилась! 🙏 Теперь пишите, я тут, отвечаю сама ❤️")
    except: pass

async def end_cmd(update, context):
    global TALK_WITH
    if str(update.message.from_user.id) != str(ADMIN_ID): return
    if TALK_WITH is None:
        await update.message.reply_text("Диалога нет.")
        return
    old = TALK_WITH
    TALK_WITH = None
    await update.message.reply_text(f"✅ Диалог с {old} закончен. Бот снова работает сам.")
    try: await context.bot.send_message(chat_id=old, text="Ташакур! ❤️😘 Сумая ушла, но бот тут, пишите если что 🍓")
    except: pass

async def handle(update, context):
    global TALK_WITH
    uid = update.message.from_user.id
    txt = update.message.text or ""
    username = update.message.from_user.username or "-"
    name = update.message.from_user.first_name or "Клиент"
    is_admin = str(uid) == str(ADMIN_ID)

    # --- ЕСЛИ ПИШЕТ АДМИН И ИДЁТ ДИАЛОГ - пересылаем клиенту ---
    if is_admin and TALK_WITH is not None:
        if update.message.photo:
            try: await context.bot.send_photo(chat_id=TALK_WITH, photo=update.message.photo[-1].file_id, caption="👩‍💼 Сумая: фото")
            except: pass
            return
        if txt.startswith("/"): return
        try: await context.bot.send_message(chat_id=TALK_WITH, text=f"👩‍💼 Сумая: {txt}")
        except: pass
        return

    if uid not in CLIENTS: CLIENTS[uid] = {"name": name, "username": username, "phone": "-"}
    # --- ЕСЛИ ПИШЕТ КЛИЕНТ И ИДЁТ ДИАЛОГ С НИМ - пересылаем админу, бот молчит ---
    if not is_admin and TALK_WITH == uid:
        if update.message.photo:
            try: await context.bot.send_photo(chat_id=int(ADMIN_ID), photo=update.message.photo[-1].file_id, caption=f"💬 Фото от {name} ID:{uid}")
            except: pass
            return
        try: await context.bot.send_message(chat_id=int(ADMIN_ID), text=f"💬 {name} ID:{uid}:\n{txt}\n\nЧтобы ответить - просто напиши текст. /end - закончить.")
        except: pass
        return

    if update.message.photo:
        photo = update.message.photo[-1].file_id
        await update.message.reply_text("Чекро месанҷад, ози ҷавобша мега ⏳😊")
        try: await context.bot.send_photo(chat_id=int(ADMIN_ID), photo=photo, caption=f"🧾 ЧЕК НА ПРОВЕРКУ!\nКлиент: {name} @{username} ID:{uid}\nТел: {CLIENTS[uid].get('phone','-')}\nЗаказ: {ORDER_STATE.get(uid, {})}\nПроверь в DC/Alif {CARD_DC} - 30 сом?\n/confirm {uid} - если да\n/reject {uid} - если нет")
        except: pass
        return
    if txt == "🍓 Клубника 📸":
        await send_photo_for(update, "клубника", "Мана, бубин! 😍🍓 Клубника в шоколаде - свежая, сегодня приготовили!\n10шт-79, 12шт-99, 20шт-149\nЧанд дона мехохи? 🍓")
        return
    if txt == "🍰 Трайфл 📸":
        await send_photo_for(update, "трайфл", "Мана, бубин! 😍🍰 Трайфл - нежный, вкусный!\n500г-59, 800г-79, 1000г-99\nЧанд грамма мехохи? 🍰")
        return
    if txt == "🍩 Пончик 📸":
        await send_photo_for(update, "пончик", "Мана, бубин! 😍🍩 Пончик - 29 сом!\nЧанд дона мехохи?")
        return
    if txt == "🎂 Торт 📸":
        await send_photo_for(update, "торт", "Мана, бубин! 😍🎂 Блинный торт - 199 сом, целый!\nМехохи?")
        return
    if txt == "📸 Хамаи меню":
        await update.message.reply_text("Мана, хамаи меню! 😍📸 Аз мо, аз ҳама арзон, ҳам бамазаҳай 😋")
        await send_photo_for(update, "клубника", "🍓 Клубника: 10шт-79, 12шт-99, 20шт-149")
        await send_photo_for(update, "трайфл", "🍰 Трайфл: 500г-59, 800г-79, 1000г-99")
        await send_photo_for(update, "пончик", "🍩 Пончик - 29 сом")
        await send_photo_for(update, "торт", "🎂 Торт - 199 сом")
        await update.message.reply_text("Кадомашро мехохи? Просто навиш номашро! 😋")
        return
    if txt == "👩‍💼 Менеджерро даъват кун":
        await update.message.reply_text("Хуб, Сумая хозир худаш нависад 🙏")
        try: await context.bot.send_message(chat_id=int(ADMIN_ID), text=f"🔔 КЛИЕНТ ЗОВЁТ МЕНЕДЖЕРА!\n{name} @{username} ID:{uid}\nНапиши /talk {uid} - чтобы начать диалог")
        except: pass
        return
    if txt == "🔥 Комбо чи дорад? 📸":
        await send_photo_for(update, "комбо", "Мана, бубин! 😍🔥 Комбо!")
        await update.message.reply_text("🔥 Комбо 1 - 199 сом:\nКлубника 10 дона + Трайфл 800г + Роллы\n\n🔥 Комбо 2 - 179 сом:\nКлубника 12 дона + Трайфл 1000г\n\nКадомашро мехохи? 1 ё 2? 😋")
        return
    low = txt.lower()
    if "клубника" in low and len(txt) < 30:
        await send_photo_for(update, "клубника", "Мана, бубин! 😍🍓 Клубника - свежая!\n10шт-79, 12шт-99, 20шт-149\nЧанд дона? 🍓")
    elif "трайфл" in low and len(txt) < 30:
        await send_photo_for(update, "трайфл", "Мана, бубин! 😍🍰 Трайфл!\n500г-59, 800г-79, 1000г-99\nЧанд грамма? 🍰")
    elif "пончик" in low:
        await send_photo_for(update, "пончик", "Мана, бубин! 😍🍩 Пончик - 29 сом!")
    elif "торт" in low and len(txt) < 30:
        await send_photo_for(update, "торт", "Мана, бубин! 😍🎂 Торт - 199 сом!")
    st = parse_order(uid, txt)
    ans = await ask_groq(uid, txt)
    if not ans: ans = fallback(txt)
    await update.message.reply_text(ans)
    if st.get("product") and st.get("qty") and st.get("delivery") and st.get("phone"):
        total = calc_sum(st)
        if total == 0: return
        CLIENTS[uid]["phone"] = st["phone"]
        is_new = uid not in TRUSTED
        deposit_text = ""
        if is_new:
            deposit_text = f"\n\n⚠️ Барои закази якум залог 30 сомон лозим! Ба DC / Alif {CARD_DC} (Сумая) партофт кун, Чекашро парто 🧾🙏 Залог ба сумма дохил мешавад. Яъне: Заказ {total} сом, залог 30 сом, монд {total-30} сом при получении."
        await update.message.reply_text(f"✅ Хисоб:\n{st['product']} - {st.get('qty')} - {total} сом (вместе с доставкой)\n{st['delivery']}\nТел: {st['phone']}\nЗаказтона қабул кардем! ✅🎉{deposit_text}\nСумая камтар пас занг мезанад 📞❤️ Ташакур! ❤️😘")
        full = f"{datetime.datetime.now().strftime('%d.%m %H:%M')} | {name} @{username} ID:{uid} | {st['product']} {st.get('qty')} | Сумма: {total} сом | Тел: {st['phone']} | {st['delivery']} | Адрес: {st.get('address','-')}"
        ORDERS.append(full); STATS["total"]+=1; STATS["today"]+=1
        try: requests.post(SHEET_URL, json={"name": name, "phone": st["phone"], "order": f"{st['product']} {st.get('qty')}", "sum": str(total), "delivery": st["delivery"], "address": st.get("address",""), "datetime": datetime.datetime.now().isoformat()}, timeout=10)
        except: pass
        try: await context.bot.send_message(chat_id=int(ADMIN_ID), text=f"🔥 НОВЫЙ ЗАКАЗ v6.8!\n{full}\n{'⚠️ НОВЫЙ КЛИЕНТ - ЖДИ ЗАЛОГ 30 сом и ЧЕК!' if is_new else '✅ Доверенный - без залога'}\nНаписать: /reply {uid} текст")
        except: pass
        ORDER_STATE[uid] = {}

app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("confirm", confirm_cmd))
app.add_handler(CommandHandler("reject", reject_cmd))
app.add_handler(CommandHandler("reply", reply_cmd))
app.add_handler(CommandHandler("clients", clients_cmd))
app.add_handler(CommandHandler("talk", talk_cmd))
app.add_handler(CommandHandler("end", end_cmd))
app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO, handle))
print("Бот v6.8 запущен - с диалогом и без зависаний...")
app.run_polling()