import asyncio
import json
import os
import logging
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Callable, Dict, Any, Awaitable

from aiogram import Bot, Dispatcher, Router, F, BaseMiddleware
from aiogram.types import Message, CallbackQuery, Update, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage


# ========== КОНФИГУРАЦИЯ ==========
BOT_TOKEN = "8386675220:AAF7SzZvRyKLNg-s4tJsCyJD00rn48miEgc"
CHANNEL_ID = "https://t.me/+1C0sxxpS4zEzMzU5"
ADMIN_IDS = [7799543606, 8215840217]
ADMIN_CHAT_ID = -1003818646179

# Антиспам настройки
ANTISPAM_LIMIT = 5
ANTISPAM_PERIOD = 4

# Категории предложок
# Категории предложок
CATEGORIES = {
    "source": "📦 Сурсы (исходники, скрипты)",
    "crack": "💻 Кряк (взлом, патч)",
    "account": "👤 Аккаунт (логин:пароль)",
    "key": "🔑 Ключ (лицензия, активация)",
    "other": "📦 Другое"
}

# ========== БАЗА ДАННЫХ (JSON) ==========
DB_FILE = "database.json"

def load_db():
    if not os.path.exists(DB_FILE):
        return {
            "users": {},
            "suggestions": {},
            "settings": {
                "antispam_limit": ANTISPAM_LIMIT,
                "antispam_period": ANTISPAM_PERIOD,
                "require_review": True,
                "welcome_text": "👋 Привет! Это бот предложки канала <b>#CrackTimes</b>.\n\nОтправь кряк, чит или утилиту — после проверки мы опубликуем!",
                "banned_users": []
            }
        }
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(db):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def get_user(user_id: int):
    db = load_db()
    uid = str(user_id)
    if uid not in db["users"]:
        db["users"][uid] = {"submissions": [], "banned": False, "warn_count": 0}
        save_db(db)
    return db["users"][uid]

def add_submission(user_id: int, message_id: int, category: str):
    db = load_db()
    uid = str(user_id)
    if uid not in db["users"]:
        db["users"][uid] = {"submissions": [], "banned": False, "warn_count": 0}
    submission = {"message_id": message_id, "category": category, "time": datetime.now().isoformat(), "status": "pending"}
    db["users"][uid]["submissions"].append(submission)
    sub_id = f"{user_id}_{message_id}"
    db["suggestions"][sub_id] = {
        "user_id": user_id,
        "message_id": message_id,
        "category": category,
        "time": datetime.now().isoformat(),
        "status": "pending"
    }
    save_db(db)
    return sub_id

def update_submission_status(sub_id: str, status: str):
    db = load_db()
    if sub_id in db["suggestions"]:
        db["suggestions"][sub_id]["status"] = status
        save_db(db)

def get_submission(sub_id: str):
    db = load_db()
    return db["suggestions"].get(sub_id)

def ban_user(user_id: int):
    db = load_db()
    uid = str(user_id)
    if uid not in db["users"]:
        db["users"][uid] = {"submissions": [], "banned": False, "warn_count": 0}
    db["users"][uid]["banned"] = True
    if uid not in db["settings"]["banned_users"]:
        db["settings"]["banned_users"].append(uid)
    save_db(db)

def unban_user(user_id: int):
    db = load_db()
    uid = str(user_id)
    if uid in db["users"]:
        db["users"][uid]["banned"] = False
    if uid in db["settings"]["banned_users"]:
        db["settings"]["banned_users"].remove(uid)
    save_db(db)

def is_banned(user_id: int) -> bool:
    db = load_db()
    return str(user_id) in db["settings"]["banned_users"]

