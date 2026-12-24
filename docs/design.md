# Design

How the bot behaves, and why. Setup and commands are in the [README](../README.md).

## Scope

One bot serves one Discord server. There is one birthday list, one announcement
channel and one message. A second server gets its own copy of the bot, so the
code never has to keep two servers' data apart.

Only a Discord user ID, month and day are stored. There is no birth year, so the
bot never knows or shows anyone's age.

## Storage

Birthdays and settings live in one SQLite file on a Docker volume. The data is
small and only one process writes to it, so a database server would add work and
no benefit.

## Daily check

The bot wakes every minute and compares the current date with the last date it
finished checking, which is saved in the database.

- **One post a day.** Everyone with a birthday shares one message. Once it is
  posted, the date is saved and the check does not run again that day.
- **Failures are retried.** The date is saved only after the post succeeds. The
  bot retries every minute at first, then about every 15 minutes.
- **No duplicates.** Each post carries an ID made from the date. If Discord
  accepted a post but the reply was lost, Discord drops a quick retry. If the
  post went out but the date could not be saved, the bot retries the save and
  not the post.
- **Missed days are caught up.** If the bot was offline, or could not post all
  day, the missed birthdays go into one belated message.
  A restored backup looks the same as time offline, so the restore steps in the
  README mark the days since the backup as done.
- **No channel means no post.** Birthdays that fall before an admin has chosen a
  channel are skipped and not posted later.
- **February 29** birthdays are announced on February 28 in other years.

The time zone is set when the bot is deployed. Admins can change the time of day
but not the zone.

## People who leave

Discord tells the bot when someone leaves, and their birthday is deleted. The bot
also looks everyone up at startup and once a day, to catch people who left while
it was offline.

Deleting cannot be undone, so nothing is ever deleted while the bot is in more
than one server. The startup and daily lookup is stricter still:

- Only Discord's "unknown member" and "unknown user" answers count as proof that
  someone left. Any other error keeps the birthday.
- Nothing is deleted if no announcement channel is set or it cannot be found.
- If two or more people are stored and none can be confirmed as a member,
  nothing is deleted, because the bot may be looking at the wrong server.

## Permissions

Admin commands are a separate group because Discord can hide a whole command
group from non-admins, but not one command inside it. The bot also checks for
Manage Server itself, because a server's own settings can override what Discord
hides.

The bot needs the Server Members intent to notice when people leave. It does not
read messages, so it does not ask for the Message Content intent. It only
connects out to Discord and needs no open ports.

## Usage data

The bot sends no usage data. Its author sees only what GitHub counts, such as how
often the Docker image has been downloaded.
