import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from database.db import get_user, claim_promo, upsert_user
from utils.keyboards import back_kb, cancel_input_kb
from utils.emojis import e
from handlers.start import _fj_block, safe_edit, _get_bot_username

STATE_PROMO = "promo_await_input"


async def profile_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    user = q.from_user
    await upsert_user(user.id, user.username, user.full_name)
    u = await get_user(user.id)
    bot_username = await _get_bot_username(ctx.bot)
    ref_link = f"https://t.me/{bot_username}?start=ref{user.id}"
    await safe_edit(
        q,
        f"{e('PROFILE')} <b>Yᴏᴜʀ Pʀᴏꜰɪʟᴇ</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('NAME')} <b>Nᴀᴍᴇ</b>      : {user.full_name}\n"
        f"{e('ID')} <b>Usᴇʀ ID</b>   : <code>{user.id}</code>\n"
        f"{e('SKULL')} <b>Usᴇʀɴᴀᴍᴇ</b>  : @{user.username or 'N/A'}\n\n"
        f"{e('GEM')} <b>Cʀᴇᴅɪᴛs</b>     : <code>{u['credits']}</code>\n"
        f"{e('DEMO')} <b>Dᴇᴍᴏ Rᴜɴs</b> : <code>{u['total_attacks']}</code>\n"
        f"{e('REFER')} <b>Rᴇꜰᴇʀʀᴀʟs</b> : <code>{u['total_referrals']}</code>\n\n"
        f"{e('TIME')} <b>Jᴏɪɴᴇᴅ</b>    : <code>{u['joined_at'][:10]}</code>\n\n"
        f"━━━━━━━━━━━━━━\n"
        f"{e('REFER')} <b>Yᴏᴜʀ Rᴇꜰ Lɪɴᴋ:</b>\n<code>{ref_link}</code>",
        parse_mode="HTML", reply_markup=back_kb()
    )


async def referral_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    user = q.from_user
    u = await get_user(user.id)
    bot_username = await _get_bot_username(ctx.bot)
    ref_link = f"https://t.me/{bot_username}?start=ref{user.id}"
    per_ref = os.getenv("CREDITS_PER_REFERRAL", "1")

    from utils.keyboards import _b
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(
            "📤 Sʜᴀʀᴇ Rᴇꜰᴇʀʀᴀʟ Lɪɴᴋ",
            url=f"https://t.me/share/url?url={ref_link}&text=🔥 Join via my link and get free credits!"
        )],
        [_b("Bᴀᴄᴋ", cb="main_menu", icon_key="BACK")]
    ])

    await safe_edit(
        q,
        f"{e('REFER')} <b>Rᴇꜰᴇʀʀᴀʟ Sʏsᴛᴇᴍ</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('STAR')} Iɴᴠɪᴛᴇ ꜰʀɪᴇɴᴅs & ᴇᴀʀɴ <b>{per_ref} ᴄʀᴇᴅɪᴛ</b> ᴘᴇʀ ʀᴇꜰᴇʀʀᴀʟ!\n\n"
        f"{e('PROFILE')} Tᴏᴛᴀʟ Rᴇꜰᴇʀʀᴀʟs : <code>{u['total_referrals']}</code>\n"
        f"{e('GEM')} Cʀᴇᴅɪᴛs Eᴀʀɴᴇᴅ  : <code>{u['total_referrals'] * int(per_ref)}</code>\n\n"
        f"{e('REFER')} <b>Yᴏᴜʀ Rᴇꜰᴇʀʀᴀʟ Lɪɴᴋ:</b>\n<code>{ref_link}</code>\n\n"
        f"<i>👆 Tᴀᴘ ᴛᴏ ᴄᴏᴘʏ, ᴛʜᴇɴ sʜᴀʀᴇ ᴡɪᴛʜ ꜰʀɪᴇɴᴅs!</i>",
        parse_mode="HTML", reply_markup=kb
    )


