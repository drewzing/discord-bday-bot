# discord-bday-bot

[![Tests](https://github.com/drewzing/discord-bday-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/drewzing/discord-bday-bot/actions/workflows/tests.yml)

A self-hosted Discord bot that tracks members' birthdays (month/day only) and
posts an announcement in a configured channel each day a birthday occurs.
The announcement on the day pings `@everyone` in its designated channel.

Default message:
> @everyone 🎉 Happy Birthday @Alice and @Bob! 🎉

- Members can set their own birthday. Admins can import a whole group at once,
  or set birthdays for particular users.
- A failed post is retried, and birthdays missed while the bot was offline go
  into one belated message.
- People who leave the server are removed automatically, and would need to
  re-setup their details if they rejoin.
- Runs as one Docker container with a SQLite file. No open ports are needed.

Built with Python 3.12 and [discord.py](https://github.com/Rapptz/discord.py).
[docs/design.md](docs/design.md) explains how it works and why.

## Commands
Everything lives under two top-level commands: `/birthday` for everyone, and `/birthday-admin`
(hidden from non-admins in Discord's UI) for server configuration.
Commands work only in the server, not in DMs.

| Command | Who | Description |
|---|---|---|
| `/birthday set month day [user]` | anyone (self); Manage Server (for `user`) | Set your birthday, or another member's |
| `/birthday remove [user]` | anyone (self); Manage Server (for `user`) | Remove your birthday, or someone else's, even if they have left |
| `/birthday me` | anyone | View your stored birthday (private reply) |
| `/birthday list` | anyone | List all birthdays, soonest first (private reply) |
| `/birthday-admin config channel channel` | Manage Server | Set the announcement channel |
| `/birthday-admin config message template` | Manage Server | Set the message template (must include `{name}`) |
| `/birthday-admin config time hour [minute]` | Manage Server | Set the daily announcement time in `TZ`; overrides `ANNOUNCE_HOUR`/`ANNOUNCE_MINUTE` |
| `/birthday-admin import entries` | Manage Server | Bulk-import lines like `<@123456789012345678> 08/25` |
| `/birthday-admin test [ping_everyone]` | Manage Server | Check the settings; on a birthday, post the announcement in the channel |

Admin commands need the **Manage Server** permission. Allowing a role to use
them in Discord's Integrations settings does not replace it.

Leaving the server normally deletes your birthday, even if the bot was offline at
the time. When the bot cannot be sure someone left,
[it keeps the birthday](docs/design.md#people-who-leave). Someone who rejoins has
to set it again.

## Setup
You need a computer that stays on, with
[Docker](https://docs.docker.com/get-started/get-docker/) (including Docker
Compose). 64-bit Intel, AMD and ARM all work, so a Raspberry Pi needs a 64-bit
system. On Windows, run the commands in this README in Git Bash or WSL.

1. Create a Discord application and bot at https://discord.com/developers/applications.
   - Enable the **Server Members Intent** (Bot > Privileged Gateway Intents).
   - Invite the bot with the `bot` and `applications.commands` scopes, and the
     **View Channel**, **Send Messages** and **Mention Everyone** permissions in
     your target server.
   - If the announcement channel is read-only or private, also allow the bot (or
     its role) in that channel's own permission settings.
   - Turn off **Public Bot** on the Bot page. If Discord refuses, first set the
     install link on the Installation page to **None**. A bot added to a second
     server would show and change the first server's birthdays there, and
     automatic removal of people who left stops working.
2. Make a folder and download the two files the bot needs:

   ```bash
   mkdir discord-bday-bot
   cd discord-bday-bot
   curl -fsSLO https://raw.githubusercontent.com/drewzing/discord-bday-bot/master/docker-compose.yml
   curl -fsSL -o .env https://raw.githubusercontent.com/drewzing/discord-bday-bot/master/.env.example
   ```

3. Open `.env` and fill in two values: `DISCORD_BOT_TOKEN`
   (choose **Reset Token** on the Bot page to get it) and `TZ`. For
   `TZ`, use a name such as `America/New_York` from the
   [list of time zones](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones),
   not an abbreviation such as `EST`, which ignores daylight time.
4. Start the bot:

   ```bash
   docker compose up -d
   ```

The SQLite database is persisted at `./data/discord-bday-bot.db` on the host.

## Check that it started
Run `docker compose logs` and look for
`Ready: connected to Discord, birthday checks are running`. If it is missing,
look for one of these errors:

| Error in the logs | Cause |
|---|---|
| `LoginFailure` | `DISCORD_BOT_TOKEN` is wrong |
| `PrivilegedIntentsRequired` | The Server Members Intent is off |
| `ZoneInfoNotFoundError` | `TZ` is not a valid time zone name |

After fixing the cause, run `docker compose up -d`.

## First-run checklist
Once the bot is online and its slash commands have synced (may take a few minutes
the first time), an admin needs to:

1. `/birthday-admin config channel`: point the bot at the channel where announcements should post.
2. `/birthday-admin config message`: optional; skip to keep the default `🎉 Happy Birthday {name}! 🎉`.
3. `/birthday-admin import`: paste in the existing friend group's birthdays to
   backfill everyone at once, one `<@123456789012345678> 08/25` per line. The
   number is the person's Discord user ID: turn on Developer Mode
   (User Settings > Advanced), then right-click them and choose Copy User ID.
   Entries may also be separated by spaces, in case your Discord client removes
   line breaks.
4. `/birthday-admin test` to check the channel, time and message. If someone has
   a birthday today, it also posts the announcement publicly in the configured
   channel and mentions that person; add `ping_everyone:true` to ping `@everyone`
   too. On other days nothing is posted and you see a sample.

Announcements post at 9:00 in your `TZ` unless you change the time.

To show the bot under another name in your server, right-click it in the member
list and choose **Change Nickname**. This needs the Manage Nicknames permission.
The command names stay the same.

## If an announcement does not appear
Check the logs with `docker compose logs`. When a post fails, the bot logs
"Birthday check failed" with the reason and keeps retrying, about every 15
minutes. Once the cause is fixed (usually a missing channel permission) the
announcement goes out without a restart. If the day has already ended, the
birthday appears in a belated message instead.

If no announcement channel is set, that day's birthdays are skipped and not
posted later.

## Back up and update
Everything the bot stores is in the `data` folder. To back it up, stop the bot
while you copy the folder:

```bash
docker compose stop
cp -r data "data-backup-$(date +%F-%H%M%S)"
docker compose start
```

To update, make a backup first, then run:

```bash
docker compose pull
docker compose up -d
```

Your `.env` and `data` are not changed by an update.

To go back to an earlier version, pick one from the
[list of versions](https://github.com/drewzing/discord-bday-bot/pkgs/container/discord-bday-bot/versions)
and set it in `.env`, for example `BOT_VERSION=1.0.0`. Then run
`docker compose up -d`. The bot stays on that version until you remove the line
and update again.

To restore a backup, use its folder name in the third line. The current data is
kept in a `data-old` folder. The fourth line stops the bot from announcing
birthdays again that have passed since the backup.

```bash
docker compose stop
mv data "data-old-$(date +%F-%H%M%S)"
cp -r data-backup-DATE data
docker compose run --rm discord-bday-bot python -m bot.skip_missed
docker compose up -d
```

On a new computer, do the setup first but do not start the bot. Copy the backup
folder there and skip the first two lines.

Any birthday the bot missed since the backup is skipped too. If you restore after
the day's announcement time, that day's announcement is also skipped.

## Security and privacy

- **Keep it updated.** The image includes system software that needs security
  fixes. Follow the [update steps](#back-up-and-update) to get the newest
  published image. To pick up system fixes without waiting for a new version,
  [build the image yourself](#development).
- **What is stored.** Discord user IDs, birthdays without a year, and the bot's
  settings, unencrypted in `data`. The logs also contain user IDs and birthdays.
  Everyone in the server can see the birthday list.
- **Where it goes.** The bot connects only to Discord and sends no usage data.
- **Protect `.env`.** Anyone with the bot token can control the bot. If it leaks,
  choose **Reset Token** on Discord's Bot page and put the new token in `.env`.
- **Found a security problem?** Report it privately with
  [Report a vulnerability](https://github.com/drewzing/discord-bday-bot/security/advisories/new).

## Running a second server
Each bot serves one server. For another, create a second Discord application,
and repeat the setup with that bot's token in a folder with a different name
(Docker Compose names the project after its folder). The two share no data.

## Development
```bash
git clone https://github.com/drewzing/discord-bday-bot.git
cd discord-bday-bot
pip install -r requirements.txt
pytest -v
```

To run your own build in Docker, copy `.env.example` to `.env` and fill it in,
leaving `BOT_VERSION` out. Build the image under the published name, then start it
with `docker compose up -d`. `--pull` fetches the newest system software:

```bash
docker build --pull -t ghcr.io/drewzing/discord-bday-bot:latest .
```

Pushing a tag such as `v1.0.0` runs the tests and publishes that version.

`requirements.txt` pins every library to an exact version. To update them, use
[uv](https://docs.astral.sh/uv/) and run the tests again:

```bash
uv pip compile --upgrade --universal --python-version 3.12 requirements.in -o requirements.txt
```

## License
[MIT](LICENSE)
