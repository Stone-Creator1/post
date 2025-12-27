import asyncio
import logging
import sqlite3
import io
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

from aiogram import Bot, Dispatcher, Router, F
from aiogram.client.default import DefaultBotProperties
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, FSInputFile, ReplyKeyboardMarkup, KeyboardButton, BufferedInputFile
from aiogram.filters import CommandStart, Command, StateFilter
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramAPIError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timezone

ADMIN_IDS = {7194433458}
BOT_TOKEN = "8257847334:AAEMnm76qP4a_ih0-98cw6UAXx8aVCvZHZ0"
DB_FILE = "bot_database.sqlite"
USERS_PER_PAGE = 10

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

main_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🎛️ Kanallar"), KeyboardButton(text="➕ Kanal Goşmak")],
        [KeyboardButton(text="❓ Kömek")]
    ],
    resize_keyboard=True
)

control_panel_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📝 Haty Üýtget"), KeyboardButton(text="⏰ Wagt")],
        [KeyboardButton(text="▶️ Başlat"), KeyboardButton(text="⏹️ Duruz")],
        [KeyboardButton(text="📊 Ýagdaý"), KeyboardButton(text="🏠 Esasy Menýu")]
    ],
    resize_keyboard=True
)

admin_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📢 Ýaýlym"), KeyboardButton(text="📊 Statistika")],
        [KeyboardButton(text="👤 Ulanyjylar"), KeyboardButton(text="⚙️ Sazlamalar")],
        [KeyboardButton(text="🚫 Banla"), KeyboardButton(text="✅ Ban Aýyr")],
        [KeyboardButton(text="🔗 Sponsor"), KeyboardButton(text="🖼️ Surat")],
        [KeyboardButton(text="💾 Faýl"), KeyboardButton(text="🚪 Çykyş")]
    ],
    resize_keyboard=True
)

admin_user_manage_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🆔 ID Gözleg"), KeyboardButton(text="📄 Sanaw")],
        [KeyboardButton(text="🔙 Yza (Admin)")]
    ],
    resize_keyboard=True
)

admin_bot_settings_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🔧 Bot"), KeyboardButton(text="🔙 Yza (Admin)")]
    ],
    resize_keyboard=True
)

time_interval_kb = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="30 Minut", callback_data="time_0:30:0"), InlineKeyboardButton(text="1 Sagat", callback_data="time_1:0:0")],
        [InlineKeyboardButton(text="3 Sagat", callback_data="time_3:0:0"), InlineKeyboardButton(text="6 Sagat", callback_data="time_6:0:0")],
        [InlineKeyboardButton(text="12 Sagat", callback_data="time_12:0:0"), InlineKeyboardButton(text="24 Sagat", callback_data="time_24:0:0")],
        [InlineKeyboardButton(text="Ýörite ⚙️", callback_data="time_custom")]
    ]
)

send_mode_kb = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="➡️ Ileri Iber (Forward)", callback_data="mode_forward")],
        [InlineKeyboardButton(text="©️ Kopiýala (Copy)", callback_data="mode_copy")]
    ]
)

def get_utc_now():
    return datetime.now(timezone.utc).isoformat()

