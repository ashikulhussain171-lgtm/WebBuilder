"""
animations.py — Security-Awareness DEMO simulation.

IMPORTANT — SAFETY / SCOPE
==========================
Everything in this module is a *fictional, self-contained animation*. It does
NOT contact Instagram (or any other service), does NOT test, guess, brute-force
or retrieve any real password, and never has network access to an account.
The numbers, "candidates", nodes and progress values below are generated with
random.* purely for a realistic-looking on-screen effect.

The simulation ALWAYS ends the same way — with "No password found. Please try
again." — and NEVER displays a password (real or fake). Masked dots (••••) are
shown only as decoration so nothing on screen can be mistaken for a credential.
"""

import os
import time
import asyncio
import random

from utils.emojis import e

# ── Configurable simulated duration (~1 hour) ──────────────────────────────────
_DEFAULT_DURATION = 3600  # 1 hour


def demo_duration() -> int:
    """Simulated run length in seconds, from env, clamped to a sane range."""
    try:
        val = int(os.getenv("DEMO_DURATION_SECONDS", str(_DEFAULT_DURATION)))
    except (ValueError, TypeError):
        val = _DEFAULT_DURATION
    return max(60, min(val, 7200))


# ── The one and only outcome of this demo ──────────────────────────────────────
NO_PASSWORD_RESULT = "No password found. Please try again."


async def stream(msg, frames: list[tuple[str, float]]):
    """Edit `msg` through a list of (text, delay) frames. Never raises."""
    for text, delay in frames:
        try:
            await msg.edit_text(text, parse_mode="HTML")
        except Exception:
            pass
        if delay:
            await asyncio.sleep(delay)


def bar(filled, total=14):
    filled = max(0, min(int(filled), total))
    on = "▰" * filled
    off = "▱" * (total - filled)
    return f"<code>{on}{off}</code>"


def _masked():
    """Purely decorative masked placeholder — never a real or fake password."""
    return "•" * random.randint(6, 12)


# ── Simulated infrastructure labels (all fictional) ────────────────────────────
NODES = ["demo-node-01", "demo-node-04", "demo-node-07", "demo-node-11", "sandbox-02"]

# Rotating, continuously-changing status lines for the long "search" phase.
# None of these do anything real — they are captions for the animation only.
STATUS_LINES = [
    "Loading simulated wordlist into sandbox…",
    "Shuffling demo dictionary segments…",
    "Rotating fictional candidate batches…",
    "Checking simulated pattern rules…",
    "Applying pretend leet-speak variations…",
    "Cycling mock keyword mutations…",
    "Re-ordering demo character sets…",
    "Warming up sandbox worker threads…",
    "Streaming placeholder combinations…",
    "Evaluating fake entropy heuristics…",
    "Sorting simulated frequency tables…",
    "Refreshing demo candidate queue…",
    "Recomputing mock probability weights…",
    "Iterating harmless test vectors…",
    "Sweeping fictional keyspace region…",
]

# Named phases the demo passes through as the simulated hour elapses.
PHASES = [
    (0.00, "Preparing simulation"),
    (0.12, "Scanning demo wordlist"),
    (0.30, "Testing simulated patterns"),
    (0.52, "Expanding fictional keyspace"),
    (0.74, "Deep simulated sweep"),
    (0.90, "Finalising simulation"),
]


def _phase_label(fraction: float) -> str:
    label = PHASES[0][1]
    for threshold, name in PHASES:
        if fraction >= threshold:
            label = name
    return label


# ── Phase 1 — quick "recon" intro (a few seconds) ──────────────────────────────

