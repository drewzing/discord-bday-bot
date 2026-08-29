import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import commands

from bot import announce, db
from bot.scheduler import build_todays_message

logger = logging.getLogger("discord_bday_bot")


class AdminCog(commands.Cog):
    def __init__(self, bot, db_path: str, timezone: str = "UTC"):
        self.bot = bot
        self.db_path = db_path
        self.timezone = timezone

    def _get_conn(self):
        return db.get_connection(self.db_path)

    def _require_manage_guild(self, interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.manage_guild

    @app_commands.command(name="setchannel", description="Set the birthday announcement channel")
    @app_commands.describe(channel="Channel to post birthday announcements in")
    @app_commands.default_permissions(manage_guild=True)
    async def setchannel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to set the announcement channel.",
                ephemeral=True,
            )
            return

        conn = self._get_conn()
        db.set_config_value(conn, "announcement_channel_id", str(channel.id))
        logger.info("setchannel: %s set announcement channel to %s", interaction.user.id, channel.id)

        await interaction.response.send_message(
            f"Announcement channel set to {channel.mention}.", ephemeral=True
        )

    @app_commands.command(name="setmessage", description="Set the birthday announcement message template")
    @app_commands.describe(template="Message template; must include {name}")
    @app_commands.default_permissions(manage_guild=True)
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
        logger.info("setmessage: %s updated the message template", interaction.user.id)

        await interaction.response.send_message(
            f"Message template updated to: {template}", ephemeral=True
        )

    @app_commands.command(
        name="setannouncetime",
        description="Set the local time the daily birthday check runs",
    )
    @app_commands.describe(
        hour="Hour (0-23) in the bot's configured timezone",
        minute="Minute (0-59), defaults to 0",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setannouncetime(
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

        conn = self._get_conn()
        db.set_config_value(conn, "announce_hour", str(hour))
        db.set_config_value(conn, "announce_minute", str(minute))
        logger.info(
            "setannouncetime: %s set the announcement time to %02d:%02d %s",
            interaction.user.id, hour, minute, self.timezone,
        )

        await interaction.response.send_message(
            f"Announcement time set to {hour:02d}:{minute:02d} in {self.timezone}.",
            ephemeral=True,
        )

    @app_commands.command(
        name="testbirthday",
        description="Trigger today's birthday announcement logic on demand",
    )
    @app_commands.describe(silent="If true, posts without the @everyone ping (default: false)")
    @app_commands.default_permissions(manage_guild=True)
    async def testbirthday(self, interaction: discord.Interaction, silent: bool = False):
        if not self._require_manage_guild(interaction):
            await interaction.response.send_message(
                "You need the Manage Server permission to run /testbirthday.",
                ephemeral=True,
            )
            return

        conn = self._get_conn()
        today = datetime.now(ZoneInfo("UTC")).date()
        message = build_todays_message(conn, today)

        if message is None:
            await interaction.response.send_message(
                "No birthdays today — nothing to announce.", ephemeral=True
            )
            return

        if silent:
            await interaction.response.send_message(message)
        else:
            await interaction.response.send_message(f"@everyone {message}")
