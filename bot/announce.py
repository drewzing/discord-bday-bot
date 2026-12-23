from datetime import date

DEFAULT_TEMPLATE = "🎉 Happy Birthday {name}! 🎉"

# Discord's limit is 2000; the margin avoids depending on how it counts emoji.
MESSAGE_LIMIT = 1900

_MONTH_ABBR = [
    "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


def template_is_valid(template: str) -> bool:
    return "{name}" in template


def _join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def render_announcement(template: str, user_ids: list[int]) -> str:
    mentions = [f"<@{user_id}>" for user_id in user_ids]
    return template.replace("{name}", _join_names(mentions))


def render_catchup(entries: list[tuple[int, int, int, date]]) -> str:
    parts = [
        f"<@{user_id}> ({_MONTH_ABBR[month]} {day})"
        for user_id, month, day, _missed_date in entries
    ]
    shown = len(parts)
    while True:
        rest = len(parts) - shown
        names = parts[:shown] + ([f"{rest} more"] if rest else [])
        message = (
            "Sorry, I was offline and missed a few birthdays — "
            f"happy belated birthday to {_join_names(names)}! 🎉"
        )
        if len(message) <= MESSAGE_LIMIT:
            return message
        shown -= 1
