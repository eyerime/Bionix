from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import (
    LoginView, PasswordChangeView, PasswordResetCompleteView, PasswordResetConfirmView,
    PasswordResetDoneView, PasswordResetView,
)
from django.contrib.messages.views import SuccessMessageMixin
from django.core.files.storage import default_storage
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_POST

from dashboard.models import Document

from .forms import (
    AccountForm, LoginForm, PreferencesForm, RegisterForm, StyledPasswordChangeForm,
    StyledPasswordResetForm, StyledSetPasswordForm,
)
from .models import UserProfile, UserStats


class BionixLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True


def register(request):
    """Create the user plus their 1-1 profile and stats rows, then sign in."""
    if request.user.is_authenticated:
        return redirect('dashboard:home')

    form = RegisterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        UserProfile.objects.get_or_create(user=user)
        UserStats.objects.get_or_create(user=user)
        login(request, user)
        messages.success(request, f'Welcome to BionixReader, {user.username}!')
        return redirect('dashboard:home')

    return render(request, 'accounts/register.html', {'form': form})


# ------------------------------------------------------------- settings --

@login_required
def settings_page(request):
    """Profile & settings: email, reader preferences, links to password / delete."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    account_form = AccountForm(instance=request.user)
    prefs_form = PreferencesForm(initial=PreferencesForm.from_profile(profile))

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'account':
            account_form = AccountForm(request.POST, instance=request.user)
            if account_form.is_valid():
                account_form.save()
                messages.success(request, 'Email updated.')
                return redirect('accounts:settings')
        elif action == 'preferences':
            prefs_form = PreferencesForm(request.POST)
            if prefs_form.is_valid():
                data = prefs_form.cleaned_data
                profile.theme_preference = data['theme_preference']
                profile.font_size_pref = data['font_size_pref']
                profile.fixation_intensity = Decimal(str(round(data['fixation_intensity'], 2)))
                profile.daily_goal_words = data['daily_goal_words']
                profile.save()
                messages.success(request, 'Preferences saved.')
                return redirect('accounts:settings')

    return render(request, 'accounts/settings.html', {
        'account_form': account_form,
        'prefs_form': prefs_form,
        'document_count': Document.objects.filter(user=request.user).count(),
    })


@login_required
@require_POST
def delete_account(request):
    """Permanently delete the account (needs the password) and the user's files."""
    user = request.user
    if not user.check_password(request.POST.get('password', '')):
        messages.error(request, 'Wrong password, so your account was not deleted.')
        return redirect('accounts:settings')

    for path in Document.objects.filter(user=user).values_list('file_path', flat=True):
        try:
            default_storage.delete(path)
        except Exception:   # a missing file must not block deleting the account
            pass
    logout(request)
    user.delete()           # cascades to profile, stats, documents, sessions, progress
    messages.info(request, 'Your account and all its data were deleted.')
    return redirect('accounts:login')


class BionixPasswordChangeView(SuccessMessageMixin, PasswordChangeView):
    template_name = 'accounts/password_change.html'
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy('accounts:settings')
    success_message = 'Your password was changed.'


class BionixPasswordResetView(PasswordResetView):
    template_name = 'accounts/password_reset.html'
    email_template_name = 'accounts/password_reset_email.txt'
    subject_template_name = 'accounts/password_reset_subject.txt'
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy('accounts:password_reset_done')


class BionixPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'accounts/password_reset_done.html'


class BionixPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'accounts/password_reset_confirm.html'
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy('accounts:password_reset_complete')


class BionixPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'accounts/password_reset_complete.html'
