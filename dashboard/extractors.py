"""Turn an uploaded file (txt / md / pdf / docx / epub) into plain text for the reader."""
import io
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree

SUPPORTED_TYPES = ('txt', 'md', 'pdf', 'docx', 'epub')


class ExtractionError(Exception):
    """The file could not be read as the type it claims to be."""


_PRIVATE_USE = re.compile('[\ue000-\uf8ff]')
_BULLET_AT_LINE_START = re.compile('^[ \\t]*[\ue000-\uf8ff]\\s*', re.MULTILINE)


def _reflow(text):
    """Rebuild paragraphs from a PDF's hard-wrapped lines.

    PDFs store text line by line, so a sentence is cut wherever the line ended.
    Lines are joined back into paragraphs; a new paragraph starts at a blank line,
    at a bullet, or when a sentence ends and the next line starts with a capital.
    Symbol-font bullets (private-use glyphs that browsers show as empty boxes)
    become "•". This is a heuristic, not perfect for every layout.
    """
    text = text.replace('\r', '')
    text = _BULLET_AT_LINE_START.sub('• ', text)
    text = _PRIVATE_USE.sub('', text)
    text = re.sub(r'(\w)-\n(?=[a-z])', r'\1', text)      # re-join hyphenated words

    paragraphs, current = [], ''
    for line in (ln.strip() for ln in text.split('\n')):
        if not line:
            if current:
                paragraphs.append(current)
            current = ''
        elif not current:
            current = line
        elif line.startswith('• ') or (
                current.endswith(('.', '!', '?', ':', '"', '\u201d'))
                and (line[0].isupper() or line[0].isdigit())):
            paragraphs.append(current)
            current = line
        else:
            current += ' ' + line
    if current:
        paragraphs.append(current)
    return '\n\n'.join(paragraphs)


def _from_pdf(raw):
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise ExtractionError('That PDF is password-protected.')
        pages = [(page.extract_text() or '').strip() for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:  # pypdf raises many different error types
        raise ExtractionError('That PDF could not be read.') from exc
    return _reflow('\n\n'.join(p for p in pages if p))


def _from_docx(raw):
    from docx import Document as DocxDocument
    try:
        doc = DocxDocument(io.BytesIO(raw))
    except Exception as exc:
        raise ExtractionError('That Word file could not be read.') from exc
    return '\n\n'.join(p.text.strip() for p in doc.paragraphs if p.text.strip())


# ------------------------------------------------------------------ epub --
# An EPUB is a zip of XHTML chapters. META-INF/container.xml points at the .opf
# package file, whose "spine" lists the chapters in reading order. Standard library
# only, so no new dependency is needed.

MAX_EPUB_BYTES = 30 * 1024 * 1024   # total unzipped size we are willing to read
_HTML_TYPES = ('application/xhtml+xml', 'text/html')
_EPUB_SKIP = {'head', 'script', 'style', 'svg', 'nav'}
_EPUB_BLOCKS = {
    'p', 'div', 'br', 'li', 'ul', 'ol', 'blockquote', 'section', 'article', 'pre', 'hr',
    'tr', 'table', 'figure', 'figcaption', 'dt', 'dd', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
}


class _ChapterText(HTMLParser):
    """Collects the text of one XHTML chapter as a list of paragraphs."""

    def __init__(self):
        super().__init__()
        self.paragraphs, self._buf, self._skip = [], [], 0

    def _flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self._buf)).strip()
        if text:
            self.paragraphs.append(text)
        self._buf = []

    def handle_starttag(self, tag, attrs):
        if tag in _EPUB_SKIP:
            self._skip += 1
        elif tag in _EPUB_BLOCKS:
            self._flush()

    def handle_endtag(self, tag):
        if tag in _EPUB_SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in _EPUB_BLOCKS:
            self._flush()

    def handle_data(self, data):
        if not self._skip:
            self._buf.append(data)

    def close(self):
        super().close()
        self._flush()


def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _from_epub(raw):
    error = ExtractionError('That EPUB could not be read.')
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
        if sum(i.file_size for i in zf.infolist()) > MAX_EPUB_BYTES:
            raise ExtractionError('That EPUB is too large to open.')

        container = ElementTree.fromstring(zf.read('META-INF/container.xml'))
        opf_path = next(e.get('full-path') for e in container.iter() if _local(e.tag) == 'rootfile')
        opf = ElementTree.fromstring(zf.read(opf_path))

        manifest = {e.get('id'): (e.get('href'), e.get('media-type'))
                    for e in opf.iter() if _local(e.tag) == 'item'}
        spine = [e.get('idref') for e in opf.iter()
                 if _local(e.tag) == 'itemref' and e.get('linear') != 'no']
        base = posixpath.dirname(opf_path)

        paragraphs = []
        for idref in spine:
            href, media_type = manifest.get(idref, (None, None))
            if not href or media_type not in _HTML_TYPES:
                continue
            path = posixpath.normpath(posixpath.join(base, unquote(href.split('#')[0])))
            try:
                html = zf.read(path).decode('utf-8', errors='replace')
            except KeyError:
                continue
            parser = _ChapterText()
            parser.feed(html)
            parser.close()
            paragraphs.extend(parser.paragraphs)
    except ExtractionError:
        raise
    except Exception as exc:   # bad zip, bad XML, missing container...
        raise error from exc

    if not paragraphs:
        raise ExtractionError('No readable text was found in that EPUB '
                              '(it may be copy-protected).')
    return '\n\n'.join(paragraphs)


def extract_text(file_type, raw):
    """Return the readable text of `raw` (bytes) for the given file type."""
    file_type = (file_type or '').lower().lstrip('.')
    if file_type == 'pdf':
        return _from_pdf(raw)
    if file_type == 'docx':
        return _from_docx(raw)
    if file_type == 'epub':
        return _from_epub(raw)
    return raw.decode('utf-8', errors='replace')   # txt / md
