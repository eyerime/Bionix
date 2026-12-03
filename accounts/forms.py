from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm,
    UserCreationForm,
)

User = get_user_model()


def _style(form):
    """Give every widget the shared .input class and a useful placeholder."""
    for name, field in form.fields.items():
        field.widget.attrs.setdefault('class', 'input')
        field.widget.attrs.setdefault('placeholder', field.label)


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True, label='Email')

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


# ------------------------------------------------ password / settings forms --


class StyledPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class StyledPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class StyledSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)


class AccountForm(forms.ModelForm):
    """Edit the account email (username stays fixed)."""

    class Meta:
        model = User
        fields = ('email',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].required = True
        _style(self)

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email


class PreferencesForm(forms.Form):
    """Reader display preferences + daily goal, stored on UserProfile."""

    THEMES = (('dark', 'Dark'), ('light', 'Light'))
    FONT_SIZES = (('sm', 'Small'), ('md', 'Medium'), ('lg', 'Large'), ('xl', 'Extra large'))

    theme_preference = forms.ChoiceField(choices=THEMES, label='Theme')
    font_size_pref = forms.ChoiceField(choices=FONT_SIZES, label='Reader font size')
    fixation_intensity = forms.FloatField(
        min_value=0.1, max_value=0.9, label='Bold intensity (0.1 - 0.9)',
        widget=forms.NumberInput(attrs={'step': '0.05', 'min': '0.1', 'max': '0.9'}))
    daily_goal_words = forms.IntegerField(
        min_value=50, max_value=50000, label='Daily goal (words)',
        widget=forms.NumberInput(attrs={'step': '50', 'min': '50', 'max': '50000'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style(self)

    @classmethod
    def from_profile(cls, profile):
        return {
            'theme_preference': profile.theme_preference,
            'font_size_pref': profile.font_size_pref,
            'fixation_intensity': float(profile.fixation_intensity),
            'daily_goal_words': profile.daily_goal_words,
        }
