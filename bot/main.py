import logging

import discord
from discord.ext import commands

from bot.config import Config, load_config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("discord_bday_bot")

_COMMAND_FAILED = (
    "Something went wrong and the command may not have finished. The bot's log has the details."
)


def build_bot(config: Config) -> commands.Bot:
    intents = discord.Intents.default()
    intents.guilds = True
    intents.members = True
    intents.message_content = False

    bot = commands.Bot(command_prefix=commands.when_mentioned, intents=intents)
    bot.config = config

    @bot.tree.error
    async def on_command_error(interaction: discord.Interaction, error: Exception):
        command = interaction.command
        name = command.qualified_name if command else "unknown"
        logger.error("command %s failed", name, exc_info=error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(_COMMAND_FAILED, ephemeral=True)
            else:
                await interaction.response.send_message(_COMMAND_FAILED, ephemeral=True)
        except Exception:
            logger.exception("could not tell the user that the command failed")

    @bot.event
    async def setup_hook():
        from bot.cogs.admin import AdminCog
        from bot.cogs.birthdays import BirthdaysCog
        from bot.scheduler import start_loop

        await bot.add_cog(BirthdaysCog(bot, config.db_path, config.timezone))
        await bot.add_cog(AdminCog(
            bot, config.db_path, config.timezone, config.announce_hour, config.announce_minute
        ))

        if config.guild_id is not None:
            guild = discord.Object(id=config.guild_id)
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
            logger.info("setup_hook: commands synced to guild %s (instant propagation)", config.guild_id)
        else:
            await bot.tree.sync()
            logger.info("setup_hook: commands synced globally (may take up to an hour to propagate)")

        start_loop(bot, config)
        logger.info("setup_hook: cogs registered, scheduler started")

    return bot


def run() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    config = load_config()
    bot = build_bot(config)
    # Logging is already set up above; discord.py's own handler would print twice.
    bot.run(config.discord_token, log_handler=None)


if __name__ == "__main__":
    run()
