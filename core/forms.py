from django import forms
from django.conf import settings
from .models import PawUser
from django.utils.translation import gettext_lazy as _


class UserChangeForm(forms.Form):
    """Form for users to update their profile settings."""

    email = forms.EmailField(
        required=True,
        label=_('Email'),
        widget=forms.EmailInput(attrs={'class': 'input input-bordered w-full'})
    )
    profile_picture = forms.ImageField(
        required=False,
        label=_('Profile Picture'),
        widget=forms.FileInput(attrs={'class': 'file-input file-input-bordered w-full'})
    )
    language = forms.ChoiceField(
        choices=settings.LANGUAGES,
        label=_('Language'),
        widget=forms.Select(attrs={'class': 'select select-bordered w-full'})
    )
    telegram_username = forms.CharField(
        required=False,
        label=_('Telegram Username'),
        widget=forms.TextInput(attrs={'class': 'grow', 'placeholder': 'Telegram Username'})
    )
    use_darkmode = forms.BooleanField(
        required=False,
        label=_('Use Dark Mode'),
        widget=forms.CheckboxInput(attrs={'class': 'toggle toggle-secondary'})
    )
    receive_email_notifications = forms.BooleanField(
        required=False,
        label=_('Receive Email Notifications'),
        widget=forms.CheckboxInput(attrs={'class': 'toggle toggle-secondary'})
    )

    class Meta:
        model = PawUser
        fields = ('email', 'profile_picture', 'language', 'telegram_username', 'use_darkmode', 'receive_email_notifications')

USERNAME_REGEX_FIELD = forms.RegexField(
    required=True,
    label=_('Username'),
    max_length=50,
    regex=r'^[a-zA-Z0-9-_@]+$',
    error_messages={
        'required': _('Please enter a username'),
        'invalid': _('Username can only have alphanumeric characters and underscores and dashes (a-z, 0-9, _, -, @)')
    },
    widget=forms.TextInput(
        attrs={'placeholder': _('Username'), 'class': 'input input-bordered w-full'}),
)

class RegisterForm(forms.Form):
    """Form for new user registration with password validation."""

    username = USERNAME_REGEX_FIELD
    email = forms.EmailField(
        required=True,
        label=_('Email'),
        widget=forms.EmailInput(attrs={'class': 'input input-bordered w-full'})
    )
    password = forms.CharField(
        required=True,
        label=_('Password'),
        widget=forms.PasswordInput(attrs={'class': 'input input-bordered w-full'})
    )
    password_confirm = forms.CharField(
        required=True,
        label=_('Confirm Password'),
        widget=forms.PasswordInput(attrs={'class': 'input input-bordered w-full'})
    )

    class Meta:
        model = PawUser
        fields = ('username', 'email', 'password')

    def clean(self):
        """
        Validate registration form data.

        Checks:
        - Passwords match
        - Password length (minimum 10 characters)
        - Username uniqueness
        - Email uniqueness

        Returns:
            Cleaned data dictionary

        Raises:
            ValidationError: If validation fails
        """
        cleaned_data = super(RegisterForm, self).clean()
        password = cleaned_data.get("password")
        password_confirm = cleaned_data.get("password_confirm")

        if password and password_confirm:
            if password != password_confirm:
                raise forms.ValidationError(
                    _("Password and Confirm Password do not match.")
                )
            if len(password) < 10:
                raise forms.ValidationError(
                    _("Password must be at least 10 characters long.")
                )

        username = cleaned_data.get("username")
        if username and PawUser.objects.filter(username=username).exists():
            raise forms.ValidationError(
                _("An account with this username already exists.")
            )

        email = cleaned_data.get("email")
        if email and PawUser.objects.filter(email=email).exists():
            raise forms.ValidationError(
                _("An account with this email already exists.")
            )

        return cleaned_data


class AccountFinishForm(forms.Form):
    """Form for completing account setup after Google SSO registration."""

    username = USERNAME_REGEX_FIELD

    class Meta:
        model = PawUser
        fields = ('username',)

    def clean(self):
        """
        Validate username uniqueness.

        Returns:
            Cleaned data dictionary

        Raises:
            ValidationError: If username already exists
        """
        cleaned_data = super(AccountFinishForm, self).clean()

        username = cleaned_data.get("username")
        if username and PawUser.objects.filter(username=username).exists():
            raise forms.ValidationError(
                _("An account with this username already exists")
            )

        return cleaned_data
