import os
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest
from telegram.ext import ContextTypes
from database.db import upsert_user, set_referred_by, get_user, get_total_users
from utils.keyboards import main_menu_kb
from utils.emojis import e
from utils.forcejoin import check_force_join, fj_keyboard, get_fj_text

# ── Bot username cache (avoids repeated get_me() calls) ───────────────────────
_bot_username: str | None = None

async def _get_bot_username(bot) -> str:
    global _bot_username
    if not _bot_username:
        me = await bot.get_me()
        _bot_username = me.username
    return _bot_username

# ── Safe edit — silently handles "not modified" and "Document_invalid" ────────
async def safe_edit(q, text: str, parse_mode="HTML", reply_markup=None):
    try:
        await q.edit_message_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
    except BadRequest as ex:
        msg = str(ex).lower()
        if "not modified" in msg:
            return  # same content, ignore silently
        if "document_invalid" in msg or "message_not_modified" in msg:
            try:
                await q.message.reply_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
            except Exception:
                pass
        else:
            raise
    except Exception:
        try:
            await q.message.reply_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
        except Exception:
            pass


async def _fj_block(update: Update, ctx) -> bool:
    user = update.effective_user
    not_joined = await check_force_join(ctx.bot, user.id)
    if not not_joined:
        return False

    kb = fj_keyboard(not_joined, callback="fj_check_start")
    q = update.callback_query

    if q:
        await q.answer(f"{e('CROSS')} You left a required channel!", show_alert=True)
        try:
            await safe_edit(q, get_fj_text(), parse_mode="HTML", reply_markup=kb)
        except Exception:
            await q.message.reply_text(get_fj_text(), parse_mode="HTML", reply_markup=kb)
    else:
        await update.message.reply_text(get_fj_text(), parse_mode="HTML", reply_markup=kb)
    return True


def _welcome_text(user, u, ref_link):
    return (
        f"{e('DEMO')} <b>Wᴇʟᴄᴏᴍᴇ ᴛᴏ ᴛʜᴇ IG Sᴇᴄᴜʀɪᴛʏ-Aᴡᴀʀᴇɴᴇss Bᴏᴛ!</b> {e('SHIELD')}\n"
        f"{e('INFO')} <i>A safe, fictional demo that shows what fake \"password finder\"\n"
        f"scams look like — so you can spot and avoid them.</i>\n\n"
        f"{e('SHIELD')} <b>100% simulation.</b> No Instagram login, no cookies, no tokens,\n"
        f"and <b>no real password is ever accessed.</b>\n\n"
        f"{e('PROFILE')} <b>Uꜱᴇʀ:</b> {user.full_name}\n"
        f"{e('GEM')} <b>Bᴀʟᴀɴᴄᴇ:</b> {u['credits'] if u else 0}\n"
        f"{e('REFER')} <b>Rᴇꜰᴇʀʀᴀʟs:</b> {u['total_referrals'] if u else 0}\n\n"
        f"{e('REFER')} <b>Iɴᴠɪᴛᴇ Lɪɴᴋ:</b>\n"
        f"<code>{ref_link}</code>\n\n"
        f"👇 <b>Cʜᴏᴏsᴇ ᴀɴ ᴏᴘᴛɪᴏɴ ʙᴇʟᴏᴡ.</b>"
    )


async def _notify_owner_new_user(ctx, user, serial: int, ref_name: str):
    admin_ids = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
    if not admin_ids:
        return

    now = datetime.now().strftime("%d %b %Y • %I:%M %p")
    username = f"@{user.username}" if user.username else "No Username"

    text = (
        f"{e('NEW_USER')} <b>NEW USER JOINED</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"{e('NAME')}  <b>Name:</b>  {user.full_name}\n"
        f"{e('ROCKET')}  <b>User:</b>  {username}\n"
        f"{e('ID')}  <b>ID:</b>  <code>{user.id}</code>\n"
        f"{e('STATS')}  <b>Serial:</b>  #{serial}\n"
        f"{e('TIME')}  <b>Time:</b>  {now}\n\n"
        f"{e('CROWN')}  <b>Referred by:</b> {ref_name}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{e('GROUP')}  <b>Total Users:</b>  {serial}\n"
        f"━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🔗 Open Chat", url=f"tg://user?id={user.id}")
    ]])
    for admin_id in admin_ids:
        try:
            await ctx.bot.send_message(admin_id, text, parse_mode="HTML", reply_markup=kb)
        except Exception:
            pass


