"""Keeps robots out of the sign-up form, and adverts out of the names our e-mails carry (same rules as Wakeel, 2026-12-31).

Two signs a person never notices: a field only robots fill, and a form sent faster than anyone can type. The limit per
visitor is in the view."""
import re
import time
import unicodedata

from django import forms
from django.core import signing

SALT = 'signup-form'
MIN_SECONDS = 3
NAME_MAX = 80
# Letters, marks, digits and spaces of any language, and the punctuation found in real names: Dr. O'Neil-Smith, Jr (Sam) & Co
NAME_PUNCTUATION = set(".,'’‘`-‐–،()&\u200c\u200d\u200e\u200f")
LINK = re.compile(r'https?|www\.|[\w-]\.(com|net|org|cc|info|biz|xyz|top|site|online|shop|club|link|click|live|pro|ru|cn|io|me|ly|co)\b',
                  re.IGNORECASE)

# Shoppers put their location in the address this way.
MAP_LINK = re.compile(r'https?://(maps\.app\.goo\.gl|goo\.gl/maps|maps\.google\.com|(www\.)?google\.com/maps)[/?]\S*', re.IGNORECASE)


def has_link(text):
    """A link other than one to Google Maps."""
    return bool(LINK.search(MAP_LINK.sub(' ', text)))


def new_stamp():
    return signing.dumps(time.time(), salt=SALT)


def stamp_age(stamp):
    """Seconds since the form was shown, or None when the stamp is missing or not ours."""
    try:
        return time.time() - signing.loads(stamp or '', salt=SALT)
    except (signing.BadSignature, TypeError):
        return None


def looks_like_a_name(text):
    if len(text) > NAME_MAX or LINK.search(text) or re.search(r'\d{5}', text):
        return False
    if not any(unicodedata.category(c)[0] == 'L' for c in text):
        return False
    return all(c in NAME_PUNCTUATION or c == ' ' or unicodedata.category(c)[0] in 'LMN' for c in text)


class AntiBotMixin:
    """Put before the form's own base class. The template includes `accounts/_antibot.html` inside the <form>.
    The two inputs are not form fields, so a template that loops over the fields does not show them."""

    def fresh_stamp(self):
        """The stamp for the page: the one already sent when it is ours, so a second try does not wait again."""
        sent = self.data.get('stamp') if self.is_bound else None
        return sent if stamp_age(sent) is not None else new_stamp()

    def clean(self):
        cleaned = super().clean()
        age = stamp_age(self.data.get('stamp'))
        if self.data.get('website') or age is None or age < MIN_SECONDS:
            raise forms.ValidationError('The form could not be sent. Wait a few seconds and try again.', code='robot')
        return cleaned


def clean_changed_name(form, field):
    """For a profile form: a changed name must look like a name. An old value is left alone."""
    value = form.cleaned_data[field]
    if value and field in form.changed_data and not looks_like_a_name(value):
        raise forms.ValidationError('Enter your name only, without links or symbols.')
    return value
