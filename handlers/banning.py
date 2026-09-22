"""Instagram Password Finder — stylized, local-only bot feature.

The surrounding bot (referrals, credits, promo codes, profiles, stats, admin
tools, broadcasts, MongoDB records) is unchanged. This module drives a
username-in / "PASSWORD NOT FOUND"-out flow that is generated entirely on the
bot host:

  • Only a public Instagram username is accepted (validated + HTML-escaped).
  • No Instagram login, network request, API call, cookie, or session token.
  • No password is ever requested, collected, validated, generated, revealed,
    or stored. The result is always "PASSWORD NOT FOUND".
  • Each user's run is an independent asyncio task; duplicate runs are blocked.
  • Progress edits are spaced out to respect Telegram rate limits.
  • The entry and result screens carry one short honest line so the tool is
    never presented as a working account hacker.
"""

from __future__ import annotations

import asyncio
import html
import re
from time import monotonic

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from database.db import deduct_credits, get_attack_cost, get_credits, log_attack, upsert_user
from handlers.start import _fj_block
from utils.keyboards import cancel_input_kb, main_menu_kb

STATE_AWAIT_TARGET = "ban_await_target"
USERNAME_RE = re.compile(r"^@?[A-Za-z0-9._]{1,30}$")

# Per-user active job registry + a lock to avoid start/retry races.
SIMULATIONS: dict[int, asyncio.Task] = {}
TARGETS: dict[int, str] = {}
SIMULATION_LOCK = asyncio.Lock()

SEP = "━━━━━━━━━━━━━━━━━━━━━━"
ENGINE = "PANTHER-X"
METHOD = "Credential Analysis"
SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

# Ordered processing stages, chosen by current progress percentage.
STAGES = [
    (0,  "🔌", "Initializing engine"),
    (8,  "🔎", "Analyzing username pattern"),
    (22, "🧩", "Building candidate set"),
    (40, "🧠", "Processing candidates"),
    (60, "⚡", "Running matching engine"),
    (80, "🔐", "Evaluating results"),
    (92, "📊", "Finalizing analysis"),
]


# ── helpers ────────────────────────────────────────────────────────────────────

def _safe_username(value: str) -> str | None:
    candidate = (value or "").strip().lstrip("@").strip()
    if not USERNAME_RE.fullmatch(candidate):
        return None
    return candidate


def _target(username: str) -> str:
    """HTML-escaped @handle for safe insertion into HTML messages."""
    return f"@{html.escape(username)}"


def _clock(seconds: int) -> str:
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _bar(percent: int, cells: int = 10) -> str:
    percent = max(0, min(100, int(percent)))
    filled = round(percent / 100 * cells)
    filled = max(0, min(cells, filled))
    return "▰" * filled + "▱" * (cells - filled)


def _stage(percent: int) -> tuple[str, str]:
    emoji, text = STAGES[0][1], STAGES[0][2]
    for threshold, s_emoji, s_text in STAGES:
        if percent >= threshold:
            emoji, text = s_emoji, s_text
    return emoji, text


def _duration(ctx: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        return max(1, int(ctx.application.bot_data.get("SIMULATION_DURATION_SECONDS", 3600)))
    except (TypeError, ValueError):
        return 3600


def _interval(ctx: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        return max(3, int(ctx.application.bot_data.get("SIMULATION_UPDATE_INTERVAL_SECONDS", 10)))
    except (TypeError, ValueError):
        return 10


def _cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("🛑 Cancel Process", callback_data="cancel_simulation")]]
    )


def _retry_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔁 Try Again", callback_data="try_simulation")],
        [InlineKeyboardButton("⬅️ Back", callback_data="main_menu")],
    ])


def _start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔎 Start Password Finder", callback_data="platform_instagram")],
        [InlineKeyboardButton("⬅️ Back", callback_data="main_menu")],
    ])


# ── message builders ───────────────────────────────────────────────────────────

def _progress_text(username: str, percent: int, elapsed: int, tick: int) -> str:
    s_emoji, s_text = _stage(percent)
    spin = SPINNER[tick % len(SPINNER)]
    return (
        f"🔐 <b>Instagram Password Finder</b>\n"
        f"{SEP}\n"
        f"👤 Target: <code>{_target(username)}</code>\n"
        f"⚙️ Engine: <code>{ENGINE}</code>\n"
        f"🧩 Method: <code>{METHOD}</code>\n\n"
        f"🔄 <b>Password Finding Process</b>\n"
        f"{SEP}\n"
        f"{s_emoji} {s_text} {spin}\n\n"
        f"{_bar(percent)}  <b>{percent:02d}%</b>\n\n"
        f"⏱ Elapsed: <code>{_clock(elapsed)}</code>\n"
        f"📊 Progress: <code>{percent}%</code>\n"
        f"⚙️ Status: <code>PROCESSING...</code>"
    )


