from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile

from .models import Document, ReadingSession

User = get_user_model()


class DailyGoalTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('g1', 'g1@example.com', 'pw-12345-xyz')
        self.client.login(username='g1', password='pw-12345-xyz')
        self.doc = Document.objects.create(
            user=self.user, title='Book', file_path='x', file_type='txt', word_count=1000)

    def _session(self, words, days_ago=0, user=None):
        return ReadingSession.objects.create(
            user=user or self.user, document=self.doc,
            started_at=timezone.now() - timedelta(days=days_ago),
            duration_seconds=60, words_read=words, reading_speed_wpm=100)

    def _home(self):
        return self.client.get(reverse('dashboard:home'))

    def test_default_goal_is_500(self):
        resp = self._home()
        self.assertEqual(resp.context['goal'], 500)
        self.assertEqual(resp.context['words_today'], 0)
        self.assertFalse(resp.context['goal_met'])
        self.assertContains(resp, 'Daily reading goal')

    def test_counts_only_todays_words(self):
        self._session(120)
        self._session(80)
        self._session(900, days_ago=2)
        resp = self._home()
        self.assertEqual(resp.context['words_today'], 200)
        self.assertEqual(resp.context['goal_percent'], 40)
        self.assertEqual(resp.context['goal_remaining'], 300)

    def test_ignores_other_users(self):
        other = User.objects.create_user('g2', 'g2@example.com', 'pw-12345-xyz')
        self._session(400, user=other)
        self.assertEqual(self._home().context['words_today'], 0)

    def test_goal_met_and_percent_capped(self):
        self._session(800)
        resp = self._home()
        self.assertTrue(resp.context['goal_met'])
        self.assertEqual(resp.context['goal_percent'], 100)
        self.assertContains(resp, 'Goal reached')

    def test_set_goal_saves(self):
        resp = self.client.post(reverse('dashboard:set_goal'), {'daily_goal_words': '1200'})
        self.assertRedirects(resp, reverse('dashboard:home'))
        self.assertEqual(UserProfile.objects.get(user=self.user).daily_goal_words, 1200)
        self.assertEqual(self._home().context['goal'], 1200)

    def test_set_goal_rejects_bad_values(self):
        for bad in ('abc', '', '10', '999999', '-5'):
            self.client.post(reverse('dashboard:set_goal'), {'daily_goal_words': bad})
            self.assertEqual(self._home().context['goal'], 500, bad)

    def test_set_goal_requires_post_and_login(self):
        self.assertEqual(self.client.get(reverse('dashboard:set_goal')).status_code, 405)
        self.client.logout()
        resp = self.client.post(reverse('dashboard:set_goal'), {'daily_goal_words': '900'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])
