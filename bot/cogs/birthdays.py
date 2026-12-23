import contextlib
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot import db, dates
from bot.replies import send_lines

logger = logging.getLogger("discord_bday_bot")


class BirthdaysCog(commands.Cog):
    birthday_group = app_commands.guild_only(
        app_commands.Group(name="birthday", description="Birthday tracking commands")
    )

    def __init__(self, bot, db_path: str, timezone: str):
        self.bot = bot
        self.db_path = db_path
        self.timezone = timezone

    def _get_conn(self):
        return contextlib.closing(db.get_connection(self.db_path))

    @birthday_group.command(
        name="set",
        description="Set your birthday (admins can set another member's with the user option)",
    )
    @app_commands.describe(
        month="Birth month (1-12)",
        day="Birth day (1-31)",
        user="Member to set (requires Manage Server permission)",
    )
    async def birthday_set(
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

        today = dates.today_in(self.timezone)
        with self._get_conn() as conn:
            db.upsert_birthday(conn, target.id, month, day)
            last_checked = db.get_last_checked_date(conn)
        logger.info("birthday set: %s set %s's birthday to %s/%s", interaction.user.id, target.id, month, day)

        reply = (
            f"Birthday for {target.mention} set to {month}/{day}. "
            "Members can see it in /birthday list, and it is announced on the day."
        )
        announced_today = dates.birthdays_matching_date([(target.id, month, day)], today)
        if announced_today and last_checked is not None and last_checked >= today:
            reply += " Today's check has already run, so the first announcement will be next year."
        await interaction.response.send_message(reply, ephemeral=True)

    @birthday_group.command(
        name="remove",
        description="Remove your birthday (admins can remove another member's with the user option)",
    )
    @app_commands.describe(
        user="Who to remove, even if they have left (requires Manage Server permission)"
    )
    async def birthday_remove(
        self,
        interaction: discord.Interaction,
        user: discord.User | None = None,
    ):
        target = user or interaction.user

        if user is not None and user.id != interaction.user.id:
            if not interaction.user.guild_permissions.manage_guild:
                await interaction.response.send_message(
                    "You need the Manage Server permission to remove another member's birthday.",
                    ephemeral=True,
                )
                return

        with self._get_conn() as conn:
            deleted = db.delete_birthday(conn, target.id)

        if deleted:
            logger.info("birthday remove: %s removed %s's birthday", interaction.user.id, target.id)
            await interaction.response.send_message(
                f"Removed the birthday for {target.mention}.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                f"{target.mention} has no birthday on file.", ephemeral=True
            )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if len(self.bot.guilds) != 1:
            logger.warning(
                "on_member_remove: the bot is in %d servers, not one; keeping %s's birthday",
                len(self.bot.guilds), member.id,
            )
            return
        with self._get_conn() as conn:
            deleted = db.delete_birthday(conn, member.id)
        if deleted:
            logger.info("on_member_remove: cleaned up birthday for departed member %s", member.id)

    @birthday_group.command(name="me", description="View your currently stored birthday")
    async def birthday_me(self, interaction: discord.Interaction):
        with self._get_conn() as conn:
            birthday = db.get_birthday(conn, interaction.user.id)

        if birthday is None:
            await interaction.response.send_message(
                "You have no birthday on file. Set one with /birthday set.", ephemeral=True
            )
            return

        month, day = birthday
        await interaction.response.send_message(
            f"Your birthday is set to {month}/{day}.", ephemeral=True
        )

    @birthday_group.command(name="list", description="List all stored birthdays, soonest first")
    async def birthday_list(self, interaction: discord.Interaction):
        with self._get_conn() as conn:
            birthdays = db.list_birthdays(conn)

        if not birthdays:
            await interaction.response.send_message("No birthdays are on file yet.", ephemeral=True)
            return

        today = dates.today_in(self.timezone)
        ordered = dates.sort_by_upcoming(birthdays, today)
        lines = [f"<@{user_id}> — {month}/{day}" for user_id, month, day in ordered]

        await send_lines(interaction, lines)
