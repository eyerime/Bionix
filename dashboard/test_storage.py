"""SupabaseStorage talks to Supabase over HTTP; here the HTTP layer is faked."""
import io
import urllib.error
from unittest import mock

from django.core.files.base import ContentFile
from django.test import SimpleTestCase

from .storage import SupabaseStorage


class FakeResponse(io.BytesIO):
    def __init__(self, body=b'', status=200):
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def make_storage():
    return SupabaseStorage(url='https://abc.supabase.co/', key='SECRET', bucket='documents')


class SupabaseStorageTests(SimpleTestCase):
    def test_save_posts_bytes_with_auth_and_returns_unique_name(self):
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen['url'], seen['method'] = req.full_url, req.get_method()
            seen['auth'], seen['data'] = req.get_header('Authorization'), req.data
            return FakeResponse(b'{"Key":"ok"}')

        with mock.patch('urllib.request.urlopen', fake_urlopen):
            name = make_storage().save('documents/7/notes.txt', ContentFile(b'hello'))

        self.assertRegex(name, r'^documents/7/[0-9a-f]{8}_notes\.txt$')
        self.assertEqual(seen['method'], 'POST')
        self.assertEqual(seen['url'], f'https://abc.supabase.co/storage/v1/object/documents/{name}')
        self.assertEqual(seen['auth'], 'Bearer SECRET')
        self.assertEqual(seen['data'], b'hello')

    def test_open_returns_content(self):
        with mock.patch('urllib.request.urlopen', lambda req, timeout=None: FakeResponse(b'body')):
            self.assertEqual(make_storage().open('documents/7/a.txt').read(), b'body')

    def test_open_missing_raises_file_not_found(self):
        err = urllib.error.HTTPError('u', 404, 'nf', {}, io.BytesIO(b'{}'))
        with mock.patch('urllib.request.urlopen', mock.Mock(side_effect=err)):
            with self.assertRaises(FileNotFoundError):
                make_storage().open('documents/7/missing.txt')

    def test_upload_failure_raises_oserror(self):
        err = urllib.error.HTTPError('u', 403, 'forbidden', {}, io.BytesIO(b'denied'))
        with mock.patch('urllib.request.urlopen', mock.Mock(side_effect=err)):
            with self.assertRaises(OSError):
                make_storage().save('documents/7/a.txt', ContentFile(b'x'))

    def test_network_down_raises_oserror(self):
        with mock.patch('urllib.request.urlopen',
                        mock.Mock(side_effect=urllib.error.URLError('offline'))):
            with self.assertRaises(OSError):
                make_storage().exists('documents/7/a.txt')

    def test_exists_and_delete(self):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req.get_method())
            return FakeResponse(b'')

        with mock.patch('urllib.request.urlopen', fake_urlopen):
            s = make_storage()
            self.assertTrue(s.exists('documents/7/a.txt'))
            s.delete('documents/7/a.txt')
        self.assertEqual(calls, ['HEAD', 'DELETE'])

    def test_delete_of_missing_object_is_not_an_error(self):
        err = urllib.error.HTTPError('u', 404, 'nf', {}, io.BytesIO(b'{}'))
        with mock.patch('urllib.request.urlopen', mock.Mock(side_effect=err)):
            make_storage().delete('documents/7/gone.txt')   # must not raise
