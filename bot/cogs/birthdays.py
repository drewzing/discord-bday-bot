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