async def _notify_referrer(ctx, referrer_id: int, new_user_name: str):
    """Referral Detected — sent immediately when referral link is used."""
    detected_text = (
        f"{e('CHECK')} <b>Rᴇꜰᴇʀʀᴀʟ Dᴇᴛᴇᴄᴛᴇᴅ</b>\n\n"
        f"{e('PROFILE')} <b>Nᴀᴍᴇ :-</b> {new_user_name}\n\n"
        f"{e('SUPPORT')} A ᴜsᴇʀ ᴊᴏɪɴᴇᴅ ᴠɪᴀ ʏᴏᴜʀ ʟɪɴᴋ. "
        f"Wᴀɪᴛɪɴɢ ꜰᴏʀ ᴄʜᴀɴɴᴇʟ ᴠᴇʀɪꜰɪᴄᴀᴛɪᴏɴ..."
    )
    try:
        await ctx.bot.send_message(referrer_id, detected_text, parse_mode="HTML")
    except Exception:
        pass


async def _notify_referrer_confirmed(ctx, referrer_id: int, new_user_name: str, bonus: int):
    """Referral Confirmed — sent after force join check passes."""
    confirmed_text = (
        f"{e('REFERRAL')} <b>Rᴇꜰᴇʀʀᴀʟ Cᴏɴꜰɪʀᴍᴇᴅ</b>\n\n"
        f"{e('PROFILE')} <b>Nᴀᴍᴇ :-</b> {new_user_name}\n\n"
        f"{e('GEM')} <b>Bᴏɴᴜs: +{bonus} Pᴏɪɴᴛs</b> ᴀᴅᴅᴇᴅ ᴛᴏ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ!"
    )
    try:
        await ctx.bot.send_message(referrer_id, confirmed_text, parse_mode="HTML")
    except Exception:
        pass


async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    for k in (
        "promo_await_input", "ban_await_target", "adm_promo_input",
        "adm_addadmin_input", "adm_rmadmin_input", "adm_broadcast_input",
        "adm_addcredits_input", "adm_rmcredits_input", "adm_addchannel_input",
        "adm_rmchannel_input", "adm_attackcredit_input", "adm_restore_confirm"
    ):
        ctx.user_data.pop(k, None)
    user = update.effective_user
    is_new = await upsert_user(user.id, user.username, user.full_name)

    ref_name = "None"
    ref_id_pending = None
    promo_code = None

    # ── Parse /start arguments ─────────────────────────────────────────────
    if ctx.args:
        raw = ctx.args[0].strip()
        if raw.startswith("promo_"):
            promo_code = raw.replace("promo_", "").upper()
        else:
            # Support both "ref123456" and "123456" formats
            raw_id = raw.replace("ref", "")
            try:
                ref_id = int(raw_id)
                if ref_id != user.id:
                    ref_user = await get_user(ref_id)
                    if ref_user:
                        ref_name = ref_user.get("full_name", str(ref_id))
                        ref_id_pending = ref_id
                        # Notify referrer: detected (before force join)
                        await _notify_referrer(ctx, ref_id, user.full_name)
            except ValueError:
                pass

    # ── Save referral link (marks relationship, credits given after FJ) ────
    referral_confirmed = False
    if ref_id_pending:
        referral_confirmed = await set_referred_by(user.id, ref_id_pending)

    # ── Force join check — AFTER saving referral info ──────────────────────
    not_joined = await check_force_join(ctx.bot, user.id)
    if not_joined:
        kb = fj_keyboard(not_joined, callback="fj_check_start")
        # Store pending referral so it can be confirmed after joining
        if ref_id_pending:
            ctx.user_data["_pending_ref_id"]    = ref_id_pending
            ctx.user_data["_pending_ref_name"]  = user.full_name
            ctx.user_data["_pending_ref_bonus"] = int(os.getenv("CREDITS_PER_REFERRAL", "1"))
        await update.message.reply_text(get_fj_text(), parse_mode="HTML", reply_markup=kb)
        return

    # ── Referral confirmed (user passed force join on first try) ───────────
    if referral_confirmed and ref_id_pending:
        per_ref = int(os.getenv("CREDITS_PER_REFERRAL", "1"))
        await _notify_referrer_confirmed(ctx, ref_id_pending, user.full_name, per_ref)

    # ── Notify owner of new user ───────────────────────────────────────────
    if is_new:
        total = await get_total_users()
        await _notify_owner_new_user(ctx, user, total, ref_name)

    u = await get_user(user.id)

    # ── Handle promo code ──────────────────────────────────────────────────
    promo_msg = ""
    if promo_code:
        from database.db import claim_promo
        res = await claim_promo(user.id, promo_code)
        if isinstance(res, int):
            promo_msg = f"\n\n{e('CHECK')} <b>Pʀᴏᴍᴏ Aᴘᴘʟɪᴇᴅ!</b>\n{e('GIFT')} <code>+{res}</code> ᴄʀᴇᴅɪᴛs ᴀᴅᴅᴇᴅ."
            u = await get_user(user.id)
        elif res == "already_claimed":
            promo_msg = f"\n\n{e('CROSS')} <b>Aʟʀᴇᴀᴅʏ Cʟᴀɪᴍᴇᴅ!</b>"
        elif res == "expired":
            promo_msg = f"\n\n{e('CROSS')} <b>Pʀᴏᴍᴏ Exᴘɪʀᴇᴅ!</b>"
        elif res == "not_found":
            promo_msg = f"\n\n{e('CROSS')} <b>Iɴᴠᴀʟɪᴅ Pʀᴏᴍᴏ!</b>"

    bot_username = await _get_bot_username(ctx.bot)
    ref_link = f"https://t.me/{bot_username}?start=ref{user.id}"
    text = _welcome_text(user, u, ref_link)

    if is_new:
        text += f"\n\n{e('GIFT')} <b>+1 Wᴇʟᴄᴏᴍᴇ Cʀᴇᴅɪᴛ Aᴅᴅᴇᴅ!</b>"

    if promo_msg:
        text += promo_msg

    await update.message.reply_text(text, parse_mode="HTML", reply_markup=main_menu_kb())


