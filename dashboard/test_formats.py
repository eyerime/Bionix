"""PDF / DOCX upload + reading, renaming documents and the dashboard charts."""
import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from docx import Document as DocxDocument

from .models import Document, ReadingSession
from .stats import chart_data

User = get_user_model()
TMP_MEDIA = tempfile.mkdtemp()


def make_pdf(text):
    """Build a tiny one-page PDF containing `text` (empty text = a page with no text)."""
    stream = f'BT /F1 12 Tf 72 720 Td ({text}) Tj ET' if text else ''
    objs = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
        '/Resources << /Font << /F1 5 0 R >> >> >>',
        f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream',
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    out, offsets = b'%PDF-1.4\n', []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f'{i} 0 obj\n{body}\nendobj\n'.encode()
    xref = len(out)
    out += f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode()
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode()
    out += f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
    return out


def make_docx(*paragraphs):
    d = DocxDocument()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class FormatTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user('fmt', 'fmt@example.com', 'pw-12345-xyz')
        self.client.login(username='fmt', password='pw-12345-xyz')

    def _upload(self, name, content):
        return self.client.post(reverse('dashboard:upload'),
                                {'title': '', 'file': SimpleUploadedFile(name, content)})

    # ---- upload
    def test_upload_docx(self):
        resp = self._upload('My Notes.docx', make_docx('alpha beta gamma', 'delta epsilon'))
        self.assertRedirects(resp, reverse('dashboard:home'))
        doc = Document.objects.get()
        self.assertEqual((doc.file_type, doc.word_count, doc.title), ('docx', 5, 'My Notes'))

    def test_upload_pdf(self):
        resp = self._upload('paper.pdf', make_pdf('reading is a skill'))
        self.assertRedirects(resp, reverse('dashboard:home'))
        doc = Document.objects.get()
        self.assertEqual((doc.file_type, doc.word_count), ('pdf', 4))

    def test_pdf_without_text_is_rejected(self):
        resp = self._upload('scan.pdf', make_pdf(''))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No readable text')
        self.assertEqual(Document.objects.count(), 0)

    def test_corrupt_files_are_rejected(self):
        for name in ('bad.pdf', 'bad.docx'):
            resp = self._upload(name, b'this is not a real file')
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'could not be read')
        self.assertEqual(Document.objects.count(), 0)

    def test_filename_with_spaces_and_unicode_is_stored_safely(self):
        self._upload('Café Menu (final).txt', b'one two')
        path = Document.objects.get().file_path
        self.assertTrue(path.startswith(f'documents/{self.user.id}/'))
        self.assertRegex(path, r'^[A-Za-z0-9_./-]+$')

    # ---- reading
    def test_reader_shows_docx_and_pdf_text(self):
        self._upload('a.docx', make_docx('zebra stripes'))
        self._upload('b.pdf', make_pdf('giraffe necks'))
        # default intensity 0.5 bolds the first half of each word
        for doc, bolded in zip(Document.objects.order_by('pk'), ('<b>zeb</b>ra', '<b>gira</b>ffe')):
            resp = self.client.get(reverse('dashboard:reader', args=[doc.pk]))
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, bolded)

    # ---- rename
    def test_rename_document(self):
        self._upload('x.txt', b'one two three')
        doc = Document.objects.get()
        resp = self.client.post(reverse('dashboard:edit_document', args=[doc.pk]),
                                {'title': '  Better title  '})
        self.assertRedirects(resp, reverse('dashboard:home'))
        doc.refresh_from_db()
        self.assertEqual(doc.title, 'Better title')

    def test_rename_rejects_blank_title(self):
        self._upload('x.txt', b'one two')
        doc = Document.objects.get()
        resp = self.client.post(reverse('dashboard:edit_document', args=[doc.pk]), {'title': '   '})
        self.assertEqual(resp.status_code, 200)
        doc.refresh_from_db()
        self.assertEqual(doc.title, 'x')

    def test_cannot_rename_other_users_document(self):
        other = User.objects.create_user('o', 'o@example.com', 'pw-12345-xyz')
        doc = Document.objects.create(user=other, title='t', file_path='x', file_type='txt')
        resp = self.client.post(reverse('dashboard:edit_document', args=[doc.pk]), {'title': 'hack'})
        self.assertEqual(resp.status_code, 404)

    def test_rename_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse('dashboard:edit_document', args=[1]))
        self.assertEqual(resp.status_code, 302)


class ChartTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('chart', 'c@example.com', 'pw-12345-xyz')
        self.client.login(username='chart', password='pw-12345-xyz')
        self.doc = Document.objects.create(
            user=self.user, title='D', file_path='x', file_type='txt', word_count=1000)

    def _session(self, days_ago, words, wpm):
        start = timezone.now() - timedelta(days=days_ago)
        return ReadingSession.objects.create(
            user=self.user, document=self.doc, started_at=start, ended_at=start,
            duration_seconds=60, words_read=words, reading_speed_wpm=wpm)

    def test_empty_charts(self):
        data = chart_data(self.user)
        self.assertFalse(data['has_daily'])
        self.assertFalse(data['has_speed'])
        self.assertEqual(len(data['daily_bars']), 14)
        resp = self.client.get(reverse('dashboard:home'))
        self.assertContains(resp, 'No reading in the last 14 days')

    def test_daily_words_and_speed(self):
        self._session(0, 400, 300)
        self._session(1, 200, 250)
        self._session(40, 999, 500)          # too old for the daily chart
        data = chart_data(self.user)
        self.assertTrue(data['has_daily'])
        self.assertEqual(data['daily_bars'][-1]['words'], 400)    # today is the last bar
        self.assertEqual(data['daily_bars'][-1]['height'], 100)
        self.assertEqual(data['daily_bars'][-2]['words'], 200)
        self.assertEqual(sum(b['words'] for b in data['daily_bars']), 600)
        self.assertEqual([d['wpm'] for d in data['speed_dots']], [500, 250, 300])  # oldest first
        resp = self.client.get(reverse('dashboard:home'))
        self.assertContains(resp, 'Words read per day')
        self.assertContains(resp, '<polyline')

    def test_charts_only_use_own_sessions(self):
        other = User.objects.create_user('o2', 'o2@example.com', 'pw-12345-xyz')
        ReadingSession.objects.create(
            user=other, document=Document.objects.create(
                user=other, title='O', file_path='o', file_type='txt'),
            started_at=timezone.now(), duration_seconds=60, words_read=999, reading_speed_wpm=400)
        self.assertFalse(chart_data(self.user)['has_daily'])
