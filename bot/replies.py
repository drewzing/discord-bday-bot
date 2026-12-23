import discord

from bot.announce import MESSAGE_LIMIT


def chunk_lines(lines: list[str], limit: int = MESSAGE_LIMIT) -> list[str]:
    """Join lines into as few messages of at most `limit` characters as possible."""
    chunks: list[str] = []
    for line in lines:
        if len(line) > limit:
            line = line[: limit - 1] + "…"
        if chunks and len(chunks[-1]) + 1 + len(line) <= limit:
            chunks[-1] += "\n" + line
        else:
            chunks.append(line)
    return chunks


async def send_lines(
    interaction: discord.Interaction,
    lines: list[str],
    allowed_mentions: discord.AllowedMentions | None = None,
) -> None:
    """Reply privately with `lines`, using follow-up messages if one is not enough.

    Works both before and after the interaction has been responded to or deferred.
    """
    options = {"ephemeral": True}
    if allowed_mentions is not None:
        options["allowed_mentions"] = allowed_mentions
    chunks = chunk_lines(lines)
    if not interaction.response.is_done():
        await interaction.response.send_message(chunks.pop(0), **options)
    for chunk in chunks:
        await interaction.followup.send(chunk, **options)
