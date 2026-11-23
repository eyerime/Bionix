import json
import os
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import Sum
from django.db.models.functions import Lower
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_POST

from accounts.models import UserProfile, UserStats

from .forms import UploadForm
from .models import Document, ReadingProgress, ReadingSession
from .reading import bionize, clamp_intensity
from .stats import recalculate_stats

THEMES = ('dark', 'light')
FONT_SIZE_CHOICES = (('sm', 'Small'), ('md', 'Medium'), ('lg', 'Large'), ('xl', 'Extra large'))
FONT_SIZES = tuple(k for k, _ in FONT_SIZE_CHOICES)
COMPLETE_AT = 98.0     # % scrolled at which a document counts as finished
MAX_WPM = 1200         # ignore absurd speeds caused by fast scrolling
MIN_WPM_SECONDS = 10   # sessions shorter than this don't produce a speed
SORT_OPTIONS = {   # key -> (label shown in the dropdown, ordering)
    'newest': ('Newest first', ('-uploaded_at',)),
    'oldest': ('Oldest first', ('uploaded_at',)),
    'title': ('Title A-Z', (Lower('title'),)),
    'words': ('Most words', ('-word_count',)),
    'progress': ('Most progress', ('-progress__progress_percent',)),
}
MIN_GOAL = 50          # smallest / largest daily goal (words) a user may set
MAX_GOAL = 50000


def _goal_context(user):
    """Today's progress towards the user's daily reading goal."""
    profile, _ = UserProfile.objects.get_or_create(user=user)
    words = (ReadingSession.objects
             .filter(user=user, started_at__date=timezone.localdate())
             .aggregate(total=Sum('words_read'))['total'] or 0)
    goal = profile.daily_goal_words or 1
    return {
        'goal': goal,
        'words_today': words,
        'goal_percent': min(100, int(words * 100 / goal)),
        'goal_met': words >= goal,
        'goal_remaining': max(0, goal - words),
        'min_goal': MIN_GOAL,
        'max_goal': MAX_GOAL,
    }


@login_required
def home(request):
    """Dashboard: reading stats cards + the user's document library."""
    stats, _ = UserStats.objects.get_or_create(user=request.user)
    all_documents = Document.objects.filter(user=request.user)

    query = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', 'newest')
    if sort not in SORT_OPTIONS:
        sort = 'newest'
    documents = all_documents.select_related('progress')
    if query:
        documents = documents.filter(title__icontains=query)
    documents = documents.order_by(*SORT_OPTIONS[sort][1], '-uploaded_at')

    completed = ReadingProgress.objects.filter(
        document__user=request.user, status='completed').count()

    context = {
        'stats': stats,
        'documents': documents,
        'total_documents': all_documents.count(),
        'completed_documents': completed,
        'query': query,
        'sort': sort,
        'sort_options': [(key, label) for key, (label, _) in SORT_OPTIONS.items()],
        'shown_count': documents.count(),
    }
    context.update(_goal_context(request.user))
    return render(request, 'dashboard/dashboard.html', context)


