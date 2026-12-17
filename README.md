# Report Intake & Review Bot

Single-bot Telegram report intake, ticket tracking, MongoDB storage, and log-channel review bot.

## Deploy to Heroku

[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/Simple-Boy-1k/report-queue-bot)

## Config Vars

- `BOT_TOKEN` — Telegram bot token from `@BotFather`
- `OWNER_ID` — Numeric Telegram user ID of the bot owner
- `LOG_CHANNEL_ID` — Private log channel ID (`-100...`, make the bot an admin)
- `MONGO_URI` — MongoDB Atlas connection string
- `DB_NAME` — MongoDB database name (default: `report_queue_bot`)
