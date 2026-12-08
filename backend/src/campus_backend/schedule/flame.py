"""Beijing calendar-day urgency, derived only from verified unexpired nodes."""
from datetime import datetime, timezone, timedelta

BEIJING = timezone(timedelta(hours=8))


def as_datetime(value):
    result = datetime.fromisoformat(value) if isinstance(value, str) else value
    return result.replace(tzinfo=BEIJING) if result.tzinfo is None else result.astimezone(BEIJING)


def days_left(end_at, now):
    return (as_datetime(end_at).date() - now.astimezone(BEIJING).date()).days


def pending_nodes(nodes, now):
    return [node for node in nodes if node.get('end_at') and as_datetime(node['end_at']) >= now]


def flame_level(schedule_source, nodes, now):
    pending = pending_nodes(nodes, now)
    if schedule_source == 'historical_baseline' or not pending:
        return 'none'
    remaining = min(days_left(node['end_at'], now) for node in pending)
    return 'intense' if remaining <= 7 else 'medium' if remaining <= 21 else 'mild'
