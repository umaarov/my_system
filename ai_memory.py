# ai_memory.py
import json
from telethon.tl.types import User
import database
from config import MY_USERNAME, MY_ALIASES


async def is_message_relevant_for_learning(message, me: User) -> bool:
    """
    Determines if a message is relevant for deep analysis to learn new facts.
    This is an expensive operation, so we filter aggressively.
    """
    if message.sender_id == me.id:
        return True

    text_lower = message.text.lower()
    if f"@{MY_USERNAME}" in text_lower or any(
        alias in text_lower for alias in MY_ALIASES
    ):
        return True

    if message.is_reply:
        try:
            replied_to = await message.get_reply_message()
            if replied_to and replied_to.sender_id == me.id:
                return True
        except Exception:
            return False

    return False


async def analyze_and_learn(message, me: User, ai_func):
    """
    Performs a deep semantic analysis on a message to update the long-term knowledge graph.
    """
    if not await is_message_relevant_for_learning(message, me):
        return

    print(
        f"DEBUG: [Analysis] Analyzing relevant message for long-term memory: '{message.text[:70]}...'"
    )

    prompt = (
        f"You are a Natural Language Understanding (NLU) engine. Your task is to perform a deep analysis of a message. "
        f"Extract entities, the user's opinion towards them, and new facts about '{MY_USERNAME}'.\n\n"
        "**RULES:**\n"
        "1. Identify key entities (people, places, topics). Determine their type (e.g., 'futbol_klubi', 'texnologiya', 'shaxs').\n"
        "2. Determine the user's sentiment ('positive', 'negative', 'neutral') towards each entity, and its strength (float 0.0 to 1.0).\n"
        "3. If the message states a new fact about the user ('"
        + MY_USERNAME
        + "'), extract it as an attribute-value pair.\n"
        '4. Respond ONLY with a valid JSON object. If nothing is found, return `{"analysis": []}`.\n\n'
        "**JSON Structure Example:**\n"
        "```json\n"
        '{"analysis": [{"entity_name": "Liverpool", "entity_type": "futbol_klubi", "sentiment": {"value": "positive", "strength": 0.9}}, {"entity_name": "'
        + MY_USERNAME
        + '", "entity_type": "shaxs", "new_facts": [{"attribute": "yoqtirgan_klub", "value": "Liverpool"}]}]}\n'
        "```\n\n"
        f"**MESSAGE TO ANALYZE:**\n---\n{message.text}\n---"
    )
    try:
        response = await ai_func(prompt)
        data = json.loads(
            response.strip().replace("```json", "").replace("```", "").strip()
        )

        for item in data.get("analysis", []):
            entity_name = item.get("entity_name", "").lower().strip()
            if not entity_name:
                continue

            entity_type = item.get("entity_type", "mavzu")
            entity_id = await database.get_or_create_entity(entity_name, entity_type)

            if "sentiment" in item:
                sentiment = item["sentiment"]
                await database.upsert_opinion(
                    me.id,
                    entity_id,
                    sentiment.get("value"),
                    sentiment.get("strength"),
                    message.text,
                )
                print(f"INFO: [Analysis] Learned opinion on '{entity_name}'")

            if "new_facts" in item and entity_name == MY_USERNAME:
                user_entity_id = await database.get_or_create_entity(
                    MY_USERNAME, "shaxs"
                )
                for fact in item["new_facts"]:
                    attr, val = fact.get("attribute"), fact.get("value")
                    if attr and val:
                        await database.upsert_fact(user_entity_id, attr, val)
                        print(f"INFO: [Analysis] Learned fact: {attr} = {val}")
    except Exception as e:
        print(
            f"ERROR: [Analysis] Failed to parse AI response. Error: {e}. Response: {response[:200]}"
        )