def get_stats():
    db = load_db()
    total = len(db["suggestions"])
    pending = sum(1 for s in db["suggestions"].values() if s["status"] == "pending")
    approved = sum(1 for s in db["suggestions"].values() if s["status"] == "approved")
    rejected = sum(1 for s in db["suggestions"].values() if s["status"] == "rejected")
    banned_count = len(db["settings"]["banned_users"])
    return {
        "total": total,
        "pending": pending,
        "approved": approved,
        "rejected": rejected,
        "banned": banned_count,
        "users": len(db["users"])
    }

def get_settings():
    db = load_db()
    return db["settings"]

def update_setting(key: str, value):
    db = load_db()
    db["settings"][key] = value
    save_db(db)

def get_banned_users():
    db = load_db()
    return db["settings"]["banned_users"]

def get_all_users():
    db = load_db()
    return list(db["users"].keys())

def get_pending_submissions():
    db = load_db()
    pending = []
    for sub_id, sub in db["suggestions"].items():
        if sub.get("status") == "pending":
            sub["id"] = sub_id
            pending.append(sub)
    return pending

# ========== КЛАВИАТУРЫ ==========
def main_menu_kb():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📨 Отправить предложку")],
            [KeyboardButton(text="📋 Мои предложки"), KeyboardButton(text="ℹ️ О боте")]
        ],
        resize_keyboard=True
    )

def category_kb():
    buttons = []
    row = []
    for key, label in CATEGORIES.items():
        row.append(InlineKeyboardButton(text=label, callback_data=f"cat_{key}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def moderation_kb(sub_id: str, user_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Принять", callback_data=f"approve_{sub_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{sub_id}")
        ],
        [
            InlineKeyboardButton(text="🚫 Забанить", callback_data=f"ban_{user_id}"),
            InlineKeyboardButton(text="👁 Профиль", callback_data=f"profile_{user_id}")
        ]
    ])

def admin_panel_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats"),
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="admin_settings")
        ],
        [
            InlineKeyboardButton(text="🚫 Забаненные", callback_data="admin_banned"),
            InlineKeyboardButton(text="📬 Очередь", callback_data="admin_queue")
        ],
        [
            InlineKeyboardButton(text="📢 Рассылка", callback_data="admin_broadcast"),
            InlineKeyboardButton(text="🔄 Антиспам", callback_data="admin_antispam")
        ]
    ])

def settings_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Приветствие", callback_data="set_welcome")],
        [InlineKeyboardButton(text="⏱ Лимит спама", callback_data="set_spam_limit")],
        [InlineKeyboardButton(text="⏳ Период спама", callback_data="set_spam_period")],
        [InlineKeyboardButton(text="🔍 Ревью вкл/выкл", callback_data="set_review")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")]
    ])

def back_kb(cb: str = "admin_back"):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="◀️ Назад", callback_data=cb)]
    ])

