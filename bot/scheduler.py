import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

import discord
from discord.ext import tasks

from bot import announce, dates, db, members

FAST_RETRIES = 5
SLOW_RETRY = timedelta(minutes=15)


@dataclass
class DeliveryState:
    failures: int = 0
    next_attempt: datetime | None = None  # UTC
    unsaved_marker: date | None = None  # posted, but last_checked_date not written yet


def _save_marker(conn: sqlite3.Connection, state: DeliveryState, day: date) -> None:
    db.set_last_checked_date(conn, day)
    state.unsaved_marker = None


def build_todays_message(conn: sqlite3.Connection, today: date) -> str | None:
    birthdays = db.list_birthdays(conn)
    matches = dates.birthdays_matching_date(birthdays, today)

    if not matches:
        return None

    template = db.get_config_value(conn, "message_template") or announce.DEFAULT_TEMPLATE
    user_ids = [user_id for user_id, _month, _day in matches]
    return announce.render_announcement(template, user_ids)


def missed_birthdays(conn: sqlite3.Connection, today: date) -> list[tuple[int, int, int, date]]:
    last_checked = db.get_last_checked_date(conn)
    gap_days = dates.missed_days(last_checked, today)

    if not gap_days:
        return []

    birthdays = db.list_birthdays(conn)
    entries = []
    for missed_date in gap_days:
        for user_id, month, day in dates.birthdays_matching_date(birthdays, missed_date):
            entries.append((user_id, month, day, missed_date))

    return entries


def build_catchup_message(conn: sqlite3.Connection, today: date) -> str | None:
    entries = missed_birthdays(conn, today)

    if not entries:
        return None

    return announce.render_catchup(entries)


class ChannelNotFoundError(Exception):
    pass


class Poster(Protocol):
    async def send(self, channel_id: int, content: str, nonce: str | None = None) -> None: ...


class DiscordPoster:
    def __init__(self, bot):
        self.bot = bot

    async def send(
        self,
        channel_id: int,
        content: str,
        nonce: str | None = None,
        allowed_mentions: discord.AllowedMentions | None = None,
    ) -> None:
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            raise ChannelNotFoundError(f"Announcement channel {channel_id} not found")
        options = {} if allowed_mentions is None else {"allowed_mentions": allowed_mentions}
        await channel.send(content, nonce=nonce, **options)


def effective_time(conn: sqlite3.Connection, default_hour: int, default_minute: int) -> tuple[int, int]:
    """The daily check time: the admin's setting, else the deploy-time default."""
    hour = db.get_config_value(conn, "announce_hour")
    minute = db.get_config_value(conn, "announce_minute")
    return (
        int(hour) if hour is not None else default_hour,
        int(minute) if minute is not None else default_minute,
    )


async def perform_catchup(
    conn: sqlite3.Connection,
    poster: Poster,
    today: date,
    logger,
    state: DeliveryState,
) -> None:
    yesterday = today - timedelta(days=1)
    last_checked = db.get_last_checked_date(conn)

    if last_checked is None:
        # Fresh install: without a starting point, a failed first post leaves no gap.
        _save_marker(conn, state, yesterday)
        return

    gap_days = dates.missed_days(last_checked, today)

    if not gap_days:
        return

    message = build_catchup_message(conn, today)
    channel_id_raw = db.get_config_value(conn, "announcement_channel_id")

    if message is not None:
        if channel_id_raw is None:
            logger.warning(
                "Catch-up: %d missed birthday(s) but no announcement channel configured",
                len(missed_birthdays(conn, today)),
            )
        else:
            await poster.send(int(channel_id_raw), message, nonce=f"catchup-{today}")
            state.unsaved_marker = yesterday

    _save_marker(conn, state, yesterday)


async def perform_daily_check(
    conn: sqlite3.Connection,
    poster: Poster,
    now: datetime,
    announce_hour: int,
    announce_minute: int,
    logger,
    state: DeliveryState,
) -> None:
    today = now.date()
    last_checked = db.get_last_checked_date(conn)

    if last_checked is not None and last_checked >= today:
        return

    if (now.hour, now.minute) < effective_time(conn, announce_hour, announce_minute):
        return

    message = build_todays_message(conn, today)

    if message is None:
        logger.info("Checked %s: no birthdays today", today)
    else:
        channel_id_raw = db.get_config_value(conn, "announcement_channel_id")
        if channel_id_raw is None:
            logger.warning("Today's birthday check matched but no announcement channel is configured")
        else:
            await poster.send(int(channel_id_raw), f"@everyone {message}", nonce=f"daily-{today}")
            state.unsaved_marker = today

    _save_marker(conn, state, today)


async def run_tick(
    db_path: str,
    poster: Poster,
    now: datetime,
    announce_hour: int,
    announce_minute: int,
    logger,
    state: DeliveryState,
) -> None:
    now_utc = now.astimezone(timezone.utc)
    if state.next_attempt is not None and now_utc < state.next_attempt:
        return

    try:
        conn = db.get_connection(db_path)
        try:
            if state.unsaved_marker is not None:
                _save_marker(conn, state, state.unsaved_marker)
            await perform_catchup(conn, poster, now.date(), logger, state)
            await perform_daily_check(
                conn, poster, now, announce_hour, announce_minute, logger, state
            )
        finally:
            conn.close()
    except Exception:
        state.failures += 1
        slow = state.failures >= FAST_RETRIES
        # None for fast retries: a one-minute deadline could be missed by a few
        # milliseconds and cost a whole extra tick.
        state.next_attempt = now_utc + SLOW_RETRY if slow else None
        logger.exception(
            "Birthday check failed (attempt %d); retrying in %d minute(s)",
            state.failures,
            15 if slow else 1,
        )
        return

    state.failures = 0
    state.next_attempt = None


def start_loop(bot, config) -> tasks.Loop:
    import logging
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(config.timezone)
    poster = DiscordPoster(bot)
    logger = logging.getLogger("discord_bday_bot")
    state = DeliveryState()
    cleaned_up_on: date | None = None
    retry_cleanup_at: datetime | None = None  # UTC

    @tasks.loop(minutes=1)
    async def _tick():
        nonlocal cleaned_up_on, retry_cleanup_at
        now = datetime.now(tz)
        now_utc = now.astimezone(timezone.utc)
        # Before the check, so someone who left during downtime is not announced.
        if cleaned_up_on != now.date() and (retry_cleanup_at is None or now_utc >= retry_cleanup_at):
            completed = await members.remove_departed(bot, config.db_path, logger)
            retry_cleanup_at = now_utc + SLOW_RETRY if completed is False else None
            if completed:
                cleaned_up_on = now.date()
        await run_tick(
            config.db_path,
            poster,
            now,
            config.announce_hour,
            config.announce_minute,
            logger,
            state,
        )

    @_tick.before_loop
    async def _startup():
        await bot.wait_until_ready()
        logger.info("Ready: connected to Discord, birthday checks are running")

    _tick.start()
    return _tick
