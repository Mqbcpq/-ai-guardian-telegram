# AI Guardian — Telegram Group Security Bot

Version 0.2 adds a first pass at in-chat administration and community safety workflows.

## Current implementation
- AI-assisted spam, suspicious-link, scam, harassment and threat classification with provider failover.
- Context-aware classification using replied-to message text; model output includes a tone label to reduce joke/banter false positives.
- Warning count and a simple 0–100 risk indicator; repeat high-confidence violations can trigger temporary mute.
- Admin-only inline settings panel: anti-raid, welcome messages and smart help toggles.
- Daily and weekly moderation reports.
- User appeals via `/appeal explanation` (stored for follow-up review).
- Welcome messages for new members and a warning when a newcomer display name matches an admin's first name.
- Admin-only `/backup` exports current chat settings as JSON.
- Permanent bans are never automated; AI/provider failure never triggers punishment.

## Commands
- `/start`, `/help`, `/status`, `/rules`
- `/panel` (admins), `/report` (admins), `/weekly` (admins), `/backup` (admins)
- `/appeal explanation` (members)

## Setup
1. Create a Telegram bot using BotFather.
2. Add it to a private test group and grant only necessary permissions.
3. Configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DATABASE_URL`, and AI provider variables.
4. Deploy the FastAPI service and set Telegram's webhook URL to `https://YOUR-SERVICE/telegram/webhook`, with the same webhook secret.
5. Test in a private group before real use.

## Important limitations
- The anti-raid toggle is a configuration flag in this first iteration; a complete time-window burst detector and automated slow-mode policy remain future work.
- Appeals are stored but do not yet have a dedicated admin review queue or resolution buttons.
- Backup currently exports settings as JSON in chat; import/restore is not implemented yet.
- Impersonation detection is a heuristic based on matching a newcomer first name to an admin first name. It is not identity verification and can produce false positives.
- Risk score is a basic warning-derived indicator, not a validated risk model.
- Database `create_all` creates new tables but does not migrate existing table schemas.
- This is not production-audited. Run tests and validate permissions, privacy notices, and false-positive rates before deployment.
