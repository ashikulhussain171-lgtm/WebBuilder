"""
banning.py — Security-Awareness DEMO flow.

Despite the historical module/handler names (kept so the rest of the bot keeps
working unchanged), this file now drives a HARMLESS SIMULATION only:

  • It accepts an Instagram *username* as a label to display.
  • It NEVER logs in, contacts Instagram, or handles cookies / tokens / APIs.
  • It NEVER tests, guesses, brute-forces or retrieves any real password.
  • It runs a fake ~1-hour "search" with changing status text, then always
    replies: "No password found. Please try again."

Multiple users run independently: each demo is its own asyncio background task,
and a per-user guard prevents one user from stacking overlapping runs.
"""

import re
import asyncio

from telegram import Update
from telegram.ext import ContextTypes

from database.db import (
    get_credits, deduct_credits, log_attack, upsert_user, get_attack_cost,
)
from utils.keyboards import demo_panel_kb, cancel_input_kb, main_menu_kb
from utils.emojis import e
from utils.animations import (
    stream, recon_frames, run_password_search_animation, result_frames,
    demo_duration, NO_PASSWORD_RESULT,
)
from handlers.start import _fj_block

STATE_AWAIT_TARGET = "ban_await_target"

# ── Per-user concurrency guard (prevents overlapping demos for one user) ───────
_active_demos: set[int] = set()

# Instagram usernames: 1–30 chars, letters/digits/period/underscore.
_IG_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def _extract_username(raw: str) -> str | None:
    """
    Turn user input into a plain Instagram handle for DISPLAY ONLY.

    Accepts '@name', 'name', or an instagram.com/name URL. Returns a sanitized
    handle, or None if it doesn't look like a valid username. This never
    triggers any lookup — it only produces a safe label to show on screen.
    """
    if not raw:
        return None
    text = raw.strip()
    # Strip a profile URL down to its first path segment.
    m = re.search(r"(?:instagram\.com|instagr\.am)/([^/?#\s]+)", text, re.IGNORECASE)
    if m:
        text = m.group(1)
    text = text.lstrip("@").strip().strip("/")
    # Keep only the first token if the user pasted extra words.
    text = text.split()[0] if text.split() else ""
    if _IG_USERNAME_RE.match(text):
        return text
    return None


async def banning_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Entry screen for the security-awareness demo."""
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    credits = await get_credits(q.from_user.id)
    cost = await get_attack_cost()
    mins = max(1, demo_duration() // 60)
    text = (
        f"{e('DEMO')} <b>Instagram Password-Finder — DEMO</b>\n"
        f"—\n\n"
        f"{e('SHIELD')} This is a <b>security-awareness simulation</b>.\n"
        f"It shows what a fake \"password finder\" tool <i>looks like</i> so you can\n"
        f"recognise and avoid scams.\n\n"
        f"{e('INFO')} It does <b>NOT</b> connect to Instagram and does <b>NOT</b> test,\n"
        f"guess or retrieve any real password. No login, cookies or tokens.\n\n"
        f"{e('GEM')} <b>Your Credits</b>   : <code>{credits}</code>\n"
        f"{e('DEMO')} <b>Cost per Demo</b> : <code>{cost} credits</code>\n"
        f"{e('HOURGLASS')} <b>Runs for</b>     : <code>~{mins} min</code> (simulated)\n\n"
        f"{'✓ Ready to run the demo.' if credits >= cost else '× Not enough credits — refer friends or use a promo code.'}\n\n"
        f"—\n"
        f"{e('SEARCH')} Tap below to start the simulation."
    )
    await q.edit_message_text(text, parse_mode="HTML", reply_markup=demo_panel_kb())


async def fj_check_panel_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("Checking...", show_alert=False)
    from utils.forcejoin import check_force_join, fj_keyboard, get_fj_text
    not_joined = await check_force_join(ctx.bot, q.from_user.id)
    if not_joined:
        kb = fj_keyboard(not_joined, callback="fj_check_panel")
        await q.edit_message_text(
            get_fj_text() + "\n\n<i>Still not joined all channels!</i>",
            parse_mode="HTML", reply_markup=kb
        )
    else:
        await banning_panel_cb(update, ctx)


async def platform_instagram_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Ask the user for an Instagram username (used only as a display label)."""
    q = update.callback_query
    await q.answer()
    if await _fj_block(update, ctx):
        return
    for k in ("promo_await_input", "adm_promo_input", "adm_attackcredit_input"):
        ctx.user_data.pop(k, None)
    ctx.user_data["platform"] = "instagram"
    ctx.user_data["target_type"] = "account"
    ctx.user_data[STATE_AWAIT_TARGET] = True
    await q.edit_message_text(
        f"{e('DEMO')} <b>Instagram Demo — Enter a Username</b>\n—\n\n"
        f"Send the Instagram <b>username</b> you want to run the <b>simulation</b> on:\n\n"
        f"<i>Examples:</i>\n  • <code>@username</code>\n  • <code>username</code>\n\n"
        f"{e('SHIELD')} <i>The username is used only as an on-screen label. Nothing is\n"
        f"sent to Instagram and no password is ever accessed.</i>",
        parse_mode="HTML", reply_markup=cancel_input_kb()
    )


