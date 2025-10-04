import asyncio
import logging
import json
import os
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest

# Bot konfigurasiýasy
BOT_TOKEN = "8034780843:AAHzdZykK2RUSDgSpCOBu6I3LUwsE-LQuzs"
ADMIN_ID = 5736007283
DATA_FILE = "bot_data.json"

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Bot we storage
bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

# Maglumat bazasy
users_db = {}
channels_db = {}
jobs_db = {}
admins_db = {}
running_jobs = {}

# Planlar
PLANS = {
    "1_gün": {"name": "1 gün", "days": 1, "price": 3},
    "3_gün": {"name": "3 gün", "days": 3, "price": 5},
    "7_gün": {"name": "7 gün", "days": 7, "price": 15},
    "1_ay": {"name": "1 aý", "days": 30, "price": 20},
    "3_ay": {"name": "3 aý", "days": 90, "price": 30},
    "1_yyl": {"name": "1 ýyl", "days": 365, "price": 50},
    "hermislik": {"name": "Hemişelik", "days": 9999, "price": 90}
}

class UserStates(StatesGroup):
    waiting_channel_username = State()
    waiting_post_message = State()
    waiting_forward_message = State()
    waiting_reply_text = State()
    waiting_broadcast = State()
    waiting_channel_message = State()
    waiting_admin_add = State()
    waiting_time_set = State()

# Maglumatlary ýükle
def load_data():
    global users_db, channels_db, jobs_db, admins_db
    try:
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                users_db = data.get('users', {})
                channels_db = data.get('channels', {})
                jobs_db = data.get('jobs', {})
                admins_db = data.get('admins', {})
                
                users_db = {int(k): v for k, v in users_db.items()}
                
                logger.info("✅ Maglumatlar ýüklenildi")
        
        if ADMIN_ID not in admins_db:
            admins_db[ADMIN_ID] = {
                'username': 'owner',
                'added_by': 'system',
                'added_at': datetime.now().isoformat()
            }
            save_data()
            logger.info("✅ Esasy admin goşuldy")
            
    except Exception as e:
        logger.error(f"❌ Maglumat ýüklemekde näsazlyk: {e}")
        admins_db[ADMIN_ID] = {
            'username': 'owner',
            'added_by': 'system',
            'added_at': datetime.now().isoformat()
        }

