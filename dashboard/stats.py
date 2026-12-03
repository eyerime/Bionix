"""Recalculate a user's aggregated reading stats from their sessions."""
from datetime import timedelta

from django.utils import timezone

from accounts.models import UserStats

from .models import ReadingProgress, ReadingSession

NORMAL_WPM = 238          # average adult silent-reading speed (baseline for "time saved")
MIN_STREAK_SECONDS = 30   # a session shorter than this does not count as a reading day


def _streaks(days):
    """Return (current_streak, longest_streak) from a set of dates."""
    if not days:
        return 0, 0
    ordered = sorted(days)
    longest = run = 1
    for prev, cur in zip(ordered, ordered[1:]):
        run = run + 1 if cur - prev == timedelta(days=1) else 1
        longest = max(longest, run)

    today = timezone.localdate()
    last = ordered[-1]
    if last < today - timedelta(days=1):
        return 0, longest
    current = 1
    for i in range(len(ordered) - 1, 0, -1):
        if ordered[i] - ordered[i - 1] == timedelta(days=1):
            current += 1
        else:
            break
    return current, longest


def recalculate_stats(user):
    stats, _ = UserStats.objects.get_or_create(user=user)
    sessions = list(ReadingSession.objects.filter(user=user))

    speeds = [s.reading_speed_wpm for s in sessions if s.reading_speed_wpm > 0]
    stats.avg_reading_speed_wpm = round(sum(speeds) / len(speeds)) if speeds else 0

    # Time saved = time the user would have needed at a normal pace minus the time
    # they actually spent. Only sessions long enough to yield a valid speed count,
    # so opening a document for a second cannot inflate the number.
    saved_seconds = 0
    for s in sessions:
        if s.reading_speed_wpm > NORMAL_WPM and s.duration_seconds > 0:
            saved_seconds += s.duration_seconds * (s.reading_speed_wpm / NORMAL_WPM - 1)
    stats.total_time_saved_min = int(saved_seconds // 60)

    stats.documents_read_count = ReadingProgress.objects.filter(
        document__user=user, status='completed').count()

    days = {timezone.localtime(s.started_at).date()
            for s in sessions if s.duration_seconds >= MIN_STREAK_SECONDS}
    stats.current_streak_days, longest = _streaks(days)
    stats.longest_streak_days = max(stats.longest_streak_days, longest)

    stats.last_calculated_at = timezone.now()
    stats.save()
    return stats


# ---------------------------------------------------------------- charts --

CHART_DAYS = 14        # days shown in the "words per day" chart
CHART_SESSIONS = 20    # sessions shown in the "reading speed" chart


def chart_data(user):
    """Context for the dashboard charts: words read per day and speed over time."""
    today = timezone.localdate()
    first_day = today - timedelta(days=CHART_DAYS - 1)

    # Words per day (last 14 days, empty days count as 0).
    per_day = {first_day + timedelta(days=i): 0 for i in range(CHART_DAYS)}
    recent = ReadingSession.objects.filter(
        user=user, started_at__date__gte=first_day).values_list('started_at', 'words_read')
    for started_at, words in recent:
        day = timezone.localtime(started_at).date()
        if day in per_day:
            per_day[day] += words
    peak = max(per_day.values()) or 1
    daily_bars = [{
        'label': f'{day:%b} {day.day}',
        'short': str(day.day),
        'words': words,
        'height': round(words * 100 / peak) if words else 0,
        'is_today': day == today,
    } for day, words in per_day.items()]

    # Reading speed per session (most recent 20 with a valid speed), oldest first.
    sessions = list(ReadingSession.objects
                    .filter(user=user, reading_speed_wpm__gt=0)
                    .order_by('-started_at')[:CHART_SESSIONS])[::-1]
    width, height, pad = 300, 100, 10
    top = max((s.reading_speed_wpm for s in sessions), default=1)
    dots = []
    for i, s in enumerate(sessions):
        x = width / 2 if len(sessions) == 1 else pad + i * (width - 2 * pad) / (len(sessions) - 1)
        y = (height - pad) - s.reading_speed_wpm / top * (height - 2 * pad)
        dots.append({
            'x': round(x, 1), 'y': round(y, 1), 'wpm': s.reading_speed_wpm,
            'label': (lambda d: f'{d:%b} {d.day}')(timezone.localtime(s.started_at)),
        })
    return {
        'daily_bars': daily_bars,
        'has_daily': any(b['words'] for b in daily_bars),
        'speed_dots': dots,
        'speed_points': ' '.join(f"{d['x']},{d['y']}" for d in dots),
        'has_speed': bool(dots),
        'speed_top': top if dots else 0,
    }
