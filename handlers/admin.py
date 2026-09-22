"""
handlers/admin.py — Admin panel with full MongoDB Backup & Restore
Only OWNER (first ADMIN_IDS entry) can use /backup and /restore.
"""

import os
import io
import re
import json
import asyncio
import logging
from datetime import datetime, timezone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile
from telegram.ext import ContextTypes
from telegram.error import TimedOut, NetworkError, RetryAfter
from database.db import (
    is_admin, add_admin, remove_admin, get_total_users,
    get_total_attacks, create_promo, get_all_promos, get_all_user_ids,
    get_all_users_full, get_top_referrals,
    add_credits, remove_credits, get_setting, set_setting,
    add_db_channel, remove_db_channel, get_db_channels, get_user,
    create_full_backup, restore_from_backup,
    get_all_admin_ids,
    get_buy_enabled, set_buy_enabled,
    get_simulation_duration, SIM_DURATION_MIN, SIM_DURATION_MAX,
)
from utils.keyboards import back_kb, cancel_input_kb
from utils.emojis import e

log = logging.getLogger(__name__)

# ── State keys ──────────────────────────────────────────────────────────────
STATE_PROMO        = "adm_promo_input"
STATE_ADDADMIN     = "adm_addadmin_input"
STATE_RMADMIN      = "adm_rmadmin_input"
STATE_BCAST        = "adm_broadcast_input"
STATE_ADDCREDITS   = "adm_addcredits_input"
STATE_RMCREDITS    = "adm_rmcredits_input"
STATE_ADDCHANNEL   = "adm_addchannel_input"
STATE_RMCHANNEL    = "adm_rmchannel_input"
STATE_ATTACKCREDIT = "adm_attackcredit_input"
STATE_SIMTIME      = "adm_simtime_input"
STATE_RESTORE      = "adm_restore_confirm"


def _clear_input_states(ctx: ContextTypes.DEFAULT_TYPE):
    for s in (
        STATE_PROMO, STATE_ADDADMIN, STATE_RMADMIN,
        STATE_BCAST, STATE_ADDCREDITS, STATE_RMCREDITS,
        STATE_ADDCHANNEL, STATE_RMCHANNEL, STATE_ATTACKCREDIT,
        STATE_SIMTIME, STATE_RESTORE, "promo_await_input", "ban_await_target"
    ):
        ctx.user_data.pop(s, None)


# ── Timer parsing / formatting (seconds · minutes · hours) ────────────────────
_DURATION_UNITS = {
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "": 1,
}


def parse_duration(text: str) -> int | None:
    """Parse '90', '30s', '5m', '2h', '1h30m' → total seconds (None if invalid)."""
    tokens = re.findall(r"(\d+)\s*([a-zA-Z]*)", (text or "").strip().lower())
    total = 0
    found = False
    for num, unit in tokens:
        if unit not in _DURATION_UNITS:
            return None
        total += int(num) * _DURATION_UNITS[unit]
        found = True
    return total if found and total > 0 else None


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}h")
    if m:
        parts.append(f"{m}m")
    if s or not parts:
        parts.append(f"{s}s")
    return " ".join(parts)


# ── Owner check ───────────────────────────────────────────────────────────────
def _get_owner_id() -> int | None:
    ids = [x.strip() for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
    if ids:
        try:
            return int(ids[0])
        except ValueError:
            pass
    return None


def is_owner(user_id: int) -> bool:
    owner = _get_owner_id()
    return owner is not None and user_id == owner


# ── Access guards ─────────────────────────────────────────────────────────────
def admin_only(func):
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if not await is_admin(uid):
            from utils.keyboards import _b
            msg = (
                f"{e('CROSS')} <b>Aᴄᴄᴇss Rᴇsᴛʀɪᴄᴛᴇᴅ</b>\n"
                f"━━━━━━━━━━━━━━\n\n"
                f"{e('SHIELD')} <i>Tʜɪs ᴀʀᴇᴀ ɪs ʀᴇsᴇʀᴠᴇᴅ ꜰᴏʀ ᴀᴅᴍɪɴɪsᴛʀᴀᴛᴏʀs ᴏɴʟʏ.</i>"
            )
            support_url = os.getenv("SUPPORT", "t.me/pantherhex")
            if not support_url.startswith("http"):
                support_url = "https://" + support_url
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("Cᴏɴᴛᴀᴄᴛ Sᴜᴘᴘᴏʀᴛ", url=support_url)
            ]])
            if update.callback_query:
                await update.callback_query.answer(f"{e('CROSS')} Admins only.", show_alert=True)
                try:
                    await update.callback_query.edit_message_text(msg, parse_mode="HTML", reply_markup=kb)
                except Exception:
                    pass
            else:
                await update.message.reply_text(msg, parse_mode="HTML", reply_markup=kb)
            return
        return await func(update, ctx)
    wrapper.__name__ = func.__name__
    return wrapper


def owner_only(func):
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid = update.effective_user.id
        if not is_owner(uid):
            msg = (
                f"{e('LOCK')} <b>Owɴᴇʀ Oɴʟʏ</b>\n\n"
                f"{e('SHIELD')} <i>Tʜɪs ᴄᴏᴍᴍᴀɴᴅ ɪs ʀᴇsᴛʀɪᴄᴛᴇᴅ ᴛᴏ ʙᴏᴛ ᴏᴡɴᴇʀ ᴏɴʟʏ.</i>"
            )
            if update.callback_query:
                await update.callback_query.answer("Owner only!", show_alert=True)
            else:
                await update.message.reply_text(msg, parse_mode="HTML")
            return
        return await func(update, ctx)
    wrapper.__name__ = func.__name__
    return wrapper