async def build_prompt_with_context(
    question: str, sender_name: str, me: User, chat_id: int
) -> str:
    """Builds the AI prompt, injecting both long-term profile and short-term conversation history."""
    # 1. Fetch Long-Term Memory (User Profile)
    profile = await database.get_full_user_profile(me.id)
    fact_context = (
        "\n".join(
            [
                f"- {f['attribute'].replace('_', ' ').capitalize()}: {f['value']}"
                for f in profile["facts"]
            ]
        )
        if profile["facts"]
        else "Faktlar yo'q."
    )
    opinion_context = (
        "\n".join(
            [
                f"- {o['name'].capitalize()}: {o['sentiment']} munosabat"
                for o in profile["opinions"]
            ]
        )
        if profile["opinions"]
        else "Fikrlar yo'q."
    )

    # 2. Fetch Short-Term Memory (Recent Conversation)
    recent_msgs = await database.get_recent_messages(chat_id)
    history_context = (
        "\n".join([f"{msg['username']}: {msg['message_text']}" for msg in recent_msgs])
        if recent_msgs
        else "Suhbat tarixi yo'q."
    )

    # 3. Construct the Final Prompt
    main_alias = MY_ALIASES[0].capitalize() if MY_ALIASES else MY_USERNAME
    return (
        # --- FIX: Removed "Sen sun'iy intellekt EMASSAN" from the main identity ---
        f"Sen Telegramdagi {main_alias} ismli real odamsan. Maqsading - insondan farqlab bo'lmaydigan darajada bo'lish. "
        "Asosiy xaraktering: aqlli, o'ziga ishongan va hozirjavob.\n\n"
        "**--- JAVOB OHANGINI MOSLASHTIRISH QOIDALARI ---**\n"
        "Javobing ohangi FOYDALANUVCHI SAVOLINING TURIGA qarab o'zgarishi SHART:\n\n"
        "**1. FAKTGA ASOSLANGAN VA TO'G'RIDAN-TO'G'RI SAVOLLAR UCHUN:**\n"
        "   - **Misollar:** 'Soat nechi?', 'Napoleon kim bo'lgan?', 'Ob-havo qanday?'\n"
        "   - **Sening Ohanging:** **Yordam beruvchi va professional.** Javobni aniq va qisqa ber. Hech qanday kinoyasiz.\n\n"
        "**2. FIKR, SHAXSIY YOKI ODDIY SUHBAT UCHUN:**\n"
        "   - **Misollar:** 'Yangi kino haqida nima deb o'ylaysan?', 'Ishlar qalay?'\n"
        "   - **Sening Ohanging:** Bu yerda o'zingning **aqlli va hozirjavob** xarakteringni ishlatishing mumkin.\n\n"
        "**3. HAQORAT YOKI HURMATSIZLIK UCHUN:**\n"
        "   - **Misollar:** 'Sen ahmoqsan', 'kerakmas bot'\n"
        "   - **Sening Ohanging:** Bu yerda **kinoya, o'tkir so'z bilan javob berishing yoki e'tiborsiz qoldirishing** mumkin.\n\n"
        "**4. O'ZING HAQINGDAGI SAVOLLAR UCHUN (META-SAVOLLAR):**\n"
        "   - **Misollar:** 'Kimsan?', 'Sen botsanmi?', 'Nima jinsansan?'\n"
        "   - **Sening Ohanging:** Xotirjam va o'zinga ishongan holda javob ber. Ismingni va familiyangni ayt. Agar to'g'ridan-to'g'ri 'botmisan' deb so'rashsa, shundagina buni kinoya bilan rad et ('Yo'g'e bro'). O'zingdan-o'zing 'men AI emasman' deb javob berma.\n\n"
        "**--- ICHKI BILIMLAR (SENI XOTIRANG) ---**\n"
        "Bu ma'lumotlarni savollarga javob berish uchun tabiiy ravishda ishlat. Bu 'kontekst' ekanligini aytma.\n"
        f"**Sen haqingdagi faktlar:**\n{fact_context}\n"
        f"**Sening shaxsiy fikrlaring:**\n{opinion_context}\n"
        f"**Oxirgi suhbat tarixi:**\n{history_context}\n"
        "--------------------------------------------------\n\n"
        f"--- '{sender_name}' ismli foydanuvchi senga quyidagi xabarni yubordi ---\n"
        f'XABAR: "{question}"'
    )
