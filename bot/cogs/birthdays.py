import logging
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

from bot import db, dates

logger = logging.getLogger("discord_bday_bot")

_IMPORT_LINE_RE = re.compile(r"^<@!?(\d+)>\s+(\d{1,2})/(\d{1,2})$")


def parse_import_line(line: str) -> tuple[int, int, int] | None:
    match = _IMPORT_LINE_RE.match(line.strip())
    if not match:
        return None
    user_id, month, day = match.groups()
    return int(user_id), int(month), int(day)


class BirthdaysCog(commands.Cog):
    def __init__(self, bot, db_path: str):
        self.bot = bot
        self.db_path = db_path

    def _get_conn(self):
        return db.get_connection(self.db_path)

    @app_commands.command(
        name="setbirthday",
        description="Set your birthday (admins can set another member's with the user option)",
    )
    @app_commands.describe(
        month="Birth month (1-12)",
        day="Birth day (1-31)",
        user="Member to set (requires Manage Server permission)",
    )
    async def setbirthday(
        self,
        interaction: discord.Interaction,
        month: int,
        day: int,
        user: discord.Member | None = None,
    ):
        target = user or interaction.user

        if user is not None and user.id != interaction.user.id:
            if not interaction.user.guild_permissions.manage_guild:
                await interaction.response.send_message(
                    "You need the Manage Server permission to set another member's birthday.",
                    ephemeral=True,
                )
                return

        if not dates.is_valid_month_day(month, day):
            await interaction.response.send_message(
                f"That's an invalid date: {month}/{day}. Use month 1-12 and a real day.",
                ephemeral=True,
            )
            return

        conn = self._get_conn()
        db.upsert_birthday(conn, target.id, month, day)
        logger.info("setbirthday: %s set %s's birthday to %s/%s", interaction.user.id, target.id, month, day)

        await interaction.response.send_message(
            f"Birthday for {target.mention} set to {month}/{day}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="removebirthday",
        description="Remove your birthday (admins can remove another member's with the user option)",
    )
    @app_commands.describe(user="Member to remove (requires Manage Server permission)")
    async def removebirthday(
        self,
        interaction: discord.Interaction,
        user: discord.Member | None = None,
    ):
        target = user or interaction.user

        if user is not None and user.id != interaction.user.id:
            if not interaction.user.guild_permissions.manage_guild:
                await interaction.response.send_message(
                    "You need the Manage Server permission to remove another member's birthday.",
                    ephemeral=True,
                )
                return

        conn = self._get_conn()
        deleted = db.delete_birthday(conn, target.id)

        if deleted:
            logger.info("removebirthday: %s removed %s's birthday", interaction.user.id, target.id)
            await interaction.response.send_message(
                f"Removed the birthday for {target.mention}.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                f"{target.mention} has no birthday on file.", ephemeral=True
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        conn = self._get_conn()
        deleted = db.delete_birthday(conn, member.id)
        if deleted:
            logger.info("on_member_remove: cleaned up birthday for departed member %s", member.id)

    @app_commands.command(name="mybirthday", description="View your currently stored birthday")
    async def mybirthday(self, interaction: discord.Interaction):
        conn = self._get_conn()
        birthday = db.get_birthday(conn, interaction.user.id)

        if birthday is None:
            await interaction.response.send_message(
                "You have no birthday on file. Set one with /setbirthday.", ephemeral=True
            )
            return

        month, day = birthday
        await interaction.response.send_message(
            f"Your birthday is set to {month}/{day}.", ephemeral=True
        )

    @app_commands.command(name="listbirthdays", description="List all stored birthdays, soonest first")
    async def listbirthdays(self, interaction: discord.Interaction):
        conn = self._get_conn()
        birthdays = db.list_birthdays(conn)

        if not birthdays:
            await interaction.response.send_message("No birthdays are on file yet.", ephemeral=True)
            return

        today = datetime.now(ZoneInfo("UTC")).date()
        ordered = dates.sort_by_upcoming(birthdays, today)
        lines = [f"<@{user_id}> — {month}/{day}" for user_id, month, day in ordered]

        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(
        name="importbirthdays",
        description="Bulk-add/update birthdays, one '<@user> MM/DD' entry per line",
    )
    @app_commands.describe(entries="One entry per line: <@user> MM/DD")
    @app_commands.default_permissions(manage_guild=True)
    async def importbirthdays(self, interaction: discord.Interaction, entries: str):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "You need the Manage Server permission to import birthdays.",
                ephemeral=True,
            )
            return

        conn = self._get_conn()
        succeeded = 0
        skipped: list[str] = []

        for raw_line in entries.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            parsed = parse_import_line(line)
            if parsed is None:
                skipped.append(f"`{line}` — could not parse (expected `<@user> MM/DD`)")
                continue
            user_id, month, day = parsed
            if not dates.is_valid_month_day(month, day):
                skipped.append(f"`{line}` — invalid date")
                continue
            db.upsert_birthday(conn, user_id, month, day)
            succeeded += 1

        logger.info(
            "importbirthdays: %s imported %s entries (%s skipped)",
            interaction.user.id, succeeded, len(skipped),
        )

        summary = f"Import complete: {succeeded} succeeded, {len(skipped)} skipped."
        if skipped:
            summary += "\n" + "\n".join(skipped)

        await interaction.response.send_message(summary, ephemeral=True)