# ========== АНТИСПАМ МИДЛВЭР ==========
class AntiSpamMiddleware(BaseMiddleware):
    def __init__(self):
        self.user_messages: Dict[int, list] = defaultdict(list)
        self.user_texts: Dict[int, dict] = defaultdict(dict)
        self.user_commands: Dict[int, list] = defaultdict(list)
        self.processing_users: set = set()

    async def __call__(self, handler: Callable, event: Update, data: Dict[str, Any]) -> Any:
        if not hasattr(event, 'message') or event.message is None:
            return await handler(event, data)
        
        message = event.message
        user_id = message.from_user.id
        
        if is_banned(user_id):
            await message.answer("🚫 Вы заблокированы в боте.")
            return
        
        settings = get_settings()
        limit = settings.get("antispam_limit", ANTISPAM_LIMIT)
        period = settings.get("antispam_period", ANTISPAM_PERIOD)
        
        now = datetime.now()
        cutoff = now - timedelta(seconds=period)
        
        self.user_messages[user_id] = [t for t in self.user_messages[user_id] if t > cutoff]
        self.user_commands[user_id] = [t for t in self.user_commands[user_id] if t > cutoff]
        
        # Защита от флуда командами
        if message.text and message.text.startswith('/'):
            if len(self.user_commands[user_id]) >= 3:
                await message.answer("⚠️ **Не флудите командами!**\nПодождите немного.", parse_mode="Markdown")
                return
            self.user_commands[user_id].append(now)
            return await handler(event, data)
        
        # Защита от повторных сообщений
        if message.text and message.text.strip():
            text_lower = message.text.lower().strip()
            last_text_time = self.user_texts[user_id].get(text_lower)
            if last_text_time and (now - last_text_time).total_seconds() < 60:
                await message.answer("🔄 **Это сообщение уже было отправлено!**\nНе дублируйте.", parse_mode="Markdown")
                return
            self.user_texts[user_id][text_lower] = now
            old_texts = [t for t, ts in self.user_texts[user_id].items() if (now - ts).total_seconds() > 300]
            for old in old_texts:
                del self.user_texts[user_id][old]
        
        # Проверка на общее количество
        if len(self.user_messages[user_id]) >= limit:
            await message.answer(
                f"⚠️ **Слишком много сообщений!**\nПодождите **{period} секунд**.\n\n"
                f"📊 Лимит: {limit} сообщений за {period} сек.",
                parse_mode="Markdown"
            )
            return
        
        # Защита от лагов
        if user_id in self.processing_users:
            await message.answer("⏳ **Ваше сообщение ещё обрабатывается!**\nПодождите...", parse_mode="Markdown")
            return
        
        self.processing_users.add(user_id)
        try:
            self.user_messages[user_id].append(now)
            return await handler(event, data)
        finally:
            await asyncio.sleep(1)
            self.processing_users.discard(user_id)

# ========== СОСТОЯНИЯ ==========
class SuggestStates(StatesGroup):
    waiting_category = State()
    waiting_content = State()

class AdminStates(StatesGroup):
    broadcast = State()
    set_welcome = State()
    set_spam_limit = State()
    set_spam_period = State()

# ========== ОБРАБОТЧИКИ ==========
user_router = Router()
admin_router = Router()

# Применяем антиспам
user_router.message.middleware(AntiSpamMiddleware())

# ---------- User handlers ----------
@user_router.message(CommandStart())
async def cmd_start(message: Message):
    settings = get_settings()
    welcome = settings.get("welcome_text", "👋 Добро пожаловать в бот предложки <b>#CrackTimes</b>!")
    await message.answer(welcome, reply_markup=main_menu_kb(), parse_mode="HTML")

@user_router.message(F.text == "📨 Отправить предложку")
async def suggest_start(message: Message, state: FSMContext):
    await state.set_state(SuggestStates.waiting_category)
    await message.answer("📂 Выберите категорию вашей предложки:", reply_markup=category_kb())

