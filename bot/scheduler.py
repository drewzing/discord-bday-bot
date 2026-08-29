import sqlite3
from datetime import date, datetime, timedelta
from typing import Protocol

from discord.ext import tasks

from bot import announce, dates, db


def build_todays_message(conn: sqlite3.Connection, today: date) -> str | None:
    birthdays = db.list_birthdays(conn)
    matches = dates.birthdays_matching_date(birthdays, today)

    if not matches:
        return None

    template = db.get_config_value(conn, "message_template") or announce.DEFAULT_TEMPLATE
    user_ids = [user_id for user_id, _month, _day in matches]
    return announce.render_announcement(template, user_ids)


def build_catchup_message(conn: sqlite3.Connection, today: date) -> str | None:
    last_checked = db.get_last_checked_date(conn)
    gap_days = dates.missed_days(last_checked, today)

    if not gap_days:
        return None

    birthdays = db.list_birthdays(conn)
    entries = []
    for missed_date in gap_days:
        for user_id, month, day in dates.birthdays_matching_date(birthdays, missed_date):
            entries.append((user_id, month, day, missed_date))

    if not entries:
        return None

    return announce.render_catchup(entries)


class Poster(Protocol):
    async def send(self, channel_id: int, content: str) -> None: ...


class DiscordPoster:
    def __init__(self, bot):
        self.bot = bot

    async def send(self, channel_id: int, content: str) -> None:
        channel = self.bot.get_channel(channel_id)
        if channel is not None:
            await channel.send(content)


async def perform_startup_catchup(conn: sqlite3.Connection, poster: Poster, today: date, logger) -> None:
    last_checked = db.get_last_checked_date(conn)
    gap_days = dates.missed_days(last_checked, today)

    if not gap_days:
        return

    message = build_catchup_message(conn, today)
    channel_id_raw = db.get_config_value(conn, "announcement_channel_id")

    if message is not None:
        if channel_id_raw is None:
            logger.warning("Catch-up: %d missed birthday(s) but no announcement channel configured", 1)
        else:
            await poster.send(int(channel_id_raw), message)

    db.set_last_checked_date(conn, today - timedelta(days=1))


async def perform_daily_check(
    conn: sqlite3.Connection,
    poster: Poster,
    now: datetime,
    announce_hour: int,
    announce_minute: int,
    logger,
) -> None:
    today = now.date()
    last_checked = db.get_last_checked_date(conn)

    if last_checked is not None and last_checked >= today:
        return

    configured_hour = db.get_config_value(conn, "announce_hour")
    configured_minute = db.get_config_value(conn, "announce_minute")
    effective_hour = int(configured_hour) if configured_hour is not None else announce_hour
    effective_minute = int(configured_minute) if configured_minute is not None else announce_minute

    if (now.hour, now.minute) < (effective_hour, effective_minute):
        return

    message = build_todays_message(conn, today)

    if message is not None:
        channel_id_raw = db.get_config_value(conn, "announcement_channel_id")
        if channel_id_raw is None:
            logger.warning("Today's birthday check matched but no announcement channel is configured")
        else:
            await poster.send(int(channel_id_raw), f"@everyone {message}")

    db.set_last_checked_date(conn, today)


def start_loop(bot, config) -> None:
    import logging
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(config.timezone)
    poster = DiscordPoster(bot)
    logger = logging.getLogger("discord_bday_bot")

    @tasks.loop(minutes=1)
    async def _tick():
        now = datetime.now(tz)
        conn = db.get_connection(config.db_path)
        try:
            await perform_daily_check(conn, poster, now, config.announce_hour, config.announce_minute, logger)
        finally:
            conn.close()

    @_tick.before_loop
    async def _startup():
        await bot.wait_until_ready()
        today = datetime.now(tz).date()
        conn = db.get_connection(config.db_path)
        try:
            await perform_startup_catchup(conn, poster, today, logger)
        finally:
            conn.close()

    _tick.start()
