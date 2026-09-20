import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from utils.emojis import e
from handlers.start import _fj_block
from database.db import get_buy_enabled

from utils.keyboards import _b

PLANS = [
    {"label": "𝗕ᴀsɪᴄ",   "credits": 10, "price": "₹149", "icon": "BRONZE", "cb": "buy_basic"},
    {"label": "𝗣ʀᴇᴍɪᴜᴍ", "credits": 25, "price": "₹349", "icon": "SILVER", "cb": "buy_premium"},
    {"label": "𝗩ɪᴘ",      "credits": 50, "price": "₹599", "icon": "GOLD", "cb": "buy_vip"},
]

def buy_menu_kb() -> InlineKeyboardMarkup:
    rows = []
    for p in PLANS:
        rows.append([_b(
            f"{p['label']}  •  {p['credits']} ᴄʀᴇᴅɪᴛs  •  {p['price']}",
            cb=p["cb"], icon_key=p["icon"]
        )])
    rows.append([_b("Back", cb="main_menu", icon_key="BACK", style="danger")])
    return InlineKeyboardMarkup(rows)


async def buy_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return

    # Check if buy is enabled by admin
    if not await get_buy_enabled():
        await q.edit_message_text(
            f"{e('CROSS')} <b>Bᴜʏ Fᴇᴀᴛᴜʀᴇ Dɪsᴀʙʟᴇᴅ</b>\n"
            f"━━━━━━━━━━━━━━\n\n"
            f"{e('WARN')} <i>Tʜᴇ ʙᴜʏ ꜰᴇᴀᴛᴜʀᴇ ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴜɴᴀᴠᴀɪʟᴀʙʟᴇ.</i>\n\n"
            f"<i>Pʟᴇᴀsᴇ ᴄʜᴇᴄᴋ ʙᴀᴄᴋ ʟᴀᴛᴇʀ ᴏʀ ᴄᴏɴᴛᴀᴄᴛ sᴜᴘᴘᴏʀᴛ.</i>",
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup([[
                _b("Back", cb="main_menu", icon_key="BACK", style="danger")
            ]])
        )
        return

    support_url = os.getenv("SUPPORT", "t.me/support")
    if not support_url.startswith("http"):
        support_url = "https://" + support_url

    text = (
        f"{e('GEM')} <b>𝗕𝗨𝗬 𝗖𝗥𝗘𝗗𝗜𝗧𝗦</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('BRONZE')} <b>𝗕ᴀsɪᴄ</b>\n"
        f"10 ᴄʀᴇᴅɪᴛs  •  ₹149\n\n"
        f"{e('SILVER')} <b>𝗣ʀᴇᴍɪᴜᴍ</b>\n"
        f"25 ᴄʀᴇᴅɪᴛs  •  ₹349\n\n"
        f"{e('GOLD')} <b>𝗩ɪᴘ</b>\n"
        f"50 ᴄʀᴇᴅɪᴛs  •  ₹599\n\n"
        f"━━━━━━━━━━━━━━\n"
        f"👇 Select a plan and contact support to pay."
    )
    await q.edit_message_text(text, parse_mode="HTML", reply_markup=buy_menu_kb())


async def buy_plan_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return

    plan_map = {p["cb"]: p for p in PLANS}
    plan = plan_map.get(q.data)
    if not plan:
        return

    support_url = os.getenv("SUPPORT", "t.me/support")
    if not support_url.startswith("http"):
        support_url = "https://" + support_url

    text = (
        f"{e('ID')} <b>Order Summary</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('PANEL')} <b>Plan:</b> {plan['label']}\n"
        f"{e('GEM')} <b>Credits:</b> {plan['credits']}\n"
        f"{e('GEM')} <b>Price:</b> {plan['price']}\n\n"
        f"━━━━━━━━━━━━━━\n"
        f"{e('SUPPORT')} Contact support with your <b>User ID</b> and selected plan to complete payment.\n\n"
        f"{e('ID')} Your ID: <code>{q.from_user.id}</code>"
    )
    kb = InlineKeyboardMarkup([
        [_b("Contact Support", url=support_url, icon_key="SUPPORT", style="success")],
        [_b("Back", cb="buy", icon_key="BACK", style="danger")],
    ])
    await q.edit_message_text(text, parse_mode="HTML", reply_markup=kb)
