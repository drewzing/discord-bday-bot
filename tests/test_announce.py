from datetime import date

from bot import announce


def test_default_template_contains_placeholder():
    assert "{name}" in announce.DEFAULT_TEMPLATE


def test_template_is_valid_true_when_placeholder_present():
    assert announce.template_is_valid("Happy Birthday {name}!") is True


def test_template_is_valid_false_when_placeholder_missing():
    assert announce.template_is_valid("Happy Birthday!") is False


def test_render_announcement_single_person():
    result = announce.render_announcement("🎉 Happy Birthday {name}! 🎉", [111])

    assert result == "🎉 Happy Birthday <@111>! 🎉"


def test_render_announcement_two_people_joined_with_and():
    result = announce.render_announcement("Happy Birthday {name}!", [111, 222])

    assert result == "Happy Birthday <@111> and <@222>!"


def test_render_announcement_three_people_oxford_style():
    result = announce.render_announcement("Happy Birthday {name}!", [111, 222, 333])

    assert result == "Happy Birthday <@111>, <@222>, and <@333>!"


def test_render_catchup_single_entry():
    entries = [(111, 8, 25, date(2026, 8, 25))]

    result = announce.render_catchup(entries)

    assert result == (
        "Sorry, I was offline and missed a few birthdays — "
        "happy belated birthday to <@111> (Aug 25)! 🎉"
    )


def test_render_catchup_multiple_entries():
    entries = [(111, 8, 25, date(2026, 8, 25)), (222, 8, 27, date(2026, 8, 27))]

    result = announce.render_catchup(entries)

    assert result == (
        "Sorry, I was offline and missed a few birthdays — "
        "happy belated birthday to <@111> (Aug 25) and <@222> (Aug 27)! 🎉"
    )


def test_render_catchup_caps_length_and_counts_the_rest():
    entries = [(10**18 + i, 8, 25, date(2026, 8, 25)) for i in range(200)]

    result = announce.render_catchup(entries)

    shown = result.count("<@")
    assert len(result) <= announce.MESSAGE_LIMIT
    assert 0 < shown < 200
    assert f"and {200 - shown} more! 🎉" in result