# ── Admin panel keyboard ───────────────────────────────────────────────────────
async def admin_panel_kb_full(ctx) -> InlineKeyboardMarkup:
    from utils.keyboards import _b
    buy_on = await get_buy_enabled()
    buy_icon = "🟢" if buy_on else "🔴"
    buy_label = f"{buy_icon} Bᴜʏ: {'ON ✅' if buy_on else 'OFF ❌'}"
    return InlineKeyboardMarkup([
        [_b("Bᴏᴛ Sᴛᴀᴛs",           cb="adm_stats",         icon_key="STATS")],
        [
            _b("Cʀᴇᴀᴛᴇ Pʀᴏᴍᴏ",    cb="adm_promo",         icon_key="PROMO"),
            _b("Lɪsᴛ Pʀᴏᴍᴏs",      cb="adm_promolist",     icon_key="REPORT"),
        ],
        [
            _b("Aᴅᴅ Aᴅᴍɪɴ",        cb="adm_addadmin",      icon_key="ADMIN"),
            _b("Rᴇᴍᴏᴠᴇ Aᴅᴍɪɴ",    cb="adm_rmadmin",       icon_key="CROSS"),
        ],
        [_b("Bʀᴏᴀᴅᴄᴀsᴛ",           cb="adm_broadcast",     icon_key="BROADCAST")],
        [
            _b("Aᴅᴅ Cʀᴇᴅɪᴛs",      cb="adm_addcredits",    icon_key="GEM"),
            _b("Rᴇᴍᴏᴠᴇ Cʀᴇᴅɪᴛs",  cb="adm_rmcredits",     icon_key="WARN"),
        ],
        [
            _b("Aᴅᴅ Cʜᴀɴɴᴇʟ",      cb="adm_addchannel",    icon_key="CHANNEL"),
            _b("Rᴇᴍ Cʜᴀɴɴᴇʟ",      cb="adm_rmchannel",     icon_key="CROSS"),
        ],
        [
            _b("Sᴇᴛ Cᴏsᴛ",           cb="adm_attackcredit",  icon_key="LIGHTNING"),
            _b("Sᴇᴛ Tɪᴍᴇʀ",          cb="adm_simtime",       icon_key="TIME"),
        ],
        [_b("Usᴇʀ Lɪsᴛ",            cb="adm_userlist",      icon_key="PROFILE")],
        [
            _b("Tᴏᴘ Rᴇꜰᴇʀʀᴀʟs",    cb="adm_toprefs",       icon_key="CROWN"),
            _b("Dᴏᴡɴʟᴏᴀᴅ Rᴇᴘᴏʀᴛ",  cb="adm_download_html", icon_key="REPORT"),
        ],
        [
            _b("💾 Bᴀᴄᴋᴜᴘ DB",      cb="adm_backup",        icon_key="LOCK"),
            _b("♻️ Rᴇsᴛᴏʀᴇ DB",     cb="adm_restore",       icon_key="UNLOCK"),
        ],
        [InlineKeyboardButton(buy_label, callback_data="adm_toggle_buy")],
    ])


# ── /admin command ─────────────────────────────────────────────────────────────
@admin_only
async def admin_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _clear_input_states(ctx)
    uid = update.effective_user.id
    owner_tag = f" {e('CROWN')} <b>Owɴᴇʀ</b>" if is_owner(uid) else ""
    msg = (
        f"{e('ADMIN')} <b>Aᴅᴍɪɴ Pᴀɴᴇʟ</b>{owner_tag}\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('SHIELD')} Wᴇʟᴄᴏᴍᴇ, <b>{update.effective_user.first_name}</b>\n"
        f"{e('STATS')} Sᴇʟᴇᴄᴛ ᴀ ꜰᴜɴᴄᴛɪᴏɴ ʙᴇʟᴏᴡ.\n\n"
        f"<i>💡 Use /cancel to abort any active operation.</i>"
    )
    await update.message.reply_text(msg, parse_mode="HTML", reply_markup=await admin_panel_kb_full(ctx))


@admin_only
async def admin_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    uid = q.from_user.id
    owner_tag = f" {e('CROWN')} <b>Owɴᴇʀ</b>" if is_owner(uid) else ""
    msg = (
        f"{e('ADMIN')} <b>Aᴅᴍɪɴ Pᴀɴᴇʟ</b>{owner_tag}\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('SHIELD')} Sᴇʟᴇᴄᴛ ᴀ ꜰᴜɴᴄᴛɪᴏɴ ʙᴇʟᴏᴡ."
    )
    await q.edit_message_text(msg, parse_mode="HTML", reply_markup=await admin_panel_kb_full(ctx))


# ── Stats ──────────────────────────────────────────────────────────────────────
@admin_only
async def adm_stats_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    total_users   = await get_total_users()
    total_attacks = await get_total_attacks()
    promos        = await get_all_promos()
    channels      = await get_db_channels()
    admins        = await get_all_admin_ids()
    msg = (
        f"{e('STATS')} <b>Bᴏᴛ Sᴛᴀᴛɪsᴛɪᴄs</b>\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('PROFILE')} <b>Usᴇʀs:</b> <code>{total_users}</code>\n"
        f"{e('ATTACK')} <b>Aᴛᴛᴀᴄᴋs:</b> <code>{total_attacks}</code>\n"
        f"{e('PROMO')} <b>Pʀᴏᴍᴏs:</b> <code>{len(promos)}</code>\n"
        f"{e('CHANNEL')} <b>Cʜᴀɴɴᴇʟs:</b> <code>{len(channels)}</code>\n"
        f"{e('ADMIN')} <b>Aᴅᴍɪɴs:</b> <code>{len(admins)}</code>\n"
        f"━━━━━━━━━━━━━━\n"
        f"{e('STATS')} <b>DB:</b> MongoDB Atlas ✅"
    )
    await q.edit_message_text(msg, parse_mode="HTML", reply_markup=back_kb("admin_panel"))


# ── Promo list ─────────────────────────────────────────────────────────────────
@admin_only
async def adm_promolist_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    promos = await get_all_promos()
    if not promos:
        await q.edit_message_text(
            f"{e('CROSS')} Nᴏ ᴘʀᴏᴍᴏs ꜰᴏᴜɴᴅ.", parse_mode="HTML",
            reply_markup=back_kb("admin_panel")
        )
        return
    lines = [f"{e('PROMO')} <b>Pʀᴏᴍᴏ Lɪsᴛ</b>\n━━━━━━━━━━━━━━\n"]
    for p in promos[:15]:
        lines.append(
            f"• <code>{p['code']}</code> — {e('GEM')}{p['credits']} ᴄʀᴇᴅ "
            f"({p['claimed']}/{p['max_claims']})"
        )
    await q.edit_message_text(
        "\n".join(lines), parse_mode="HTML", reply_markup=back_kb("admin_panel")
    )


