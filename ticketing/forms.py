from django import forms
from .models import Ticket, Template, Team, Category
from django.utils.translation import gettext_lazy as _
import magic
import logging

logger = logging.getLogger(__name__)

# Maximum file size: 5MB
MAX_FILE_SIZE = 5 * 1024 * 1024

ATTACHMENT_CONTENT_TYPES = [
    'image/jpeg',
    'image/png',
    'application/pdf'
]


class MultipleFileInput(forms.ClearableFileInput):
    """Custom file input widget that allows multiple file selection."""
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Custom file field that handles multiple file uploads."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(
            attrs={'class': 'file-input file-input-bordered w-full'}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        """
        Clean and validate multiple files.

        Args:
            data: File or list of files to validate
            initial: Initial value

        Returns:
            Cleaned file or list of files
        """
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            result = [single_file_clean(d, initial) for d in data]
        else:
            result = single_file_clean(data, initial)
        return result


def clean_attachments(files):
    """
    Validate uploaded attachments for size and type.

    Args:
        files: File or list of files to validate

    Returns:
        Validated files

    Raises:
        ValidationError: If files don't meet requirements
    """
    if not files:
        return files

    if not isinstance(files, list):
        files = [files]

    for file in files:
        # Check file size
        if file.size > MAX_FILE_SIZE:
            raise forms.ValidationError(
                _('File "%(filename)s" is too large. Maximum size is 5MB.'),
                params={'filename': file.name}
            )

        # Check file type using python-magic for security
        try:
            uploaded_content_type = file.content_type
            mg = magic.Magic(mime=True)
            content_type = mg.from_buffer(file.read(1024))
            file.seek(0)

            # Trust magic over browser-reported content type
            if content_type != uploaded_content_type:
                uploaded_content_type = content_type

            if uploaded_content_type not in ATTACHMENT_CONTENT_TYPES:
                raise forms.ValidationError(
                    _('File "%(filename)s" type not supported. Supported types are: .jpg, .png, .pdf'),
                    params={'filename': file.name}
                )
        except Exception as e:
            logger.error(f"Error validating file {file.name}: {e}")
            raise forms.ValidationError(
                _('Error validating file "%(filename)s"'),
                params={'filename': file.name}
            )

    return files


class CommentForm(forms.Form):
    text = forms.CharField(widget=forms.Textarea(
        attrs={'class': 'textarea textarea-bordered h-32', 'placeholder': 'Enter your comment here...'}))
    hidden_from_client = forms.BooleanField(widget=forms.CheckboxInput(
        attrs={'class': 'checkbox checkbox-secondary'}), required=False)

    attachments = MultipleFileField(required=False)

    def clean_attachments(self):
        return clean_attachments(self.cleaned_data.get('attachments'))


class TicketForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ['title', 'description', 'category', 'follow_up_to']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'input input-bordered w-full', 'placeholder': _('Please enter a title'), 'aria-label': _('Title')}),
            'description': forms.Textarea(attrs={'class': 'textarea textarea-bordered h-32 w-full', 'placeholder': _('Please describe your issue'), 'aria-label': _('Description')}),
            'category': forms.Select(attrs={'class': 'select select-bordered w-full'}),
            'follow_up_to': forms.Select(attrs={'class': 'select select-bordered w-full'}),
        }

    def __init__(self, user, *args, **kwargs):
        super(TicketForm, self).__init__(*args, **kwargs)
        self.fields['category'].empty_label = _('General')
        self.fields['follow_up_to'].empty_label = _('No Follow-up')
        self.fields['follow_up_to'].queryset = Ticket.objects.filter(
            status=Ticket.Status.CLOSED, user=user)

    attachments = MultipleFileField(required=False)

    def clean_attachments(self):
        return clean_attachments(self.cleaned_data.get('attachments'))


class TemplateForm(forms.Form):

    template_select = forms.ModelChoiceField(queryset=Template.objects.all(), widget=forms.Select(
        attrs={'class': 'select select-bordered select-sm w-full'}))


class TeamAssignmentForm(forms.Form):
    team_select = forms.ModelChoiceField(queryset=Team.objects.filter(readonly_access=False), empty_label=_('No Team'), required=False, widget=forms.Select(
        attrs={'class': 'select select-bordered select-sm w-full'}))


class CategoryAssignmentForm(forms.Form):
    category_select = forms.ModelChoiceField(queryset=Category.objects.all(), empty_label=_('General'), required=False, widget=forms.Select(
        attrs={'class': 'select select-bordered select-sm w-full'}))