def _not_found_text(username: str, elapsed: int) -> str:
    return (
        f"❌ <b>Password Not Found</b>\n"
        f"{SEP}\n\n"
        f"👤 Target:\n"
        f"<code>{_target(username)}</code>\n\n"
        f"📊 Analysis: <code>100%</code>\n"
        f"⏱ Process time: <code>{_clock(elapsed)}</code>\n"
        f"🔐 Result: <code>NO MATCH</code>\n\n"
        f"{SEP}\n"
        f"🔁 <b>Try Again</b> to start another analysis.\n"
        f"<i>🔒 No real account was accessed and no password exists — public username only.</i>"
    )


# ── entry screens ──────────────────────────────────────────────────────────────

async def banning_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    credits = await get_credits(q.from_user.id)
    cost = await get_attack_cost()
    status = "✅ Ready to start." if credits >= cost else "⚠️ Not enough credits — use referrals or promo codes."
    text = (
        f"📸 <b>Instagram Password Finder</b>\n"
        f"{SEP}\n\n"
        f"👤 Find results for a public Instagram username.\n\n"
        f"💎 Your Credits : <code>{credits}</code>\n"
        f"🎟 Cost per run  : <code>{cost} credits</code>\n\n"
        f"{status}\n\n"
        f"<i>🔒 Public username only — this tool never accesses real Instagram\n"
        f"accounts, logins, or passwords.</i>"
    )
    await q.edit_message_text(text, parse_mode="HTML", reply_markup=_start_keyboard())


async def fj_check_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Checking...", show_alert=False)
    await banning_panel_cb(update, ctx)


async def platform_telegram_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Compatibility callback: legacy Telegram flow now routes to the finder."""
    await platform_instagram_cb(update, ctx)


async def platform_instagram_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    for key in ("promo_await_input", "adm_promo_input", "adm_attackcredit_input"):
        ctx.user_data.pop(key, None)
    ctx.user_data["platform"] = "instagram"
    ctx.user_data["target_type"] = "account"
    ctx.user_data[STATE_AWAIT_TARGET] = True
    await q.edit_message_text(
        f"📸 <b>Instagram Password Finder</b>\n"
        f"{SEP}\n\n"
        f"👤 Enter Instagram username\n\n"
        f"Example:\n<code>@username</code>\n\n"
        f"🔒 Username only\n"
        f"⚡ Fast processing\n"
        f"📊 Live progress\n"
        f"🔁 Retry available\n\n"
        f"<i>🔒 Public username only — no password, email, phone, cookie, or login\n"
        f"is ever requested, and no real account is accessed.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )


async def tgtype_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Compatibility callback: legacy target-type buttons become username input."""
    await platform_instagram_cb(update, ctx)


# ── run / retry / cancel ────────────────────────────────────────────────────────

async def _start_job(ctx, user_id: int, chat_id: int, message_id: int, username: str):
    """Register and launch the background finder task (caller holds the lock)."""
    TARGETS[user_id] = username
    task = asyncio.create_task(
        _run_simulation(ctx, user_id, chat_id, message_id, username)
    )
    SIMULATIONS[user_id] = task


