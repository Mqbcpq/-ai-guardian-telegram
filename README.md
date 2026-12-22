# AI Guardian — Telegram Group Security Bot

A safety-first Telegram moderation bot with AI-assisted classification and provider failover.

## Features
- Detects spam, suspicious links, harassment, threats, and scam-like messages.
- Uses NVIDIA's OpenAI-compatible API first, then a configurable secondary provider.
- Can warn, delete, or temporarily mute based on configured confidence thresholds.
- Never permanently bans a member automatically.
- Stores warning counts and moderation events in PostgreSQL (SQLite for local testing).
- FastAPI webhook endpoint with Telegram webhook-secret verification.
- Health endpoint for Render.

## Setup
1. Create a Telegram bot using Telegram's official BotFather.
2. Add it to a private test group and grant only the permissions it needs: delete messages and restrict members.
3. Configure the environment variables listed in `.env.example` in Render. Never commit real tokens or API keys.
4. Deploy the service and set Telegram's webhook URL to `https://YOUR-SERVICE.onrender.com/telegram/webhook`, passing the exact `TELEGRAM_WEBHOOK_SECRET` as Telegram's `secret_token`.
5. Test commands `/help`, `/status`, and `/rules` in the group.

## Required environment variables
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_WEBHOOK_SECRET` (long random secret)
- `DATABASE_URL`

## AI providers
- `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, and `NVIDIA_MODEL` configure the primary provider.
- `SECONDARY_AI_API_KEY`, `SECONDARY_AI_BASE_URL`, and `SECONDARY_AI_MODEL` configure the fallback provider.
- The model name must be enabled for the relevant provider account.

## Local development
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Safety and limitations
- AI provider failures do not trigger automated punishment.
- Admins and group owners are exempt from automated moderation.
- Permanent bans are not automated.
- This is an initial starter, not a production-audited moderation system. Test in a private group, inspect decisions, and tune thresholds before use in a real community.
- Ensure members are informed that automated moderation is active and follow applicable laws and Telegram policies.
