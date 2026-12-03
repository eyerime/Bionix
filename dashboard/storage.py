"""Supabase Storage backend, so uploaded files live in the cloud, not on one PC.

Enabled automatically when SUPABASE_URL and SUPABASE_SERVICE_KEY are set in .env
(see settings.py). Without them, Django's normal local `media/` storage is used.
Uses only the standard library (urllib), so there is nothing extra to install.
"""
import urllib.error
import urllib.parse
import urllib.request
import uuid

from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class SupabaseStorage(Storage):
    def __init__(self, url=None, key=None, bucket=None):
        if not (url and key and bucket):
            from django.conf import settings
            url = url or settings.SUPABASE_URL
            key = key or settings.SUPABASE_SERVICE_KEY
            bucket = bucket or settings.SUPABASE_BUCKET
        self.base_url = url.rstrip('/')
        self.key = key
        self.bucket = bucket

    # -- helpers -----------------------------------------------------------
    def _object_url(self, name, authenticated=False):
        quoted = urllib.parse.quote(name.lstrip('/'))
        middle = 'object/authenticated' if authenticated else 'object'
        return f'{self.base_url}/storage/v1/{middle}/{self.bucket}/{quoted}'

    def _request(self, method, url, data=None, content_type=None):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header('Authorization', f'Bearer {self.key}')
        req.add_header('apikey', self.key)
        if content_type:
            req.add_header('Content-Type', content_type)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
        except urllib.error.URLError as exc:
            raise OSError(f'Could not reach Supabase Storage: {exc.reason}') from exc

    # -- Storage API -------------------------------------------------------
    def get_available_name(self, name, max_length=None):
        # A random prefix makes every key unique, so we never need an exists() check.
        directory, _, filename = name.replace('\\', '/').rpartition('/')
        unique = f'{uuid.uuid4().hex[:8]}_{filename}'
        return f'{directory}/{unique}' if directory else unique

    def _save(self, name, content):
        content.seek(0)
        status, body = self._request(
            'POST', self._object_url(name), data=content.read(),
            content_type='application/octet-stream')
        if status not in (200, 201):
            raise OSError(f'Supabase upload failed ({status}): {body[:200]!r}')
        return name

    def _open(self, name, mode='rb'):
        status, body = self._request('GET', self._object_url(name, authenticated=True))
        if status != 200:
            raise FileNotFoundError(f'{name} not found in Supabase Storage ({status})')
        return ContentFile(body, name=name)

    def exists(self, name):
        status, _ = self._request('HEAD', self._object_url(name, authenticated=True))
        return status == 200

    def delete(self, name):
        status, body = self._request('DELETE', self._object_url(name))
        if status not in (200, 204, 400, 404):   # missing object = already gone
            raise OSError(f'Supabase delete failed ({status}): {body[:200]!r}')

    def size(self, name):
        return len(self._open(name).read())

    def url(self, name):
        raise NotImplementedError('Files are private; the app reads them through storage.')