async def main_menu_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    for k in (
        "promo_await_input", "ban_await_target", "adm_promo_input",
        "adm_addadmin_input", "adm_rmadmin_input", "adm_broadcast_input",
        "adm_addcredits_input", "adm_rmcredits_input", "adm_addchannel_input",
        "adm_rmchannel_input", "adm_attackcredit_input", "adm_restore_confirm"
    ):
        ctx.user_data.pop(k, None)
    user = q.from_user
    await upsert_user(user.id, user.username, user.full_name)
    u = await get_user(user.id)
    bot_username = await _get_bot_username(ctx.bot)
    ref_link = f"https://t.me/{bot_username}?start=ref{user.id}"
    await safe_edit(q, _welcome_text(user, u, ref_link), parse_mode="HTML", reply_markup=main_menu_kb())


async def fj_check_start_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Checking...", show_alert=False)
    not_joined = await check_force_join(ctx.bot, q.from_user.id)
    if not_joined:
        kb = fj_keyboard(not_joined, callback="fj_check_start")
        await safe_edit(
            q,
            get_fj_text() + f"\n\n{e('WARN')} <i>Sᴛɪʟʟ ɴᴏᴛ ᴊᴏɪɴᴇᴅ ᴀʟʟ ᴄʜᴀɴɴᴇʟs!</i>",
            parse_mode="HTML", reply_markup=kb
        )
    else:
        user = q.from_user
        await upsert_user(user.id, user.username, user.full_name)

        pending_ref_id    = ctx.user_data.pop("_pending_ref_id", None)
        pending_ref_name  = ctx.user_data.pop("_pending_ref_name", user.full_name)
        pending_ref_bonus = ctx.user_data.pop("_pending_ref_bonus", int(os.getenv("CREDITS_PER_REFERRAL", "1")))

        if pending_ref_id:
            confirmed = await set_referred_by(user.id, pending_ref_id)
            if confirmed:
                await _notify_referrer_confirmed(ctx, pending_ref_id, pending_ref_name, pending_ref_bonus)

        u = await get_user(user.id)
        bot_username = await _get_bot_username(ctx.bot)
        ref_link = f"https://t.me/{bot_username}?start=ref{user.id}"
        await safe_edit(q, _welcome_text(user, u, ref_link), parse_mode="HTML", reply_markup=main_menu_kb())
