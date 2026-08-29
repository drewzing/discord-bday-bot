# discord-bday-bot

A self-hosted Discord bot that tracks members' birthdays (month/day only) and
posts an announcement in a configured channel each day a birthday occurs.

## Setup

1. Create a Discord application and bot at https://discord.com/developers/applications.
   - Enable the **Server Members Intent** (Bot > Privileged Gateway Intents).
   - Invite the bot with the `bot` and `applications.commands` scopes, and the
     **Send Messages** + **Mention Everyone** permissions in your target server.
2. Copy `.env.example` to `.env` and fill in `DISCORD_BOT_TOKEN` and `TZ`.
3. Run:

   ```bash
   docker compose up -d --build
   ```

The SQLite database is persisted at `./data/discord-bday-bot.db` on the host.

## First-run checklist

Once the bot is online and its slash commands have synced (may take a few minutes
the first time), an admin needs to:

1. `/setchannel` — point the bot at the channel where announcements should post.
2. `/setmessage` — optional; skip to keep the default `🎉 Happy Birthday {name}! 🎉`.
3. `/importbirthdays` — paste in the existing friend group's birthdays, one
   `<@user> MM/DD` per line, to backfill everyone at once.
4. `/testbirthday silent:true` — post a preview in the configured channel
   without pinging `@everyone`, to confirm formatting looks right.

## Running a second server

Each deployment is a single, self-contained instance: one bot token, one `.env`,
one SQLite file. There's no multi-guild support within a single running bot — to
cover a different Discord server, deploy a second instance from the same codebase
with its own bot token and its own `data/` volume (e.g. a second `docker compose`
project directory, or a second service block with a different `env_file` and
volume path). The two instances never share data.

## Commands

| Command | Who | Description |
|---|---|---|
| `/setbirthday month day [user]` | anyone (self); Manage Server (for `user`) | Set your birthday, or another member's |
| `/removebirthday [user]` | anyone (self); Manage Server (for `user`) | Remove your birthday, or another member's |
| `/mybirthday` | anyone | View your stored birthday (ephemeral) |
| `/listbirthdays` | anyone | List all birthdays, soonest first (ephemeral) |
| `/setchannel channel` | Manage Server | Set the announcement channel |
| `/setmessage template` | Manage Server | Set the message template (must include `{name}`) |
| `/setannouncetime hour [minute]` | Manage Server | Set the local time (in the bot's configured `TZ`) the daily check runs; overrides `ANNOUNCE_HOUR`/`ANNOUNCE_MINUTE` until changed again |
| `/testbirthday [silent]` | Manage Server | Preview today's announcement on demand |
| `/importbirthdays entries` | Manage Server | Bulk-import `<@user> MM/DD` lines |

## Development

```bash
pip install -r requirements.txt
pytest -v
```