@login_required
@require_POST
def set_goal(request):
    """Save the user's daily reading goal (in words)."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    try:
        goal = int(request.POST.get('daily_goal_words', ''))
    except ValueError:
        goal = None
    if goal is None or not MIN_GOAL <= goal <= MAX_GOAL:
        messages.error(request, f'Enter a daily goal between {MIN_GOAL:,} and {MAX_GOAL:,} words.')
    else:
        profile.daily_goal_words = goal
        profile.save(update_fields=['daily_goal_words', 'updated_at'])
        messages.success(request, f'Daily goal set to {goal:,} words.')
    return redirect('dashboard:home')


@login_required
def upload(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        f = form.cleaned_data['file']
        raw = f.read()
        text = raw.decode('utf-8', errors='replace')
        ext = os.path.splitext(f.name)[1].lower()

        safe_name = get_valid_filename(os.path.basename(f.name))
        saved_path = default_storage.save(
            f'documents/{request.user.id}/{safe_name}', ContentFile(raw))

        title = form.cleaned_data['title'].strip() or os.path.splitext(f.name)[0]
        doc = Document.objects.create(
            user=request.user,
            title=title,
            file_path=saved_path,
            file_type=ext.lstrip('.'),
            word_count=len(text.split()),
        )
        ReadingProgress.objects.create(document=doc)

        messages.success(request, f'"{doc.title}" uploaded ({doc.word_count:,} words).')
        return redirect('dashboard:home')

    return render(request, 'dashboard/upload.html', {'form': form})


@login_required
@require_POST
def delete_document(request, pk):
    doc = get_object_or_404(Document, pk=pk, user=request.user)
    title = doc.title
    try:
        default_storage.delete(doc.file_path)
    except OSError:
        pass
    doc.delete()
    messages.info(request, f'"{title}" was removed.')
    return redirect('dashboard:home')


# ---------------------------------------------------------------- reader --

def _apply_progress(doc, percent):
    """Save reading position/status for a document. Returns the progress row."""
    percent = max(0.0, min(100.0, float(percent)))
    progress, _ = ReadingProgress.objects.get_or_create(document=doc)

    progress.current_position = int(round(percent * 100))   # resume point (basis points)
    progress.progress_percent = Decimal(str(round(
        max(float(progress.progress_percent), percent), 2)))  # furthest point reached
    if progress.status != 'completed':
        if float(progress.progress_percent) >= COMPLETE_AT:
            progress.status = 'completed'
        elif float(progress.progress_percent) > 0:
            progress.status = 'in_progress'
    progress.last_read_at = timezone.now()
    progress.save()
    return progress


@login_required
def reader(request, pk):
    doc = get_object_or_404(Document, pk=pk, user=request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    progress, _ = ReadingProgress.objects.get_or_create(document=doc)

    try:
        with default_storage.open(doc.file_path) as fh:
            text = fh.read().decode('utf-8', errors='replace')
    except (OSError, ValueError):
        messages.error(request, 'The file for this document could not be found.')
        return redirect('dashboard:home')

    doc.last_opened_at = timezone.now()
    doc.save(update_fields=['last_opened_at'])

    resume_percent = progress.current_position / 100
    if progress.status == 'completed' and resume_percent >= COMPLETE_AT:
        resume_percent = 0   # finished documents reopen from the top
    session = ReadingSession.objects.create(
        user=request.user, document=doc, started_at=timezone.now())

    return render(request, 'dashboard/reader.html', {
        'doc': doc,
        'content': bionize(text, profile.fixation_intensity),
        'profile': profile,
        'intensity': float(profile.fixation_intensity),
        'resume_percent': resume_percent,
        'session_id': session.session_id,
        'themes': THEMES,
        'font_sizes': FONT_SIZE_CHOICES,
    })


@login_required
@require_POST
def save_progress(request, pk):
    """Called by the reader's JavaScript: stores position and updates the session."""
    doc = get_object_or_404(Document, pk=pk, user=request.user)
    try:
        data = json.loads(request.body or b'{}')
        percent = float(data.get('percent', 0))
        start = float(data.get('start_percent', 0))
        furthest = float(data.get('furthest', percent))
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'error': 'bad data'}, status=400)

    progress = _apply_progress(doc, percent)

    session = ReadingSession.objects.filter(
        pk=data.get('session_id') or 0, user=request.user, document=doc).first()
    if session:
        now = timezone.now()
        duration = max(0, int((now - session.started_at).total_seconds()))
        covered = max(0.0, min(100.0, furthest) - max(0.0, min(100.0, start)))
        words = int(doc.word_count * covered / 100)
        wpm = 0
        if duration >= MIN_WPM_SECONDS and words > 0:
            wpm = min(MAX_WPM, int(words / (duration / 60)))
        session.ended_at = now
        session.duration_seconds = duration
        session.words_read = words
        session.reading_speed_wpm = wpm
        session.save()

    recalculate_stats(request.user)
    return JsonResponse({
        'ok': True,
        'percent': float(progress.progress_percent),
        'status': progress.status,
    })


@login_required
@require_POST
def reader_settings(request, pk):
    """Save display preferences to the user's profile, then return to the reader."""
    doc = get_object_or_404(Document, pk=pk, user=request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    theme = request.POST.get('theme')
    if theme in THEMES:
        profile.theme_preference = theme
    font = request.POST.get('font_size')
    if font in FONT_SIZES:
        profile.font_size_pref = font
    if 'fixation_intensity' in request.POST:
        profile.fixation_intensity = Decimal(
            str(round(clamp_intensity(request.POST['fixation_intensity']), 2)))
    profile.save()

    # keep the reader's place across the reload
    try:
        _apply_progress(doc, float(request.POST.get('percent', '')))
    except ValueError:
        pass

    return redirect('dashboard:reader', pk=doc.pk)


# --------------------------------------------------------------- history --

def _fmt_duration(seconds):
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'{hours}h {minutes}m'
    if minutes:
        return f'{minutes}m {secs}s'
    return f'{secs}s'


@login_required
def history(request):
    """Every reading session the user has had, newest first."""
    sessions = (ReadingSession.objects
                .filter(user=request.user, duration_seconds__gt=0)
                .select_related('document').order_by('-started_at'))
    totals = sessions.aggregate(time=Sum('duration_seconds'), words=Sum('words_read'))
    page = Paginator(sessions, 15).get_page(request.GET.get('page'))
    rows = [{'session': s, 'duration': _fmt_duration(s.duration_seconds)} for s in page]

    return render(request, 'dashboard/history.html', {
        'page': page,
        'rows': rows,
        'session_count': sessions.count(),
        'total_time': _fmt_duration(totals['time'] or 0),
        'total_words': totals['words'] or 0,
    })