# Maglumatlary sakla
def save_data():
    try:
        data = {
            'users': users_db,
            'channels': channels_db,
            'jobs': jobs_db,
            'admins': admins_db
        }
        with open(DATA_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
    except Exception as e:
        logger.error(f"❌ Maglumat saklamakda näsazlyk: {e}")

load_data()

# Admin hukugyny barla
def is_admin(user_id: int) -> bool:
    return user_id in admins_db

# Wagty barla
def check_expire_time(user_id: int) -> bool:
    try:
        user = users_db.get(user_id)
        if not user:
            return False
        
        expire_time = datetime.fromisoformat(user['expire_time']) if isinstance(user['expire_time'], str) else user['expire_time']
        if datetime.now() > expire_time:
            user['is_active'] = False
            save_data()
            return False
        return True
    except Exception as e:
        logger.error(f"Wagt barlamakda näsazlyk: {e}")
        return False

# Täze post işi - 30 sekuntda bir iberip we silmek
async def post_job(job_id: str):
    try:
        while True:
            job = jobs_db.get(job_id)
            if not job or not job.get('active', True):
                break
            
            user_id = job.get('user_id')
            if not user_id or not check_expire_time(user_id):
                job['active'] = False
                save_data()
                break
            
            try:
                channel_id = job['channel_id']
                message = job['message']
                
                # Posty iber
                if message.text:
                    sent_msg = await bot.send_message(chat_id=channel_id, text=message.text)
                elif message.photo:
                    sent_msg = await bot.send_photo(chat_id=channel_id, photo=message.photo[-1].file_id, caption=message.caption)
                elif message.video:
                    sent_msg = await bot.send_video(chat_id=channel_id, video=message.video.file_id, caption=message.caption)
                elif message.document:
                    sent_msg = await bot.send_document(chat_id=channel_id, document=message.document.file_id, caption=message.caption)
                else:
                    sent_msg = await bot.copy_message(chat_id=channel_id, from_chat_id=message.chat.id, message_id=message.message_id)
                
                job['last_sent'] = datetime.now().isoformat()
                job['last_message_id'] = sent_msg.message_id
                save_data()
                
                logger.info(f"✅ Täze post iberildi: {channel_id}")
                
                # 25 sekunt garaş we mesajy sil
                await asyncio.sleep(25)
                
                # Mesajy sil
                try:
                    await bot.delete_message(chat_id=channel_id, message_id=sent_msg.message_id)
                    logger.info(f"✅ Täze post mesajy silindi: {channel_id}")
                except Exception as e:
                    logger.error(f"❌ Täze post mesaj silinmedi: {e}")
                
                # 5 sekunt dynç al (jemi 30 sekunt)
                await asyncio.sleep(5)
                
            except TelegramForbiddenError:
                logger.error(f"❌ Bot kanaldan çykaryldy: {job['channel_title']}")
                job['active'] = False
                save_data()
                break
            except TelegramBadRequest as e:
                if "message to delete not found" in str(e):
                    logger.info("✅ Täze post mesajy eýýäm silinen")
                else:
                    logger.error(f"❌ Telegram näsazlygy: {e}")
            except Exception as e:
                logger.error(f"❌ Täze post ibermekde näsazlyk: {e}")
                await asyncio.sleep(30)
    
    except Exception as e:
        logger.error(f"❌ Täze post job işinde näsazlyk: {e}")

# Forward-reply post işi - 30 sekuntda bir diňe reply mesajyny iberip we silmek
async def reply_job_worker(job_id: str, reply_text: str, channel_id: int, post_id: int):
    try:
        while True:
            job = jobs_db.get(job_id)
            if not job or not job.get('active', True):
                break
            
            user_id = job.get('user_id')
            if not user_id or not check_expire_time(user_id):
                job['active'] = False
                save_data()
                break
            
            try:
                # Diňe REPLY mesajyny iber
                sent_msg = await bot.send_message(
                    chat_id=channel_id,
                    text=reply_text,
                    reply_to_message_id=post_id
                )
                
                job['last_sent'] = datetime.now().isoformat()
                job['last_message_id'] = sent_msg.message_id
                save_data()
                
                logger.info(f"✅ Reply mesajy iberildi: {channel_id}")
                
                # 25 sekunt garaş we mesajy sil
                await asyncio.sleep(25)
                
                # Mesajy sil
                try:
                    await bot.delete_message(chat_id=channel_id, message_id=sent_msg.message_id)
                    logger.info(f"✅ Reply mesajy silindi: {channel_id}")
                except Exception as e:
                    logger.error(f"❌ Reply mesaj silinmedi: {e}")
                
                # 5 sekunt dynç al (jemi 30 sekunt)
                await asyncio.sleep(5)
                
            except TelegramForbiddenError:
                logger.error(f"❌ Bot kanaldan çykaryldy: {job['channel_title']}")
                job['active'] = False
                save_data()
                break
            except TelegramBadRequest as e:
                if "message to delete not found" in str(e):
                    logger.info("✅ Reply mesajy eýýäm silinen")
                elif "message to reply not found" in str(e):
                    logger.error("❌ Target mesaj tapylmady")
                    job['active'] = False
                    save_data()
                    break
                else:
                    logger.error(f"❌ Telegram näsazlygy: {e}")
            except Exception as e:
                logger.error(f"❌ Reply mesaj ibermekde näsazlyk: {e}")
                await asyncio.sleep(30)
    
    except Exception as e:
        logger.error(f"❌ Reply job işinde näsazlyk: {e}")

# Start komandasy
@dp.message(Command("start"))
async def start_command(message: types.Message):
    try:
        user_id = message.from_user.id
        
        if is_admin(user_id):
            await admin_command(message)
            return
        
        if user_id not in users_db:
            users_db[user_id] = {
                'username': message.from_user.username,
                'first_name': message.from_user.first_name,
                'expire_time': (datetime.now() + timedelta(days=3)).isoformat(),
                'is_active': True,
                'channels': [],
                'posts': []
            }
            save_data()
            await message.answer("✅ 3 gün mugt açyldy!")
        
        await show_main_menu(message, user_id)
    
    except Exception as e:
        logger.error(f"Start command error: {e}")

async def show_main_menu(message: types.Message, user_id: int):
    try:
        if not check_expire_time(user_id):
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="💰 Balansy doldur", callback_data="fill_balance")]
            ])
            await message.answer("⛔ Wagtyň gutardy. Balansy doldur.", reply_markup=keyboard)
            return
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Meniň wagtym", callback_data="my_time")],
            [
                InlineKeyboardButton(text="➕ Kanal goş", callback_data="add_channel"),
                InlineKeyboardButton(text="🆕 Täze post", callback_data="new_post")
            ],
            [
                InlineKeyboardButton(text="📋 Postlarym", callback_data="my_posts"),
                InlineKeyboardButton(text="🛑 Post durdur", callback_data="stop_post")
            ],
            [InlineKeyboardButton(text="💰 Balansy doldur", callback_data="fill_balance")]
        ])
        
        await message.answer("🎛 Esasy menýu:", reply_markup=keyboard)
    
    except Exception as e:
        logger.error(f"Show main menu error: {e}")

