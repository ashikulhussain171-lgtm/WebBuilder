# Instagram Security‑Awareness DEMO Bot

A Telegram bot that **simulates** what a fake "Instagram password finder" tool
looks like, so people can recognise and avoid these scams. It is a harmless
teaching demo — nothing it does is real.

## What it does

1. You open the bot and pick **IG Demo Scanner**.
2. You enter an Instagram **username** (used only as an on‑screen label).
3. The bot plays a realistic‑looking **~1 hour simulated "search"** with
   continuously changing progress and status messages.
4. When the simulation finishes it always replies:

   > **No password found. Please try again.**

…followed by a short security‑awareness note explaining that real accounts
cannot be unlocked this way and that any tool claiming otherwise is a scam.

## Safety guarantees (by design)

- **No real password is ever accessed, tested, guessed, brute‑forced or
  retrieved.** The entire flow is a local animation driven by `random.*`.
- **No Instagram connection.** No login, cookies, session tokens or API
  credentials are used or accepted — there is nowhere to enter them.
- **No password is ever displayed**, real or fake. On‑screen "attempts" are
  only masked dots (`••••`) shown as decoration, plus fictional counters.
- **The outcome is fixed**: every run ends with *"No password found. Please
  try again."* — success is not a possible result.
- **Isolated & concurrent**: each user's demo is its own async background task,
  so many people can run demos at once without blocking each other. A per‑user
  guard prevents one user from stacking overlapping runs.
- **No secrets in the repo**: real credentials live only in a local `.env`
  (git‑ignored). See `.env.example` for the required Telegram values.

## Configuration

Copy `.env.example` to `.env` and fill in your Telegram bot token, MongoDB
connection and admin IDs. The simulated run length is controlled by
`DEMO_DURATION_SECONDS` (default `3600`, i.e. ~1 hour; clamped to 60–7200).

## Run

```bash
pip install -r requirements.txt
python main.py
```

## Project layout

| Path                 | Purpose                                              |
|----------------------|------------------------------------------------------|
| `main.py`            | Bot bootstrap, handler registration                  |
| `handlers/banning.py`| The demo flow (username input → simulated search)    |
| `utils/animations.py`| The fictional ~1‑hour simulation frames              |
| `handlers/start.py`  | Welcome / main menu                                  |
| `handlers/user.py`   | Profile, referral, promo, stats                      |
| `handlers/admin.py`  | Admin panel (credits, promos, broadcast, backups)    |
| `database/db.py`     | MongoDB access layer                                 |
