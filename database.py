import os
import aiomysql
import ssl
from dotenv import load_dotenv

load_dotenv()
pool = None


async def connect_db():
    global pool
    if pool:
        return
    try:
        ssl_context = ssl.create_default_context(cafile="ca.pem")

        pool = await aiomysql.create_pool(
            host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", 3306)),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASS"),
            db=os.getenv("DB_NAME"),
            autocommit=True,
            charset="utf8mb4",
            cursorclass=aiomysql.DictCursor,
            minsize=1,
            maxsize=10,
            ssl=ssl_context,
        )
        print("INFO: Database connection pool created successfully.")
    except Exception as e:
        print(f"ERROR: Could not connect to the database: {e}")
        exit(1)


async def get_or_create_entity(name: str, type: str) -> int:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id FROM entities WHERE name = %s", (name,))
            result = await cur.fetchone()
            if result:
                return result["id"]
            try:
                await cur.execute(
                    "INSERT INTO entities (name, type) VALUES (%s, %s)", (name, type)
                )
                return cur.lastrowid
            except aiomysql.IntegrityError:
                await cur.execute("SELECT id FROM entities WHERE name = %s", (name,))
                result = await cur.fetchone()
                return result["id"]


async def upsert_fact(entity_id: int, attribute: str, value: str):
    sql = "INSERT INTO facts (entity_id, attribute, value) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE value = %s;"
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql, (entity_id, attribute, value, value))


async def upsert_opinion(
    user_id: int, entity_id: int, sentiment: str, strength: float, source_message: str
):
    sentiment_map = {"positive": "ijobiy", "negative": "salbiy", "neutral": "neytral"}
    db_sentiment = sentiment_map.get(sentiment, "neytral")
    sql = "INSERT INTO user_opinions (user_telegram_id, entity_id, sentiment, strength, source_message) VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE sentiment = %s, strength = %s, source_message = %s;"
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                sql,
                (
                    user_id,
                    entity_id,
                    db_sentiment,
                    strength,
                    source_message,
                    db_sentiment,
                    strength,
                    source_message,
                ),
            )


async def get_full_user_profile(user_id: int) -> dict:
    profile = {"facts": [], "opinions": []}
    from config import MY_USERNAME

    user_entity_id = await get_or_create_entity(MY_USERNAME, "shaxs")
    if user_entity_id:
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT attribute, value FROM facts WHERE entity_id = %s",
                    (user_entity_id,),
                )
                profile["facts"] = await cur.fetchall()

    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT e.name, o.sentiment, o.strength FROM user_opinions o
                JOIN entities e ON o.entity_id = e.id
                WHERE o.user_telegram_id = %s ORDER BY o.strength DESC;
            """,
                (user_id,),
            )
            profile["opinions"] = await cur.fetchall()
    return profile


async def log_message(chat_id: int, user_id: int, username: str, text: str):
    """Logs a message to the conversation history."""
    sql = "INSERT INTO conversation_history (chat_id, user_id, username, message_text) VALUES (%s, %s, %s, %s)"
    try:
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, (chat_id, user_id, username, text))
    except Exception as e:
        print(f"ERROR: [DB] Failed to log message: {e}")


async def get_recent_messages(chat_id: int, limit: int = 15) -> list:
    """Retrieves the most recent messages from a chat for context."""
    sql = "SELECT username, message_text FROM conversation_history WHERE chat_id = %s ORDER BY timestamp DESC LIMIT %s"
    try:
        async with pool.acquire() as conn:
            async with conn.cursor() as cur:
                await cur.execute(sql, (chat_id, limit))
                messages = await cur.fetchall()
                # Reverse to get chronological order for the prompt
                return list(reversed(messages))
    except Exception as e:
        print(f"ERROR: [DB] Failed to get recent messages: {e}")
        return []