def recon_frames(username: str):
    """Short intro before the long simulated search begins."""
    label = f"<b>@{username}</b>"
    node = random.choice(NODES)
    return [
        (f"{e('DEMO')} <b>SECURITY-AWARENESS DEMO</b>\n"
         f"—\n"
         f"{e('SEARCH')} Starting <b>simulated</b> password-recovery run…\n"
         f"<i>No real Instagram account is contacted.</i>", 1.0),

        (f"{e('DEMO')} <b>SECURITY-AWARENESS DEMO</b>\n"
         f"—\n"
         f"{e('PROFILE')} Handle (label only) : {label}\n"
         f"{e('LOCK')} Sandbox node        : <code>{node}</code>\n\n"
         f"{bar(0)} <code>0%</code>\n"
         f"<i>{e('INFO')} Spinning up isolated demo environment…</i>", 1.2),

        (f"{e('DEMO')} <b>SIMULATION READY</b>\n"
         f"—\n"
         f"{e('PROFILE')} Handle (label only) : {label}\n"
         f"{e('SHIELD')} Mode                : <b>OFFLINE / FAKE DATA</b>\n\n"
         f"{bar(1)} <code>2%</code>\n"
         f"<i>{e('HOURGLASS')} Beginning simulated search (runs ~1 hour)…</i>", 1.2),
    ]


# ── Phase 2 — the long (~1 hour) simulated search ──────────────────────────────

async def run_password_search_animation(msg, username: str, duration: int | None = None):
    """
    Runs a *fake* progress animation for ~`duration` seconds (default ~1 hour).

    Progress is driven by elapsed wall-clock time (not iteration count), so the
    run lasts the intended duration regardless of how many edits happen. Each
    update shows a different status line and a growing simulated counter. It is
    fully async (never blocks other users) and swallows all edit errors so one
    user's demo can never crash another's.

    Returns nothing meaningful — the outcome is always NO_PASSWORD_RESULT.
    """
    if duration is None:
        duration = demo_duration()

    label = f"<b>@{username}</b>"
    node = random.choice(NODES)
    spinners = ["⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷"]

    start = time.monotonic()
    sp = 0
    # A simulated "candidates checked" counter — grows to a large but fake total.
    simulated_total = random.randint(480_000, 920_000)

    while True:
        elapsed = time.monotonic() - start
        fraction = min(elapsed / duration, 0.999)  # never hits 100% until the end
        if elapsed >= duration:
            break

        pct = int(fraction * 100)
        checked = int(simulated_total * fraction)
        sp = (sp + 1) % len(spinners)
        status = random.choice(STATUS_LINES)
        phase = _phase_label(fraction)
        remaining = max(0, int(duration - elapsed))
        mm, ss = divmod(remaining, 60)

        text = (
            f"{spinners[sp]} <b>SIMULATED SEARCH — {phase.upper()}</b>\n"
            f"—\n"
            f"{e('PROFILE')} Handle (label only) : {label}\n"
            f"{e('LOCK')} Sandbox node        : <code>{node}</code>\n\n"
            f"{bar(fraction * 14)} <code>{pct}%</code>\n"
            f"{e('SEARCH')} Candidates (fake)  : <code>{checked:,} / {simulated_total:,}</code>\n"
            f"{e('KEY')} Current attempt     : <code>{_masked()}</code> <i>(masked demo)</i>\n"
            f"{e('HOURGLASS')} Est. time left    : <code>{mm:02d}:{ss:02d}</code>\n\n"
            f"<i>{e('INFO')} {status}</i>\n"
            f"<i>{e('SHIELD')} Demo only — not connected to Instagram.</i>"
        )
        try:
            await msg.edit_text(text, parse_mode="HTML")
        except Exception:
            pass  # deleted message / flood control / not-modified — keep going

        # Space updates out so an hour-long run makes ~100-160 edits (no flooding).
        await asyncio.sleep(random.uniform(18, 32))


# ── Phase 3 — final result (always the same, harmless outcome) ─────────────────

def result_frames(username: str):
    label = f"<b>@{username}</b>"
    ref = "".join(str(random.randint(0, 9)) for _ in range(8))
    return [
        (f"{e('HOURGLASS')} <b>SIMULATION FINISHED</b>\n"
         f"—\n"
         f"{e('PROFILE')} Handle (label only) : {label}\n"
         f"{bar(14)} <code>100%</code>\n"
         f"<i>{e('INFO')} Compiling demo report…</i>", 1.6),
    ]