# ── User list ──────────────────────────────────────────────────────────────────
@admin_only
async def adm_userlist_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    users = await get_all_users_full()
    lines = [f"{e('PROFILE')} <b>Usᴇʀ Lɪsᴛ</b> ({len(users)} ᴛᴏᴛᴀʟ)\n━━━━━━━━━━━━━━\n"]
    for u in users[:20]:
        uname = f"@{u['username']}" if u.get("username") else "—"
        lines.append(
            f"• <code>{u['user_id']}</code> {u.get('full_name','?')} {uname} "
            f"[{e('GEM')}{u.get('credits',0)}]"
        )
    if len(users) > 20:
        lines.append(f"\n<i>...ᴀɴᴅ {len(users)-20} ᴍᴏʀᴇ. Usᴇ /backup ꜰᴏʀ ꜰᴜʟʟ ʟɪsᴛ.</i>")
    await q.edit_message_text(
        "\n".join(lines), parse_mode="HTML", reply_markup=back_kb("admin_panel")
    )


# ── Top referrals ──────────────────────────────────────────────────────────────
@admin_only
async def adm_toprefs_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    top = await get_top_referrals(10)
    lines = [f"{e('CROWN')} <b>Tᴏᴘ Rᴇꜰᴇʀʀᴀʟs</b>\n━━━━━━━━━━━━━━\n"]
    medals = ["🥇","🥈","🥉"]
    for i, u in enumerate(top):
        medal = medals[i] if i < 3 else f"{i+1}."
        lines.append(
            f"{medal} {u.get('full_name','?')} — "
            f"{e('REFER')}<b>{u.get('total_referrals',0)}</b> ʀᴇꜰs"
        )
    await q.edit_message_text(
        "\n".join(lines) if top else f"{e('CROSS')} Nᴏ ᴅᴀᴛᴀ.",
        parse_mode="HTML", reply_markup=back_kb("admin_panel")
    )


# ── BACKUP (Fixed: retry logic + proper timeout handling) ─────────────────────

async def _send_backup_document(chat_id, bot, buf, filename, caption):
    """Send backup file with retry on timeout."""
    max_retries = 3
    for attempt in range(max_retries):
        try:
            buf.seek(0)
            await bot.send_document(
                chat_id=chat_id,
                document=buf,
                filename=filename,
                caption=caption,
                parse_mode="HTML",
                write_timeout=120,
                read_timeout=120,
                connect_timeout=30,
            )
            return True
        except (TimedOut, NetworkError) as ex:
            if attempt < max_retries - 1:
                log.warning(f"Backup send attempt {attempt+1} failed: {ex}. Retrying...")
                await asyncio.sleep(3)
            else:
                raise
        except RetryAfter as ex:
            await asyncio.sleep(ex.retry_after + 1)
            buf.seek(0)
            await bot.send_document(
                chat_id=chat_id,
                document=buf,
                filename=filename,
                caption=caption,
                parse_mode="HTML",
                write_timeout=120,
                read_timeout=120,
            )
            return True
    return False


@owner_only
async def backup_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Command: /backup — generates and sends full JSON backup file."""
    status_msg = await update.message.reply_text(
        f"{e('LOADING')} <b>Gᴇɴᴇʀᴀᴛɪɴɢ ꜰᴜʟʟ ʙᴀᴄᴋᴜᴘ...</b>\n"
        f"{e('STATS')} Exᴘᴏʀᴛɪɴɢ ᴀʟʟ MongoDB ᴄᴏʟʟᴇᴄᴛɪᴏɴs...",
        parse_mode="HTML"
    )
    try:
        backup = await create_full_backup()
        backup_json = json.dumps(backup, indent=2, ensure_ascii=False, default=str)
        buf = io.BytesIO(backup_json.encode("utf-8"))
        buf.seek(0)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"pantherbot_backup_{ts}.json"

        stats = backup.get("stats", {})
        caption = (
            f"{e('LOCK')} <b>Fᴜʟʟ Bᴀᴄᴋᴜᴘ Cᴏᴍᴘʟᴇᴛᴇ</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n\n"
            f"{e('PROFILE')} Usᴇʀs: <code>{stats.get('total_users', 0)}</code>\n"
            f"{e('ATTACK')} Aᴛᴛᴀᴄᴋs: <code>{stats.get('total_attacks', 0)}</code>\n"
            f"{e('PROMO')} Pʀᴏᴍᴏs: <code>{stats.get('total_promos', 0)}</code>\n"
            f"{e('CHANNEL')} Cʜᴀɴɴᴇʟs: <code>{stats.get('total_channels', 0)}</code>\n"
            f"{e('BAN')} Bᴀɴɴᴇᴅ: <code>{stats.get('total_banned', 0)}</code>\n"
            f"{e('ADMIN')} Aᴅᴍɪɴs: <code>{stats.get('total_admins', 0)}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{e('TIME')} {datetime.now(timezone.utc).strftime('%d %b %Y • %H:%M UTC')}"
        )

        await _send_backup_document(
            update.effective_chat.id, ctx.bot, buf, filename, caption
        )
        await status_msg.delete()
        log.info(f"✅ Backup generated by owner {update.effective_user.id}: {filename}")

    except Exception as ex:
        log.error(f"Backup failed: {ex}", exc_info=True)
        try:
            await status_msg.edit_text(
                f"{e('CROSS')} <b>Bᴀᴄᴋᴜᴘ Fᴀɪʟᴇᴅ</b>\n\n"
                f"<code>{str(ex)[:300]}</code>\n\n"
                f"<i>Try again or check bot logs.</i>",
                parse_mode="HTML"
            )
        except Exception:
            pass


@owner_only
async def adm_backup_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Callback version of backup from admin panel."""
    q = update.callback_query
    await q.answer("Generating backup...", show_alert=False)
    status_msg = await q.message.reply_text(
        f"{e('LOADING')} <b>Gᴇɴᴇʀᴀᴛɪɴɢ ꜰᴜʟʟ ʙᴀᴄᴋᴜᴘ...</b>",
        parse_mode="HTML"
    )
    try:
        backup = await create_full_backup()
        backup_json = json.dumps(backup, indent=2, ensure_ascii=False, default=str)
        buf = io.BytesIO(backup_json.encode("utf-8"))
        buf.seek(0)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"pantherbot_backup_{ts}.json"

        stats = backup.get("stats", {})
        caption = (
            f"{e('LOCK')} <b>Fᴜʟʟ Bᴀᴄᴋᴜᴘ Cᴏᴍᴘʟᴇᴛᴇ</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n\n"
            f"{e('PROFILE')} Usᴇʀs: <code>{stats.get('total_users', 0)}</code>\n"
            f"{e('ATTACK')} Aᴛᴛᴀᴄᴋs: <code>{stats.get('total_attacks', 0)}</code>\n"
            f"{e('PROMO')} Pʀᴏᴍᴏs: <code>{stats.get('total_promos', 0)}</code>\n"
            f"{e('CHANNEL')} Cʜᴀɴɴᴇʟs: <code>{stats.get('total_channels', 0)}</code>\n"
            f"{e('BAN')} Bᴀɴɴᴇᴅ: <code>{stats.get('total_banned', 0)}</code>\n"
            f"{e('ADMIN')} Aᴅᴍɪɴs: <code>{stats.get('total_admins', 0)}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{e('TIME')} {datetime.now(timezone.utc).strftime('%d %b %Y • %H:%M UTC')}"
        )
        await _send_backup_document(
            q.message.chat_id, ctx.bot, buf, filename, caption
        )
        await status_msg.delete()
        log.info(f"✅ Backup via panel by owner {q.from_user.id}: {filename}")

    except Exception as ex:
        log.error(f"Backup cb failed: {ex}", exc_info=True)
        try:
            await status_msg.edit_text(
                f"{e('CROSS')} <b>Bᴀᴄᴋᴜᴘ Fᴀɪʟᴇᴅ:</b>\n\n"
                f"<code>{str(ex)[:300]}</code>\n\n"
                f"<i>Check your internet connection and try again.</i>",
                parse_mode="HTML"
            )
        except Exception:
            pass


