"""Who is still in the server. Removing a birthday cannot be undone, so doubt keeps it."""
import contextlib

import discord

from bot import db

# Discord's error codes for Unknown Member and Unknown User.
_GONE_CODES = {10007, 10013}


async def is_member(guild, user_id: int) -> bool:
    """False only if Discord says this person is not there. Other errors are raised."""
    if guild.get_member(user_id) is not None:
        return True
    try:
        await guild.fetch_member(user_id)
    except discord.NotFound as error:
        if error.code in _GONE_CODES:
            return False
        raise
    return True


async def remove_departed(bot, db_path: str, logger) -> None:
    """Delete the birthdays of people who left the announcement channel's server. Never raises."""
    try:
        with contextlib.closing(db.get_connection(db_path)) as conn:
            channel_id = db.get_config_value(conn, "announcement_channel_id")
            user_ids = [user_id for user_id, _month, _day in db.list_birthdays(conn)]

        # Without the channel there is no telling which server the birthdays belong to.
        channel = bot.get_channel(int(channel_id)) if channel_id is not None else None
        if channel is None:
            return

        for user_id in user_ids:
            try:
                if await is_member(channel.guild, user_id):
                    continue
                with contextlib.closing(db.get_connection(db_path)) as conn:
                    db.delete_birthday(conn, user_id)
                logger.info("cleanup: removed the birthday of departed member %s", user_id)
            except Exception:
                logger.exception("cleanup: could not check or remove %s; skipping", user_id)
    except Exception:
        logger.exception("cleanup: could not remove the birthdays of departed members")
