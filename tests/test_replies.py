from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot.replies import chunk_lines, send_lines


def test_chunk_lines_splits_between_lines_and_loses_nothing():
    lines = [f"line {i}" for i in range(20)]

    chunks = chunk_lines(lines, limit=30)

    assert len(chunks) > 1
    assert all(len(chunk) <= 30 for chunk in chunks)
    assert "\n".join(chunks).split("\n") == lines


def test_chunk_lines_truncates_a_single_overlong_line():
    assert chunk_lines(["x" * 50, "ok"], limit=10) == ["x" * 9 + "…", "ok"]


async def test_send_lines_uses_followups_after_the_first_message():
    interaction = SimpleNamespace(
        response=SimpleNamespace(send_message=AsyncMock(), is_done=lambda: False),
        followup=SimpleNamespace(send=AsyncMock()),
    )

    await send_lines(interaction, ["a" * 1500, "b" * 1500, "c" * 1500])

    interaction.response.send_message.assert_awaited_once_with("a" * 1500, ephemeral=True)
    assert [call.args[0][0] for call in interaction.followup.send.await_args_list] == ["b", "c"]
    assert all(call.kwargs["ephemeral"] for call in interaction.followup.send.await_args_list)


async def test_send_lines_uses_only_followups_after_a_deferral():
    interaction = SimpleNamespace(
        response=SimpleNamespace(send_message=AsyncMock(), is_done=lambda: True),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    mentions = object()

    await send_lines(interaction, ["a" * 1500, "b" * 1500], allowed_mentions=mentions)

    interaction.response.send_message.assert_not_awaited()
    assert [call.args[0][0] for call in interaction.followup.send.await_args_list] == ["a", "b"]
    for call in interaction.followup.send.await_args_list:
        assert call.kwargs == {"ephemeral": True, "allowed_mentions": mentions}
