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

## Commands

| Command | Who | Description |
|---|---|---|
| `/setbirthday month day [user]` | anyone (self); Manage Server (for `user`) | Set your birthday, or another member's |
| `/removebirthday [user]` | anyone (self); Manage Server (for `user`) | Remove your birthday, or another member's |
| `/mybirthday` | anyone | View your stored birthday (ephemeral) |
| `/listbirthdays` | anyone | List all birthdays, soonest first (ephemeral) |
| `/setchannel channel` | Manage Server | Set the announcement channel |
| `/setmessage template` | Manage Server | Set the message template (must include `{name}`) |
| `/testbirthday [silent]` | Manage Server | Preview today's announcement on demand |
| `/importbirthdays entries` | Manage Server | Bulk-import `<@user> MM/DD` lines |

## Development

```bash
pip install -r requirements.txt
pytest -v
```
