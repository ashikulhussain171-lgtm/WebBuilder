"""
database/db.py — Full MongoDB backend for PantherBot v2
Ultra-optimized: connection pooling, in-memory caching, parallel writes.
"""

import os
import time
import logging
import asyncio
from datetime import datetime, timezone
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import UpdateOne, DESCENDING

log = logging.getLogger(__name__)

# ── Connection ────────────────────────────────────────────────────────────────

_client: AsyncIOMotorClient = None
_db = None


def _get_db():
    global _client, _db
    if _db is None:
        uri = os.getenv("MONGO_URI")
        if not uri:
            raise RuntimeError("MONGO_URI not set in .env")

        try:
            import dns.resolver
            dns.resolver.default_resolver = dns.resolver.Resolver(configure=False)
            dns.resolver.default_resolver.nameservers = ['8.8.8.8', '8.8.4.4']
        except Exception as ex:
            log.warning(f"Could not configure DNS resolver: {ex}")

        _client = AsyncIOMotorClient(
            uri,
            serverSelectionTimeoutMS=10000,
            maxPoolSize=200,        # was default 100 — allow 200 concurrent DB ops
            minPoolSize=10,         # keep 10 connections warm
            maxIdleTimeMS=30000,    # recycle idle connections every 30s
            connectTimeoutMS=5000,
            socketTimeoutMS=15000,
            retryWrites=True,
            retryReads=True,
            compressors="zstd",     # compress wire traffic (faster on VPS/Termux)
        )
        _db = _client[os.getenv("MONGO_DB_NAME", "pantherbot")]
    return _db


async def init_db():
    db = _get_db()
    try:
        await _client.admin.command("ping")
        log.info("✅ MongoDB connected successfully.")
    except Exception as e:
        log.critical(f"❌ MongoDB connection failed: {e}")
        raise

    await db.users.create_index("user_id", unique=True)
    await db.admins.create_index("user_id", unique=True)
    await db.promo_codes.create_index("code", unique=True)
    await db.promo_claims.create_index([("user_id", 1), ("code", 1)], unique=True)
    await db.attacks.create_index("user_id")
    await db.fj_channels.create_index("chat_id")
    await db.banned_users.create_index("user_id", unique=True)

    log.info("✅ MongoDB indexes ensured.")


# ── In-memory caches ──────────────────────────────────────────────────────────
# Reduces DB hits for hot-path reads (force join, admin check, banned check)

_cache: dict = {}
_CACHE_TTL = 30  # seconds — tune as needed


def _cache_get(key: str):
    entry = _cache.get(key)
    if entry and time.monotonic() - entry[0] < _CACHE_TTL:
        return entry[1], True
    return None, False


def _cache_set(key: str, value):
    _cache[key] = (time.monotonic(), value)


def _cache_del(key: str):
    _cache.pop(key, None)


def _cache_del_prefix(prefix: str):
    for k in list(_cache.keys()):
        if k.startswith(prefix):
            del _cache[k]


# ── Write queue (non-blocking) ─────────────────────────────────────────────────

_write_queue: asyncio.Queue = asyncio.Queue(maxsize=50000)


async def _write_worker():
    while True:
        try:
            coro = await asyncio.wait_for(_write_queue.get(), timeout=30)
            try:
                await coro
            except Exception as e:
                log.warning(f"Write queue error: {e}")
            finally:
                _write_queue.task_done()
        except asyncio.TimeoutError:
            continue
        except asyncio.CancelledError:
            break


def enqueue_write(coro):
    try:
        _write_queue.put_nowait(coro)
    except asyncio.QueueFull:
        log.warning("Write queue full — dropping write (high load)")


async def start_write_worker():
    # Spawn 4 parallel write workers for high throughput
    for i in range(4):
        asyncio.create_task(_write_worker())
    log.info("✅ 4x async write queue workers started.")


# ── Users ─────────────────────────────────────────────────────────────────────

async def get_user(user_id: int) -> dict | None:
    cached, hit = _cache_get(f"user:{user_id}")
    if hit:
        return cached
    db = _get_db()
    doc = await db.users.find_one({"user_id": user_id}, {"_id": 0})
    _cache_set(f"user:{user_id}", doc)
    return doc


async def upsert_user(user_id: int, username: str, full_name: str) -> bool:
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    result = await db.users.find_one_and_update(
        {"user_id": user_id},
        {
            "$set": {"username": username, "full_name": full_name},
            "$setOnInsert": {
                "user_id": user_id,
                "credits": 1,
                "total_attacks": 0,
                "referred_by": None,
                "total_referrals": 0,
                "joined_at": now,
            },
        },
        upsert=True,
        return_document=False,
    )
    _cache_del(f"user:{user_id}")
    return result is None


