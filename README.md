# AI Guardian — Telegram Group Security Bot

Version 0.3 is an expanded prototype for AI-assisted group moderation and admin workflows.

## Implemented in this prototype
- AI-assisted spam, suspicious-link, scam, harassment and threat classification with NVIDIA-first provider failover.
- Context-aware classification using replied-to message text and a tone label to help distinguish joking from targeted abuse.
- Warning count and a basic 0–100 risk indicator; repeat high-confidence violations can trigger temporary mute.
- Admin-only inline settings panel with anti-raid, welcome and smart-help toggles.
- Sliding-window burst guard: more than eight messages from one non-admin in ten seconds triggers deletion of the current message and a cooldown notice. Its counters are in memory and reset on process restart.
- Daily and weekly moderation reports.
- Appeals via `/appeal explanation`; admins can review open appeals using `/appeals` and mark them reviewed.
- Welcome messages for new members and a heuristic warning when a newcomer first name matches an admin first name.
- Admin-only `/backup` exports settings as JSON; `/restore JSON` restores a backup for the same chat.
- Permanent bans are never automated; AI/provider failure never triggers punishment.

## Commands
- `/start`, `/help`, `/status`, `/rules`
- `/panel` (admins), `/report` (admins), `/weekly` (admins)
- `/appeal explanation` (members), `/appeals` (admins)
- `/backup` and `/restore JSON` (admins)

## Setup
1. Create a Telegram bot using BotFather.
2. Add it to a private test group and grant only necessary permissions.
3. Configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DATABASE_URL`, and AI provider variables.
4. Deploy the FastAPI service and set Telegram's webhook URL to `https://YOUR-SERVICE/telegram/webhook`, with the same webhook secret.
5. Test in a private group before real use.

## Important limitations
- The anti-raid burst counter is process-local; it is not shared across multiple service instances and resets on restart.
- Appeals can be marked reviewed, but the prototype does not yet support a full decision workflow or notifying the member of the outcome.
- The impersonation warning is only a first-name similarity heuristic. It is not identity verification and can produce false positives.
- Risk score is a basic warning-derived indicator, not a validated risk model.
- The AI's joke/hostility label is probabilistic and must not be treated as proof of intent.
- Database `create_all` creates new tables but does not migrate existing table schemas.
- The app has not yet been deployed or tested against a live Telegram group. Run the CI checks and validate permissions, privacy notices, and false-positive rates before production use.
