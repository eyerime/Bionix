from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Document, ReadingProgress

User = get_user_model()


class LibrarySearchSortTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('l1', 'l1@example.com', 'pw-12345-xyz')
        self.client.login(username='l1', password='pw-12345-xyz')
        self.moby = self._doc('Moby Dick', 900, 40)
        self.alice = self._doc('alice in wonderland', 300, 90)
        self.zen = self._doc('Zen and Motorcycles', 600, 10)

    def _doc(self, title, words, percent, user=None):
        doc = Document.objects.create(
            user=user or self.user, title=title, file_path='x', file_type='txt', word_count=words)
        ReadingProgress.objects.create(document=doc, progress_percent=percent)
        return doc

    def _titles(self, **params):
        resp = self.client.get(reverse('dashboard:home'), params)
        self.assertEqual(resp.status_code, 200)
        return [d.title for d in resp.context['documents']], resp

    def test_default_is_newest_first(self):
        titles, _ = self._titles()
        self.assertEqual(titles, ['Zen and Motorcycles', 'alice in wonderland', 'Moby Dick'])

    def test_sort_options(self):
        self.assertEqual(self._titles(sort='oldest')[0],
                         ['Moby Dick', 'alice in wonderland', 'Zen and Motorcycles'])
        self.assertEqual(self._titles(sort='title')[0],
                         ['alice in wonderland', 'Moby Dick', 'Zen and Motorcycles'])
        self.assertEqual(self._titles(sort='words')[0],
                         ['Moby Dick', 'Zen and Motorcycles', 'alice in wonderland'])
        self.assertEqual(self._titles(sort='progress')[0],
                         ['alice in wonderland', 'Moby Dick', 'Zen and Motorcycles'])

    def test_invalid_sort_falls_back(self):
        titles, resp = self._titles(sort='nonsense')
        self.assertEqual(resp.context['sort'], 'newest')
        self.assertEqual(len(titles), 3)

    def test_search_is_case_insensitive_and_partial(self):
        self.assertEqual(self._titles(q='MOBY')[0], ['Moby Dick'])
        self.assertEqual(self._titles(q='  WONDER ')[0], ['alice in wonderland'])  # trims spaces

    def test_search_and_sort_together(self):
        self.assertEqual(self._titles(q='o', sort='words')[0],
                         ['Moby Dick', 'Zen and Motorcycles', 'alice in wonderland'])

    def test_no_match_shows_message_and_keeps_total(self):
        titles, resp = self._titles(q='xyz')
        self.assertEqual(titles, [])
        self.assertEqual(resp.context['total_documents'], 3)
        self.assertContains(resp, 'No documents match')
        self.assertNotContains(resp, 'No documents yet')

    def test_only_own_documents(self):
        other = User.objects.create_user('l2', 'l2@example.com', 'pw-12345-xyz')
        self._doc('Moby Secret', 100, 0, user=other)
        titles, resp = self._titles(q='moby')
        self.assertEqual(titles, ['Moby Dick'])
        self.assertEqual(resp.context['total_documents'], 3)

    def test_empty_library_shows_first_upload_prompt(self):
        Document.objects.all().delete()
        resp = self.client.get(reverse('dashboard:home'), {'q': 'abc'})
        self.assertContains(resp, 'No documents yet')
        self.assertNotContains(resp, 'library-tools')
