"""Copy documents saved in the local media/ folder up to Supabase Storage.

Run ONCE after you set SUPABASE_URL / SUPABASE_SERVICE_KEY in .env, so documents
uploaded before the switch still open (also on other computers):

    python manage.py upload_local_media            # upload what is missing
    python manage.py upload_local_media --dry-run  # just list what would be uploaded

The database `file_path` values are kept as they are; the files are uploaded under
the same key. Safe to run again: files already in the bucket are skipped.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from dashboard.models import Document
from dashboard.storage import SupabaseStorage


class Command(BaseCommand):
    help = 'Upload documents from the local media/ folder to Supabase Storage.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        if not (settings.SUPABASE_URL and settings.SUPABASE_SERVICE_KEY):
            raise CommandError('Set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env first.')
        remote = SupabaseStorage()
        uploaded = skipped = missing = 0

        for doc in Document.objects.all():
            local = Path(settings.MEDIA_ROOT) / doc.file_path
            if remote.exists(doc.file_path):
                skipped += 1
            elif not local.is_file():
                missing += 1
                self.stdout.write(self.style.WARNING(f'No local file for #{doc.pk} {doc.file_path}'))
            elif options['dry_run']:
                uploaded += 1
                self.stdout.write(f'Would upload {doc.file_path}')
            else:
                status, body = remote._request(
                    'POST', remote._object_url(doc.file_path),
                    data=local.read_bytes(), content_type='application/octet-stream')
                if status == 409 or (status == 400 and b'Duplicate' in body):
                    skipped += 1          # already there (exists() could not tell)
                    continue
                if status not in (200, 201):
                    raise CommandError(f'Upload of {doc.file_path} failed ({status}): {body[:200]!r}')
                uploaded += 1
                self.stdout.write(f'Uploaded {doc.file_path}')

        self.stdout.write(self.style.SUCCESS(
            f'Done: {uploaded} uploaded, {skipped} already in the bucket, {missing} missing locally.'))
