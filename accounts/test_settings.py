import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from dashboard.models import Document

from .models import UserProfile, UserStats

User = get_user_model()
PW = 'Str0ng-pass-123'


class SettingsPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sam', 'sam@example.com', PW)
        UserProfile.objects.create(user=self.user)
        UserStats.objects.create(user=self.user)
        self.client.login(username='sam', password=PW)
        self.url = reverse('accounts:settings')

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_page_renders(self):
        resp = self.client.get(self.url)
        self.assertContains(resp, 'sam@example.com')
        self.assertContains(resp, 'Delete account')

    def test_update_email(self):
        resp = self.client.post(self.url, {'action': 'account', 'email': 'New@Example.com'})
        self.assertRedirects(resp, self.url)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'new@example.com')

    def test_email_must_be_unique(self):
        User.objects.create_user('other', 'taken@example.com', PW)
        resp = self.client.post(self.url, {'action': 'account', 'email': 'taken@example.com'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'already uses this email')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'sam@example.com')

    def test_keeping_own_email_is_fine(self):
        resp = self.client.post(self.url, {'action': 'account', 'email': 'sam@example.com'})
        self.assertRedirects(resp, self.url)

    def test_save_preferences(self):
        resp = self.client.post(self.url, {
            'action': 'preferences', 'theme_preference': 'light', 'font_size_pref': 'xl',
            'fixation_intensity': '0.7', 'daily_goal_words': '1200'})
        self.assertRedirects(resp, self.url)
        p = UserProfile.objects.get(user=self.user)
        self.assertEqual((p.theme_preference, p.font_size_pref, p.daily_goal_words),
                         ('light', 'xl', 1200))
        self.assertEqual(float(p.fixation_intensity), 0.7)

    def test_invalid_preferences_are_rejected(self):
        resp = self.client.post(self.url, {
            'action': 'preferences', 'theme_preference': 'neon', 'font_size_pref': 'md',
            'fixation_intensity': '5', 'daily_goal_words': '1'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(UserProfile.objects.get(user=self.user).theme_preference, 'dark')

    def test_delete_account_needs_correct_password(self):
        resp = self.client.post(reverse('accounts:delete_account'), {'password': 'wrong'})
        self.assertRedirects(resp, self.url)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_delete_account_removes_everything(self):
        Document.objects.create(user=self.user, title='d', file_path='nope', file_type='txt')
        resp = self.client.post(reverse('accounts:delete_account'), {'password': PW})
        self.assertRedirects(resp, reverse('accounts:login'))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertEqual(Document.objects.count(), 0)
        self.assertEqual(UserProfile.objects.count(), 0)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_delete_account_requires_post(self):
        self.assertEqual(self.client.get(reverse('accounts:delete_account')).status_code, 405)


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('pat', 'pat@example.com', PW)
        self.client.login(username='pat', password=PW)

    def test_change_password(self):
        resp = self.client.post(reverse('accounts:password_change'), {
            'old_password': PW, 'new_password1': 'Brand-new-pass-9', 'new_password2': 'Brand-new-pass-9'})
        self.assertRedirects(resp, reverse('accounts:settings'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Brand-new-pass-9'))
        # still logged in afterwards
        self.assertEqual(self.client.get(reverse('accounts:settings')).status_code, 200)

    def test_wrong_old_password(self):
        resp = self.client.post(reverse('accounts:password_change'), {
            'old_password': 'nope', 'new_password1': 'Brand-new-pass-9', 'new_password2': 'Brand-new-pass-9'})
        self.assertEqual(resp.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PW))

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('accounts:password_change')).status_code, 302)


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('ria', 'ria@example.com', PW)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse('accounts:login')), reverse('accounts:password_reset'))

    def test_full_reset_flow(self):
        resp = self.client.post(reverse('accounts:password_reset'), {'email': 'ria@example.com'})
        self.assertRedirects(resp, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r'http://testserver(/accounts/password/reset/[^\s]+)', mail.outbox[0].body).group(1)

        resp = self.client.get(link, follow=True)       # Django swaps the token for a session key
        self.assertContains(resp, 'Choose a new password')
        resp = self.client.post(resp.redirect_chain[-1][0], {
            'new_password1': 'Reset-pass-4567', 'new_password2': 'Reset-pass-4567'})
        self.assertRedirects(resp, reverse('accounts:password_reset_complete'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Reset-pass-4567'))

    def test_unknown_email_gives_same_response_and_sends_nothing(self):
        resp = self.client.post(reverse('accounts:password_reset'), {'email': 'ghost@example.com'})
        self.assertRedirects(resp, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 0)

    def test_bad_token_is_rejected(self):
        resp = self.client.get(reverse('accounts:password_reset_confirm',
                                       args=['MQ', 'bad-token-xyz']))
        self.assertContains(resp, 'Link not valid')
