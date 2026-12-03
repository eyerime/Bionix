import io
import shutil
import tempfile
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .extractors import ExtractionError, extract_text
from .models import Document

CONTAINER = (
    '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
    'version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>')


def make_epub(chapters, spine_order=None):
    """Build a tiny EPUB in memory. `spine_order` lets a test shuffle the reading order."""
    items = ''.join(
        f'<item id="c{i}" href="Text/ch {i}.xhtml" media-type="application/xhtml+xml"/>'
        for i in range(len(chapters)))
    order = spine_order if spine_order is not None else range(len(chapters))
    spine = ''.join(f'<itemref idref="c{i}"/>' for i in order)
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           f'<manifest>{items}</manifest><spine>{spine}</spine></package>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', CONTAINER)
        z.writestr('OEBPS/content.opf', opf)
        for i, body in enumerate(chapters):
            z.writestr(f'OEBPS/Text/ch {i}.xhtml', f'<html><head><title>x</title></head><body>{body}</body></html>')
    return buf.getvalue()


class EpubExtractorTests(SimpleTestCase):
    def test_reads_text_in_spine_order(self):
        raw = make_epub(['<p>First chapter.</p>', '<p>Second chapter.</p>'], spine_order=[1, 0])
        self.assertEqual(extract_text('epub', raw), 'Second chapter.\n\nFirst chapter.')

    def test_tags_entities_and_scripts(self):
        raw = make_epub(['<h1>Title</h1><p>A <i>dark</i> &amp; stormy<br/>night.</p><script>bad()</script>'])
        self.assertEqual(extract_text('epub', raw), 'Title\n\nA dark & stormy\n\nnight.')

    def test_not_a_zip_is_an_error(self):
        with self.assertRaises(ExtractionError):
            extract_text('epub', b'definitely not an epub')

    def test_no_text_is_an_error(self):
        with self.assertRaises(ExtractionError):
            extract_text('epub', make_epub(['<p>   </p>']))


TMP_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class EpubUploadTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def test_upload_epub_creates_document(self):
        user = get_user_model().objects.create_user('ep', 'ep@example.com', 'pw-12345-xyz')
        self.client.login(username='ep', password='pw-12345-xyz')
        raw = make_epub(['<p>one two three four five</p>'])
        resp = self.client.post(reverse('dashboard:upload'), {
            'title': '', 'file': SimpleUploadedFile('book.epub', raw)})
        self.assertRedirects(resp, reverse('dashboard:home'))
        doc = Document.objects.get(user=user)
        self.assertEqual((doc.file_type, doc.word_count, doc.title), ('epub', 5, 'book'))