async def set_referred_by(user_id: int, referrer_id: int) -> bool:
    db = _get_db()
    result = await db.users.update_one(
        {"user_id": user_id, "referred_by": None},
        {"$set": {"referred_by": referrer_id}},
    )
    if result.modified_count == 0:
        return False
    per_ref = int(await get_setting("credits_per_referral") or os.getenv("CREDITS_PER_REFERRAL", "1"))
    await db.users.update_one(
        {"user_id": referrer_id},
        {"$inc": {"total_referrals": 1, "credits": per_ref}},
    )
    _cache_del(f"user:{user_id}")
    _cache_del(f"user:{referrer_id}")
    return True


async def get_credits(user_id: int) -> int:
    # Don't cache credits — must be real-time to prevent race conditions
    db = _get_db()
    doc = await db.users.find_one({"user_id": user_id}, {"credits": 1})
    return doc["credits"] if doc else 0


async def deduct_credits(user_id: int, amount: int):
    db = _get_db()
    await db.users.update_one({"user_id": user_id}, {"$inc": {"credits": -amount}})
    _cache_del(f"user:{user_id}")


async def add_credits(user_id: int, amount: int) -> bool:
    """Add credits to a user. Returns True if user existed and credits were updated."""
    db = _get_db()
    result = await db.users.update_one(
        {"user_id": user_id},
        {"$inc": {"credits": amount}}
    )
    _cache_del(f"user:{user_id}")
    return result.matched_count > 0


async def remove_credits(user_id: int, amount: int) -> tuple[bool, int]:
    db = _get_db()
    doc = await db.users.find_one({"user_id": user_id}, {"credits": 1})
    if not doc:
        return False, 0
    new_val = max(0, doc["credits"] - amount)
    await db.users.update_one({"user_id": user_id}, {"$set": {"credits": new_val}})
    _cache_del(f"user:{user_id}")
    return True, new_val


async def get_total_users() -> int:
    cached, hit = _cache_get("total_users")
    if hit:
        return cached
    db = _get_db()
    count = await db.users.count_documents({})
    _cache_set("total_users", count)
    return count


async def get_all_users_full() -> list[dict]:
    db = _get_db()
    # Use batch iteration instead of loading all into RAM
    cursor = db.users.find({}, {"_id": 0}).sort("joined_at", DESCENDING)
    return await cursor.to_list(length=5000)  # cap at 5000 to prevent OOM


async def get_top_referrals(limit: int = 10) -> list[dict]:
    db = _get_db()
    cursor = db.users.find({}, {"_id": 0}).sort("total_referrals", DESCENDING).limit(limit)
    return await cursor.to_list(length=None)


async def get_all_user_ids() -> list[int]:
    db = _get_db()
    cursor = db.users.find({}, {"user_id": 1, "_id": 0})
    docs = await cursor.to_list(length=None)
    return [d["user_id"] for d in docs]


# ── Admins ────────────────────────────────────────────────────────────────────

async def is_admin(user_id: int) -> bool:
    env_ids = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
    if user_id in env_ids:
        return True
    cached, hit = _cache_get(f"admin:{user_id}")
    if hit:
        return cached
    db = _get_db()
    doc = await db.admins.find_one({"user_id": user_id})
    result = doc is not None
    _cache_set(f"admin:{user_id}", result)
    return result


async def add_admin(user_id: int):
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.admins.update_one(
        {"user_id": user_id},
        {"$setOnInsert": {"user_id": user_id, "added_at": now}},
        upsert=True,
    )
    _cache_del(f"admin:{user_id}")


async def remove_admin(user_id: int):
    db = _get_db()
    await db.admins.delete_one({"user_id": user_id})
    _cache_del(f"admin:{user_id}")


async def get_all_admin_ids() -> list[int]:
    db = _get_db()
    cursor = db.admins.find({}, {"user_id": 1, "_id": 0})
    docs = await cursor.to_list(length=None)
    static = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
    db_ids = [d["user_id"] for d in docs]
    return list(set(static + db_ids))


# ── Banned Users ──────────────────────────────────────────────────────────────

async def ban_user(user_id: int, banned_by: int = None):
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.banned_users.update_one(
        {"user_id": user_id},
        {"$setOnInsert": {"user_id": user_id, "banned_by": banned_by, "banned_at": now}},
        upsert=True,
    )
    _cache_del(f"banned:{user_id}")


async def unban_user(user_id: int):
    db = _get_db()
    await db.banned_users.delete_one({"user_id": user_id})
    _cache_del(f"banned:{user_id}")