# ── RESTORE ───────────────────────────────────────────────────────────────────

@owner_only
async def restore_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    _clear_input_states(ctx)
    if update.message.document:
        await _handle_restore_file(update, ctx)
        return

    await update.message.reply_text(
        f"{e('WARN')} <b>Rᴇsᴛᴏʀᴇ Mᴏᴅᴇ</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"{e('LOADING')} Sᴇɴᴅ ʏᴏᴜʀ <b>backup JSON ꜰɪʟᴇ</b> ɴᴏᴡ.\n\n"
        f"{e('CROSS')} <i>Wᴀʀɴɪɴɢ: Tʜɪs ᴡɪʟʟ ᴏᴠᴇʀᴡʀɪᴛᴇ ᴀʟʟ ᴄᴜʀʀᴇɴᴛ ᴅᴀᴛᴀ!</i>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML",
        reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_RESTORE] = "waiting_file"


async def _handle_restore_file(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc.file_name.endswith(".json"):
        await update.message.reply_text(
            f"{e('CROSS')} Pʟᴇᴀsᴇ sᴇɴᴅ ᴀ <b>.json</b> ꜰɪʟᴇ.",
            parse_mode="HTML"
        )
        return

    file = await doc.get_file()
    buf = io.BytesIO()
    await file.download_to_memory(buf)
    buf.seek(0)

    try:
        data = json.loads(buf.read().decode("utf-8"))
    except json.JSONDecodeError as ex:
        await update.message.reply_text(
            f"{e('CROSS')} <b>Iɴᴠᴀʟɪᴅ JSON</b>\n<code>{ex}</code>",
            parse_mode="HTML"
        )
        return

    required_keys = {"users", "admins", "promo_codes", "bot_settings"}
    if not required_keys.issubset(data.keys()):
        await update.message.reply_text(
            f"{e('CROSS')} <b>Iɴᴠᴀʟɪᴅ ʙᴀᴄᴋᴜᴘ ꜰɪʟᴇ.</b>\n"
            f"Missing: <code>{required_keys - set(data.keys())}</code>",
            parse_mode="HTML"
        )
        return

    ctx.user_data["_restore_data"] = data
    meta = data.get("meta", {})
    orig_stats = data.get("stats", {})

    from utils.keyboards import _b
    confirm_kb = InlineKeyboardMarkup([
        [_b("✅ Yᴇs, Rᴇsᴛᴏʀᴇ Nᴏᴡ", cb="adm_restore_confirm", icon_key="CHECK", style="danger")],
        [_b("❌ Cᴀɴᴄᴇʟ", cb="main_menu", icon_key="CROSS", style="success")],
    ])

    await update.message.reply_text(
        f"{e('WARN')} <b>Cᴏɴꜰɪʀᴍ Rᴇsᴛᴏʀᴇ</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"{e('TIME')} Bᴀᴄᴋᴜᴘ Dᴀᴛᴇ: <code>{meta.get('created_at','?')[:19]}</code>\n"
        f"{e('PROFILE')} Usᴇʀs: <code>{orig_stats.get('total_users','?')}</code>\n"
        f"{e('ATTACK')} Aᴛᴛᴀᴄᴋs: <code>{orig_stats.get('total_attacks','?')}</code>\n"
        f"{e('PROMO')} Pʀᴏᴍᴏs: <code>{orig_stats.get('total_promos','?')}</code>\n"
        f"{e('CHANNEL')} Cʜᴀɴɴᴇʟs: <code>{orig_stats.get('total_channels','?')}</code>\n\n"
        f"{e('CROSS')} <b>Tʜɪs ᴡɪʟʟ ᴡɪᴘᴇ ᴀʟʟ ᴄᴜʀʀᴇɴᴛ ᴅᴀᴛᴀ!</b>\n"
        f"<i>Aʀᴇ ʏᴏᴜ sᴜʀᴇ?</i>",
        parse_mode="HTML",
        reply_markup=confirm_kb
    )


@owner_only
async def adm_restore_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('WARN')} <b>Rᴇsᴛᴏʀᴇ Mᴏᴅᴇ</b>\n"
        f"━━━━━━━━━━━━━━━━━━━\n\n"
        f"Sᴇɴᴅ ʏᴏᴜʀ <b>backup .json ꜰɪʟᴇ</b> ɪɴ ᴛʜɪs ᴄʜᴀᴛ.\n\n"
        f"{e('CROSS')} <i>Aʟʟ ᴄᴜʀʀᴇɴᴛ ᴅᴀᴛᴀ ᴡɪʟʟ ʙᴇ ᴏᴠᴇʀᴡʀɪᴛᴛᴇɴ!</i>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML",
        reply_markup=back_kb("admin_panel")
    )
    ctx.user_data[STATE_RESTORE] = "waiting_file"


