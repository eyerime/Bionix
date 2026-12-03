"""Fill the database with sample documents, progress rows and reading sessions.

Usage:
    python manage.py seed_sample_data                 # seeds user "testy"
    python manage.py seed_sample_data --user renz     # seeds another user
    python manage.py seed_sample_data --reset         # remove this command's sample data first

Safe to re-run: documents whose title already exists for the user are skipped.
Only touches the chosen user's rows; --reset only deletes the sample titles below.
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import UserProfile, UserStats
from dashboard.models import Document, ReadingProgress, ReadingSession
from dashboard.stats import recalculate_stats

PARAGRAPH = (
    "Reading is a skill that improves with practice. When your eyes land on the "
    "first letters of each word, the brain fills in the rest, which lets you move "
    "through a page faster without losing the meaning. Take a steady pace, keep "
    "your attention on the line in front of you, and let the highlighted fixation "
    "points guide your eyes from one word to the next."
)

# (title, paragraphs, sessions) - sessions = list of (days_ago, seconds, percent_covered)
# Documents with no sessions are the ones the "Unread" (subquery) page will show.
SAMPLES = [
    ("Intro to Databases", 14, [(4, 240, 100), (2, 90, 100)]),
    ("Python Study Notes", 10, [(3, 180, 60), (1, 120, 85)]),
    ("Django Cheat Sheet", 8, [(0, 150, 40)]),
    ("History of Cebu", 12, []),
    ("Biology Chapter 5", 9, []),
    ("Weekly Reading List", 6, []),
]


class Command(BaseCommand):
    help = 'Create sample documents, progress and reading sessions for one user.'

    def add_arguments(self, parser):
        parser.add_argument('--user', default='testy', help='username to seed (default: testy)')
        parser.add_argument('--reset', action='store_true',
                            help="delete this command's sample documents for the user first")

    def handle(self, *args, **opts):
        User = get_user_model()
        try:
            user = User.objects.get(username=opts['user'])
        except User.DoesNotExist:
            raise CommandError(f"No user named '{opts['user']}'. Register or pass --user.")

        UserProfile.objects.get_or_create(user=user)
        UserStats.objects.get_or_create(user=user)

        titles = [t for t, _, _ in SAMPLES]
        if opts['reset']:
            for doc in Document.objects.filter(user=user, title__in=titles):
                try:
                    default_storage.delete(doc.file_path)
                except OSError:
                    pass
                doc.delete()
            self.stdout.write('Old sample documents removed.')

        now = timezone.now()
        rng = random.Random(42)   # same data every run
        made_docs = made_sessions = 0

        for title, n_paragraphs, sessions in SAMPLES:
            if Document.objects.filter(user=user, title=title).exists():
                self.stdout.write(f'  skip (exists): {title}')
                continue

            text = '\n\n'.join(PARAGRAPH for _ in range(n_paragraphs))
            safe = title.lower().replace(' ', '_') + '.txt'
            path = default_storage.save(f'documents/{user.id}/{safe}', ContentFile(text.encode()))
            doc = Document.objects.create(
                user=user, title=title, file_path=path, file_type='txt',
                word_count=len(text.split()))
            progress = ReadingProgress.objects.create(document=doc)
            made_docs += 1

            furthest = 0
            for days_ago, seconds, percent in sessions:
                started = now - timedelta(days=days_ago, minutes=rng.randint(0, 300))
                words = int(doc.word_count * percent / 100)
                wpm = min(1200, int(words / (seconds / 60))) if seconds >= 10 and words else 0
                ReadingSession.objects.create(
                    user=user, document=doc, started_at=started,
                    ended_at=started + timedelta(seconds=seconds),
                    duration_seconds=seconds, words_read=words, reading_speed_wpm=wpm)
                furthest = max(furthest, percent)
                made_sessions += 1

            if sessions:
                progress.progress_percent = Decimal(str(furthest))
                progress.current_position = int(furthest * 100)
                progress.status = 'completed' if furthest >= 98 else 'in_progress'
                progress.last_read_at = now - timedelta(days=sessions[-1][0])
                progress.save()
                doc.last_opened_at = progress.last_read_at
                doc.save(update_fields=['last_opened_at'])

        recalculate_stats(user)
        self.stdout.write(self.style.SUCCESS(
            f'Done for "{user.username}": {made_docs} documents, {made_sessions} sessions added. '
            f'Unread (no sessions): {Document.objects.filter(user=user).exclude(reading_sessions__isnull=False).count()}'))