async def is_banned(user_id: int) -> bool:
    cached, hit = _cache_get(f"banned:{user_id}")
    if hit:
        return cached
    db = _get_db()
    doc = await db.banned_users.find_one({"user_id": user_id})
    result = doc is not None
    _cache_set(f"banned:{user_id}", result)
    return result


async def get_all_banned() -> list[dict]:
    db = _get_db()
    cursor = db.banned_users.find({}, {"_id": 0})
    return await cursor.to_list(length=None)


# ── Promo Codes ───────────────────────────────────────────────────────────────

async def create_promo(code: str, credits: int, max_claims: int, created_by: int) -> bool:
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    try:
        await db.promo_codes.insert_one({
            "code": code.upper(),
            "credits": credits,
            "max_claims": max_claims,
            "claimed": 0,
            "created_by": created_by,
            "created_at": now,
        })
        return True
    except Exception:
        return False


async def claim_promo(user_id: int, code: str):
    db = _get_db()
    code = code.upper()
    promo = await db.promo_codes.find_one({"code": code})
    if not promo:
        return "not_found"
    if promo["claimed"] >= promo["max_claims"]:
        return "expired"
    claim_exists = await db.promo_claims.find_one({"user_id": user_id, "code": code})
    if claim_exists:
        return "already_claimed"
    await db.promo_claims.insert_one({"user_id": user_id, "code": code})
    await db.promo_codes.update_one({"code": code}, {"$inc": {"claimed": 1}})
    await db.users.update_one({"user_id": user_id}, {"$inc": {"credits": promo["credits"]}})
    _cache_del(f"user:{user_id}")
    return promo["credits"]


async def get_all_promos() -> list[dict]:
    db = _get_db()
    cursor = db.promo_codes.find({}, {"_id": 0}).sort("created_at", DESCENDING)
    return await cursor.to_list(length=None)


async def delete_promo(code: str):
    db = _get_db()
    await db.promo_codes.delete_one({"code": code.upper()})


# ── Attacks ───────────────────────────────────────────────────────────────────

async def log_attack(user_id: int, platform: str, target: str, target_type: str):
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    await db.attacks.insert_one({
        "user_id": user_id,
        "platform": platform,
        "target": target,
        "target_type": target_type,
        "status": "pending",
        "started_at": now,
    })
    await db.users.update_one({"user_id": user_id}, {"$inc": {"total_attacks": 1}})
    _cache_del(f"user:{user_id}")


async def get_total_attacks() -> int:
    cached, hit = _cache_get("total_attacks")
    if hit:
        return cached
    db = _get_db()
    count = await db.attacks.count_documents({})
    _cache_set("total_attacks", count)
    return count


async def get_user_attacks(user_id: int) -> list[dict]:
    db = _get_db()
    cursor = db.attacks.find({"user_id": user_id}, {"_id": 0}).sort("started_at", DESCENDING).limit(10)
    return await cursor.to_list(length=None)


# ── Bot Settings ──────────────────────────────────────────────────────────────

async def get_setting(key: str) -> str | None:
    cached, hit = _cache_get(f"setting:{key}")
    if hit:
        return cached
    db = _get_db()
    doc = await db.bot_settings.find_one({"key": key})
    val = doc["value"] if doc else None
    _cache_set(f"setting:{key}", val)
    return val


async def set_setting(key: str, value):
    db = _get_db()
    await db.bot_settings.update_one(
        {"key": key},
        {"$set": {"key": key, "value": str(value)}},
        upsert=True,
    )
    _cache_del(f"setting:{key}")


async def get_all_settings() -> dict:
    db = _get_db()
    cursor = db.bot_settings.find({}, {"_id": 0})
    docs = await cursor.to_list(length=None)
    return {d["key"]: d["value"] for d in docs}


# ── Buy Toggle ────────────────────────────────────────────────────────────────

async def get_buy_enabled() -> bool:
    """Returns True if buy feature is enabled (default: True)."""
    val = await get_setting("buy_enabled")
    if val is None:
        return True  # enabled by default
    return val.lower() == "true"


async def set_buy_enabled(enabled: bool):
    """Enable or disable the buy feature."""
    await set_setting("buy_enabled", "true" if enabled else "false")


# ── Attack Cost ───────────────────────────────────────────────────────────────

async def get_attack_cost() -> int:
    """Returns the dynamic cost in credits for launching an attack."""
    val = await get_setting("credits_per_attack")
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return int(os.getenv("CREDITS_PER_ATTACK", "4"))


# ── Password Finder Timer ─────────────────────────────────────────────────────

