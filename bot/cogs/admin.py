import discord
from discord import app_commands
from discord.ext import commands

from bot import db


class AdminCog(commands.Cog):
    def __init__(self, bot, db_path: str):
        self.bot = bot
        self.db_path = db_path

    def _get_conn(self):
        return db.get_connection(self.db_path)

    def _require_manage_guild(self, interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.manage_guild

    @app_commands.command(name="setchannel", description="Set the birthday announcement channel")
    @app_commands.describe(channel="Channel to post birthday announcements in")
    async def setchannel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to set the announcement channel.",
                ephemeral=True,
            )
            return

        conn = self._get_conn()
        db.set_config_value(conn, "announcement_channel_id", str(channel.id))

        await interaction.response.send_message(
            f"Announcement channel set to {channel.mention}.", ephemeral=True
        )
