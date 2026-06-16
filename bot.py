import asyncio
import os
import logging
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError, PhoneCodeInvalidError, PasswordHashInvalidError, FloodWaitError
from telethon.sessions import StringSession

# Logging setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Environment variables
API_ID = os.getenv("API_ID")
API_HASH = os.getenv("API_HASH")
BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    print("Error: BOT_TOKEN environment variable is not set.")

bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher(storage=MemoryStorage())

class SessionGen(StatesGroup):
    waiting_for_api_id = State()
    waiting_for_api_hash = State()
    waiting_for_phone = State()
    waiting_for_otp = State()
    waiting_for_password = State()

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "👋 **Welcome to the Telegram Session Generator Bot!**\n\n"
        "I can help you generate a Telethon `.session` file securely.\n\n"
        "To begin, please enter your **API ID**.\n"
        "(You can get it from [my.telegram.org](https://my.telegram.org))",
        parse_mode="Markdown",
        disable_web_page_preview=True
    )
    await state.set_state(SessionGen.waiting_for_api_id)

@dp.message(SessionGen.waiting_for_api_id)
async def process_api_id(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ Invalid API ID. Please enter a numeric API ID.")
        return
    await state.update_data(api_id=int(message.text))
    await message.answer("✅ API ID saved. Now please enter your **API Hash**.")
    await state.set_state(SessionGen.waiting_for_api_hash)

@dp.message(SessionGen.waiting_for_api_hash)
async def process_api_hash(message: types.Message, state: FSMContext):
    if len(message.text) < 10:
        await message.answer("❌ Invalid API Hash. Please enter a valid API Hash.")
        return
    await state.update_data(api_hash=message.text)
    await message.answer("✅ API Hash saved. Now enter your **Phone Number** (with country code, e.g., `+919876543210`).")
    await state.set_state(SessionGen.waiting_for_phone)

@dp.message(SessionGen.waiting_for_phone)
async def process_phone(message: types.Message, state: FSMContext):
    phone = message.text.strip().replace(" ", "")
    if not phone.startswith('+'):
        await message.answer("❌ Phone number must start with `+` and include country code.")
        return
    
    data = await state.get_data()
    api_id = data['api_id']
    api_hash = data['api_hash']
    
    # We use a temporary session name to avoid conflicts
    temp_session = f"temp_{message.from_user.id}"
    client = TelegramClient(temp_session, api_id, api_hash)
    
    try:
        await client.connect()
        sent_code = await client.send_code_request(phone)
        await state.update_data(phone=phone, phone_code_hash=sent_code.phone_code_hash, session_name=temp_session)
        await message.answer("📩 **OTP Sent!**\nPlease enter the code you received on Telegram.")
        await state.set_state(SessionGen.waiting_for_otp)
    except FloodWaitError as e:
        await message.answer(f"⚠️ Flood wait error: Please try again after {e.seconds} seconds.")
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Error: {str(e)}")
        await state.clear()
    finally:
        await client.disconnect()

@dp.message(SessionGen.waiting_for_otp)
async def process_otp(message: types.Message, state: FSMContext):
    otp = message.text.strip().replace(" ", "")
    data = await state.get_data()
    api_id = data['api_id']
    api_hash = data['api_hash']
    phone = data['phone']
    phone_code_hash = data['phone_code_hash']
    session_name = data['session_name']

    client = TelegramClient(session_name, api_id, api_hash)
    await client.connect()

    try:
        await client.sign_in(phone, otp, phone_code_hash=phone_code_hash)
        # Success! Send the file
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            final_name = f"{phone.strip('+')}.session"
            os.rename(session_file, final_name)
            await message.answer_document(
                types.FSInputFile(final_name),
                caption="✅ **Session file generated successfully!**\nKeep this file safe."
            )
            os.remove(final_name)
        else:
            await message.answer("❌ Error: Session file not found.")
        
        await state.clear()
    except SessionPasswordNeededError:
        await message.answer("🔐 **Two-Step Verification** is enabled. Please enter your password.")
        await state.set_state(SessionGen.waiting_for_password)
    except PhoneCodeInvalidError:
        await message.answer("❌ Invalid OTP. Please try again.")
    except Exception as e:
        await message.answer(f"❌ Error: {str(e)}")
        await state.clear()
    finally:
        await client.disconnect()

@dp.message(SessionGen.waiting_for_password)
async def process_password(message: types.Message, state: FSMContext):
    password = message.text
    data = await state.get_data()
    api_id = data['api_id']
    api_hash = data['api_hash']
    phone = data['phone']
    session_name = data['session_name']

    client = TelegramClient(session_name, api_id, api_hash)
    await client.connect()

    try:
        await client.sign_in(password=password)
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            final_name = f"{phone.strip('+')}.session"
            os.rename(session_file, final_name)
            await message.answer_document(
                types.FSInputFile(final_name),
                caption="✅ **Session file generated successfully!**\nKeep this file safe."
            )
            os.remove(final_name)
        else:
            await message.answer("❌ Error: Session file not found.")
        
        await state.clear()
    except PasswordHashInvalidError:
        await message.answer("❌ Invalid password. Please try again.")
    except Exception as e:
        await message.answer(f"❌ Error: {str(e)}")
        await state.clear()
    finally:
        await client.disconnect()

async def main():
    if not bot:
        logger.error("Bot token not found. Exiting.")
        return
    logger.info("Bot started...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped.")
