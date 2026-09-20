import os
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from utils.emojis import btn_char, get_id

_COLORED = os.getenv("COLORED_BUTTONS", "true").lower() != "false"
_VALID_STYLES = {"primary", "success", "danger"}

def _b(text: str, cb: str = None, url: str = None,
       icon_key: str = None, style: str = "success") -> InlineKeyboardButton:
    """
    Build an InlineKeyboardButton.
    - If premium emoji ID exists for icon_key → adds icon_custom_emoji_id (no plain emoji in label)
    - If no premium ID → prepends plain emoji to label
    """
    ak: dict = {}
    if _COLORED and style in _VALID_STYLES:
        ak["style"] = style

    label = text
    if icon_key:
        eid = get_id(icon_key)
        if eid:
            # Premium emoji — don't put plain char in label
            ak["icon_custom_emoji_id"] = eid
        else:
            # No premium ID — use plain emoji in label
            char = btn_char(icon_key)
            if char:
                label = f"{char} {text}"

    kwargs = {"api_kwargs": ak} if ak else {}
    if url:
        return InlineKeyboardButton(label, url=url, **kwargs)
    return InlineKeyboardButton(label, callback_data=cb or "noop", **kwargs)


def main_menu_kb() -> InlineKeyboardMarkup:
    support_url = os.getenv("SUPPORT", "t.me/support")
    if not support_url.startswith("http"):
        support_url = "https://" + support_url
    return InlineKeyboardMarkup([
        [_b("IG Dᴇᴍᴏ Sᴄᴀɴɴᴇʀ",  cb="banning_panel",  icon_key="DEMO",     style="danger")],
        [
            _b("Pʀᴏꜰɪʟᴇ",        cb="profile",        icon_key="PROFILE",  style="success"),
            _b("Rᴇꜰᴇʀʀᴀʟ",       cb="referral",       icon_key="REFER",    style="success"),
        ],
        [
            _b("Pʀᴏᴍᴏ Cᴏᴅᴇ",    cb="promo",          icon_key="PROMO",    style="primary"),
            _b("Mʏ Sᴛᴀᴛs",       cb="my_stats",       icon_key="STATS",    style="primary"),
        ],
        [_b("Bᴜʏ Cʀᴇᴅɪᴛs",      cb="buy",            icon_key="GEM",      style="danger")],
        [_b("Sᴜᴘᴘᴏʀᴛ",           url=support_url,     icon_key="SUPPORT",  style="success")],
    ])


def back_kb(cb: str = "main_menu") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[_b("Bᴀᴄᴋ", cb=cb, icon_key="BACK", style="success")]])


def demo_panel_kb() -> InlineKeyboardMarkup:
    """Start screen for the Instagram security-awareness demo."""
    return InlineKeyboardMarkup([
        [_b("▶️ Sᴛᴀʀᴛ Dᴇᴍᴏ Sɪᴍᴜʟᴀᴛɪᴏɴ", cb="platform_instagram", icon_key="SEARCH", style="primary")],
        [_b("Bᴀᴄᴋ", cb="main_menu", icon_key="BACK", style="danger")],
    ])


def platform_kb() -> InlineKeyboardMarkup:
    """Legacy alias — routes straight into the Instagram demo."""
    return demo_panel_kb()


def tg_type_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            _b("Aᴄᴄᴏᴜɴᴛ", cb="tgtype_account", icon_key="PROFILE", style="success"),
            _b("Gʀᴏᴜᴘ",   cb="tgtype_group",   icon_key="GROUP",   style="success"),
        ],
        [
            _b("Cʜᴀɴɴᴇʟ", cb="tgtype_channel", icon_key="CHANNEL", style="success"),
            _b("Bᴏᴛ",     cb="tgtype_bot",     icon_key="BOT",     style="success"),
        ],
        [_b("Bᴀᴄᴋ", cb="banning_panel", icon_key="BACK", style="danger")],
    ])


def cancel_input_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[_b("Cᴀɴᴄᴇʟ", cb="main_menu", icon_key="CANCEL", style="danger")]])


def admin_panel_kb() -> InlineKeyboardMarkup:
    """Minimal admin kb (used as fallback — full panel is in admin.py)."""
    return InlineKeyboardMarkup([
        [_b("Bᴏᴛ Sᴛᴀᴛs",         cb="adm_stats",      icon_key="STATS")],
        [
            _b("Cʀᴇᴀᴛᴇ Pʀᴏᴍᴏ",  cb="adm_promo",      icon_key="PROMO"),
            _b("Lɪsᴛ Pʀᴏᴍᴏs",    cb="adm_promolist",  icon_key="REPORT"),
        ],
        [
            _b("Aᴅᴅ Aᴅᴍɪɴ",      cb="adm_addadmin",   icon_key="ADMIN"),
            _b("Rᴇᴍᴏᴠᴇ Aᴅᴍɪɴ",  cb="adm_rmadmin",    icon_key="CROSS"),
        ],
        [_b("Bʀᴏᴀᴅᴄᴀsᴛ",          cb="adm_broadcast",  icon_key="BROADCAST")],
        [
            _b("Aᴅᴅ Cʀᴇᴅɪᴛs",    cb="adm_addcredits", icon_key="GEM"),
            _b("Rᴇᴍ Cʀᴇᴅɪᴛs",    cb="adm_rmcredits",  icon_key="WARN"),
        ],
        [
            _b("Aᴅᴅ Cʜᴀɴɴᴇʟ",    cb="adm_addchannel", icon_key="CHANNEL"),
            _b("Rᴇᴍ Cʜᴀɴɴᴇʟ",    cb="adm_rmchannel",  icon_key="CROSS"),
        ],
        [_b("Sᴇᴛ Aᴛᴛᴀᴄᴋ Cʀᴇᴅ",   cb="adm_attackcredit", icon_key="LIGHTNING")],
        [_b("Usᴇʀ Lɪsᴛ",           cb="adm_userlist",   icon_key="PROFILE")],
        [
            _b("Tᴏᴘ Rᴇꜰs",        cb="adm_toprefs",    icon_key="CROWN"),
            _b("Dᴏᴡɴʟᴏᴀᴅ Rᴇᴘᴏʀᴛ",cb="adm_download_html", icon_key="REPORT"),
        ],
        [_b("Fᴜʟʟ Bᴀᴄᴋᴜᴘ",         cb="adm_backup",     icon_key="LOCK")],
    ])