def init_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            join_date TEXT,
            language TEXT DEFAULT 'tk'
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            channel_id TEXT,
            interval_h INTEGER DEFAULT 1,
            interval_m INTEGER DEFAULT 0,
            interval_s INTEGER DEFAULT 0,
            status TEXT DEFAULT 'inactive',
            last_message_id INTEGER,
            msg_from_chat_id INTEGER,
            msg_id INTEGER,
            send_mode TEXT DEFAULT 'forward',
            buttons TEXT,
            FOREIGN KEY(user_id) REFERENCES users(user_id)
        )
    ''')

    try:
        cursor.execute("SELECT buttons FROM channels LIMIT 1")
    except sqlite3.OperationalError:
        print("⚠️ Updated...")
        cursor.execute("ALTER TABLE channels ADD COLUMN buttons TEXT")
        print("✅ Updated sucsessful!")

    cursor.execute('CREATE TABLE IF NOT EXISTS banned_users (user_id INTEGER PRIMARY KEY)')
    cursor.execute('CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT)')
    
    cursor.execute("INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)", ("maintenance_mode", "0"))
    cursor.execute("INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)", ("welcome_photo", "https://i.imgur.com/K5V4LzN.png"))
    cursor.execute("INSERT OR IGNORE INTO config (key, value) VALUES (?, ?)", ("sponsor_channel", None))

    conn.commit()
    conn.close()

def get_conn():
    return sqlite3.connect(DB_FILE, check_same_thread=False)

def db_add_user(user_id):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id, join_date, language) VALUES (?, ?, 'tk')", (user_id, get_utc_now()))

def db_get_language(user_id):
    with get_conn() as conn:
        res = conn.execute("SELECT language FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return res[0] if res else 'tk'

def db_set_language(user_id, lang):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO users (user_id, join_date, language) VALUES (?, ?, ?)", (user_id, get_utc_now(), lang))
        conn.execute("UPDATE users SET language = ? WHERE user_id = ?", (lang, user_id))

def db_get_config(key):
    try:
        with get_conn() as conn:
            res = conn.execute("SELECT value FROM config WHERE key=?", (key,)).fetchone()
            return res[0] if res else None
    except: return None

def db_set_config(key, value):
    with get_conn() as conn:
        conn.execute("REPLACE INTO config (key, value) VALUES (?, ?)", (key, str(value) if value is not None else None))

def db_is_banned(user_id):
    with get_conn() as conn:
        res = conn.execute("SELECT 1 FROM banned_users WHERE user_id=?", (user_id,)).fetchone()
        return res is not None

def db_ban_user(user_id):
    with get_conn() as conn:
        conn.execute("INSERT OR IGNORE INTO banned_users (user_id) VALUES (?)", (user_id,))

def db_unban_user(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM banned_users WHERE user_id=?", (user_id,))

def db_add_channel(user_id, channel_id):
    with get_conn() as conn:
        conn.execute("INSERT INTO channels (user_id, channel_id) VALUES (?, ?)", (user_id, channel_id))

def db_delete_channel(user_id, channel_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM channels WHERE user_id=? AND channel_id=?", (user_id, channel_id))

def db_check_channel_exists(user_id, channel_id):
    with get_conn() as conn:
        res = conn.execute("SELECT 1 FROM channels WHERE user_id=? AND channel_id=?", (user_id, channel_id)).fetchone()
        return res is not None

def db_get_user_channels(user_id):
    with get_conn() as conn:
        return conn.execute("SELECT channel_id FROM channels WHERE user_id=?", (user_id,)).fetchall()

def db_update_channel_msg(user_id, channel_id, from_chat, msg_id, mode):
    with get_conn() as conn:
        conn.execute("UPDATE channels SET msg_from_chat_id=?, msg_id=?, send_mode=? WHERE user_id=? AND channel_id=?", 
                     (from_chat, msg_id, mode, user_id, channel_id))

def db_update_channel_buttons(user_id, channel_id, buttons_text):
    with get_conn() as conn:
        conn.execute("UPDATE channels SET buttons=? WHERE user_id=? AND channel_id=?", 
                     (buttons_text, user_id, channel_id))

def db_update_channel_interval(user_id, channel_id, h, m, s):
    with get_conn() as conn:
        conn.execute("UPDATE channels SET interval_h=?, interval_m=?, interval_s=? WHERE user_id=? AND channel_id=?", 
                     (h, m, s, user_id, channel_id))

def db_update_channel_status(user_id, channel_id, status):
    with get_conn() as conn:
        conn.execute("UPDATE channels SET status=? WHERE user_id=? AND channel_id=?", (status, user_id, channel_id))

def db_get_channel_info(user_id, channel_id):
    with get_conn() as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM channels WHERE user_id=? AND channel_id=?", (user_id, channel_id)).fetchone()

class UserStates(StatesGroup):
    waiting_for_channel = State()
    waiting_for_message = State()
    waiting_for_send_mode = State()
    waiting_for_buttons = State()
    waiting_for_custom_time = State()

class AdminStates(StatesGroup):
    waiting_for_broadcast_message = State()
    waiting_for_broadcast_button_text = State()
    waiting_for_broadcast_button_url = State()
    waiting_for_broadcast_confirmation = State()
    waiting_for_user_id_lookup = State()
    waiting_for_ban_id = State()
    waiting_for_unban_id = State()
    waiting_for_sponsor_channel = State()
    waiting_for_welcome_photo = State()

def parse_buttons(text):
    if not text: return None
    try:
        rows = []
        for line in text.split('|'):
            row = []
            parts = line.split('-', 1)
            if len(parts) >= 2:
                btn_text = parts[0].strip()
                btn_url = parts[1].strip()
                if not btn_url.startswith('http'):
                    btn_url = 'https://' + btn_url
                row.append(InlineKeyboardButton(text=btn_text, url=btn_url))
            rows.append(row)
        return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
    except Exception as e:
        logging.error(f"Button parse: {e}")
        return None

storage = MemoryStorage()
dp = Dispatcher(storage=storage)
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
scheduler = AsyncIOScheduler(timezone="Europe/Istanbul")
router = Router()

async def access_middleware(handler, event: Message | CallbackQuery, data: dict):
    user = event.from_user
    if not user: return await handler(event, data)
    
    if db_is_banned(user.id): return
    if user.id in ADMIN_IDS: return await handler(event, data)

    m_mode = db_get_config("maintenance_mode")
    if m_mode == "1":
        if isinstance(event, Message): await event.answer("Bot bakımda.")
        else: await event.answer("Bot bakımda.", show_alert=True)
        return

    sponsor = db_get_config("sponsor_channel")
    if isinstance(event, CallbackQuery): return await handler(event, data)

    if sponsor and sponsor != "None" and (not event.text or not event.text.startswith('/start')):
        try:
            member = await bot.get_chat_member(chat_id=sponsor, user_id=user.id)
            if member.status in ['left', 'kicked']:
                kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Kanala Git", url=f"https://t.me/{sponsor.replace('@', '')}")]])
                await event.answer(f"Lütfen sponsora katılın: {sponsor}", reply_markup=kb)
                return
        except: pass

    return await handler(event, data)

async def send_scheduled_message(user_id: int, channel_id: str):
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    try:
        row = cursor.execute("SELECT * FROM channels WHERE user_id=? AND channel_id=?", (user_id, channel_id)).fetchone()
        
        if not row:
            if job := scheduler.get_job(f"{user_id}_{channel_id}"): job.remove()
            return

        if row['status'] != 'active' or not row['msg_id']:
            return

        if row['last_message_id']:
            try: 
                await bot.delete_message(chat_id=channel_id, message_id=row['last_message_id'])
                logging.info(f"Önceki mesaj silindi: {channel_id} - {row['last_message_id']}")
            except Exception as e:
                logging.error(f"Mesaj silinemedi {channel_id}: {e}")

        markup = None
        if 'buttons' in row.keys() and row['buttons']:
            markup = parse_buttons(row['buttons'])

        sent = None
        try:
            if row['send_mode'] == 'copy':
                sent = await bot.copy_message(
                    chat_id=channel_id,
                    from_chat_id=row['msg_from_chat_id'],
                    message_id=row['msg_id'],
                    reply_markup=markup
                )
            else:
                sent = await bot.forward_message(
                    chat_id=channel_id,
                    from_chat_id=row['msg_from_chat_id'],
                    message_id=row['msg_id']
                )
                
            logging.info(f"Mesaj gönderildi: {channel_id} - {sent.message_id}")
                
        except Exception as e:
            logging.error(f"ERROR {channel_id}: {e}")
            if "Forbidden" in str(e) or "chat not found" in str(e) or "bot was kicked" in str(e):
                conn.execute("UPDATE channels SET status='inactive' WHERE user_id=? AND channel_id=?", (user_id, channel_id))
                conn.commit()
                if job := scheduler.get_job(f"{user_id}_{channel_id}"): job.pause()
            return

        if sent:
            conn.execute("UPDATE channels SET last_message_id=? WHERE user_id=? AND channel_id=?", (sent.message_id, user_id, channel_id))
            conn.commit()
            
    except Exception as e:
        logging.error(f"DB error: {e}")
    finally:
        conn.close()

@router.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("Häzir ýatyryp boljak işjeň amal ýok.")
        return
    
    user_data = await state.get_data()
    current_channel = user_data.get("current_channel")
    await state.clear()
    
    if message.from_user.id in ADMIN_IDS:
        await message.answer("❌ Amal ýatyryldy.\nAdmin paneline dolanyldy.", reply_markup=admin_kb)
    else:
        if current_channel:
             await state.update_data(current_channel=current_channel)
             await message.answer("❌ Amal ýatyryldy.", reply_markup=control_panel_kb)
        else:
             await message.answer("❌ Amal ýatyryldy.\nEsasy menýu.", reply_markup=main_kb)

@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    db_add_user(user_id)
    
    photo_id = db_get_config("welcome_photo") or "https://i.imgur.com/K5V4LzN.png"
    caption = """
👋 <b>Salam! Men Poster Bot.</b>

Meni bir kanala <b>Admin</b> edip goşuň, kesgitlän hatyňyzy islendik aralykda kanalda ýaýradaryn.

Könesini pozup, täzesini ibermek arkaly kanalyňyzy hemişe täze we janly saklaryn!

Başlamak üçin aşakdaky menýuny ulanyň.
"""
    await message.answer_photo(photo=photo_id, caption=caption, reply_markup=main_kb)

@router.message(F.text.in_({"🏠 Esasy Menýu", "❓ Kömek"}))
async def main_menu_actions(message: Message, state: FSMContext):
    await state.clear()
    if message.text == "❓ Kömek":
        help_text = """
<b>Bot nähili işleýär?</b>

1. <code>➕ Kanal Goşmak</code> bilen boty kanalyňyza birikdiriň.
2. <code>🎛️ Kanallar</code> bilen sazlamak isleýän kanalyňyzy saýlaň.
3. <code>📝 Haty Üýtget</code> menýusyndan kanalda ýaýradyljak haty iberiň we iberiş usulyny (Kopiýala ýa-da Ileri Iber) saýlaň.
4. <code>⏰ Wagt</code> bilen wagt aralygyny sazlaň.
5. <code>▶️ Başlat</code> bilen awtomatiki iberişi başladyň.

❗️<b>Möhüm:</b> Hatlary pozup bilmegim üçin botuň kanalda <b>Admin</b> bolmagy we hatlary pozmak hukugynyň bolmagy zerurdyr!
"""
        await message.answer(help_text, reply_markup=main_kb)
    else:
        await message.answer("🏠 Esasy menýu.", reply_markup=main_kb)

@router.message(F.text == "➕ Kanal Goşmak")
async def add_new_channel(message: Message, state: FSMContext):
    await state.set_state(UserStates.waiting_for_channel)
    await message.answer("Gowy! Täze kanalyň ulanyjy adyny ýazyň.\n(Meselem: <code>@kanalady</code> ýa-da <code>-10012345678</code>)\n\nAmaly ýatyrmak üçin <code>/cancel</code> ýazyň.")

@router.message(StateFilter(UserStates.waiting_for_channel))
async def process_new_channel(message: Message, state: FSMContext):
    channel_id = message.text
    user_id = message.from_user.id
    
    try:
        chat_admins = await bot.get_chat_administrators(channel_id)
        admin_ids = {admin.user.id for admin in chat_admins}
        
        if bot.id not in admin_ids:
            await message.answer("❌ <b>Bot bu kanalda admin däl.</b>\nHaýyş, ilki bilen boty kanalyňyza 'Admin' edip goşuň we ähli ygtyýarlyklary beriň.")
            return
        if user_id not in admin_ids:
            await message.answer("❌ <b>Siz bu kanalda admin dälsiňiz.</b>\nBoty diňe öz administratory bolan kanallaryňyza goşup bilersiňiz.")
            return
    except Exception as e:
        logging.error(f"Kanal goşmakda ýalňyşlyk: {e}")
        await message.answer("❌ <b>Kanal tapylmady ýa-da nädogry.</b>\nUlanyjy adyny dogry ýazandygyňyzy, botuň kanalda admin bolandygyny we siziň hem admin bolandygyňyzy barlaň.")
        return
        
    if db_check_channel_exists(user_id, channel_id):
        await message.answer("⚠️ Bu kanal eýýäm goşulan.\nOny <code>🎛️ Kanallar</code> menýusyndan saýlap bilersiňiz.", reply_markup=main_kb)
        await state.clear()
        return
        
    db_add_channel(user_id, channel_id)
    await state.clear()
    await message.answer(f"✅ <code>{channel_id}</code> kanaly üstünlikli goşuldy!\nIndi ony <code>🎛️ Kanallar</code> menýusyndan dolandyryp bilersiňiz.", reply_markup=main_kb)

@router.message(F.text == "🎛️ Kanallar")
async def manage_channels(message: Message):
    user_id = message.from_user.id
    channels = db_get_user_channels(user_id)
    
    if not channels:
        await message.answer("Siz entek hiç hili kanal goşmansyňyz.\nBaşlamak üçin <code>➕ Kanal Goşmak</code> düwmesine basyň.", reply_markup=main_kb)
        return
        
    buttons = []
    for ch in channels:
        channel_id = ch[0]
        buttons.append([
            InlineKeyboardButton(text=channel_id, callback_data=f"select_channel_{channel_id}"),
            InlineKeyboardButton(text="❌ Pozmak", callback_data=f"delete_channel_{channel_id}")
        ])
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    await message.answer("Haýyş, sazlamak ýa-da pozmak isleýän kanalyňyzy saýlaň:", reply_markup=keyboard)

@router.callback_query(F.data.startswith("delete_channel_"))
async def delete_channel_confirm(callback: CallbackQuery):
    channel_id = callback.data.split("_", 2)[2]
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Hawa, Poz", callback_data=f"confirm_delete_{channel_id}"),
                InlineKeyboardButton(text="❌ Ýok", callback_data="cancel_delete")
            ]
        ]
    )
    await callback.message.edit_text(
        f"⚠️ <b>Tassyklama Gerek</b>\n\nHakykatdan hem <code>{channel_id}</code> kanalyny pozmak isleýärsiňizmi?\nBu amal yzyna alynyp bilinmez.",
        reply_markup=keyboard
    )

@router.callback_query(F.data.startswith("confirm_delete_"))
async def delete_channel_execute(callback: CallbackQuery, state: FSMContext):
    channel_id = callback.data.split("_", 2)[2]
    user_id = callback.from_user.id
    db_delete_channel(user_id, channel_id)
    await state.clear()
    await callback.message.edit_text(f"✅ <code>{channel_id}</code> kanaly we oňa degişli ähli sazlamalar üstünlikli pozuldy.")
    await callback.message.answer("🏠 Esasy menýu.", reply_markup=main_kb)

@router.callback_query(F.data == "cancel_delete")
async def delete_channel_cancel(callback: CallbackQuery):
    await callback.message.edit_text("❌ Amal ýatyryldy.")

@router.callback_query(F.data.startswith("select_channel_"))
async def select_channel_callback(callback: CallbackQuery, state: FSMContext):
    channel_id = callback.data.split("_", 2)[2]
    user_id = callback.from_user.id

    try:
        chat_admins = await bot.get_chat_administrators(channel_id)
        admin_ids = {admin.user.id for admin in chat_admins}

        if bot.id not in admin_ids or user_id not in admin_ids:
            raise Exception("Yetki yok")

        await state.update_data(current_channel=channel_id)
        await callback.message.delete()
        await callback.message.answer(f"Seçilen kanal: <code>{channel_id}</code>\nDolandyryş panelini ulany bilersiňiz.", reply_markup=control_panel_kb)

    except Exception as e:
        logging.error(e)
        await callback.message.delete()
        await callback.message.answer(f"❌ <b>Kanal Awtomatiki Pozuldy</b>\nKanal: <code>{channel_id}</code>\nSebäbi: Bot ýa-da siz admin däl.", reply_markup=main_kb)
        db_delete_channel(user_id, channel_id)
        await state.clear()

@router.message(F.text.in_({"⏰ Wagt", "▶️ Başlat", "⏹️ Duruz", "📊 Ýagdaý"}))
async def control_panel_handler_main(message: Message, state: FSMContext):
    user_data = await state.get_data()
    channel_id = user_data.get("current_channel")
    user_id = message.from_user.id
    
    if not channel_id:
        await message.answer("Haýyş, ilki <code>🎛️ Kanallar</code> bilen bir kanal saýlaň.", reply_markup=main_kb)
        return
        
    channel_data = db_get_channel_info(user_id, channel_id)
    if not channel_data:
        await message.answer("❌ Ýalňyşlyk: Kanal maglumatlary tapylmady.", reply_markup=main_kb)
        await state.clear()
        return

    if message.text == "⏰ Wagt":
        await message.answer("Hatyň haýsy ýygylykda iberilmegini isleýärsiňiz?", reply_markup=time_interval_kb)
        
    elif message.text == "▶️ Başlat":
        if not channel_data['msg_id']:
            await message.answer("❌ <b>Ýaýlym başlap bilmedi.</b>\nIlki bilen <code>📝 Haty Üýtget</code> düwmesi arkaly bir hat sazlamaly.")
            return
        db_update_channel_status(user_id, channel_id, "active")
        interval_str = f"{channel_data['interval_h']}s, {channel_data['interval_m']}m, {channel_data['interval_s']}s"
        await message.answer(f"🚀 <b>Ýaýlym başlandy!</b>\nHatyňyz <code>{channel_id}</code> kanalyna her <b>{interval_str}</b> bir ýaýradylar.")
        
    elif message.text == "⏹️ Duruz":
        db_update_channel_status(user_id, channel_id, "inactive")
        await message.answer(f"✋ <b>Ýaýlym duruzyldy.</b>\n<code>{channel_id}</code> kanaly üçin indi awtomatiki hat iberilmez.")
        
    elif message.text == "📊 Ýagdaý":
        status = "Işjeň ✅" if channel_data['status'] == 'active' else "Işjeň däl ❌"
        interval_str = f"{channel_data['interval_h']} sagat, {channel_data['interval_m']} minut"
        msg_preview = "Sazlandy ✅" if channel_data['msg_id'] else "Sazlanmadyk ❌"
        send_mode_text = "Ileri Iber (Forward)" if channel_data['send_mode'] == "forward" else "Kopiýala (Copy)"
        btns_status = "✅ Bar" if channel_data['buttons'] else "❌ Ýok"
        
        report_text = f"""
<b>Kanalyň Ýagdaýy</b>

<b>Kanal:</b> <code>{channel_id}</code>
<b>Ýagdaýy:</b> {status}
<b>Aralyk:</b> {interval_str}

<b>Iberiljek Hat:</b> {msg_preview}
<b>Iberiş Usuly:</b> {send_mode_text}
<b>Düwmeler:</b> {btns_status}
"""
        await message.answer(report_text)

@router.message(F.text == "📝 Haty Üýtget")
async def ask_for_message(message: Message, state: FSMContext):
    user_data = await state.get_data()
    if not user_data.get("current_channel"):
        await message.answer("Haýyş, ilki <code>🎛️ Kanallar</code> bilen bir kanal saýlaň.", reply_markup=main_kb)
        return
    await state.set_state(UserStates.waiting_for_message)
    await message.answer("Haýyş, kanalda iberiljek haty <b>ileri iberiň (forward ediň)</b> ýa-da ýazyň.\n\nAmaly ýatyrmak üçin <code>/cancel</code> ýazyň.")

@router.message(StateFilter(UserStates.waiting_for_message))
async def process_new_message(message: Message, state: FSMContext):
    await state.update_data(
        temp_message_info={
            "from_chat_id": message.chat.id,
            "message_id": message.message_id
        }
    )
    await state.set_state(UserStates.waiting_for_send_mode)
    explanation_text = """
Haýyş, bu haty kanala nähili ibermelidigini saýlaň:
---
➡️ <b>Ileri Iber (Forward):</b>
Hatyň asyl görnüşi bozulmaz.
---
©️ <b>Kopiýala (Copy):</b>
Hat botuň adyndan iberiler. <b>Düwme (Button) diňe şu modda işlär!</b>
"""
    await message.answer(explanation_text, reply_markup=send_mode_kb)

@router.callback_query(F.data.startswith("mode_"), StateFilter(UserStates.waiting_for_send_mode))
async def process_send_mode(callback: CallbackQuery, state: FSMContext):
    send_mode = callback.data.split("_")[1]
    user_data = await state.get_data()
    cid = user_data["current_channel"]
    msg_data = user_data["temp_message_info"]
    user_id = callback.from_user.id

    db_update_channel_msg(user_id, cid, msg_data["from_chat_id"], msg_data["message_id"], send_mode)
    await state.update_data(selected_mode=send_mode)

    await callback.message.delete()
    await callback.message.answer(f"✅ Hat we usul ({send_mode}) saklandy.")

    if send_mode == "copy":
        await state.set_state(UserStates.waiting_for_buttons)
        kb = ReplyKeyboardMarkup(keyboard=[
            [KeyboardButton(text="🔘 Düwme Goş")],
            [KeyboardButton(text="➡️ Geç (Düwmesiz)")]
        ], resize_keyboard=True)
        await callback.message.answer(
            "Indi bu hata <b>Link Düwmesi (URL Button)</b> goşmak isleýärsiňizmi?\n"
            "Aşakdaky menýudan saýlaň:", 
            reply_markup=kb
        )
    else:
        await state.clear()
        await state.update_data(current_channel=cid)
        await callback.message.answer("Forward modunda düwme goşulmaýar. Sazlama tamamlandy.", reply_markup=control_panel_kb)
        
        await callback.message.answer("--- ÖNIZLEME ---")
        try:
            await bot.forward_message(callback.from_user.id, msg_data["from_chat_id"], msg_data["message_id"])
        except: pass

@router.message(StateFilter(UserStates.waiting_for_buttons))
async def process_buttons_step(message: Message, state: FSMContext):
    user_data = await state.get_data()
    cid = user_data.get("current_channel")
    msg_data = user_data.get("temp_message_info")
    user_id = message.from_user.id

    if message.text == "➡️ Geç (Düwmesiz)":
        db_update_channel_buttons(user_id, cid, None)
        
        await state.clear()
        await state.update_data(current_channel=cid)
        await message.answer("Düwme goşulmady. Sazlama tamamlandy.", reply_markup=control_panel_kb)
        
        await message.answer("--- ÖNIZLEME ---")
        try:
            await bot.copy_message(user_id, msg_data["from_chat_id"], msg_data["message_id"])
        except: pass
        return

    if message.text == "🔘 Düwme Goş":
        await message.answer(
            "Düwmeleri şu formatda iberiň:\n\n"
            "<code>Ady - Link | Ady 2 - Link 2</code>\n\n"
            "Meselem:\n"
            "<code>Kanala Git - https://t.me/kanal | Google - google.com</code>",
            reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="➡️ Geç (Düwmesiz)")]], resize_keyboard=True)
        )
        return

    buttons_text = message.text
    parsed_kb = parse_buttons(buttons_text)
    
    if not parsed_kb:
        await message.answer("❌ Format nädogry! Lütfen şu formatda ýazyň: `Ad - Link`\nÖrnek: <code>Kanal - t.me/test</code>")
        return

    db_update_channel_buttons(user_id, cid, buttons_text)

    await state.clear()
    await state.update_data(current_channel=cid)
    await message.answer("✅ Düwmeler goşuldy! Sazlama tamamlandy.", reply_markup=control_panel_kb)

    await message.answer("--- TÄZE ÖNIZLEME ---")
    try:
        await bot.copy_message(
            chat_id=user_id,
            from_chat_id=msg_data["from_chat_id"],
            message_id=msg_data["message_id"],
            reply_markup=parsed_kb
        )
    except Exception as e:
        await message.answer(f"Önizleme hatasy: {e}")

@router.callback_query(F.data.startswith("time_"))
async def process_time_interval(callback: CallbackQuery, state: FSMContext):
    await callback.message.delete()
    if callback.data == "time_custom":
        await state.set_state(UserStates.waiting_for_custom_time)
        await callback.message.answer("Haýyş, wagt aralygyny <code>SS:MM:ss</code> (Sagat:Minut:sekunt) formatynda giriziň.\nMeselem: <code>01:30:00</code>\n\nAmaly ýatyrmak üçin <code>/cancel</code> ýazyň.")
        return
        
    user_data = await state.get_data()
    channel_id = user_data.get("current_channel")
    user_id = callback.from_user.id
    
    parts = callback.data.split("_")[1].split(":")
    h, m, s = map(int, parts)
    db_update_channel_interval(user_id, channel_id, h, m, s)
    
    await callback.message.answer(f"✅ Wagt aralygy <b>{h} sagat, {m} minut</b> edip sazlandy.", reply_markup=control_panel_kb)

@router.message(StateFilter(UserStates.waiting_for_custom_time))
async def process_custom_time(message: Message, state: FSMContext):
    user_data = await state.get_data()
    channel_id = user_data["current_channel"]
    user_id = message.from_user.id
    
    try:
        parts = message.text.split(":")
        if len(parts) != 3: raise ValueError
        h, m, s = map(int, parts)
    except ValueError:
        await message.answer("❌ <b>Nädogry format!</b> Haýyş, wagty <code>SS:MM:ss</code> formatynda giriziň.")
        return
        
    db_update_channel_interval(user_id, channel_id, h, m, s)
    await state.clear()
    await state.update_data(current_channel=channel_id)
    await message.answer(f"✅ Ýörite wagt aralygy <b>{h} sagat, {m} minut, {s} sekunt</b> edip sazlandy.", reply_markup=control_panel_kb)

@router.message(Command("storm"), F.from_user.id.in_(ADMIN_IDS))
async def admin_panel(message: Message):
    await message.answer("Admin paneline hoş geldiňiz!", reply_markup=admin_kb)

@router.message(F.text == "🚪 Çykyş", F.from_user.id.in_(ADMIN_IDS))
async def admin_exit(message: Message):
    await message.answer("Admin panelinden çykyldy.", reply_markup=main_kb)

@router.message(F.text == "📊 Statistika", F.from_user.id.in_(ADMIN_IDS))
async def get_stats(message: Message):
    status_msg = await message.answer("📊 Analiz edilýär...")
    try:
        with sqlite3.connect(DB_FILE) as conn:
            cur = conn.cursor()
            uc = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            bc = cur.execute("SELECT COUNT(*) FROM banned_users").fetchone()[0]
            ac = cur.execute("SELECT COUNT(*) FROM channels WHERE status='active'").fetchone()[0]
            ic = cur.execute("SELECT COUNT(*) FROM channels WHERE status='inactive'").fetchone()[0]
            tc = ac + ic

        if tc > 0:
            labels = [f'Aktif ({ac})', f'Pasif ({ic})']
            sizes = [ac, ic]
            colors = ['#2ecc71', '#e74c3c']
            explode = (0.1, 0)
        else:
            labels = ['Yok']
            sizes = [1]
            colors = ['#bdc3c7']
            explode = (0,)

        plt.figure(figsize=(6, 6))
        plt.pie(sizes, explode=explode, labels=labels, colors=colors, autopct='%1.1f%%', shadow=True, startangle=140)
        plt.title(f"Kanallar (Jemi: {tc})")
        
        buf = io.BytesIO()
        plt.savefig(buf, format='png')
        buf.seek(0)
        plt.close()
        
        photo = BufferedInputFile(buf.read(), filename="stats.png")
        await status_msg.delete()
        await message.answer_photo(photo, caption=f"👤 Ulanyjy: {uc}\n🚫 Ban: {bc}\n📺 Kanal: {tc}")
    except Exception as e:
        await status_msg.edit_text(f"Hata: {e}")

@router.message(F.text == "💾 Faýl", F.from_user.id.in_(ADMIN_IDS))
async def get_database(message: Message):
    try: await message.answer_document(FSInputFile(DB_FILE))
    except Exception as e: await message.answer(f"Faýl iberilmedi: {e}")

@router.message(F.text == "📢 Ýaýlym", F.from_user.id.in_(ADMIN_IDS))
async def ask_broadcast_message(message: Message, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_broadcast_message)
    await message.answer("Ähli ulanyjylara ibermek üçin hatyňyzy ýazyň (ýa-da forward ediň).\n\nAmaly ýatyrmak üçin <code>/cancel</code> ýazyň.")

@router.message(StateFilter(AdminStates.waiting_for_broadcast_message), F.from_user.id.in_(ADMIN_IDS))
async def broadcast_get_message(message: Message, state: FSMContext):
    await state.update_data(broadcast_from_chat_id=message.chat.id, broadcast_message_id=message.message_id)
    await state.set_state(AdminStates.waiting_for_broadcast_button_text)
    await message.answer("Düwme (button) goşmak isleýärsiňizmi?\n\nIsleseňiz, düwme tekstini iberiň.\nGerek däl bolsa <code>/skip</code> ýazyň.")

@router.message(Command("skip"), StateFilter(AdminStates.waiting_for_broadcast_button_text), F.from_user.id.in_(ADMIN_IDS))
async def broadcast_skip_button(message: Message, state: FSMContext):
    await state.update_data(broadcast_button_text=None, broadcast_button_url=None)
    await state.set_state(AdminStates.waiting_for_broadcast_confirmation)
    
    data = await state.get_data()
    await message.answer("<b>--- ÖNIZLEME ---</b>")
    await bot.copy_message(
        chat_id=message.from_user.id,
        from_chat_id=data['broadcast_from_chat_id'],
        message_id=data['broadcast_message_id']
    )
    
    confirm_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Iber", callback_data="broadcast_confirm_send")],
        [InlineKeyboardButton(text="❌ Ýatyr", callback_data="broadcast_confirm_cancel")]
    ])
    await message.answer("Hatyňyz şu görnüşde iberiler. Tassyklaýarsyňyzmy?", reply_markup=confirm_kb)

@router.message(StateFilter(AdminStates.waiting_for_broadcast_button_text), F.from_user.id.in_(ADMIN_IDS))
async def broadcast_get_button_text(message: Message, state: FSMContext):
    await state.update_data(broadcast_button_text=message.text)
    await state.set_state(AdminStates.waiting_for_broadcast_button_url)
    await message.answer("Gowy! Indi düwme üçin <b>linki (URL)</b> iberiň.\n(Meselem: <code>https://google.com</code>)")

@router.message(StateFilter(AdminStates.waiting_for_broadcast_button_url), F.from_user.id.in_(ADMIN_IDS))
async def broadcast_get_button_url(message: Message, state: FSMContext):
    if not (message.text.startswith("http://") or message.text.startswith("https://")):
        await message.answer("❌ Nädogry URL formaty.")
        return
        
    await state.update_data(broadcast_button_url=message.text)
    await state.set_state(AdminStates.waiting_for_broadcast_confirmation)

    data = await state.get_data()
    button = InlineKeyboardButton(text=data['broadcast_button_text'], url=data['broadcast_button_url'])
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[button]])
    
    await message.answer("<b>--- ÖNIZLEME ---</b>")
    await bot.copy_message(
        chat_id=message.from_user.id,
        from_chat_id=data['broadcast_from_chat_id'],
        message_id=data['broadcast_message_id'],
        reply_markup=keyboard
    )
    
    confirm_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Iber", callback_data="broadcast_confirm_send")],
        [InlineKeyboardButton(text="❌ Ýatyr", callback_data="broadcast_confirm_cancel")]
    ])
    await message.answer("Hatyňyz şu görnüşde iberiler. Tassyklaýarsyňyzmy?", reply_markup=confirm_kb)

@router.callback_query(F.data == "broadcast_confirm_cancel", StateFilter(AdminStates.waiting_for_broadcast_confirmation))
async def broadcast_cancel(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("❌ Ýaýlym ýatyryldy.", reply_markup=None)
    await callback.message.answer("Admin paneli.", reply_markup=admin_kb)

@router.callback_query(F.data == "broadcast_confirm_send", StateFilter(AdminStates.waiting_for_broadcast_confirmation))
async def broadcast_start(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    
    users = []
    with sqlite3.connect(DB_FILE) as conn:
        users = [r[0] for r in conn.execute("SELECT user_id FROM users").fetchall()]
    
    success_count = 0
    fail_count = 0
    
    await callback.message.edit_text(f"{len(users)} sany ulanyja hat iberilip başlandy...", reply_markup=None)
    
    keyboard = None
    if data.get("broadcast_button_text") and data.get("broadcast_button_url"):
        button = InlineKeyboardButton(text=data['broadcast_button_text'], url=data['broadcast_button_url'])
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[button]])
        
    for user_id in users:
        try:
            await bot.copy_message(
                chat_id=user_id,
                from_chat_id=data['broadcast_from_chat_id'],
                message_id=data['broadcast_message_id'],
                reply_markup=keyboard
            )
            success_count += 1
        except Exception:
            fail_count += 1
        await asyncio.sleep(0.05)
        
    await callback.message.answer(f"✅ Hat ibermek tamamlandy.\nÜstünlikli: {success_count}\nŞowsuz: {fail_count}", reply_markup=admin_kb)

@router.message(F.text == "👤 Ulanyjylar", F.from_user.id.in_(ADMIN_IDS))
async def admin_user_management(message: Message):
    await message.answer("Ulanyjy dolandyryş menýusy:", reply_markup=admin_user_manage_kb)

@router.message(F.text == "🔙 Yza (Admin)", F.from_user.id.in_(ADMIN_IDS))
async def admin_back_to_main(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Esasy admin paneli:", reply_markup=admin_kb)

@router.message(F.text == "🆔 ID Gözleg", F.from_user.id.in_(ADMIN_IDS))
async def admin_ask_user_id(message: Message, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_user_id_lookup)
    await message.answer("ID ýazyň.")

@router.message(StateFilter(AdminStates.waiting_for_user_id_lookup), F.from_user.id.in_(ADMIN_IDS))
async def admin_get_user_info(message: Message, state: FSMContext):
    try: uid = int(message.text)
    except: return
    await state.clear()
    await message.answer(f"ID: {uid} gözlendi.")

@router.message(F.text == "📄 Sanaw", F.from_user.id.in_(ADMIN_IDS))
async def admin_show_all_users(message: Message):
    with sqlite3.connect(DB_FILE) as conn:
        users = [r[0] for r in conn.execute("SELECT user_id FROM users LIMIT 20").fetchall()]
    await message.answer("Ilkinji 20 ulanyjy:\n" + "\n".join(map(str, users)))

@router.message(F.text == "⚙️ Sazlamalar", F.from_user.id.in_(ADMIN_IDS))
async def admin_bot_settings(message: Message):
    await message.answer("Bot sazlamalary:", reply_markup=admin_bot_settings_kb)

@router.message(F.text == "🔧 Bakym Modu", F.from_user.id.in_(ADMIN_IDS))
async def admin_toggle_maintenance(message: Message):
    curr = db_get_config("maintenance_mode")
    new = "1" if curr == "0" else "0"
    db_set_config("maintenance_mode", new)
    st = "AÇIK" if new=="1" else "KAPALI"
    await message.answer(f"Bakym: {st}")

@router.message(F.text.in_({"🚫 Banla", "✅ Ban Aýyr"}), F.from_user.id.in_(ADMIN_IDS))
async def ask_ban(message: Message, state: FSMContext):
    if "Banla" in message.text:
        await state.set_state(AdminStates.waiting_for_ban_id)
        await message.answer("Ban ID:")
    else:
        await state.set_state(AdminStates.waiting_for_unban_id)
        await message.answer("Unban ID:")

@router.message(StateFilter(AdminStates.waiting_for_ban_id), F.from_user.id.in_(ADMIN_IDS))
async def ban_u(message: Message, state: FSMContext):
    try: db_ban_user(int(message.text))
    except: pass
    await state.clear()
    await message.answer("Banlandy.")

@router.message(StateFilter(AdminStates.waiting_for_unban_id), F.from_user.id.in_(ADMIN_IDS))
async def unban_u(message: Message, state: FSMContext):
    try: db_unban_user(int(message.text))
    except: pass
    await state.clear()
    await message.answer("Ban aýyryldy.")

@router.message(F.text == "🔗 Sponsor", F.from_user.id.in_(ADMIN_IDS))
async def spon(message: Message, state: FSMContext):
    curr = db_get_config("sponsor_channel")
    await message.answer(f"Şu anki: {curr}\nYenisini yaz (@kanal) veya iptal et.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="İptal", callback_data="del_spon")]]))
    await state.set_state(AdminStates.waiting_for_sponsor_channel)

@router.callback_query(F.data == "del_spon")
async def del_spon(c: CallbackQuery, state: FSMContext):
    db_set_config("sponsor_channel", None)
    await state.clear()
    await c.message.edit_text("Sponsor silindi.")

@router.message(StateFilter(AdminStates.waiting_for_sponsor_channel), F.from_user.id.in_(ADMIN_IDS))
async def set_spon(message: Message, state: FSMContext):
    db_set_config("sponsor_channel", message.text)
    await state.clear()
    await message.answer("Sponsor ayarlandı.")

@router.message(F.text == "🖼️ Surat", F.from_user.id.in_(ADMIN_IDS))
async def photo_ask(message: Message, state: FSMContext):
    await state.set_state(AdminStates.waiting_for_welcome_photo)
    await message.answer("Foto at.")

@router.message(StateFilter(AdminStates.waiting_for_welcome_photo), F.photo, F.from_user.id.in_(ADMIN_IDS))
async def photo_save(message: Message, state: FSMContext):
    db_set_config("welcome_photo", message.photo[-1].file_id)
    await state.clear()
    await message.answer("Foto kaydedildi.")

async def main():
    init_db()
    
    dp.message.middleware(access_middleware)
    dp.callback_query.middleware(access_middleware)
    dp.include_router(router)
    
    conn = sqlite3.connect(DB_FILE)
    rows = conn.execute("SELECT user_id, channel_id, interval_h, interval_m, interval_s FROM channels WHERE status='active' AND msg_id IS NOT NULL").fetchall()
    for row in rows:
        uid, cid, h, m, s = row
        job_id = f"{uid}_{cid}"
        if scheduler.get_job(job_id): scheduler.remove_job(job_id)
        
        total_seconds = h * 3600 + m * 60 + s
        if total_seconds > 0:
            scheduler.add_job(send_scheduled_message, 'interval', seconds=total_seconds, id=job_id, args=[uid, cid])
            logging.info(f"Scheduled job added: {cid} every {total_seconds} seconds")
    conn.close()
    
    scheduler.start()
    logging.info("Bot started")
    
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())