# Clamp bounds for the finder run length (5 seconds … 24 hours).
SIM_DURATION_MIN = 5
SIM_DURATION_MAX = 86400


async def get_simulation_duration() -> int:
    """Dynamic run length (seconds) for the password finder, admin-configurable.

    Priority: DB setting → SIMULATION_DURATION_SECONDS env → 3600. Always
    clamped to [SIM_DURATION_MIN, SIM_DURATION_MAX].
    """
    val = await get_setting("simulation_duration_seconds")
    if val is None:
        val = os.getenv("SIMULATION_DURATION_SECONDS", "3600")
    try:
        seconds = int(val)
    except (ValueError, TypeError):
        seconds = 3600
    return max(SIM_DURATION_MIN, min(SIM_DURATION_MAX, seconds))


# ── Force Join Channels ───────────────────────────────────────────────────────

async def add_db_channel(chat_id, link: str, label: str = "Channel"):
    db = _get_db()
    now = datetime.now(timezone.utc).isoformat()
    counter = await db.counters.find_one_and_update(
        {"_id": "fj_channels"},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=True,
    )
    seq = counter["seq"]
    await db.fj_channels.insert_one({
        "id": seq,
        "chat_id": str(chat_id),
        "link": link,
        "label": label,
        "added_at": now,
    })
    _cache_del("fj_channels")


async def remove_db_channel(channel_id: int):
    db = _get_db()
    await db.fj_channels.delete_one({"id": channel_id})
    _cache_del("fj_channels")


async def get_db_channels() -> list[dict]:
    cached, hit = _cache_get("fj_channels")
    if hit:
        return cached
    db = _get_db()
    cursor = db.fj_channels.find({}, {"_id": 0}).sort("id", 1)
    result = await cursor.to_list(length=None)
    _cache_set("fj_channels", result)
    return result


# ── Backup & Restore ──────────────────────────────────────────────────────────

async def create_full_backup() -> dict:
    db = _get_db()
    log.info("📦 Starting full backup...")

    async def col_to_list(name):
        cursor = db[name].find({}, {"_id": 0})
        return await cursor.to_list(length=None)

    backup = {
        "meta": {
            "version": "2.0",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "bot": "PantherBot v2",
        },
        "users":        await col_to_list("users"),
        "admins":       await col_to_list("admins"),
        "banned_users": await col_to_list("banned_users"),
        "promo_codes":  await col_to_list("promo_codes"),
        "promo_claims": await col_to_list("promo_claims"),
        "attacks":      await col_to_list("attacks"),
        "bot_settings": await col_to_list("bot_settings"),
        "fj_channels":  await col_to_list("fj_channels"),
        "stats": {
            "total_users":    await db.users.count_documents({}),
            "total_attacks":  await db.attacks.count_documents({}),
            "total_promos":   await db.promo_codes.count_documents({}),
            "total_channels": await db.fj_channels.count_documents({}),
            "total_banned":   await db.banned_users.count_documents({}),
            "total_admins":   await db.admins.count_documents({}),
        },
    }
    log.info(f"✅ Backup complete: {backup['stats']}")
    return backup


async def restore_from_backup(data: dict) -> dict:
    db = _get_db()
    log.warning("🔄 Starting FULL restore — wiping existing data...")

    stats = {}
    collections_map = {
        "users":        "users",
        "admins":       "admins",
        "banned_users": "banned_users",
        "promo_codes":  "promo_codes",
        "promo_claims": "promo_claims",
        "attacks":      "attacks",
        "bot_settings": "bot_settings",
        "fj_channels":  "fj_channels",
    }

    for key, col_name in collections_map.items():
        docs = data.get(key, [])
        if docs:
            await db[col_name].drop()
            await db[col_name].insert_many(docs)
            stats[key] = len(docs)
        else:
            stats[key] = 0
        log.info(f"  ✅ Restored {col_name}: {stats[key]} docs")

    await db.users.create_index("user_id", unique=True)
    await db.admins.create_index("user_id", unique=True)
    await db.promo_codes.create_index("code", unique=True)
    await db.promo_claims.create_index([("user_id", 1), ("code", 1)], unique=True)
    await db.attacks.create_index("user_id")
    await db.fj_channels.create_index("chat_id")
    await db.banned_users.create_index("user_id", unique=True)

    max_ch = await db.fj_channels.find_one({}, sort=[("id", DESCENDING)])
    max_id = max_ch["id"] if max_ch else 0
    await db.counters.update_one(
        {"_id": "fj_channels"},
        {"$set": {"seq": max_id}},
        upsert=True,
    )

    # Clear all caches after restore
    _cache.clear()

    log.info(f"✅ Full restore complete: {stats}")
    return stats
