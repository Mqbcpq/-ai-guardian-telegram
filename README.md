# AI Guardian — Telegram Group Security Bot

Version 0.5 completes several of the previously partial controls and adds persistent moderation workflows.

## Implemented in this prototype
- AI-assisted spam, suspicious-link, scam, harassment and threat classification with NVIDIA-first provider failover.
- Context-aware classification using replied-to message text and a tone label to help distinguish joking from targeted abuse.
- Warning count and a basic 0–100 risk indicator; repeat high-confidence violations can trigger temporary mute.
- Admin-only inline settings panel with anti-raid, welcome and smart-help toggles.
- Per-user sliding-window burst guard: more than eight messages in ten seconds creates a review signal; outside simulation mode it opens a human-review case rather than automatically deleting or muting. Counters are process-local and reset on restart.
- Daily and weekly moderation reports.
- Appeals via `/appeal explanation`; admins can review open appeals using `/appeals` and mark them reviewed.
- Welcome messages for new members and a heuristic warning when a newcomer first name matches an admin first name.
- Admin-only `/backup` exports settings as JSON; `/restore JSON` restores a backup for the same chat.
- Permanent bans are never automated; AI/provider failure never triggers punishment.

## 20-feature framework (v0.5)

The 23 admin switches include the original controls and these implemented foundations:

1. Short rolling per-user context for AI classification (in-memory, bounded).
2. Persian normalization and Finglish hinting.
3. AI tone labels for possible joking or sarcasm; probabilistic only.
4. Per-user burst detection for raid-like behavior.
5. Image attachment detection with human-review case creation; no vision model is connected.
6. URL caution heuristics; no live reputation provider is connected.
7. Repeated-message fingerprint detection (in-memory).
8. Per-user burst anomaly signal.
9. New-member display-name collision warning; not identity verification.
10. Human-approved quarantine workflow with dismiss or temporary-restrict actions.
11. Inline admin feature panel.
12. Persistent reviewer/moderator roles; only Telegram admins can grant or revoke roles and edit global settings.
13. Appeal intake and reviewer marking.
14. Daily/weekly event reports.
15. Persistent custom phrase rules with add/list/remove commands; matches go to review, not automatic deletion.
16. Per-chat settings and data separation for multiple groups.
17. Welcome toggle and basic personalized greeting using display name.
18. Rules command and smart-help response.
19. Health endpoint now checks database connectivity.
20. Simulation mode remains enabled by default and prevents AI verdicts from triggering automated moderation.

### Commands added
- `/rule_add phrase`, `/rule_list`, `/rule_remove id` — admin-only custom rules.
- `/mod_grant user_id reviewer|moderator`, `/mod_revoke user_id` — admin-only role management.
- Quarantine review buttons allow an authorized reviewer to dismiss a case or approve a temporary restriction.

### Remaining external integrations
Image understanding, live URL reputation, scheduled push reports, a separate multi-group web dashboard, external health alerts and a durable shared cache (Redis) are not connected. These require additional provider/deployment configuration and are not represented as finished features.

**Safety defaults:** simulation mode is on; image and link signals are review-only; no permanent bans are automated. Similar names and AI tone labels are not proof of wrongdoing.

**Database migration:** startup now applies additive `ALTER TABLE` changes for the new `ChatSettings` switches and creates the new workflow tables without dropping existing data. Back up the database before upgrading.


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

## External integrations (v0.6 groundwork)

Optional provider adapters are now wired with conservative review-only behavior:
- VirusTotal URL lookup: set `VIRUSTOTAL_API_KEY`. A flagged URL opens the existing review path; unknown/unscanned results are not treated as safe.
- Vision inspection: set `VISION_API_KEY`, `VISION_BASE_URL` (OpenAI-compatible API base ending in /v1), and `VISION_MODEL`. Images are fetched from Telegram and classified as allow/review/harmful; uncertain/provider-failure cases go to human review. The provider must support image_url chat-completions.
- Redis: set `REDIS_URL`. Shared duplicate fingerprints use Redis when reachable; process-local bounded caches remain the fallback. Configure Redis with TLS and a private network where possible.
- Scheduled reports: enabled by default; daily and weekly UTC jobs send to chats with recorded moderation events. Set `SCHEDULED_REPORTS_ENABLED=false` to disable, `DAILY_REPORT_HOUR_UTC` (0-23), and `WEEKLY_REPORT_WEEKDAY` (0=Monday).
- Multi-group dashboard API: set a long random `DASHBOARD_TOKEN`, then call `GET /dashboard` with `X-Dashboard-Token`. It returns aggregate counts and chat IDs only, not message content.
- Outage alerts: set `MONITOR_ALERT_WEBHOOK` to a trusted HTTPS webhook endpoint; database health failures send an alert. The external monitor still needs to ping `/health` independently.

These integrations are optional and cannot be considered live until credentials are configured and a real service test succeeds. Never commit secrets. Use GitHub Actions repository secrets or the hosting provider's secret manager. For production, run one scheduler instance only (or add a distributed scheduler lock) to avoid duplicate reports. Redis currently shares duplicate fingerprints; context and burst counters still use bounded process-local memory.
