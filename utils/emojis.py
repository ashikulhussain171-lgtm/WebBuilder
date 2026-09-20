import os

# Fallback plain emoji — used ONLY when no premium ID is set in .env
DEFAULTS: dict[str, str] = {
    "SKULL":     "💀", "FIRE":      "🔥", "LIGHTNING": "⚡",
    "SHIELD":    "🛡", "CROWN":     "👑", "GEM":       "💎",
    "ROCKET":    "🚀", "TARGET":    "🎯", "LOCK":      "🔒",
    "UNLOCK":    "🔓", "STAR":      "⭐", "WARN":      "⚠️",
    "CHECK":     "✅", "CROSS":     "❌", "LOADING":   "⏳",
    "STATS":     "📊", "PROMO":     "🎟", "REFER":     "🔗",
    "PROFILE":   "👤", "PANEL":     "⚔️", "SUPPORT":   "💬",
    "ADMIN":     "🔧", "BROADCAST": "📢", "BAN":       "🔨",
    "TELEGRAM":  "✈️", "INSTAGRAM": "📸",
    "TIME":      "🕒", "NAME":      "✨", "ID":        "⚙️",
    "REPORT":    "📋", "BACK":      "◀️", "CANCEL":    "✖️",
    "GROUP":     "👥", "CHANNEL":   "📢", "BOT":       "🤖",
    "GIFT":      "🎁", "CREDIT":    "💰", "ATTACK":    "⚡",
    "BRONZE":    "🥉", "SILVER":    "🥈", "GOLD":      "🥇",
    "VERIFIED":  "✅", "NEW_USER":  "👋", "REFERRAL":  "🎉",
    # ── Security-awareness demo icons ──────────────────────────────────
    "SEARCH":    "🔍", "KEY":       "🔑", "INFO":      "ℹ️",
    "DEMO":      "🧪", "BOOK":      "📘", "HOURGLASS": "⌛",
}

def get_id(key: str) -> str | None:
    """Get premium emoji ID from .env — returns None if not set."""
    return os.getenv(f"EMOJI_{key.upper()}", "").strip() or None

def e(key: str) -> str:
    """
    For HTML message text — returns <tg-emoji> tag if premium ID set,
    otherwise returns plain emoji fallback. ALWAYS shows something.
    """
    key = key.upper()
    eid = get_id(key)
    char = DEFAULTS.get(key, "⚡")
    if eid:
        return f'<tg-emoji emoji-id="{eid}">{char}</tg-emoji>'
    return char

def btn_char(key: str) -> str:
    """
    For button labels — returns plain emoji ONLY if no premium ID is set.
    If premium ID exists, returns '' because icon_custom_emoji_id handles it.
    """
    if get_id(key):
        return ""
    return DEFAULTS.get(key.upper(), "")

def btn_kwargs(key: str, style: str = "success") -> dict:
    """api_kwargs dict for InlineKeyboardButton."""
    eid = get_id(key)
    kwargs: dict = {"style": style}
    if eid:
        kwargs["icon_custom_emoji_id"] = eid
    return kwargs
