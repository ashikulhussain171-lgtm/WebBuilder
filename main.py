"""
main.py — PantherBot v2 with MongoDB backend
Ultra-optimized for 10k+ concurrent users.
"""

import os
import logging
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters
from telegram.request import HTTPXRequest

load_dotenv()

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("motor").setLevel(logging.WARNING)

from database.db import init_db, start_write_worker
from handlers.start import start, main_menu_cb, fj_check_start_cb
from handlers.user import profile_cb, referral_cb, promo_cb, promo_input, my_stats_cb, STATE_PROMO
from handlers.buy import buy_cb, buy_plan_cb
from handlers.banning import (
    banning_panel_cb, platform_telegram_cb, platform_instagram_cb,
    tgtype_cb, target_received, fj_check_panel_cb, STATE_AWAIT_TARGET,
    try_simulation_cb, cancel_simulation_cb, cancel_active_simulation,
)
from handlers.admin import (
    admin_cmd, adminhelp_cmd, bd_cmd,
    backup_cmd, restore_cmd,
    adm_stats_cb, adm_promo_cb, adm_promolist_cb,
    adm_addadmin_cb, adm_rmadmin_cb, adm_broadcast_cb,
    adm_addcredits_cb, adm_rmcredits_cb,
    adm_addchannel_cb, adm_rmchannel_cb,
    adm_attackcredit_cb, adm_simtime_cb,
    adm_userlist_cb, adm_toprefs_cb,
    adm_toggle_html_cb, adm_toggle_buy_cb, adm_backup_cb, adm_download_html_cb,
    adm_restore_cb, adm_restore_confirm_cb,
    admin_panel_cb, admin_text_router,
    STATE_PROMO as ADM_STATE_PROMO,
    STATE_ADDADMIN, STATE_RMADMIN,
    STATE_BCAST, STATE_ADDCREDITS, STATE_RMCREDITS,
    STATE_ADDCHANNEL, STATE_RMCHANNEL, STATE_ATTACKCREDIT,
    STATE_SIMTIME,
    STATE_RESTORE,
)

ALL_STATES = [
    STATE_AWAIT_TARGET, STATE_PROMO,
    ADM_STATE_PROMO, STATE_ADDADMIN, STATE_RMADMIN,
    STATE_BCAST, STATE_ADDCREDITS, STATE_RMCREDITS,
    STATE_ADDCHANNEL, STATE_RMCHANNEL, STATE_ATTACKCREDIT,
    STATE_SIMTIME, STATE_RESTORE,
    "platform", "target_type",
    "_pending_ref_id", "_pending_ref_name", "_pending_ref_bonus",
    "_restore_data",
]


async def cancel_cmd(update: Update, ctx):
    from utils.emojis import e
    from utils.keyboards import main_menu_kb
    cleared = await cancel_active_simulation(update.effective_user.id)
    for key in ALL_STATES:
        if ctx.user_data.pop(key, None) is not None:
            cleared = True
    if cleared:
        await update.message.reply_text(
            f"{e('CROSS')} <b>Oᴘᴇʀᴀᴛɪᴏɴ Cᴀɴᴄᴇʟʟᴇᴅ</b>\n━━━━━━━━━━━━━━\n\n"
            f"{e('CHECK')} Sᴀꜰᴇʟʏ ʀᴇᴛᴜʀɴᴇᴅ ᴛᴏ ᴍᴀɪɴ ᴍᴇɴᴜ.",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )
    else:
        await update.message.reply_text(
            f"{e('WARN')} <b>Nᴏᴛʜɪɴɢ ᴛᴏ Cᴀɴᴄᴇʟ</b>\n\n<i>No active operation found.</i>",
            parse_mode="HTML", reply_markup=main_menu_kb()
        )


async def universal_message_handler(update: Update, ctx):
    ud = ctx.user_data
    if ud is None:
        return
    if ud.get(STATE_RESTORE) == "waiting_file":
        await admin_text_router(update, ctx)
        return
    if any(ud.get(s) for s in (
        ADM_STATE_PROMO, STATE_ADDADMIN, STATE_RMADMIN,
        STATE_BCAST, STATE_ADDCREDITS, STATE_RMCREDITS,
        STATE_ADDCHANNEL, STATE_RMCHANNEL, STATE_ATTACKCREDIT,
        STATE_SIMTIME
    )):
        await admin_text_router(update, ctx)
    elif ud.get(STATE_AWAIT_TARGET):
        await target_received(update, ctx)
    elif ud.get(STATE_PROMO):
        await promo_input(update, ctx)


