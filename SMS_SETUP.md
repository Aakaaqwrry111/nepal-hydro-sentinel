# Real SMS alerts (5-minute setup)

When an operator clicks **Approve & send** in the Dispatch queue, the backend sends the alert as a real SMS.
The text is plain ASCII and fits one 160-character SMS, for example:

```
[DEMO] SENTINEL CRITICAL: Kaligandaki A (144MW). Landslide 100% next 1-3d, Flood 66% next 1-6h. Pause works on exposed slopes and move people.
```

The message starts with `[DEMO]` in Replay and `[DRILL]` in Timeline. Live mode has no tag.

## Option A: Aakash SMS (recommended: Nepali gateway, reaches NTC and Ncell)

1. Sign up at https://aakashsms.com. New accounts get a few free credits for testing.
2. In the dashboard, generate an **auth token**.
3. In the project root: `cp .env.example .env`, then set:
   ```
   SENTINEL_SMS_PROVIDER=aakash
   AAKASH_TOKEN=your_token
   SENTINEL_SMS_TO=98XXXXXXXX
   SENTINEL_SMS_ALLOW_CUSTOM=1
   ```
4. Restart the backend: `uvicorn backend.main:app --port 8000`, then open http://localhost:8000
5. In the Agents tab the SMS bar turns green. Click **Send test** and check your phone.

## Option B: Telegram (free, instant, good backup if SMS credit runs out)

1. In Telegram, message **@BotFather**, send `/newbot`, copy the token.
2. Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
3. In `.env`: `SENTINEL_SMS_PROVIDER=telegram`, `TELEGRAM_BOT_TOKEN=...`, `TELEGRAM_CHAT_ID=...`

## Other providers

- **Sparrow SMS**: `SPARROW_TOKEN` plus `SPARROW_FROM` (your approved sender ID).
- **Twilio**: works, but trial accounts can't use the alphanumeric sender IDs Nepal requires, so delivery is best-effort. Avoid it for the pitch.

## Pitch trick

With `SENTINEL_SMS_ALLOW_CUSTOM=1`, a number field appears under the SMS bar. Type a judge's number, then click **Approve & send** on a CRITICAL alert, and their phone buzzes.

## Guard rails (built in)

- Each send goes to at most 3 numbers.
- The same alert can go out only once every 20 seconds, with a cap of 30 sends per hour.
- Only Nepali mobiles are accepted (98, 97 or 96 followed by 8 digits).
- Tokens stay on the server. They're never logged or sent to the browser.
- `.env` is in `.gitignore`, so don't commit it.
- With no provider set, sends are a dry run and the backend log shows what would have gone out.
