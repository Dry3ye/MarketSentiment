from datetime import datetime, timezone
from services.api.calendar_feed import RELEASES, parse_bls, serialize


def test_calendar_timezones_and_impact():
    events = serialize(RELEASES)
    assert {e["tier"] for e in events} == {"t1", "t2"}
    assert all("actual" not in e for e in events)
    assert len({e["id"] for e in events}) == len(events)
    assert datetime.fromisoformat(events[0]["release_time"]).astimezone(timezone.utc).hour == 13


def test_bls_local_dst_utc_and_cancellation():
    rows = parse_bls("""BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270610T083000
SUMMARY:Consumer Price Index
END:VEVENT
BEGIN:VEVENT
DTSTART:20270702T123000Z
SUMMARY:Employment Situation
END:VEVENT
BEGIN:VEVENT
DTSTART:20270712T123000Z
SUMMARY:Producer Price Index
STATUS:CANCELLED
END:VEVENT""")
    items = serialize(rows)
    assert len(items) == 2
    assert all(datetime.fromisoformat(e["release_time"]).astimezone(timezone.utc).hour == 12 for e in items)
