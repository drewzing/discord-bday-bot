import asyncio
import contextlib
import logging
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from bot import announce, dates, db, members
from bot.replies import send_lines
from bot.scheduler import (
    ChannelNotFoundError,
    DiscordPoster,
    build_todays_message,
    effective_time,
)

logger = logging.getLogger("discord_bday_bot")

# Failures to reach Discord at all, as opposed to Discord saying no.
_NETWORK_ERRORS = (OSError, asyncio.TimeoutError, aiohttp.ClientError)

_IMPORT_LINE_RE = re.compile(r"^<@!?(\d+)>\s+(\d{1,2})/(\d{1,2})$")
_BEFORE_MENTION_RE = re.compile(r"(?=<@!?\d+>)")
_IMPORT_EXAMPLE = "<@123456789012345678> 08/25"
_USER_ID_HINT = (
    "The number is the person's Discord user ID: turn on Developer Mode "
    "(User Settings > Advanced), then right-click them and choose Copy User ID."
)


def parse_import_line(line: str) -> tuple[int, int, int] | None:
    match = _IMPORT_LINE_RE.match(line.strip())
    if not match:
        return None
    user_id, month, day = match.groups()
    return int(user_id), int(month), int(day)


def split_import_entries(text: str) -> list[str]:
    """Split on line breaks and before each mention, so lost line breaks do not matter."""
    return [
        piece.strip()
        for line in text.splitlines()
        for piece in _BEFORE_MENTION_RE.split(line)
        if piece.strip()
    ]


_POSTING_PERMISSIONS = {
    "view_channel": "View Channel",
    "send_messages": "Send Messages",
    "mention_everyone": "Mention Everyone",
}


def channel_problem(channel) -> str | None:
    """What stops the bot from announcing properly in `channel`, or None."""
    permissions = channel.permissions_for(channel.guild.me)
    missing = [name for flag, name in _POSTING_PERMISSIONS.items() if not getattr(permissions, flag)]
    if not missing:
        return None
    if missing == ["Mention Everyone"]:
        return (
            "The bot can post there, but @everyone will not notify anyone until it is "
            "allowed: Mention Everyone."
        )
    return (
        "The bot cannot post there yet. In the channel's permission settings, "
        f"allow it: {', '.join(missing)}."
    )


