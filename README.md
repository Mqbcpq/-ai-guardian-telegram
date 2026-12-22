# AI Guardian — Telegram Group Security Bot

Version 0.4 adds a configurable 20-feature safety framework on top of the v0.3 moderation prototype.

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

## 20-feature framework (v0.4)

The admin panel now exposes switches for these capabilities:

1. Short rolling conversation context for classification (process-local).
2. Persian text normalization and a Finglish hint detector (not a full translator).
3. AI tone labels for possible sarcasm/joking; these remain uncertain signals.
4. Message-burst detection for possible raid waves (process-local heuristic).
5. Image attachment detection and review notice; **automatic image understanding is not connected yet**.
6. URL caution heuristics for shortened links, unusual subdomains and selected TLDs; **no live reputation database is connected**.
7. Repeated-message fingerprint detection within a chat (process-local).
8. Per-user burst behavior signal (process-local).
9. Admin-name collision warning for new members; this is not identity verification.
10. Review/quarantine feature switch and risk signal foundation; no isolated quarantine chat is configured yet.
11. Expanded inline admin controls for feature switches.
12. Feature switch foundation for delegated moderator roles; granular role policy is not yet enforced.
13. Appeal records with admin review; full ticket lifecycle and private admin delivery are still pending.
14. Event-count reporting for recent moderation activity.
15. Custom-rule matching helper; rule storage and admin editor are still pending.
16. Per-chat settings foundation for multiple groups; there is no separate web dashboard.
17. Personalized welcome toggle; current welcome text is a basic template.
18. Smart-help toggle and group rules command.
19. Health endpoint for external uptime checks; no alerting/monitoring integration yet.
20. Simulation mode, enabled by default, records proposed actions without deleting or muting based on AI verdicts.

**Safety defaults:** simulation mode is on; image moderation is review-only; URL checks are caution heuristics, not proof; AI classification is probabilistic. Do not treat name similarity, sarcasm labels, or a link warning as proof of misconduct.

**Deployment note:** adding new ChatSettings columns requires a database migration for an existing database. create_all does not add columns to an existing table. This project is not yet deployed or validated in a live group.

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
