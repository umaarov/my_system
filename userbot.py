import os
import re
import asyncio
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.tl.types import User
import google.generativeai as genai

import database
import ai_memory
from config import MY_USERNAME

# --- 1. CONFIGURATION ---
print("INFO: Loading configuration...")
load_dotenv()
API_ID, API_HASH, GOOGLE_API_KEY = (
    os.getenv("API_ID"),
    os.getenv("API_HASH"),
    os.getenv("GOOGLE_API_KEY"),
)
if not all([API_ID, API_HASH, GOOGLE_API_KEY]):
    print("ERROR: Environment variables are missing.")
    exit(1)

try:
    print("INFO: Configuring Gemini AI model...")
    genai.configure(api_key=GOOGLE_API_KEY)
    model = genai.GenerativeModel("gemini-2.5-flash")
except Exception as e:
    print(f"ERROR: Failed to configure Gemini AI: {e}")
    exit(1)

client = TelegramClient("userbot.session", int(API_ID), API_HASH)
print("INFO: Userbot client initialized.")


# --- 2. AI HELPER ---
async def get_ai_response(prompt: str) -> str:
    try:
        response = await asyncio.to_thread(model.generate_content, prompt)
        return response.text
    except Exception as e:
        print(f"ERROR: An error occurred with the Gemini API: {e}")
        return "Uzr, sun'iy intellektda xatolik yuz berdi."


# --- 3. EVENT HANDLERS ---
@client.on(events.NewMessage(pattern=r"\.summarize(?:\s+(.+))?", outgoing=True))
async def advanced_summarize(event):
    """Advanced summarization tool. Usage: .summarize [limit|@username|unread]"""
    await event.edit("`Analiz qilinmoqda...`")
    args_str = event.pattern_match.group(1)
    limit, from_user, target_messages = 100, None, []
    try:
        if args_str:
            if args_str.isdigit():
                limit = int(args_str)
            elif args_str.startswith("@"):
                from_user = args_str.lstrip("@")
                limit = 50
            elif args_str == "unread":
                await event.edit("`O'qilmagan xabarlar qidirilmoqda...`")
                async for m in client.iter_messages(event.chat_id, limit=200):
                    if m.unread and m.text and not m.text.startswith("."):
                        target_messages.append(m)
                if not target_messages:
                    return await event.edit("`O'qilmagan xabarlar topilmadi.`")
            else:
                return await event.edit(
                    "`Noto'g'ri argument: .summarize [son|@username|unread]`"
                )

        if not target_messages:
            async for m in client.iter_messages(
                event.chat_id, limit=limit, from_user=from_user
            ):
                if m.text and not m.text.startswith("."):
                    target_messages.append(m)
        if not target_messages:
            return await event.edit("`Xulosa qilish uchun xabarlar topilmadi.`")

        messages_text = []
        for msg in reversed(target_messages):
            sender = await msg.get_sender()
            sender_name = getattr(sender, "first_name", "Noma'lum")
            messages_text.append(f"{sender_name}: {msg.text}")
        conversation = "\n".join(messages_text)
        prompt = (
            f"Summarize the key points and general vibe of the following chat. "
            f"Keep it short and use the same primary language.\n\nCHAT HISTORY:\n---\n{conversation}\n---"
        )
        summary = await get_ai_response(prompt)
        await event.edit(f"**Suhbat xulosasi:**\n\n{summary}")
    except Exception as e:
        await event.edit(f"`Xulosa qilishda xatolik: {e}`")


@client.on(
    events.NewMessage(
        func=lambda e: (e.is_private or e.is_group) and e.text and not e.via_bot
    )
)
async def global_message_handler(event):
    """Listens to all messages to log them for short-term memory,
    analyzes relevant ones for long-term memory, and replies to mentions."""
    me = await client.get_me()
    sender = await event.get_sender()
    if not isinstance(sender, User):
        return

    # --- Log EVERY message for short-term conversational memory ---
    await database.log_message(event.chat_id, sender.id, sender.first_name, event.text)

    # --- Analyze relevant messages for long-term knowledge ---
    await ai_memory.analyze_and_learn(event.message, me, get_ai_response)

    # --- Reply if mentioned (and not by self) ---
    if not event.message.mentioned or event.sender_id == me.id:
        return

    try:
        print(f"INFO: [Reply] Mentioned in chat {event.chat_id}")
        question = re.sub(r"@\w+", "", event.message.text).strip()
        if not question:
            return

        async with client.action(event.chat_id, "typing"):
            # Build prompt with both long-term and short-term memory
            prompt = await ai_memory.build_prompt_with_context(
                question, sender.first_name, me, event.chat_id
            )
            answer = await get_ai_response(prompt)
            await event.reply(answer)
            print(f"INFO: [Reply] Sent AI reply to chat {event.chat_id}")
    except Exception as e:
        print(f"ERROR: [Reply] Failed to handle mention: {e}")


async def main():
    await database.connect_db()

    await client.start()
    me = await client.get_me()
    print("-" * 30)
    print(f"SUCCESS: Userbot started! Logged in as {me.first_name} (@{me.username})")
    print("INFO: Listening to all messages for learning and mentions.")
    print("-" * 30)
    await client.run_until_disconnected()


if __name__ == "__main__":
    asyncio.run(main())
