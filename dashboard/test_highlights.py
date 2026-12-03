import json
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Document, Highlight, ReadingProgress

User = get_user_model()
TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class HighlightTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user('h1', 'h1@example.com', 'pw-12345-xyz')
        self.client.login(username='h1', password='pw-12345-xyz')
        path = default_storage.save('documents/hl/doc.txt', ContentFile(b'reading is fun ' * 50))
        self.doc = Document.objects.create(
            user=self.user, title='Doc', file_path=path, file_type='txt', word_count=150)
        ReadingProgress.objects.create(document=self.doc)
        self.create_url = reverse('dashboard:highlight_create', args=[self.doc.pk])

    def _create(self, **extra):
        body = {'start': 0, 'end': 7, 'text': 'reading', 'color': 'green'}
        body.update(extra)
        return self.client.post(self.create_url, json.dumps(body), content_type='application/json')

    def _make(self, **kw):
        defaults = dict(user=self.user, document=self.doc, start_offset=0, end_offset=7, text='reading')
        defaults.update(kw)
        return Highlight.objects.create(**defaults)

    def _url(self, name, h, doc=None):
        return reverse(f'dashboard:{name}', args=[(doc or self.doc).pk, h.pk])

    def test_create_saves_highlight(self):
        resp = self._create()
        self.assertEqual(resp.status_code, 201)
        h = Highlight.objects.get()
        self.assertEqual((h.user, h.document, h.color, h.text), (self.user, self.doc, 'green', 'reading'))
        self.assertEqual(resp.json()['highlight']['id'], h.pk)

    def test_create_requires_login(self):
        self.client.logout()
        self.assertEqual(self._create().status_code, 302)
        self.assertEqual(Highlight.objects.count(), 0)

    def test_create_rejects_bad_data(self):
        for extra in ({'color': 'purple'}, {'start': -1}, {'end': 0}, {'text': '   '},
                      {'text': 'x' * 2001}, {'start': 'abc'}):
            self.assertEqual(self._create(**extra).status_code, 400, extra)
        resp = self.client.post(self.create_url, 'not json', content_type='application/json')
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(Highlight.objects.count(), 0)

    def test_cannot_highlight_other_users_document(self):
        other = User.objects.create_user('h2', 'h2@example.com', 'pw-12345-xyz')
        d = Document.objects.create(user=other, title='x', file_path='x', file_type='txt')
        resp = self.client.post(reverse('dashboard:highlight_create', args=[d.pk]),
                                json.dumps({'start': 0, 'end': 3, 'text': 'abc'}),
                                content_type='application/json')
        self.assertEqual(resp.status_code, 404)

    def test_update_color_and_note(self):
        h = self._make()
        resp = self.client.post(self._url('highlight_update', h),
                                json.dumps({'color': 'blue', 'note': '  remember this  '}),
                                content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        h.refresh_from_db()
        self.assertEqual((h.color, h.note), ('blue', 'remember this'))

    def test_update_rejects_bad_color_and_long_note(self):
        h = self._make()
        url = self._url('highlight_update', h)
        for body in ({'color': 'nope'}, {'note': 'x' * 1001}):
            resp = self.client.post(url, json.dumps(body), content_type='application/json')
            self.assertEqual(resp.status_code, 400)

    def test_delete(self):
        h = self._make()
        resp = self.client.post(self._url('highlight_delete', h))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Highlight.objects.count(), 0)

    def test_cannot_change_or_delete_other_users_highlight(self):
        other = User.objects.create_user('h2', 'h2@example.com', 'pw-12345-xyz')
        odoc = Document.objects.create(user=other, title='x', file_path='x', file_type='txt')
        h = Highlight.objects.create(user=other, document=odoc, start_offset=0, end_offset=3, text='abc')
        resp = self.client.post(self._url('highlight_delete', h, odoc))
        self.assertEqual(resp.status_code, 404)
        resp = self.client.post(self._url('highlight_update', h, odoc), json.dumps({'color': 'pink'}),
                                content_type='application/json')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(Highlight.objects.count(), 1)

    def test_write_endpoints_reject_get(self):
        h = self._make()
        self.assertEqual(self.client.get(self.create_url).status_code, 405)
        self.assertEqual(self.client.get(self._url('highlight_delete', h)).status_code, 405)

    def test_reader_only_includes_own_highlights(self):
        self._make(text='mine')
        other = User.objects.create_user('h2', 'h2@example.com', 'pw-12345-xyz')
        Highlight.objects.create(user=other, document=self.doc, start_offset=0, end_offset=6, text='theirs')
        resp = self.client.get(reverse('dashboard:reader', args=[self.doc.pk]))
        self.assertContains(resp, 'id="highlights-data"')
        self.assertContains(resp, 'mine')
        self.assertNotContains(resp, 'theirs')

    def test_deleting_document_removes_highlights(self):
        self._make()
        self.doc.delete()
        self.assertEqual(Highlight.objects.count(), 0)
