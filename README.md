# discord-bday-bot

A self-hosted Discord bot that tracks members' birthdays (month/day only) and
posts an announcement in a configured channel each day a birthday occurs.

## Setup

1. Create a Discord application and bot at https://discord.com/developers/applications.
   - Enable the **Server Members Intent** (Bot > Privileged Gateway Intents).
   - Invite the bot with the `bot` and `applications.commands` scopes, and the
     **View Channel**, **Send Messages** and **Mention Everyone** permissions in
     your target server.
   - If the announcement channel is read-only or private, also allow the bot (or
     its role) in that channel's own permission settings.
2. Copy `.env.example` to `.env` and fill in `DISCORD_BOT_TOKEN` and `TZ`.
3. Run:

   ```bash
   docker compose up -d --build
   ```

The SQLite database is persisted at `./data/discord-bday-bot.db` on the host.

## First-run checklist

Once the bot is online and its slash commands have synced (may take a few minutes
the first time), an admin needs to:

1. `/birthday-admin config channel` — point the bot at the channel where announcements should post.
2. `/birthday-admin config message` — optional; skip to keep the default `🎉 Happy Birthday {name}! 🎉`.
3. `/birthday-admin import` — paste in the existing friend group's birthdays to
   backfill everyone at once, one `<@123456789012345678> 08/25` per line. The
   number is the person's Discord user ID: turn on Developer Mode (User Settings
   > Advanced), then right-click them and choose Copy User ID. Entries may also
   be separated by spaces, in case your Discord client removes line breaks.
4. `/birthday-admin test` to check the channel, time and message. If someone has
   a birthday today, it also posts the announcement publicly in the configured
   channel and mentions that person; add `ping_everyone:true` to ping `@everyone`
   too. On other days nothing is posted and you see a sample.

## If an announcement does not appear

Check the logs with `docker compose logs`. When a post fails, the bot logs
"Birthday check failed" with the reason and keeps retrying, about every 15
minutes. Once the cause is fixed (usually a missing channel permission) the
announcement goes out without a restart. If the day has already ended, the
birthday appears in a belated message instead.

## Running a second server

Each deployment is a single, self-contained instance: one bot token, one `.env`,
one SQLite file. There's no multi-guild support within a single running bot — to
cover a different Discord server, deploy a second instance from the same codebase
with its own bot token and its own `data/` volume (e.g. a second `docker compose`
project directory, or a second service block with a different `env_file` and
volume path). The two instances never share data.

## Commands

Everything lives under two top-level commands — `/birthday` for everyone, `/birthday-admin`
(hidden from non-admins in Discord's UI) for server configuration:

| Command | Who | Description |
|---|---|---|
| `/birthday set month day [user]` | anyone (self); Manage Server (for `user`) | Set your birthday, or another member's |
| `/birthday remove [user]` | anyone (self); Manage Server (for `user`) | Remove your birthday, or someone else's, even if they have left |
| `/birthday me` | anyone | View your stored birthday (ephemeral) |
| `/birthday list` | anyone | List all birthdays, soonest first (ephemeral) |
| `/birthday-admin config channel channel` | Manage Server | Set the announcement channel |
| `/birthday-admin config message template` | Manage Server | Set the message template (must include `{name}`) |
| `/birthday-admin config time hour [minute]` | Manage Server | Set the local time (in the bot's configured `TZ`) the daily check runs; overrides `ANNOUNCE_HOUR`/`ANNOUNCE_MINUTE` until changed again |
| `/birthday-admin import entries` | Manage Server | Bulk-import lines like `<@123456789012345678> 08/25` |
| `/birthday-admin test [ping_everyone]` | Manage Server | Check the settings; on a birthday, post the announcement in the channel |

Leaving the server deletes your birthday, even if the bot was offline at the
time. Someone who rejoins has to set it again.

## Development

```bash
pip install -r requirements.txt
pytest -v
```