async def platform_telegram_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Legacy button — this demo only simulates Instagram username lookups."""
    q = update.callback_query
    await q.answer("This demo only simulates Instagram.", show_alert=True)
    await banning_panel_cb(update, ctx)


async def tgtype_cb(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Legacy handler kept for routing safety — sends the user back to the demo."""
    q = update.callback_query
    await q.answer()
    await banning_panel_cb(update, ctx)


async def _run_demo(msg, username: str, user_id: int):
    """Full simulated pipeline — background task; never blocks other users."""
    try:
        await stream(msg, recon_frames(username))
        await asyncio.sleep(1.0)
        await run_password_search_animation(msg, username)
        await stream(msg, result_frames(username))
        await asyncio.sleep(1.0)
        await msg.edit_text(
            f"{e('CROSS')} <b>{NO_PASSWORD_RESULT}</b>\n"
            f"—\n\n"
            f"{e('PROFILE')} Handle (label only) : <b>@{username}</b>\n"
            f"{e('SHIELD')} Result              : <b>Simulation complete</b>\n\n"
            f"{e('INFO')} <b>What this demo teaches:</b>\n"
            f"Real accounts <i>cannot</i> be unlocked by tools like this. Any site or\n"
            f"bot claiming to \"find\" an Instagram password is a scam. Protect your\n"
            f"account with a strong password and two-factor authentication.\n\n"
            f"<i>{e('DEMO')} No Instagram account was contacted and no password was\n"
            f"accessed at any point — this was a fictional simulation.</i>",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
    except Exception:
        pass
    finally:
        _active_demos.discard(user_id)


async def target_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.user_data.get(STATE_AWAIT_TARGET):
        return
    # FJ re-check before consuming credits
    if await _fj_block(update, ctx):
        ctx.user_data.pop(STATE_AWAIT_TARGET, None)
        return

    ctx.user_data.pop(STATE_AWAIT_TARGET, None)
    user = update.effective_user
    ctx.user_data.pop("platform", None)
    ctx.user_data.pop("target_type", None)

    username = _extract_username(update.message.text or "")
    if not username:
        await update.message.reply_text(
            f"{e('WARN')} <b>Invalid username.</b>\n\n"
            f"Please send a valid Instagram username (letters, numbers, '.' or '_',\n"
            f"up to 30 characters). Example: <code>@username</code>",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    # Concurrency guard — one live demo per user at a time.
    if user.id in _active_demos:
        await update.message.reply_text(
            f"{e('HOURGLASS')} <b>A demo is already running for you.</b>\n\n"
            f"Please wait for it to finish before starting another.",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    await upsert_user(user.id, user.username, user.full_name)

    cost = await get_attack_cost()
    user_credits = await get_credits(user.id)
    if user_credits < cost:
        await update.message.reply_text(
            f"{e('CROSS')} <b>Insufficient Credits!</b>\n\n"
            f"You need <code>{cost}</code> credits to run the demo.\n"
            f"Refer friends or redeem a promo code to earn more!",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
        return

    await deduct_credits(user.id, cost)
    # Logged as a "demo" run (schema field name kept for compatibility).
    await log_attack(user.id, "instagram", f"@{username}", "demo")

    _active_demos.add(user.id)
    msg = await update.message.reply_text(
        f"{e('DEMO')} <b>Starting simulation…</b>", parse_mode="HTML"
    )
    asyncio.create_task(_run_demo(msg, username, user.id))