@owner_only
async def adm_restore_confirm_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Restoring...", show_alert=False)

    data = ctx.user_data.pop("_restore_data", None)
    if not data:
        await q.edit_message_text(
            f"{e('CROSS')} Nᴏ ʙᴀᴄᴋᴜᴘ ᴅᴀᴛᴀ ꜰᴏᴜɴᴅ. Pʟᴇᴀsᴇ sᴇɴᴅ ꜰɪʟᴇ ᴀɢᴀɪɴ.",
            parse_mode="HTML",
            reply_markup=back_kb("admin_panel")
        )
        return

    await q.edit_message_text(
        f"{e('LOADING')} <b>Rᴇsᴛᴏʀɪɴɢ ᴅᴀᴛᴀ...</b>\n"
        f"<i>Pʟᴇᴀsᴇ ᴅᴏ ɴᴏᴛ ʀᴇsᴛᴀʀᴛ ᴛʜᴇ ʙᴏᴛ.</i>",
        parse_mode="HTML"
    )

    try:
        stats = await restore_from_backup(data)
        uid = q.from_user.id
        log.warning(f"🔄 Restore completed by owner {uid}: {stats}")

        await q.edit_message_text(
            f"{e('CHECK')} <b>Rᴇsᴛᴏʀᴇ Cᴏᴍᴘʟᴇᴛᴇ!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n\n"
            f"{e('PROFILE')} Usᴇʀs: <code>{stats.get('users',0)}</code>\n"
            f"{e('ADMIN')} Aᴅᴍɪɴs: <code>{stats.get('admins',0)}</code>\n"
            f"{e('BAN')} Bᴀɴɴᴇᴅ: <code>{stats.get('banned_users',0)}</code>\n"
            f"{e('PROMO')} Pʀᴏᴍᴏs: <code>{stats.get('promo_codes',0)}</code>\n"
            f"{e('ATTACK')} Aᴛᴛᴀᴄᴋs: <code>{stats.get('attacks',0)}</code>\n"
            f"{e('CHANNEL')} Cʜᴀɴɴᴇʟs: <code>{stats.get('fj_channels',0)}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"{e('CHECK')} MongoDB ꜰᴜʟʟʏ ʀᴇsᴛᴏʀᴇᴅ!",
            parse_mode="HTML",
            reply_markup=back_kb("admin_panel")
        )
    except Exception as ex:
        log.error(f"Restore failed: {ex}")
        await q.edit_message_text(
            f"{e('CROSS')} <b>Rᴇsᴛᴏʀᴇ Fᴀɪʟᴇᴅ</b>\n<code>{ex}</code>",
            parse_mode="HTML",
            reply_markup=back_kb("admin_panel")
        )


# ── Other admin callbacks ─────────────────────────────────────────────────────

@admin_only
async def adm_promo_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('PROMO')} <b>Cʀᴇᴀᴛᴇ Pʀᴏᴍᴏ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Sᴇɴᴅ: <code>CODE CREDITS MAX_CLAIMS</code>\n"
        f"Exᴀᴍᴘʟᴇ: <code>PANTHER50 50 100</code>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_PROMO] = True


@admin_only
async def adm_addadmin_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('ADMIN')} <b>Aᴅᴅ Aᴅᴍɪɴ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Sᴇɴᴅ ᴛʜᴇ <b>User ID</b> ᴛᴏ ᴀᴅᴅ ᴀs ᴀᴅᴍɪɴ:\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_ADDADMIN] = True


@admin_only
async def adm_rmadmin_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('CROSS')} <b>Rᴇᴍᴏᴠᴇ Aᴅᴍɪɴ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Sᴇɴᴅ ᴛʜᴇ <b>User ID</b> ᴛᴏ ʀᴇᴍᴏᴠᴇ:\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_RMADMIN] = True


@admin_only
async def adm_broadcast_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('BROADCAST')} <b>Bʀᴏᴀᴅᴄᴀsᴛ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Sᴇɴᴅ ᴀɴʏ ᴍᴇssᴀɢᴇ (ᴛᴇxᴛ/ᴘʜᴏᴛᴏ/ᴠɪᴅᴇᴏ) ᴛᴏ ʙʀᴏᴀᴅᴄᴀsᴛ:\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_BCAST] = True


@admin_only
async def adm_addcredits_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('GEM')} <b>Aᴅᴅ Cʀᴇᴅɪᴛs</b>\n━━━━━━━━━━━━━━\n\n"
        f"Fᴏʀᴍᴀᴛ: <code>USER_ID AMOUNT</code>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_ADDCREDITS] = True


@admin_only
async def adm_rmcredits_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('WARN')} <b>Rᴇᴍᴏᴠᴇ Cʀᴇᴅɪᴛs</b>\n━━━━━━━━━━━━━━\n\n"
        f"Fᴏʀᴍᴀᴛ: <code>USER_ID AMOUNT</code>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_RMCREDITS] = True


