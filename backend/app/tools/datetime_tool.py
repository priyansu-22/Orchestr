from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.tools.base import Tool


async def current_datetime(args: dict, ctx) -> dict:
    tz_name = str(args.get("timezone") or "UTC").strip() or "UTC"
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
        tz_name = "UTC"

    now = datetime.now(tz)
    utc_now = datetime.now(timezone.utc)
    return {
        "summary": f"{now.strftime('%A, %B %d %Y, %H:%M')} ({tz_name})",
        "datetime": now.isoformat(),
        "utc": utc_now.isoformat(),
        "timezone": tz_name,
        "weekday": now.strftime("%A"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
    }


TOOL = Tool(
    name="get_datetime",
    description=(
        "Get the current date and time. Returns local time for an optional "
        "IANA timezone (e.g. 'America/New_York', 'Europe/Lisbon'); defaults to UTC."
    ),
    parameters={
        "type": "object",
        "properties": {
            "timezone": {
                "type": "string",
                "description": "IANA timezone name, e.g. 'Europe/Lisbon'. Optional.",
                "maxLength": 64,
            }
        },
        "required": [],
    },
    permission="read",
    handler=current_datetime,
)