async def promo_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    for k in ("ban_await_target", "adm_promo_input", "adm_attackcredit_input"):
        ctx.user_data.pop(k, None)
    ctx.user_data[STATE_PROMO] = True
    await q.edit_message_text(
        f"{e('PROMO')} <b>Rᴇᴅᴇᴇᴍ Pʀᴏᴍᴏ Cᴏᴅᴇ</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('GIFT')} Eɴᴛᴇʀ ʏᴏᴜʀ ᴘʀᴏᴍᴏ ᴄᴏᴅᴇ ʙᴇʟᴏᴡ\n"
        f"ᴛᴏ ᴄʟᴀɪᴍ ꜰʀᴇᴇ ᴄʀᴇᴅɪᴛs!\n\n"
        f"<i>{e('STAR')} Pʀᴏᴍᴏ ᴄᴏᴅᴇs ᴀʀᴇ ʀᴇʟᴇᴀsᴇᴅ ʙʏ ᴀᴅᴍɪɴs.\n"
        f"Sᴛᴀʏ ᴛᴜɴᴇᴅ ᴛᴏ ᴛʜᴇ sᴜᴘᴘᴏʀᴛ ᴄʜᴀɴɴᴇʟ!</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )


async def promo_input(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.user_data.get(STATE_PROMO):
        return
    if await _fj_block(update, ctx):
        ctx.user_data.pop(STATE_PROMO, None)
        return
    ctx.user_data.pop(STATE_PROMO, None)
    code = update.message.text.strip()
    user = update.effective_user
    result = await claim_promo(user.id, code)

    if result == "not_found":
        msg = (
            f"{e('CROSS')} <b>Iɴᴠᴀʟɪᴅ Cᴏᴅᴇ!</b>\n\n"
            f"Tʜɪs ᴘʀᴏᴍᴏ ᴄᴏᴅᴇ ᴅᴏᴇs ɴᴏᴛ ᴇxɪsᴛ.\n"
            f"Dᴏᴜʙʟᴇ-ᴄʜᴇᴄᴋ ᴀɴᴅ ᴛʀʏ ᴀɢᴀɪɴ!"
        )
    elif result == "expired":
        msg = (
            f"{e('WARN')} <b>Cᴏᴅᴇ Exᴘɪʀᴇᴅ!</b>\n\n"
            f"Tʜɪs ᴘʀᴏᴍᴏ ʜᴀs ʀᴇᴀᴄʜᴇᴅ ɪᴛs ᴄʟᴀɪᴍ ʟɪᴍɪᴛ."
        )
    elif result == "already_claimed":
        msg = (
            f"{e('WARN')} <b>Aʟʀᴇᴀᴅʏ Cʟᴀɪᴍᴇᴅ!</b>\n\n"
            f"Yᴏᴜ ʜᴀᴠᴇ ᴀʟʀᴇᴀᴅʏ ᴜsᴇᴅ ᴛʜɪs ᴄᴏᴅᴇ."
        )
    else:
        # ── Success — teri exact format ──────────────────────────────────
        u = await get_user(user.id)
        new_bal = u['credits'] if u else result
        msg = (
            f"{e('TARGET')} <b>Gɪꜰᴛ Cᴏᴅᴇ Cʟᴀɪᴍᴇᴅ</b>\n"
            f"━━━━━━━━━━━━━━\n\n"
            f"{e('CHECK')} Yᴏᴜʀ Gɪꜰᴛ Cᴏᴅᴇ ʜᴀs ʙᴇᴇɴ ᴀᴅᴅᴇᴅ\n"
            f"ᴛᴏ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ!\n\n"
            f"{e('GEM')} Bᴏɴᴜs Cʀᴇᴅɪᴛs  :  <b>+{result}</b>\n"
            f"{e('STAR')} Yᴏᴜʀ Bᴀʟᴀɴᴄᴇ  :  <b>{new_bal} Cʀᴇᴅɪᴛs</b>"
        )
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=back_kb())


async def my_stats_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    user = q.from_user
    u = await get_user(user.id)
    from database.db import get_user_attacks
    attacks = await get_user_attacks(user.id)
    lines = "".join(
        f"  ├ {a['platform'].upper()} → <code>{a['target']}</code> [{a['started_at'][:10]}]\n"
        for a in attacks[:5]
    ) or f"  <i>{e('WARN')} Nᴏ ᴅᴇᴍᴏ ʀᴜɴs ʏᴇᴛ.</i>\n"
    await safe_edit(
        q,
        f"{e('STATS')} <b>Mʏ Sᴛᴀᴛs</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('GEM')} Cʀᴇᴅɪᴛs         : <code>{u['credits']}</code>\n"
        f"{e('DEMO')} Tᴏᴛᴀʟ Dᴇᴍᴏ Rᴜɴs : <code>{u['total_attacks']}</code>\n"
        f"{e('REFER')} Rᴇꜰᴇʀʀᴀʟs      : <code>{u['total_referrals']}</code>\n\n"
        f"{e('DEMO')} <b>Rᴇᴄᴇɴᴛ Dᴇᴍᴏ Rᴜɴs:</b>\n{lines}\n━━━━━━━━━━━━━━",
        parse_mode="HTML", reply_markup=back_kb()
    )
