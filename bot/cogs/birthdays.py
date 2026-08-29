from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

from bot import db, dates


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
        db.delete_birthday(conn, member.id)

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
