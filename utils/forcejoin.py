"""
utils/forcejoin.py — Force Join checker with TTL per-user caching
"""

import os
import re
import time
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import TelegramError
from utils.emojis import e

# ── Per-user FJ result cache (TTL: 60s) ──────────────────────────────────────
_fj_cache: dict = {}
_FJ_TTL = 60  # seconds


def _fj_cache_get(user_id: int):
    entry = _fj_cache.get(user_id)
    if entry and time.monotonic() - entry[0] < _FJ_TTL:
        return entry[1], True
    return None, False


def _fj_cache_set(user_id: int, value):
    _fj_cache[user_id] = (time.monotonic(), value)


def _fj_cache_clear(user_id: int):
    _fj_cache.pop(user_id, None)


def _parse_env_channels():
    raw_links = os.getenv("FJ_CHANNEL_LINKS", "").strip()
    raw_ids   = os.getenv("FJ_CHANNEL_IDS",   "").strip()
    if not raw_links:
        return []
    links = [l.strip() for l in raw_links.split(",") if l.strip()]
    ids   = [i.strip() for i in raw_ids.split(",") if i.strip()] if raw_ids else []
    channels = []
    for idx, link in enumerate(links):
        if idx < len(ids):
            chat_id = ids[idx]
            try:
                chat_id = int(chat_id)
            except ValueError:
                pass
        else:
            username = re.sub(r"^(https?://)?(t\.me/|telegram\.me/)", "", link).strip("/")
            chat_id  = f"@{username}"
        url = link if link.startswith("http") else f"https://{link}"
        channels.append((chat_id, url))
    return channels


# Cache the DB channel list — refreshed from db.py's own cache
async def _parse_db_channels():
    try:
        from database.db import get_db_channels
        rows = await get_db_channels()  # already cached in db.py
        result = []
        for row in rows:
            chat_id = row["chat_id"]
            try:
                chat_id = int(chat_id)
            except ValueError:
                pass
            result.append((chat_id, row["link"]))
        return result
    except Exception:
        return []


async def check_force_join(bot, user_id: int) -> list:
    # Serve from cache if fresh
    cached, hit = _fj_cache_get(user_id)
    if hit:
        return cached

    env_channels = _parse_env_channels()
    db_channels  = await _parse_db_channels()
    seen = set()
    all_channels = []
    for ch in env_channels + db_channels:
        key = str(ch[0])
        if key not in seen:
            seen.add(key)
            all_channels.append(ch)

    if not all_channels:
        _fj_cache_set(user_id, [])
        return []

    # Check all channels in parallel
    import asyncio

    async def _check_one(chat_id, url):
        try:
            member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
            if member.status in ("left", "kicked", "banned"):
                return (chat_id, url)
        except TelegramError:
            return (chat_id, url)
        return None

    results = await asyncio.gather(*[_check_one(cid, url) for cid, url in all_channels])
    not_joined = [r for r in results if r is not None]

    _fj_cache_set(user_id, not_joined)
    return not_joined


def fj_keyboard(not_joined: list, callback: str = "fj_check") -> InlineKeyboardMarkup:
    from utils.keyboards import _b
    buttons = []
    for i, (_, url) in enumerate(not_joined):
        buttons.append([_b(f" Cʜᴀɴɴᴇʟ {i+1} — Jᴏɪɴ Nᴏᴡ", url=url, icon_key="TELEGRAM", style="primary")])
    buttons.append([_b(" I'ᴠᴇ Jᴏɪɴᴇᴅ Aʟʟ ", cb=callback, icon_key="CHECK", style="success")])
    return InlineKeyboardMarkup(buttons)


def get_fj_text():
    return (
        f"{e('LOCK')} <b>Aᴄᴄᴇss Rᴇsᴛʀɪᴄᴛᴇᴅ</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"{e('SHIELD')} ʏᴏᴜ ᴍᴜsᴛ ᴊᴏɪɴ ᴏᴜʀ ᴄʜᴀɴɴᴇʟ(s)\n"
        f"ʙᴇꜰᴏʀᴇ ᴜsɪɴɢ ᴛʜɪs ʙᴏᴛ.\n\n"
        f"{e('BROADCAST')} Cʟɪᴄᴋ ᴛʜᴇ ʙᴜᴛᴛᴏɴs ʙᴇʟᴏᴡ ᴛᴏ ᴊᴏɪɴ,\n"
        f"ᴛʜᴇɴ ᴘʀᴇss <b>I'ᴠᴇ Jᴏɪɴᴇᴅ Aʟʟ</b> {e('CHECK')}"
    )


def get_fj_text_cached():
    return get_fj_text()
