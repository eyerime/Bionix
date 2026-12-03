import os

from django import forms

ALLOWED_EXTENSIONS = ('.txt', '.md', '.pdf', '.docx', '.epub')
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB


class UploadForm(forms.Form):
    title = forms.CharField(
        max_length=255, required=False,
        widget=forms.TextInput(attrs={
            'class': 'input', 'placeholder': 'Title (optional, defaults to file name)'}),
    )
    file = forms.FileField(
        widget=forms.ClearableFileInput(attrs={
            'class': 'input', 'accept': ','.join(ALLOWED_EXTENSIONS)}),
    )

    def clean_file(self):
        f = self.cleaned_data['file']
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise forms.ValidationError('Only .txt, .md, .pdf, .docx and .epub files are supported.')
        if f.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError('File is too large (max 5 MB).')
        if f.size == 0:
            raise forms.ValidationError('That file is empty.')
        return f


class EditDocumentForm(forms.Form):
    title = forms.CharField(
        max_length=255, label='Title',
        widget=forms.TextInput(attrs={'class': 'input', 'placeholder': 'Title'}),
    )

    def clean_title(self):
        title = self.cleaned_data['title'].strip()
        if not title:
            raise forms.ValidationError('The title cannot be blank.')
        return title