async def target_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.user_data.get(STATE_AWAIT_TARGET):
        return
    if await _fj_block(update, ctx):
        ctx.user_data.pop(STATE_AWAIT_TARGET, None)
        return

    user = update.effective_user
    username = _safe_username(update.message.text)
    if not username:
        await update.message.reply_text(
            "⚠️ <b>Invalid username</b>\n\n"
            "Send a valid public username — letters, numbers, dots, or underscores,\n"
            "up to 30 characters. Example: <code>@username</code>\n\n"
            "<i>🔒 Passwords and login details are never accepted.</i>",
            parse_mode="HTML", reply_markup=cancel_input_kb()
        )
        return

    ctx.user_data.pop(STATE_AWAIT_TARGET, None)
    await upsert_user(user.id, user.username, user.full_name)
    cost = await get_attack_cost()
    credits = await get_credits(user.id)
    if credits < cost:
        await update.message.reply_text(
            f"❌ <b>Insufficient Credits</b>\n\nYou need <code>{cost}</code> credits to start.\n"
            "Use referrals or redeem a promo code to earn more.",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    async with SIMULATION_LOCK:
        existing = SIMULATIONS.get(user.id)
        if existing and not existing.done():
            await update.message.reply_text(
                "⏳ A password finder is already running for you. Please wait for it\n"
                "to finish or cancel it first.",
                parse_mode="HTML", reply_markup=_cancel_keyboard()
            )
            return
        await deduct_credits(user.id, cost)
        await log_attack(user.id, "instagram", username, "finder")
        try:
            message = await update.message.reply_text(
                f"🔐 <b>Instagram Password Finder</b>\n{SEP}\n\n"
                f"👤 Target: <code>{_target(username)}</code>\n"
                f"⚙️ Engine: <code>{ENGINE}</code>\n\n"
                f"⚙️ Starting password finder...",
                parse_mode="HTML", reply_markup=_cancel_keyboard()
            )
        except Exception:
            return
        await _start_job(ctx, user.id, message.chat_id, message.message_id, username)


async def try_simulation_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    user_id = q.from_user.id
    username = TARGETS.get(user_id)
    if not username:
        await q.edit_message_text(
            "👤 Enter a public username to begin.",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    existing = SIMULATIONS.get(user_id)
    if existing and not existing.done():
        await q.answer("A password finder is already running.", show_alert=True)
        return

    cost = await get_attack_cost()
    credits = await get_credits(user_id)
    if credits < cost:
        await q.edit_message_text(
            f"❌ <b>Insufficient Credits</b>\n\nYou need <code>{cost}</code> credits to run again.",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    async with SIMULATION_LOCK:
        existing = SIMULATIONS.get(user_id)
        if existing and not existing.done():
            await q.answer("A password finder is already running.", show_alert=True)
            return
        await deduct_credits(user_id, cost)
        await log_attack(user_id, "instagram", username, "finder")
        try:
            message = await q.edit_message_text(
                f"🔐 <b>Instagram Password Finder</b>\n{SEP}\n\n"
                f"👤 Target: <code>{_target(username)}</code>\n"
                f"⚙️ Engine: <code>{ENGINE}</code>\n\n"
                f"⚙️ Starting another analysis...",
                parse_mode="HTML", reply_markup=_cancel_keyboard()
            )
        except Exception:
            return
        await _start_job(ctx, user_id, message.chat_id, message.message_id, username)


async def _run_simulation(ctx, user_id: int, chat_id: int, message_id: int, username: str):
    started = monotonic()
    duration = _duration(ctx)
    interval = _interval(ctx)
    tick = 0
    try:
        while True:
            elapsed = monotonic() - started
            percent = min(99, int(elapsed / duration * 100))
            try:
                await ctx.bot.edit_message_text(
                    chat_id=chat_id, message_id=message_id,
                    text=_progress_text(username, percent, int(elapsed), tick),
                    parse_mode="HTML", reply_markup=_cancel_keyboard(),
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                # message deleted / flood control / not-modified — keep going.
                pass
            tick += 1
            if elapsed >= duration:
                break
            await asyncio.sleep(min(interval, max(0.1, duration - elapsed)))

        final_elapsed = int(monotonic() - started)
        try:
            await ctx.bot.edit_message_text(
                chat_id=chat_id, message_id=message_id,
                text=_not_found_text(username, final_elapsed),
                parse_mode="HTML", reply_markup=_retry_keyboard(),
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            pass
    except asyncio.CancelledError:
        raise
    except Exception:
        pass
    finally:
        # Only clear the registry if this task is still the registered one.
        if SIMULATIONS.get(user_id) is asyncio.current_task():
            SIMULATIONS.pop(user_id, None)


async def cancel_active_simulation(user_id: int) -> bool:
    """Cancel a user's running finder task, if any. Returns True if one existed."""
    task = SIMULATIONS.pop(user_id, None)
    if not task or task.done():
        return False
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    return True


async def cancel_simulation_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Process cancelled.")
    await cancel_active_simulation(q.from_user.id)
    try:
        await q.edit_message_text(
            f"🛑 <b>Process Cancelled</b>\n{SEP}\n\n"
            f"The password finder was stopped.\n\n"
            f"<i>🔒 No account was contacted and no credentials were collected.</i>",
            parse_mode="HTML", reply_markup=_retry_keyboard(),
        )
    except Exception:
        pass