@admin_only
async def adm_addchannel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    await q.edit_message_text(
        f"{e('CHANNEL')} <b>Aᴅᴅ Fᴏʀᴄᴇ Jᴏɪɴ Cʜᴀɴɴᴇʟ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Fᴏʀᴍᴀᴛ: <code>CHAT_ID LINK LABEL</code>\n"
        f"Exᴀᴍᴘʟᴇ: <code>-1001234567890 https://t.me/mychan My Channel</code>\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_ADDCHANNEL] = True


@admin_only
async def adm_rmchannel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    channels = await get_db_channels()
    if not channels:
        await q.edit_message_text(
            f"{e('CROSS')} Nᴏ ᴄʜᴀɴɴᴇʟs ᴀᴅᴅᴇᴅ ʏᴇᴛ.",
            parse_mode="HTML", reply_markup=back_kb("admin_panel")
        )
        return
    lines = [f"{e('CHANNEL')} <b>Rᴇᴍᴏᴠᴇ Cʜᴀɴɴᴇʟ</b>\n━━━━━━━━━━━━━━\n"]
    for ch in channels:
        lines.append(f"• ID <code>{ch['id']}</code> — {ch.get('label','?')} ({ch['chat_id']})")
    lines.append("\nSᴇɴᴅ ᴛʜᴇ <b>ID</b> ᴛᴏ ʀᴇᴍᴏᴠᴇ:\n\n<i>Use /cancel to abort.</i>")
    await q.edit_message_text("\n".join(lines), parse_mode="HTML", reply_markup=cancel_input_kb())
    ctx.user_data[STATE_RMCHANNEL] = True


@admin_only
async def adm_attackcredit_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    current = await get_setting("credits_per_attack") or os.getenv("CREDITS_PER_ATTACK", "4")
    await q.edit_message_text(
        f"{e('LIGHTNING')} <b>Sᴇᴛ Aᴛᴛᴀᴄᴋ Cʀᴇᴅɪᴛ Cᴏsᴛ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Cᴜʀʀᴇɴᴛ: <code>{current}</code>\n\nSᴇɴᴅ ɴᴇᴡ ᴠᴀʟᴜᴇ:\n\n"
        f"<i>Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_ATTACKCREDIT] = True


@admin_only
async def adm_simtime_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    _clear_input_states(ctx)
    current = await get_simulation_duration()
    await q.edit_message_text(
        f"{e('TIME')} <b>Sᴇᴛ Fɪɴᴅᴇʀ Tɪᴍᴇʀ</b>\n━━━━━━━━━━━━━━\n\n"
        f"Cᴜʀʀᴇɴᴛ: <code>{format_duration(current)}</code> "
        f"(<code>{current}s</code>)\n\n"
        f"Sᴇɴᴅ ᴀ ɴᴇᴡ ᴅᴜʀᴀᴛɪᴏɴ. Exᴀᴍᴘʟᴇs:\n"
        f"  • <code>30s</code>  — 30 seconds\n"
        f"  • <code>1m</code>   — 1 minute\n"
        f"  • <code>90</code>   — 90 seconds\n"
        f"  • <code>1h</code>   — 1 hour\n"
        f"  • <code>1h30m</code> — 1 hour 30 min\n\n"
        f"<i>Allowed range: {format_duration(SIM_DURATION_MIN)} – "
        f"{format_duration(SIM_DURATION_MAX)}. Use /cancel to abort.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )
    ctx.user_data[STATE_SIMTIME] = True


@admin_only
async def adm_download_html_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Generating report...", show_alert=False)
    users = await get_all_users_full()
    rows = ""
    for u in users:
        rows += (
            f"<tr><td>{u['user_id']}</td><td>{u.get('full_name','?')}</td>"
            f"<td>@{u.get('username','—')}</td><td>{u.get('credits',0)}</td>"
            f"<td>{u.get('total_referrals',0)}</td><td>{u.get('total_attacks',0)}</td>"
            f"<td>{u.get('joined_at','?')[:10]}</td></tr>\n"
        )
    html = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<title>PantherBot Report</title>"
        f"<style>body{{font-family:monospace;background:#0a0a0a;color:#0f0;}} "
        f"table{{border-collapse:collapse;width:100%}} "
        f"th,td{{border:1px solid #0f0;padding:6px 10px}} "
        f"th{{background:#111}}</style></head><body>"
        f"<h2>PantherBot — User Report ({len(users)} users)</h2>"
        f"<table><tr><th>ID</th><th>Name</th><th>Username</th>"
        f"<th>Credits</th><th>Refs</th><th>Attacks</th><th>Joined</th></tr>"
        f"{rows}</table></body></html>"
    )
    buf = io.BytesIO(html.encode("utf-8"))
    buf.seek(0)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    report_filename = f"pantherbot_report_{ts}.html"
    await q.message.reply_document(
        document=buf,
        filename=report_filename,
        caption=f"{e('REPORT')} <b>Usᴇʀ Rᴇᴘᴏʀᴛ</b> — {len(users)} ᴜsᴇʀs",
        parse_mode="HTML"
    )


# ── Text router ────────────────────────────────────────────────────────────────
async def admin_text_router(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id

    # Restore: waiting for file
    if ctx.user_data.get(STATE_RESTORE) == "waiting_file" and is_owner(uid):
        if update.message.document:
            ctx.user_data.pop(STATE_RESTORE, None)
            await _handle_restore_file(update, ctx)
        else:
            await update.message.reply_text(
                f"{e('WARN')} Pʟᴇᴀsᴇ sᴇɴᴅ ᴛʜᴇ <b>.json</b> ʙᴀᴄᴋᴜᴘ ꜰɪʟᴇ.\n"
                f"<i>Use /cancel to abort.</i>",
                parse_mode="HTML"
            )
        return

    if ctx.user_data.pop(STATE_PROMO, False):
        parts = update.message.text.strip().split()
        if len(parts) != 3:
            await update.message.reply_text(
                f"{e('CROSS')} Fᴏʀᴍᴀᴛ: <code>CODE CREDITS MAX_CLAIMS</code>",
                parse_mode="HTML"
            )
            return
        code, credits_str, max_str = parts
        try:
            ok = await create_promo(code, int(credits_str), int(max_str), uid)
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ɴᴜᴍʙᴇʀs.", parse_mode="HTML")
            return
        if ok:
            bot = await ctx.bot.get_me()
            promo_link = f"https://t.me/{bot.username}?start=promo_{code.upper()}"
            await update.message.reply_text(
                f"{e('CHECK')} <b>Pʀᴏᴍᴏ Cʀᴇᴀᴛᴇᴅ!</b>\n\n"
                f"{e('PROMO')} Cᴏᴅᴇ: <code>{code.upper()}</code>\n"
                f"{e('GEM')} Cʀᴇᴅɪᴛs: <code>{credits_str}</code>\n"
                f"{e('PROFILE')} Mᴀx: <code>{max_str}</code>\n\n"
                f"{e('REFER')} <b>Lɪɴᴋ:</b>\n<code>{promo_link}</code>",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        else:
            await update.message.reply_text(f"{e('CROSS')} Cᴏᴅᴇ ᴀʟʀᴇᴀᴅʏ ᴇxɪsᴛs!", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_ADDADMIN, False):
        try:
            target_uid = int(update.message.text.strip())
            await add_admin(target_uid)
            await update.message.reply_text(
                f"{e('CHECK')} <code>{target_uid}</code> ɪs ɴᴏᴡ ᴀɴ ᴀᴅᴍɪɴ!",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ᴜsᴇʀ ID.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_RMADMIN, False):
        try:
            target_uid = int(update.message.text.strip())
            await remove_admin(target_uid)
            await update.message.reply_text(
                f"{e('CHECK')} <code>{target_uid}</code> ʀᴇᴍᴏᴠᴇᴅ ꜰʀᴏᴍ ᴀᴅᴍɪɴs.",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ᴜsᴇʀ ID.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_ADDCREDITS, False):
        parts = update.message.text.strip().split()
        if len(parts) != 2:
            await update.message.reply_text(
                f"{e('CROSS')} Fᴏʀᴍᴀᴛ: <code>USER_ID AMOUNT</code>", parse_mode="HTML"
            )
            return
        try:
            target_uid, amount = int(parts[0]), int(parts[1])
            user_found = await add_credits(target_uid, amount)
            if not user_found:
                await update.message.reply_text(
                    f"{e('CROSS')} Usᴇʀ <code>{target_uid}</code> ɴᴏᴛ ꜰᴏᴜɴᴅ ɪɴ ᴅᴀᴛᴀʙᴀsᴇ.\n"
                    f"{e('WARN')} Mᴀᴋᴇ sᴜʀᴇ ᴜʀ ᴇɴᴛᴇʀᴇᴅ ᴛʜᴇ ᴄᴏʀʀᴇᴄᴛ Usᴇʀ ID.",
                    parse_mode="HTML", reply_markup=back_kb("admin_panel")
                )
                return
            u = await get_user(target_uid)
            new_bal = u["credits"] if u else "?"
            await update.message.reply_text(
                f"{e('CHECK')} +<b>{amount}</b> ᴄʀᴇᴅɪᴛs → <code>{target_uid}</code>\n"
                f"{e('GEM')} Nᴇᴡ Bᴀʟ: <code>{new_bal}</code>",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_RMCREDITS, False):
        parts = update.message.text.strip().split()
        if len(parts) != 2:
            await update.message.reply_text(
                f"{e('CROSS')} Fᴏʀᴍᴀᴛ: <code>USER_ID AMOUNT</code>", parse_mode="HTML"
            )
            return
        try:
            target_uid, amount = int(parts[0]), int(parts[1])
            ok, new_val = await remove_credits(target_uid, amount)
            if ok:
                await update.message.reply_text(
                    f"{e('CHECK')} -<b>{amount}</b> ꜰʀᴏᴍ <code>{target_uid}</code>\n"
                    f"{e('GEM')} Nᴇᴡ Bᴀʟ: <code>{new_val}</code>",
                    parse_mode="HTML", reply_markup=back_kb("admin_panel")
                )
            else:
                await update.message.reply_text(f"{e('CROSS')} Usᴇʀ ɴᴏᴛ ꜰᴏᴜɴᴅ.", parse_mode="HTML")
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ɪɴᴘᴜᴛ.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_ADDCHANNEL, False):
        parts = update.message.text.strip().split(None, 2)
        if len(parts) < 2:
            await update.message.reply_text(
                f"{e('CROSS')} Fᴏʀᴍᴀᴛ: <code>CHAT_ID LINK LABEL</code>", parse_mode="HTML"
            )
            return
        try:
            chat_id = parts[0]
            link    = parts[1]
            label   = parts[2] if len(parts) > 2 else "Channel"
            await add_db_channel(chat_id, link, label)
            await update.message.reply_text(
                f"{e('CHECK')} <b>Cʜᴀɴɴᴇʟ Aᴅᴅᴇᴅ!</b>\n"
                f"{e('CHANNEL')} <code>{chat_id}</code>\n"
                f"{e('REFER')} {link}",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except Exception as ex:
            await update.message.reply_text(f"{e('CROSS')} Eʀʀᴏʀ: <code>{ex}</code>", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_RMCHANNEL, False):
        try:
            ch_id = int(update.message.text.strip())
            await remove_db_channel(ch_id)
            await update.message.reply_text(
                f"{e('CHECK')} Cʜᴀɴɴᴇʟ <code>#{ch_id}</code> ʀᴇᴍᴏᴠᴇᴅ.",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Sᴇɴᴅ ᴀ ᴠᴀʟɪᴅ ID.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_ATTACKCREDIT, False):
        try:
            amount = int(update.message.text.strip())
            if amount < 0:
                raise ValueError
            await set_setting("credits_per_attack", amount)
            await update.message.reply_text(
                f"{e('CHECK')} Aᴛᴛᴀᴄᴋ ᴄᴏsᴛ sᴇᴛ ᴛᴏ <code>{amount}</code> ᴄʀᴇᴅɪᴛs.",
                parse_mode="HTML", reply_markup=back_kb("admin_panel")
            )
        except ValueError:
            await update.message.reply_text(f"{e('CROSS')} Sᴇɴᴅ ᴀ ᴘᴏsɪᴛɪᴠᴇ ɴᴜᴍʙᴇʀ.", parse_mode="HTML")

    elif ctx.user_data.pop(STATE_SIMTIME, False):
        seconds = parse_duration(update.message.text)
        if seconds is None:
            await update.message.reply_text(
                f"{e('CROSS')} Iɴᴠᴀʟɪᴅ ꜰᴏʀᴍᴀᴛ. Tʀʏ <code>30s</code>, <code>5m</code>, "
                f"<code>1h</code>, ᴏʀ <code>1h30m</code>.",
                parse_mode="HTML"
            )
            return
        clamped = max(SIM_DURATION_MIN, min(SIM_DURATION_MAX, seconds))
        await set_setting("simulation_duration_seconds", clamped)
        # Keep the in-memory fallback in sync so it takes effect immediately.
        ctx.application.bot_data["SIMULATION_DURATION_SECONDS"] = clamped
        note = "" if clamped == seconds else f"\n<i>Adjusted into allowed range.</i>"
        await update.message.reply_text(
            f"{e('CHECK')} Fɪɴᴅᴇʀ ᴛɪᴍᴇʀ sᴇᴛ ᴛᴏ <code>{format_duration(clamped)}</code> "
            f"(<code>{clamped}s</code>).{note}",
            parse_mode="HTML", reply_markup=back_kb("admin_panel")
        )

    elif ctx.user_data.pop(STATE_BCAST, False):
        await _do_broadcast(update, ctx, update.message)


async def _do_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE, source_msg):
    user_ids = await get_all_user_ids()
    ok = fail = 0
    status_msg = await source_msg.reply_text(
        f"{e('LOADING')} Bʀᴏᴀᴅᴄᴀsᴛɪɴɢ ᴛᴏ <code>{len(user_ids)}</code> ᴜsᴇʀs...",
        parse_mode="HTML"
    )
    for uid in user_ids:
        try:
            await source_msg.copy(chat_id=uid)
            ok += 1
            # Small sleep to avoid flood limits
            if ok % 30 == 0:
                await asyncio.sleep(1)
        except RetryAfter as ex:
            await asyncio.sleep(ex.retry_after + 1)
            try:
                await source_msg.copy(chat_id=uid)
                ok += 1
            except Exception:
                fail += 1
        except Exception:
            fail += 1
    await status_msg.edit_text(
        f"{e('CHECK')} <b>Bʀᴏᴀᴅᴄᴀsᴛ Dᴏɴᴇ</b>\n\n"
        f"{e('CHECK')} Sᴇɴᴛ: <code>{ok}</code>\n"
        f"{e('CROSS')} Fᴀɪʟᴇᴅ: <code>{fail}</code>",
        parse_mode="HTML"
    )


@admin_only
async def bd_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    source = update.message.reply_to_message or update.message
    await _do_broadcast(update, ctx, source)


@admin_only
async def adminhelp_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    owner_cmds = ""
    if is_owner(update.effective_user.id):
        owner_cmds = (
            f"\n\n{e('CROWN')} <b>Owɴᴇʀ Cᴏᴍᴍᴀɴᴅs:</b>\n"
            f"/backup — Gᴇɴᴇʀᴀᴛᴇ ꜰᴜʟʟ MongoDB ʙᴀᴄᴋᴜᴘ\n"
            f"/restore — Rᴇsᴛᴏʀᴇ ꜰʀᴏᴍ ʙᴀᴄᴋᴜᴘ JSON ꜰɪʟᴇ"
        )
    await update.message.reply_text(
        f"{e('ADMIN')} <b>Aᴅᴍɪɴ Hᴇʟᴘ</b>\n━━━━━━━━━━━━━━\n\n"
        f"/admin — Oᴘᴇɴ ᴀᴅᴍɪɴ ᴘᴀɴᴇʟ\n"
        f"/bd — Bʀᴏᴀᴅᴄᴀsᴛ (ʀᴇᴘʟʏ)\n"
        f"/cancel — Cᴀɴᴄᴇʟ ᴀɴʏ ᴀᴄᴛɪᴠᴇ ᴏᴘᴇʀᴀᴛɪᴏɴ\n"
        f"/adminhelp — Tʜɪs ʜᴇʟᴘ{owner_cmds}",
        parse_mode="HTML"
    )


@admin_only
async def adm_toggle_buy_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Toggle Buy feature ON/OFF."""
    q = update.callback_query
    await q.answer()
    current = await get_buy_enabled()
    new_state = not current
    await set_buy_enabled(new_state)
    state_text = f"🟢 <b>ON</b> ✅" if new_state else f"🔴 <b>OFF</b> ❌"
    await q.answer(f"Buy feature is now {'ON' if new_state else 'OFF'}!", show_alert=True)
    # Refresh admin panel with updated toggle
    uid = q.from_user.id
    owner_tag = f" {e('CROWN')} <b>Oᴡɴᴇʀ</b>" if is_owner(uid) else ""
    msg = (
        f"{e('ADMIN')} <b>Aᴅᴍɪɴ Pᴀɴᴇʟ</b>{owner_tag}\n"
        f"━━━━━━━━━━━━━━\n\n"
        f"{e('CHECK')} Bᴜʏ Tᴏɢɢʟᴇ ᴜᴘᴅᴀᴛᴇᴅ ᴛᴏ: {state_text}\n\n"
        f"{e('SHIELD')} Sᴇʟᴇᴄᴛ ᴀ ꜰᴜɴᴄᴛɪᴏɴ ʙᴇʟᴏᴡ."
    )
    try:
        await q.edit_message_text(msg, parse_mode="HTML", reply_markup=await admin_panel_kb_full(ctx))
    except Exception:
        pass


async def adm_toggle_html_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Legacy stub — redirects to buy toggle."""
    await adm_toggle_buy_cb(update, ctx)
