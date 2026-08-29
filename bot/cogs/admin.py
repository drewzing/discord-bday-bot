import discord
from discord import app_commands
from discord.ext import commands

from bot import announce, db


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

    @app_commands.command(name="setmessage", description="Set the birthday announcement message template")
    @app_commands.describe(template="Message template; must include {name}")
    async def setmessage(self, interaction: discord.Interaction, template: str):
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

        conn = self._get_conn()
        db.set_config_value(conn, "message_template", template)

        await interaction.response.send_message(
            f"Message template updated to: {template}", ephemeral=True
        )