# Kanal goşmak
@dp.callback_query(F.data == "add_channel")
async def add_channel_callback(callback: types.CallbackQuery, state: FSMContext):
    try:
        if not check_expire_time(callback.from_user.id):
            await callback.answer("Wagtyň gutardy!")
            return
        
        await callback.message.answer(
            "📢 Kanal goşmak üçin:\n"
            "1. Boty kanala admin ediň\n"
            "2. Kanalyň username-ni ýa-da ID-sini ýazyň\n\n"
            "📝 Mysallar:\n"
            "- @kanal_username\n"
            "- kanal_username\n"
            "- -1001234567890\n\n"
            "Boty kanala ADMIN edip, ähli hukuklary beriň!"
        )
        await state.set_state(UserStates.waiting_channel_username)
    
    except Exception as e:
        logger.error(f"Add channel callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

@dp.message(UserStates.waiting_channel_username)
async def process_channel_username(message: types.Message, state: FSMContext):
    try:
        user_id = message.from_user.id
        channel_input = message.text.strip()
        
        chat_id = None
        
        if channel_input.startswith('@'):
            chat_id = channel_input
        elif channel_input.startswith('-100') and channel_input[4:].isdigit():
            chat_id = int(channel_input)
        else:
            chat_id = f"@{channel_input}"
        
        try:
            chat_member = await bot.get_chat_member(chat_id, bot.id)
            if chat_member.status not in ['administrator', 'creator']:
                await message.answer("❌ Boty kanala admin ediň! Ähli hukuklary beriň.")
                return
            
            chat = await bot.get_chat(chat_id)
            channel_username = f"@{chat.username}" if chat.username else f"ID:{chat.id}"
            channel_title = chat.title
            
        except Exception as e:
            await message.answer(f"❌ Kanaly tapyp bilmedim: {e}")
            return
        
        if user_id not in users_db:
            users_db[user_id] = {
                'username': message.from_user.username,
                'first_name': message.from_user.first_name,
                'expire_time': datetime.now().isoformat(),
                'is_active': True,
                'channels': [],
                'posts': []
            }
        
        channel_exists = False
        for channel in users_db[user_id]['channels']:
            if str(chat_id) in str(channel):
                channel_exists = True
                break
        
        if not channel_exists:
            users_db[user_id]['channels'].append({
                'chat_id': chat_id,
                'username': channel_username,
                'title': channel_title
            })
        
        channel_key = str(chat_id)
        if channel_key not in channels_db:
            channels_db[channel_key] = {
                'owner': user_id,
                'username': channel_username,
                'title': channel_title
            }
        
        save_data()
        await message.answer(f"✅ {channel_title} ({channel_username}) kanal goşuldy!")
        await state.clear()
        await show_main_menu(message, user_id)
    
    except Exception as e:
        logger.error(f"Process channel username error: {e}")
        await message.answer("❌ Näsazlyk! Başdan synaň.")

# Täze post
@dp.callback_query(F.data == "new_post")
async def new_post_callback(callback: types.CallbackQuery, state: FSMContext):
    try:
        user_id = callback.from_user.id
        
        if not check_expire_time(user_id):
            await callback.answer("Wagtyň gutardy!")
            return
        
        user_channels = users_db.get(user_id, {}).get('channels', [])
        if not user_channels:
            await callback.answer("Ilki bilen kanal goşmaly!")
            return
        
        buttons = []
        for channel in user_channels:
            buttons.append([InlineKeyboardButton(
                text=f"{channel['title']} ({channel['username']})", 
                callback_data=f"select_channel_{channel['chat_id']}"
            )])
        
        buttons.append([InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        await callback.message.answer("📝 Post ibermek üçin kanal saýlaň:", reply_markup=keyboard)
        await state.set_state(UserStates.waiting_post_message)
    
    except Exception as e:
        logger.error(f"New post callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

@dp.callback_query(F.data.startswith("select_channel_"))
async def select_channel_callback(callback: types.CallbackQuery, state: FSMContext):
    try:
        channel_id = callback.data.replace("select_channel_", "")
        await state.update_data(selected_channel=channel_id)
        
        channel_title = "Kanal"
        for channel in users_db.get(callback.from_user.id, {}).get('channels', []):
            if str(channel['chat_id']) == channel_id:
                channel_title = channel['title']
                break
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")]
        ])
        
        await callback.message.answer(f"📝 {channel_title} üçin post mesajyny ýazyň:", reply_markup=keyboard)
        await state.set_state(UserStates.waiting_post_message)
    
    except Exception as e:
        logger.error(f"Select channel callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

@dp.message(UserStates.waiting_post_message)
async def process_post_message(message: types.Message, state: FSMContext):
    try:
        user_id = message.from_user.id
        data = await state.get_data()
        channel_id = data.get('selected_channel')
        
        if not channel_id:
            await message.answer("❌ Näsazlyk. Başdan synaň.")
            await state.clear()
            await show_main_menu(message, user_id)
            return
        
        channel_info = None
        for channel in users_db.get(user_id, {}).get('channels', []):
            if str(channel['chat_id']) == channel_id:
                channel_info = channel
                break
        
        if not channel_info:
            await message.answer("❌ Kanal tapylmady!")
            await state.clear()
            await show_main_menu(message, user_id)
            return
        
        job_id = f"{user_id}_{channel_id}_{int(time.time())}"
        jobs_db[job_id] = {
            'channel_id': channel_info['chat_id'],
            'channel_title': channel_info['title'],
            'message': message,
            'active': True,
            'last_sent': datetime.now().isoformat(),
            'type': 'post',
            'user_id': user_id
        }
        
        if 'posts' not in users_db[user_id]:
            users_db[user_id]['posts'] = []
        
        users_db[user_id]['posts'].append({
            'job_id': job_id,
            'channel': channel_info['title'],
            'channel_username': channel_info['username'],
            'message_text': message.text if message.text else "Media post",
            'type': 'post',
            'created_at': datetime.now().isoformat()
        })
        
        save_data()
        
        await message.answer(
            f"✅ Täze post işi başlandy!\n"
            f"📝 Kanal: {channel_info['title']}\n"
            f"⏰ Her 30 sekuntda bir iberiler we siliner"
        )
        await state.clear()
        await show_main_menu(message, user_id)
        
        asyncio.create_task(post_job(job_id))
    
    except Exception as e:
        logger.error(f"Process post message error: {e}")
        await message.answer("❌ Näsazlyk! Başdan synaň.")

# Forward mesajyny işlemek
@dp.message(F.forward_from_chat)
async def handle_forward_message(message: types.Message, state: FSMContext):
    try:
        user_id = message.from_user.id
        
        if not check_expire_time(user_id):
            await message.answer("⛔ Wagtyň gutardy. Balansy doldur.")
            return
        
        # Forward edilen postyň maglumatlaryny al
        channel_id = message.forward_from_chat.id
        post_id = message.forward_from_message_id
        
        # Geçici sakla
        temp_key = f"_tmp_forward_{user_id}"
        jobs_db[temp_key] = {
            'channel_id': channel_id,
            'post_id': post_id,
            'timestamp': time.time()
        }
        save_data()
        
        await message.answer(
            "✅ Post kabul edildi!\n\n"
            "📝 Bu posta yanıt olarak hangi mesajı göndereyim? Yaz:"
        )
        await state.set_state(UserStates.waiting_reply_text)
        
    except Exception as e:
        logger.error(f"Handle forward message error: {e}")
        await message.answer("❌ Näsazlyk! Başdan synaň.")

# Reply tekstini kabul etmek
@dp.message(UserStates.waiting_reply_text)
async def handle_reply_text(message: types.Message, state: FSMContext):
    try:
        user_id = message.from_user.id
        reply_text = message.text
        
        # Geçici maglumatlary al
        temp_key = f"_tmp_forward_{user_id}"
        temp_data = jobs_db.get(temp_key)
        
        if not temp_data:
            await message.answer("❌ Forward edilen post kaydedilmedi. Tekrar deneyin.")
            await state.clear()
            return
        
        channel_id = temp_data['channel_id']
        post_id = temp_data['post_id']
        
        # Job ID döret
        job_id = f"job_{int(time.time())}_{user_id}"
        
        # Kanal adyny tap
        channel_title = "Kanal"
        for channel in users_db.get(user_id, {}).get('channels', []):
            if str(channel['chat_id']) == str(channel_id):
                channel_title = channel['title']
                break
        
        # Job maglumatlaryny sakla
        jobs_db[job_id] = {
            'user_id': user_id,
            'channel_id': channel_id,
            'channel_title': channel_title,
            'post_id': post_id,
            'reply_text': reply_text,
            'active': True,
            'type': 'reply',
            'created_at': datetime.now().isoformat()
        }
        
        # Geçici maglumatlary poz
        jobs_db.pop(temp_key, None)
        
        # Posty ulanyjynyň sanawyna goş
        if 'posts' not in users_db[user_id]:
            users_db[user_id]['posts'] = []
        
        users_db[user_id]['posts'].append({
            'job_id': job_id,
            'channel': channel_title,
            'channel_username': f"ID:{channel_id}",
            'message_text': f"Reply: {reply_text}",
            'type': 'reply',
            'created_at': datetime.now().isoformat()
        })
        
        save_data()
        
        # Durdurmak üçin düwme
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🛑 Post Durdur", callback_data=f"stop_{job_id}")],
            [InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")]
        ])
        
        await message.answer(
            f"✅ Yanıtlı gönderim başladı!\n\n"
            f"📝 Kanal: {channel_title}\n"
            f"💬 Mesaj: {reply_text}\n"
            f"⏰ Her 30 sekuntda bir iberiler we siliner",
            reply_markup=keyboard
        )
        await state.clear()
        
        # İşi başlat
        asyncio.create_task(reply_job_worker(job_id, reply_text, channel_id, post_id))
    
    except Exception as e:
        logger.error(f"Handle reply text error: {e}")
        await message.answer("❌ Näsazlyk! Başdan synaň.")

# Postlary görkezmek
@dp.callback_query(F.data == "my_posts")
async def my_posts_callback(callback: types.CallbackQuery):
    try:
        user_id = callback.from_user.id
        user_posts = users_db.get(user_id, {}).get('posts', [])
        
        if not user_posts:
            await callback.answer("📭 Post ýok!")
            return
        
        text = "📋 Postlarym:\n\n"
        for i, post in enumerate(user_posts[:10], 1):
            job_active = jobs_db.get(post['job_id'], {}).get('active', False)
            status = "✅ Işleýär" if job_active else "⛔ Durdyryldy"
            text += f"{i}. {post['channel']}\n"
            text += f"   Tür: {post['type']}\n"
            text += f"   Status: {status}\n"
            text += f"   Sene: {post['created_at'][:16]}\n\n"
        
        await callback.message.answer(text)
    
    except Exception as e:
        logger.error(f"My posts callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Post durdurmak
@dp.callback_query(F.data == "stop_post")
async def stop_post_callback(callback: types.CallbackQuery):
    try:
        user_id = callback.from_user.id
        user_posts = users_db.get(user_id, {}).get('posts', [])
        
        if not user_posts:
            await callback.answer("📭 Post ýok!")
            return
        
        # Işleýän postlary tap
        active_posts = []
        for post in user_posts:
            job = jobs_db.get(post['job_id'])
            if job and job.get('active'):
                active_posts.append(post)
        
        if not active_posts:
            await callback.answer("⛔ Işleýän post ýok!")
            return
        
        # Durdurmak üçin düwmeler düz
        buttons = []
        for post in active_posts[:5]:
            buttons.append([InlineKeyboardButton(
                text=f"🛑 {post['channel']} - {post['type']}",
                callback_data=f"stop_{post['job_id']}"
            )])
        
        buttons.append([InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        await callback.message.answer("🛑 Haysy posty durdurmak isleýäňiz?", reply_markup=keyboard)
    
    except Exception as e:
        logger.error(f"Stop post callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Post durdurmak
@dp.callback_query(F.data.startswith("stop_"))
async def stop_specific_post(callback: types.CallbackQuery):
    try:
        job_id = callback.data.replace("stop_", "")
        
        if job_id in jobs_db:
            jobs_db[job_id]['active'] = False
            save_data()
            await callback.answer("✅ Post durdyryldy!")
            await callback.message.answer("✅ Post durdyryldy!")
        else:
            await callback.answer("❌ Post tapylmady!")
    
    except Exception as e:
        logger.error(f"Stop specific post error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Balansy doldurmak
@dp.callback_query(F.data == "fill_balance")
async def fill_balance_callback(callback: types.CallbackQuery):
    try:
        buttons = []
        for plan_key, plan in PLANS.items():
            buttons.append([InlineKeyboardButton(
                text=f"{plan['name']} - {plan['price']} TMT",
                callback_data=f"buy_{plan_key}"
            )])
        
        buttons.append([InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        await callback.message.answer("💰 Plan saýlaň:", reply_markup=keyboard)
    
    except Exception as e:
        logger.error(f"Fill balance callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Plan satyn almak
@dp.callback_query(F.data.startswith("buy_"))
async def buy_plan_callback(callback: types.CallbackQuery):
    try:
        plan_key = callback.data.replace("buy_", "")
        plan = PLANS.get(plan_key)
        
        if not plan:
            await callback.answer("❌ Plan tapylmady!")
            return
        
        await callback.message.answer(
            f"💳 {plan['name']} plany üçin {plan['price']} TMT tölemeli.\n\n"
            f"📞 Töleg üçin: @millionaire_90\n\n"
            f"Tölegden soň admin bilen habarlaşyň!"
        )
    
    except Exception as e:
        logger.error(f"Buy plan callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Wagy görkezmek
@dp.callback_query(F.data == "my_time")
async def my_time_callback(callback: types.CallbackQuery):
    try:
        user_id = callback.from_user.id
        user = users_db.get(user_id)
        
        if not user:
            await callback.answer("❌ Ulanyjy tapylmady!")
            return
        
        expire_time = datetime.fromisoformat(user['expire_time']) if isinstance(user['expire_time'], str) else user['expire_time']
        remaining = expire_time - datetime.now()
        
        if remaining.total_seconds() <= 0:
            text = "⛔ Wagtyňyz gutardy!"
        else:
            days = remaining.days
            hours = remaining.seconds // 3600
            minutes = (remaining.seconds % 3600) // 60
            text = f"📅 Galan wagtyňyz: {days} gün, {hours} sagat, {minutes} minut"
        
        await callback.message.answer(text)
    
    except Exception as e:
        logger.error(f"My time callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Esasy menýu
@dp.callback_query(F.data == "main_menu")
async def main_menu_callback(callback: types.CallbackQuery):
    try:
        await show_main_menu(callback.message, callback.from_user.id)
        await callback.answer()
    except Exception as e:
        logger.error(f"Main menu callback error: {e}")

# Admin komandasy
@dp.message(Command("admin"))
async def admin_command(message: types.Message):
    try:
        if not is_admin(message.from_user.id):
            await message.answer("❌ Admin hukugyňyz ýok!")
            return
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats")],
            [InlineKeyboardButton(text="📢 Bildiriş", callback_data="admin_broadcast")],
            [InlineKeyboardButton(text="⏰ Wagt sazla", callback_data="admin_set_time")],
            [InlineKeyboardButton(text="🔙 Esasy menýu", callback_data="main_menu")]
        ])
        await message.answer("🔧 Admin menýusy:", reply_markup=keyboard)
    
    except Exception as e:
        logger.error(f"Admin command error: {e}")

# Admin statistikasy
@dp.callback_query(F.data == "admin_stats")
async def admin_stats_callback(callback: types.CallbackQuery):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        total_users = len(users_db)
        total_channels = len(channels_db)
        active_jobs = sum(1 for job in jobs_db.values() if job.get('active'))
        
        text = (
            f"📊 Statistika:\n\n"
            f"👥 Jemi ulanyjylar: {total_users}\n"
            f"📢 Jemi kanallar: {total_channels}\n"
            f"🔄 Aktiw işler: {active_jobs}\n"
            f"💾 Joblar: {len(jobs_db)}"
        )
        
        await callback.message.answer(text)
    
    except Exception as e:
        logger.error(f"Admin stats callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Admin bildiriş
@dp.callback_query(F.data == "admin_broadcast")
async def admin_broadcast_callback(callback: types.CallbackQuery, state: FSMContext):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        await callback.message.answer(
            "📢 Bildiriş ibermek üçin mesajyňyzy ýazyň:\n\n"
            "💡 Bu mesaj botyň admin bolan ähli kanallara iberiler."
        )
        await state.set_state(UserStates.waiting_broadcast)
    
    except Exception as e:
        logger.error(f"Admin broadcast callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Bildiriş mesajyny ibermek
@dp.message(UserStates.waiting_broadcast)
async def process_broadcast(message: types.Message, state: FSMContext):
    try:
        if not is_admin(message.from_user.id):
            await message.answer("❌ Admin hukugyňyz ýok!")
            return
        
        # Botyň admin bolan kanallary tap
        sent_count = 0
        error_count = 0
        
        for channel_id in channels_db.keys():
            try:
                # Kanal ID-sini düzgün formatda al
                chat_id = int(channel_id) if channel_id.lstrip('-').isdigit() else channel_id
                
                # Mesajy iber
                if message.text:
                    await bot.send_message(chat_id=chat_id, text=message.text)
                elif message.photo:
                    await bot.send_photo(chat_id=chat_id, photo=message.photo[-1].file_id, caption=message.caption)
                elif message.video:
                    await bot.send_video(chat_id=chat_id, video=message.video.file_id, caption=message.caption)
                elif message.document:
                    await bot.send_document(chat_id=chat_id, document=message.document.file_id, caption=message.caption)
                else:
                    await bot.copy_message(chat_id=chat_id, from_chat_id=message.chat.id, message_id=message.message_id)
                
                sent_count += 1
                await asyncio.sleep(0.1)  # Spam bolmazlyk üçin
                
            except Exception as e:
                error_count += 1
                logger.error(f"Bildiriş ibermekde näsazlyk {channel_id}: {e}")
        
        await message.answer(
            f"✅ Bildiriş tamamlandy!\n\n"
            f"📤 Iberilen: {sent_count}\n"
            f"❌ Näsazlyk: {error_count}"
        )
        await state.clear()
    
    except Exception as e:
        logger.error(f"Process broadcast error: {e}")
        await message.answer("❌ Näsazlyk! Başdan synaň.")

# Admin wagt sazlama
@dp.callback_query(F.data == "admin_set_time")
async def admin_set_time_callback(callback: types.CallbackQuery, state: FSMContext):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        # Ulanyjylaryň sanawyny görkez
        buttons = []
        user_list = list(users_db.items())[:10]  # Ilkinji 10 ulanyjy
        
        for user_id, user_data in user_list:
            username = user_data.get('username', 'Ýok')
            first_name = user_data.get('first_name', 'Ýok')
            buttons.append([InlineKeyboardButton(
                text=f"{first_name} (@{username})",
                callback_data=f"settime_{user_id}"
            )])
        
        buttons.append([InlineKeyboardButton(text="🔙 Admin menýu", callback_data="admin_menu")])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        await callback.message.answer("⏰ Haysy ulanyjynyň wagtyny sazlamak isleýäňiz?", reply_markup=keyboard)
    
    except Exception as e:
        logger.error(f"Admin set time callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Ulanyjy saýlamak
@dp.callback_query(F.data.startswith("settime_"))
async def select_user_for_time(callback: types.CallbackQuery, state: FSMContext):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        user_id = int(callback.data.replace("settime_", ""))
        user_data = users_db.get(user_id)
        
        if not user_data:
            await callback.answer("❌ Ulanyjy tapylmady!")
            return
        
        await state.update_data(selected_user_id=user_id)
        
        # Wagt sazlama düwmeleri
        buttons = [
            [InlineKeyboardButton(text="➕ 1 gün", callback_data="add_1")],
            [InlineKeyboardButton(text="➕ 3 gün", callback_data="add_3")],
            [InlineKeyboardButton(text="➕ 7 gün", callback_data="add_7")],
            [InlineKeyboardButton(text="➕ 1 aý", callback_data="add_30")],
            [InlineKeyboardButton(text="➕ 3 aý", callback_data="add_90")],
            [InlineKeyboardButton(text="➕ 1 ýyl", callback_data="add_365")],
            [InlineKeyboardButton(text="♾️ Hemişelik", callback_data="add_9999")],
            [InlineKeyboardButton(text="🔙 Yza", callback_data="admin_set_time")]
        ]
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        
        username = user_data.get('username', 'Ýok')
        expire_time = datetime.fromisoformat(user_data['expire_time']) if isinstance(user_data['expire_time'], str) else user_data['expire_time']
        
        await callback.message.answer(
            f"⏰ Ulanyjy: @{username}\n"
            f"📅 Häzirki wagt: {expire_time.strftime('%Y-%m-%d %H:%M')}\n\n"
            f"Wagt goşmak üçin düwmä basyň:",
            reply_markup=keyboard
        )
    
    except Exception as e:
        logger.error(f"Select user for time error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Wagt goşmak
@dp.callback_query(F.data.startswith("add_"))
async def add_time_to_user(callback: types.CallbackQuery, state: FSMContext):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        data = await state.get_data()
        user_id = data.get('selected_user_id')
        
        if not user_id:
            await callback.answer("❌ Ulanyjy saýlanmady!")
            return
        
        days_to_add = int(callback.data.replace("add_", ""))
        
        user_data = users_db.get(user_id)
        if not user_data:
            await callback.answer("❌ Ulanyjy tapylmady!")
            return
        
        # Wagtyny täzele
        current_time = datetime.fromisoformat(user_data['expire_time']) if isinstance(user_data['expire_time'], str) else user_data['expire_time']
        if datetime.now() > current_time:
            current_time = datetime.now()
        
        new_time = current_time + timedelta(days=days_to_add)
        user_data['expire_time'] = new_time.isoformat()
        user_data['is_active'] = True
        
        save_data()
        
        username = user_data.get('username', 'Ýok')
        await callback.message.answer(
            f"✅ @{username} üçin wagt goşuldy!\n"
            f"📅 Täze wagt: {new_time.strftime('%Y-%m-%d %H:%M')}\n"
            f"⏰ Goşulan: {days_to_add} gün"
        )
        
        # Ulanyjya habar ber
        try:
            await bot.send_message(
                user_id,
                f"✅ Admin siziň wagtyňyzy {days_to_add} gün artdyrdy!\n"
                f"📅 Täze gutarma wagtyňyz: {new_time.strftime('%Y-%m-%d %H:%M')}"
            )
        except:
            pass
        
        await state.clear()
    
    except Exception as e:
        logger.error(f"Add time to user error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Admin menýu
@dp.callback_query(F.data == "admin_menu")
async def admin_menu_callback(callback: types.CallbackQuery):
    try:
        if not is_admin(callback.from_user.id):
            await callback.answer("❌ Admin hukugyňyz ýok!")
            return
        
        await admin_command(callback.message)
    
    except Exception as e:
        logger.error(f"Admin menu callback error: {e}")
        await callback.answer("❌ Näsazlyk!")

# Boty işlet
async def main():
    try:
        logger.info("🤖 Bot işe başlady...")
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Bot işinde näsazlyk: {e}")
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
