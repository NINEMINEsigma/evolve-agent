"""Format Unix timestamps and zoned ISO times in the host's local time zone."""

from datetime import datetime, timezone
import math


def _format_local_datetime(whole_seconds: int, milliseconds: int | None = None) -> str:
    local_time = datetime.fromtimestamp(whole_seconds, tz=timezone.utc).astimezone()
    text = local_time.replace(tzinfo=None).isoformat(sep=" ", timespec="seconds")
    if milliseconds is not None:
        # 仅由本模块传入整毫秒余数，范围为0—999。
        text = f"{text}.{milliseconds:03d}"
    offset = local_time.strftime("%z")
    # %z的前五位为±HHMM，其余部分保留历史时区的秒及可能的小数。
    offset_text = f"{offset[:3]}:{offset[3:5]}"
    if len(offset) > 5:
        offset_text += f":{offset[5:]}"
    return f"{text} {offset_text}"


def format_unix_timestamp(timestamp: float) -> str:
    """Format finite Unix seconds without rounding into the following second."""
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        raise TypeError("Unix seconds must be an int or float")
    if isinstance(timestamp, float) and not math.isfinite(timestamp):
        raise ValueError("Unix seconds must be finite")
    return _format_local_datetime(math.floor(timestamp))


def format_unix_milliseconds(timestamp_ms: int | float) -> str:
    """Format finite Unix milliseconds with three digits and a local UTC offset."""
    if isinstance(timestamp_ms, bool) or not isinstance(timestamp_ms, (int, float)):
        raise TypeError("Unix milliseconds must be an int or float")
    if isinstance(timestamp_ms, float) and not math.isfinite(timestamp_ms):
        raise ValueError("Unix milliseconds must be finite")
    whole_seconds, milliseconds = divmod(math.floor(timestamp_ms), 1000)
    return _format_local_datetime(whole_seconds, milliseconds)


def format_iso_timestamp(timestamp: str | None) -> str | None:
    """Format a zoned ISO time to local seconds, preserving an absent time."""
    if timestamp is None:
        return None
    if not isinstance(timestamp, str):
        raise TypeError("ISO time must be a string or None")
    parsed = datetime.fromisoformat(timestamp)
    if parsed.utcoffset() is None:
        raise ValueError("ISO time must include a UTC offset")
    utc_delta = parsed.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    # timedelta的整日及非负整秒部分精确给出所在秒，避免浮点或微秒舍入进位。
    whole_seconds = utc_delta.days * 86400 + utc_delta.seconds
    return format_unix_timestamp(whole_seconds)