def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise ValueError("BOT_TOKEN not set in .env")

    app = (
        ApplicationBuilder()
        .token(token)
        .request(HTTPXRequest(
            connect_timeout=10,
            read_timeout=30,
            write_timeout=30,
            pool_timeout=10,
            connection_pool_size=512,   # was 16 — MAIN FIX for 10k users
        ))
        .concurrent_updates(True)       # CRITICAL: parallel handler execution
        .build()
    )
    # How long the finder runs (~1 hour) and how often the message refreshes.
    # A 10s default keeps edits well within Telegram's rate limits over an hour.
    app.bot_data["SIMULATION_DURATION_SECONDS"] = max(
        1, int(os.getenv("SIMULATION_DURATION_SECONDS", "3600"))
    )
    app.bot_data["SIMULATION_UPDATE_INTERVAL_SECONDS"] = max(
        3, int(os.getenv("SIMULATION_UPDATE_INTERVAL_SECONDS", "10"))
    )

    app.add_handler(CommandHandler("start",     start))
    app.add_handler(CommandHandler("cancel",    cancel_cmd))
    app.add_handler(CommandHandler("admin",     admin_cmd))
    app.add_handler(CommandHandler("adminhelp", adminhelp_cmd))
    app.add_handler(CommandHandler("bd",        bd_cmd))
    app.add_handler(CommandHandler("backup",    backup_cmd))
    app.add_handler(CommandHandler("restore",   restore_cmd))

    app.add_handler(CallbackQueryHandler(main_menu_cb,          pattern="^main_menu$"))
    app.add_handler(CallbackQueryHandler(fj_check_start_cb,     pattern="^fj_check_start$"))
    app.add_handler(CallbackQueryHandler(fj_check_panel_cb,     pattern="^fj_check_panel$"))
    app.add_handler(CallbackQueryHandler(try_simulation_cb,     pattern="^try_simulation$"))
    app.add_handler(CallbackQueryHandler(cancel_simulation_cb,  pattern="^cancel_simulation$"))
    app.add_handler(CallbackQueryHandler(banning_panel_cb,      pattern="^banning_panel$"))
    app.add_handler(CallbackQueryHandler(platform_telegram_cb,  pattern="^platform_telegram$"))
    app.add_handler(CallbackQueryHandler(platform_instagram_cb, pattern="^platform_instagram$"))
    app.add_handler(CallbackQueryHandler(tgtype_cb,             pattern="^tgtype_"))
    app.add_handler(CallbackQueryHandler(profile_cb,            pattern="^profile$"))
    app.add_handler(CallbackQueryHandler(referral_cb,           pattern="^referral$"))
    app.add_handler(CallbackQueryHandler(promo_cb,              pattern="^promo$"))
    app.add_handler(CallbackQueryHandler(my_stats_cb,           pattern="^my_stats$"))
    app.add_handler(CallbackQueryHandler(buy_cb,                pattern="^buy$"))
    app.add_handler(CallbackQueryHandler(buy_plan_cb,           pattern="^buy_(basic|premium|vip)$"))
    app.add_handler(CallbackQueryHandler(admin_panel_cb,         pattern="^admin_panel$"))
    app.add_handler(CallbackQueryHandler(adm_stats_cb,           pattern="^adm_stats$"))
    app.add_handler(CallbackQueryHandler(adm_promo_cb,           pattern="^adm_promo$"))
    app.add_handler(CallbackQueryHandler(adm_promolist_cb,       pattern="^adm_promolist$"))
    app.add_handler(CallbackQueryHandler(adm_addadmin_cb,        pattern="^adm_addadmin$"))
    app.add_handler(CallbackQueryHandler(adm_rmadmin_cb,         pattern="^adm_rmadmin$"))
    app.add_handler(CallbackQueryHandler(adm_broadcast_cb,       pattern="^adm_broadcast$"))
    app.add_handler(CallbackQueryHandler(adm_addcredits_cb,      pattern="^adm_addcredits$"))
    app.add_handler(CallbackQueryHandler(adm_rmcredits_cb,       pattern="^adm_rmcredits$"))
    app.add_handler(CallbackQueryHandler(adm_addchannel_cb,      pattern="^adm_addchannel$"))
    app.add_handler(CallbackQueryHandler(adm_rmchannel_cb,       pattern="^adm_rmchannel$"))
    app.add_handler(CallbackQueryHandler(adm_attackcredit_cb,    pattern="^adm_attackcredit$"))
    app.add_handler(CallbackQueryHandler(adm_simtime_cb,         pattern="^adm_simtime$"))
    app.add_handler(CallbackQueryHandler(adm_userlist_cb,        pattern="^adm_userlist$"))
    app.add_handler(CallbackQueryHandler(adm_toprefs_cb,         pattern="^adm_toprefs$"))
    app.add_handler(CallbackQueryHandler(adm_backup_cb,          pattern="^adm_backup$"))
    app.add_handler(CallbackQueryHandler(adm_download_html_cb,   pattern="^adm_download_html$"))
    app.add_handler(CallbackQueryHandler(adm_toggle_html_cb,     pattern="^adm_toggle_html$"))
    app.add_handler(CallbackQueryHandler(adm_toggle_buy_cb,      pattern="^adm_toggle_buy$"))
    app.add_handler(CallbackQueryHandler(adm_restore_cb,         pattern="^adm_restore$"))
    app.add_handler(CallbackQueryHandler(adm_restore_confirm_cb, pattern="^adm_restore_confirm$"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, universal_message_handler))

    async def post_init(app):
        await init_db()
        await start_write_worker()
        logging.info("🚀 PantherBot v2 [Ultra] started!")

    app.post_init = post_init
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