@user_router.callback_query(F.data.startswith("cat_"))
async def category_selected(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    category = callback.data.split("_", 1)[1]
    await state.update_data(category=category)
    await state.set_state(SuggestStates.waiting_content)
    await callback.message.edit_text(
        f"✅ Категория: <b>{CATEGORIES[category]}</b>\n\n"
        "📎 Теперь отправьте:\n"
        "• Текст с описанием\n"
        "• Файл / архив\n"
        "• Ссылку\n\n"
        "<i>Одно сообщение = одна предложка</i>",
        parse_mode="HTML"
    )

@user_router.callback_query(F.data == "cancel")
async def cancel_suggest(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await state.clear()
    await callback.message.edit_text("❌ Отменено.")

@user_router.message(SuggestStates.waiting_content)
async def receive_suggestion(message: Message, state: FSMContext, bot: Bot):
    if is_banned(message.from_user.id):
        await message.answer("🚫 Вы заблокированы в боте.")
        return
    
    data = await state.get_data()
    category = data.get("category", "other")
    await state.clear()

    sub_id = add_submission(message.from_user.id, message.message_id, category)
    cat_label = CATEGORIES.get(category, category)
    
    header = (
        f"📬 <b>Новая предложка #{sub_id}</b>\n"
        f"👤 От: <a href='tg://user?id={message.from_user.id}'>{message.from_user.full_name}</a> "
        f"(<code>{message.from_user.id}</code>)\n"
        f"🏷 Категория: {cat_label}"
    )

    await bot.send_message(ADMIN_CHAT_ID, header, parse_mode="HTML")
    await message.forward(ADMIN_CHAT_ID)
    await bot.send_message(ADMIN_CHAT_ID, "⬆️ Что делаем?", reply_markup=moderation_kb(sub_id, message.from_user.id))

    await message.answer(
        "✅ <b>Предложка отправлена на проверку!</b>\n\n"
        "⏳ Ожидайте — модераторы рассмотрят её в ближайшее время.",
        parse_mode="HTML",
        reply_markup=main_menu_kb()
    )

@user_router.message(F.text == "📋 Мои предложки")
async def my_suggestions(message: Message):
    user = get_user(message.from_user.id)
    subs = user.get("submissions", [])
    if not subs:
        await message.answer("📭 У вас пока нет предложок.")
        return
    text = "📋 <b>Ваши предложки:</b>\n\n"
    icons = {"pending": "⏳", "approved": "✅", "rejected": "❌"}
    for s in subs[-10:]:
        icon = icons.get(s["status"], "❓")
        cat = CATEGORIES.get(s["category"], s["category"])
        text += f"{icon} {cat} — <i>{s['time'][:10]}</i>\n"
    await message.answer(text, parse_mode="HTML")

@user_router.message(F.text == "ℹ️ О боте")
async def about_bot(message: Message):
    await message.answer(
        "ℹ️ <b>Бот предложки #CrackTimes</b>\n\n"
        "Здесь вы можете предложить:\n"
        "💻 Кряки и патчи\n"
        "🎮 Приватные читы\n"
        "🔧 Полезные утилиты\n\n"
        "После проверки модераторами — публикуем в канале!",
        parse_mode="HTML"
    )

# ---------- Admin moderation ----------
@admin_router.callback_query(F.data.startswith("approve_"))
async def approve_suggestion(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    
    await callback.answer("✅ Публикую...")
    sub_id = callback.data.split("_", 1)[1]
    update_submission_status(sub_id, "approved")
    
    submission = get_submission(sub_id)
    if submission:
        user_id = submission["user_id"]
        message_id = submission["message_id"]
        try:
            await bot.forward_message(CHANNEL_ID, ADMIN_CHAT_ID, message_id)
            await bot.send_message(user_id, "🎉 <b>Ваша предложка принята и опубликована в канале!</b>", parse_mode="HTML")
        except Exception as e:
            print(f"Ошибка публикации: {e}")
    
    await callback.message.edit_text(f"✅ Предложка <code>{sub_id}</code> одобрена и опубликована.", parse_mode="HTML")

@admin_router.callback_query(F.data.startswith("reject_"))
async def reject_suggestion(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    
    await callback.answer("❌ Отклоняю...")
    sub_id = callback.data.split("_", 1)[1]
    update_submission_status(sub_id, "rejected")
    
    submission = get_submission(sub_id)
    if submission:
        user_id = submission["user_id"]
        await bot.send_message(user_id, "❌ <b>Ваша предложка отклонена модератором.</b>", parse_mode="HTML")
    
    await callback.message.edit_text(f"❌ Предложка <code>{sub_id}</code> отклонена.", parse_mode="HTML")

@admin_router.callback_query(F.data.startswith("ban_"))
async def ban_user_cb(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    
    await callback.answer("🔨 Баню...")
    user_id = int(callback.data.split("_")[1])
    ban_user(user_id)
    await bot.send_message(user_id, "🚫 <b>Вы заблокированы в боте предложки.</b>", parse_mode="HTML")
    await callback.message.answer(f"🚫 Пользователь <code>{user_id}</code> заблокирован.", parse_mode="HTML")

@admin_router.callback_query(F.data.startswith("profile_"))
async def view_profile(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    
    await callback.answer()
    user_id = int(callback.data.split("_")[1])
    user = get_user(user_id)
    subs = user.get("submissions", [])
    total = len(subs)
    approved = sum(1 for s in subs if s["status"] == "approved")
    rejected = sum(1 for s in subs if s["status"] == "rejected")
    text = (
        f"👤 <b>Профиль пользователя</b>\n"
        f"ID: <code>{user_id}</code>\n"
        f"Забанен: {'🚫 Да' if user.get('banned') else '✅ Нет'}\n\n"
        f"📊 Предложок всего: {total}\n"
        f"✅ Принято: {approved}\n"
        f"❌ Отклонено: {rejected}"
    )
    await callback.message.answer(text, parse_mode="HTML")

# ---------- Admin panel ----------
@admin_router.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён!")
        return
    await message.answer("⚙️ <b>Панель администратора</b>", parse_mode="HTML", reply_markup=admin_panel_kb())

@admin_router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    stats = get_stats()
    text = (
        "📊 <b>Статистика бота</b>\n\n"
        f"👥 Пользователей: <b>{stats['users']}</b>\n"
        f"📬 Всего предложок: <b>{stats['total']}</b>\n"
        f"⏳ На проверке: <b>{stats['pending']}</b>\n"
        f"✅ Принято: <b>{stats['approved']}</b>\n"
        f"❌ Отклонено: <b>{stats['rejected']}</b>\n"
        f"🚫 Забанено: <b>{stats['banned']}</b>"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())

@admin_router.callback_query(F.data == "admin_settings")
async def admin_settings(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    settings = get_settings()
    text = (
        "⚙️ <b>Настройки бота</b>\n\n"
        f"🔍 Ревью: {'✅ Вкл' if settings.get('require_review') else '❌ Выкл'}\n"
        f"⏱ Лимит спама: <b>{settings.get('antispam_limit', 3)}</b> сообщений\n"
        f"⏳ Период: <b>{settings.get('antispam_period', 3600)}</b> сек\n\n"
        "Выберите что изменить:"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=settings_kb())

@admin_router.callback_query(F.data == "set_review")
async def toggle_review(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    settings = get_settings()
    new_val = not settings.get("require_review", True)
    update_setting("require_review", new_val)
    status = "✅ включено" if new_val else "❌ выключено"
    await callback.answer(f"Ревью {status}!", show_alert=True)
    await admin_settings(callback)

@admin_router.callback_query(F.data == "set_spam_limit")
async def set_spam_limit(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await state.set_state(AdminStates.set_spam_limit)
    await callback.message.edit_text("⏱ Введите новый лимит сообщений (число, например: 3):", reply_markup=back_kb())
    await callback.answer()

@admin_router.message(AdminStates.set_spam_limit)
async def save_spam_limit(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён!")
        return
    try:
        val = int(message.text)
        update_setting("antispam_limit", val)
        await state.clear()
        await message.answer(f"✅ Лимит спама обновлён: <b>{val}</b>", parse_mode="HTML", reply_markup=admin_panel_kb())
    except ValueError:
        await message.answer("❌ Введите число!")

@admin_router.callback_query(F.data == "set_spam_period")
async def set_spam_period(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await state.set_state(AdminStates.set_spam_period)
    await callback.message.edit_text("⏳ Введите период в секундах (например: 3600 = 1 час):", reply_markup=back_kb())
    await callback.answer()

@admin_router.message(AdminStates.set_spam_period)
async def save_spam_period(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён!")
        return
    try:
        val = int(message.text)
        update_setting("antispam_period", val)
        await state.clear()
        await message.answer(f"✅ Период обновлён: <b>{val} сек</b>", parse_mode="HTML", reply_markup=admin_panel_kb())
    except ValueError:
        await message.answer("❌ Введите число!")

@admin_router.callback_query(F.data == "admin_banned")
async def admin_banned(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    banned = get_banned_users()
    if not banned:
        text = "✅ Забаненных пользователей нет."
        await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())
        return
    
    buttons = []
    for uid in banned:
        buttons.append([InlineKeyboardButton(text=f"🔓 Разбанить {uid}", callback_data=f"unban_{uid}")])
    buttons.append([InlineKeyboardButton(text="◀️ Назад", callback_data="admin_back")])
    
    text = "🚫 <b>Забаненные пользователи:</b>\n\nНажмите на пользователя, чтобы разбанить."
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

@admin_router.callback_query(F.data.startswith("unban_"))
async def unban_user_cb(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    
    user_id = int(callback.data.split("_")[1])
    unban_user(user_id)  # используем функцию из database
    
    await bot.send_message(user_id, "✅ <b>Вы разблокированы в боте!</b>\n\nТеперь вы снова можете отправлять предложки.", parse_mode="HTML")
    await callback.answer(f"✅ Пользователь {user_id} разбанен!")
    await admin_banned(callback)

@admin_router.callback_query(F.data == "admin_banned")
async def admin_banned(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    banned = get_banned_users()
    if not banned:
        text = "✅ Забаненных пользователей нет."
    else:
        text = "🚫 <b>Забаненные пользователи:</b>\n\n"
        for uid in banned:
            text += f"• <code>{uid}</code>\n"
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())

@admin_router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_start(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await state.set_state(AdminStates.broadcast)
    await callback.message.edit_text("📢 Отправьте сообщение для рассылки всем пользователям:", reply_markup=back_kb())
    await callback.answer()

@admin_router.message(AdminStates.broadcast)
async def do_broadcast(message: Message, state: FSMContext, bot: Bot):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён!")
        return
    users = get_all_users()
    sent, failed = 0, 0
    for uid in users:
        try:
            await bot.send_message(int(uid), f"📢 <b>Сообщение от администрации:</b>\n\n{message.text}", parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    await state.clear()
    await message.answer(f"✅ Рассылка завершена!\nОтправлено: {sent}, ошибок: {failed}", reply_markup=admin_panel_kb())

@admin_router.callback_query(F.data == "admin_antispam")
async def admin_antispam(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    settings = get_settings()
    text = (
        "🔄 <b>Антиспам настройки</b>\n\n"
        f"Лимит: <b>{settings.get('antispam_limit', 3)}</b> сообщений\n"
        f"Период: <b>{settings.get('antispam_period', 3600)}</b> сек\n\n"
        "Изменить через ⚙️ Настройки"
    )
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())

@admin_router.callback_query(F.data == "admin_queue")
async def admin_queue(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    pending = get_pending_submissions()
    if not pending:
        text = "✅ Очередь пуста — нет предложок на проверке."
    else:
        text = f"📬 <b>На проверке: {len(pending)} предложок</b>\n\n"
        for sub in pending[:10]:
            cat = CATEGORIES.get(sub["category"], sub["category"])
            text += f"• <code>{sub['id']}</code> | {cat} | {sub['time'][:10]}\n"
    await callback.message.edit_text(text, parse_mode="HTML", reply_markup=back_kb())

@admin_router.callback_query(F.data == "admin_back")
async def admin_back(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("⛔ У вас нет прав!", show_alert=True)
        return
    await callback.answer()
    await callback.message.edit_text("⚙️ <b>Панель администратора</b>", parse_mode="HTML", reply_markup=admin_panel_kb())

# ========== ЗАПУСК БОТА ==========
async def main():
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    
    dp.include_router(admin_router)
    dp.include_router(user_router)
    
    await bot.delete_webhook(drop_pending_updates=True)
    print("🚀 CrackTimes бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())