class AdminCog(commands.Cog):
    admin_group = app_commands.guild_only(
        app_commands.Group(
            name="birthday-admin",
            description="Admin-only birthday bot configuration",
            default_permissions=discord.Permissions(manage_guild=True),
        )
    )
    config_group = app_commands.Group(
        name="config",
        description="Configure the announcement channel, message, and time",
        parent=admin_group,
    )

    def __init__(
        self,
        bot,
        db_path: str,
        timezone: str = "UTC",
        announce_hour: int = 9,
        announce_minute: int = 0,
    ):
        self.bot = bot
        self.db_path = db_path
        self.timezone = timezone
        self.announce_hour = announce_hour
        self.announce_minute = announce_minute

    def _get_conn(self):
        return contextlib.closing(db.get_connection(self.db_path))

    def _require_manage_guild(self, interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.manage_guild

    @config_group.command(name="channel", description="Set the birthday announcement channel")
    @app_commands.describe(channel="Channel to post birthday announcements in")
    async def config_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to set the announcement channel.",
                ephemeral=True,
            )
            return

        with self._get_conn() as conn:
            db.set_config_value(conn, "announcement_channel_id", str(channel.id))
        logger.info("config channel: %s set announcement channel to %s", interaction.user.id, channel.id)

        reply = f"Announcement channel set to {channel.mention}."
        problem = channel_problem(channel)
        if problem:
            reply += f"\n{problem}"
        await interaction.response.send_message(reply, ephemeral=True)

    @config_group.command(name="message", description="Set the birthday announcement message template")
    @app_commands.describe(template="Message template; must include {name}")
    async def config_message(
        self, interaction: discord.Interaction, template: app_commands.Range[str, 1, 1500]
    ):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to set the message template.",
                ephemeral=True,
            )
            return

        if not announce.template_is_valid(template):
            await interaction.response.send_message(
                "That template must include a {name} placeholder.", ephemeral=True
            )
            return

        # The longest announcement for one person: Discord IDs have at most 20 digits.
        length = len("@everyone " + announce.render_announcement(template, [10**19]))
        if length > announce.MESSAGE_LIMIT:
            await interaction.response.send_message(
                "That template is too long to post: with @everyone and a name filled in it "
                f"would be {length} characters, and the limit is {announce.MESSAGE_LIMIT}. "
                "Shorten it or use {name} fewer times.",
                ephemeral=True,
            )
            return

        with self._get_conn() as conn:
            db.set_config_value(conn, "message_template", template)
        logger.info("config message: %s updated the message template", interaction.user.id)

        await interaction.response.send_message(
            f"Message template updated to: {template}", ephemeral=True
        )

    @config_group.command(name="time", description="Set the local time the daily birthday check runs")
    @app_commands.describe(
        hour="Hour (0-23) in the bot's configured timezone",
        minute="Minute (0-59), defaults to 0",
    )
    async def config_time(
        self,
        interaction: discord.Interaction,
        hour: app_commands.Range[int, 0, 23],
        minute: app_commands.Range[int, 0, 59] = 0,
    ):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to set the announcement time.",
                ephemeral=True,
            )
            return

        with self._get_conn() as conn:
            db.set_config_value(conn, "announce_hour", str(hour))
            db.set_config_value(conn, "announce_minute", str(minute))
            last_checked = db.get_last_checked_date(conn)
        logger.info(
            "config time: %s set the announcement time to %02d:%02d %s",
            interaction.user.id, hour, minute, self.timezone,
        )

        reply = f"Announcement time set to {hour:02d}:{minute:02d} in {self.timezone}."
        if last_checked is not None and last_checked >= dates.today_in(self.timezone):
            reply += " Today's check has already run, so this takes effect tomorrow."
        await interaction.response.send_message(reply, ephemeral=True)

    @admin_group.command(
        name="import",
        description=f"Bulk-add/update birthdays, one '{_IMPORT_EXAMPLE}' entry per line",
    )
    @app_commands.describe(entries=f"One entry per line: {_IMPORT_EXAMPLE}")
    async def admin_import(self, interaction: discord.Interaction, entries: str):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to import birthdays.",
                ephemeral=True,
            )
            return

        # Looking people up can take longer than Discord waits for a first reply.
        await interaction.response.defer(ephemeral=True)

        accepted: list[tuple[int, int, int]] = []
        skipped: list[str] = []
        unparsed = False

        for line in split_import_entries(entries):
            parsed = parse_import_line(line)
            if parsed is None:
                skipped.append(f"`{line}` — could not parse (expected `{_IMPORT_EXAMPLE}`)")
                unparsed = True
                continue
            user_id, month, day = parsed
            if not dates.is_valid_month_day(month, day):
                skipped.append(f"`{line}` — invalid date")
                continue
            try:
                if not await members.is_member(interaction.guild, user_id):
                    skipped.append(f"`{line}`: not a member of this server")
                    continue
            except (discord.HTTPException, *_NETWORK_ERRORS) as error:
                logger.warning("admin import: could not look up %s: %s", user_id, error)
                skipped.append(f"`{line}`: could not check membership, try again")
                continue
            accepted.append(parsed)

        with self._get_conn() as conn:
            for user_id, month, day in accepted:
                db.upsert_birthday(conn, user_id, month, day)
        succeeded = len(accepted)

        logger.info(
            "admin import: %s imported %s entries (%s skipped)",
            interaction.user.id, succeeded, len(skipped),
        )

        summary = f"Import complete: {succeeded} succeeded, {len(skipped)} skipped."
        hint = [_USER_ID_HINT] if unparsed else []
        await send_lines(interaction, [summary, *skipped, *hint])

    @admin_group.command(
        name="test",
        description="Post today's announcement in the set channel, or show a sample and the settings",
    )
    @app_commands.describe(ping_everyone="Ping @everyone with the test post (default: false)")
    async def admin_test(self, interaction: discord.Interaction, ping_everyone: bool = False):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to run /birthday-admin test.",
                ephemeral=True,
            )
            return

        with self._get_conn() as conn:
            message = build_todays_message(conn, dates.today_in(self.timezone))
            channel_id_raw = db.get_config_value(conn, "announcement_channel_id")
            template = db.get_config_value(conn, "message_template") or announce.DEFAULT_TEMPLATE
            hour, minute = effective_time(conn, self.announce_hour, self.announce_minute)

        channel_id = int(channel_id_raw) if channel_id_raw is not None else None
        problem = None
        if channel_id is not None:
            channel = self.bot.get_channel(channel_id)
            problem = channel_problem(channel) if channel else "The bot cannot find this channel."

        if message is None:
            sample = announce.render_announcement(template, [interaction.user.id])
            lines = [
                "No birthdays today, so nothing was posted.",
                f"Sample: @everyone {sample}",
            ]
        elif channel_id is None:
            lines = ["No announcement channel is set. Use /birthday-admin config channel first."]
        else:
            # Posting can take longer than Discord waits for a first reply.
            await interaction.response.defer(ephemeral=True)
            content = f"@everyone {message}" if ping_everyone else message
            try:
                # No nonce: a shared one would make Discord drop the real announcement.
                # The template may itself say @everyone, so the flag decides what pings.
                mentions = discord.AllowedMentions(
                    everyone=ping_everyone, roles=ping_everyone, users=True
                )
                await DiscordPoster(self.bot).send(channel_id, content, allowed_mentions=mentions)
            except (discord.HTTPException, ChannelNotFoundError) as error:
                logger.warning("admin test: could not post in %s: %s", channel_id, error)
                lines = [f"Could not post in <#{channel_id}>: {error}"]
            except _NETWORK_ERRORS as error:
                # The connection broke, so the post may have gone out anyway.
                detail = str(error) or type(error).__name__
                logger.warning("admin test: could not confirm the post in %s: %s", channel_id, detail)
                lines = [f"Could not confirm the post in <#{channel_id}>: {detail}"]
            else:
                logger.info("admin test: %s posted a test in %s", interaction.user.id, channel_id)
                lines = [f"Posted in <#{channel_id}>."]

        lines += [
            f"Channel: <#{channel_id}>" if channel_id is not None else "Channel: not set",
            f"Time: {hour:02d}:{minute:02d} {self.timezone}",
            f"Message: {template}",
        ]
        if problem:
            lines.append(problem)

        await send_lines(interaction, lines, allowed_mentions=discord.AllowedMentions.none())
