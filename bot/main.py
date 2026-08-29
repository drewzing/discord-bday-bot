import logging

import discord
from discord.ext import commands

from bot.config import Config, load_config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("discord_bday_bot")


def build_bot(config: Config) -> commands.Bot:
    intents = discord.Intents.default()
    intents.guilds = True
    intents.members = True
    intents.message_content = False

    bot = commands.Bot(command_prefix="!", intents=intents)
    bot.config = config

    @bot.event
    async def setup_hook():
        from bot.cogs.admin import AdminCog
        from bot.cogs.birthdays import BirthdaysCog
        from bot.scheduler import start_loop

        await bot.add_cog(BirthdaysCog(bot, config.db_path))
        await bot.add_cog(AdminCog(bot, config.db_path, config.timezone))
        await bot.tree.sync()
        start_loop(bot, config)
        logger.info("setup_hook: cogs registered, commands synced, scheduler started")

    return bot


def run() -> None:
    config = load_config()
    bot = build_bot(config)
    bot.run(config.discord_token)


if __name__ == "__main__":
    run()
