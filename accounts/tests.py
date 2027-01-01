"""Robots and the account e-mails (the Comprehensive Test's LESSONS: robots signing up)."""
import re
import time
from unittest import mock

from django.core import mail, signing
from django.core.cache import caches
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import antibot, views
from .models import User

ADVERT = '*SCAM SERVICE 24/7: https://bad.example/ * * * hs=d93015e8b378d12bab2be825f5b45d4a*'
PASSWORD = 'Strong-pass-123'


def old_stamp(seconds=60):
    return signing.dumps(time.time() - seconds, salt=antibot.SALT)


class NowThread:
    """Runs the e-mail thread at once, so the outbox is complete when the request returns."""

    def __init__(self, target, **kwargs):
        self.start = target


class NameTests(SimpleTestCase):
    def test_names(self):
        for name in ['خطاب', 'م.أحمد عبد الله', "Dr.Ahmed O'Neil-Smith", 'José Núñez', 'राहुल शर्मा', 'eng.ali']:
            self.assertTrue(antibot.looks_like_a_name(name), name)
        for name in [ADVERT, 'Win at myxa.cc now', 'www.example', 'call 0123456789', '***', 'a <b>']:
            self.assertFalse(antibot.looks_like_a_name(name), name)


class AccountMailTests(TestCase):
    def setUp(self):
        caches['counters'].clear()
        patcher = mock.patch('accounts.emails.threading.Thread', NowThread)
        patcher.start()
        self.addCleanup(patcher.stop)

    def register(self, n=1, **changes):
        data = {'email': f'n{n}@x.test', 'password1': PASSWORD, 'password2': PASSWORD, 'privacy_consent': 'on',
                'website': '', 'stamp': old_stamp()}
        return self.client.post(reverse('accounts:register'), {**data, **changes})

    def test_a_person_signs_up_and_confirms(self):
        self.assertEqual(self.register().status_code, 302)
        self.assertEqual([m.to for m in mail.outbox], [['n1@x.test']])
        link = re.search(r'http://testserver(/\S+/verify-email/\S+)', mail.outbox[0].body).group(1)
        self.client.get(link)
        self.assertTrue(User.objects.get(email='n1@x.test').is_email_verified)

    def test_robots_are_refused(self):
        for changes in ({'website': 'https://bad.example'}, {'stamp': ''}, {'stamp': 'forged'}, {'stamp': old_stamp(0)}):
            page = self.register(**changes)
            self.assertContains(page, 'form-errors')
        self.assertFalse(User.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_the_page_carries_a_good_stamp_and_hides_the_trap(self):
        page = self.client.get(reverse('accounts:register')).content.decode()
        self.assertIsNotNone(antibot.stamp_age(re.search(r'name="stamp" value="([^"]+)"', page).group(1)))
        self.assertEqual(page.count('name="website"'), 1)

    def test_one_visitor_cannot_open_many_accounts(self):
        for n in range(views.SIGNUPS_PER_VISITOR):
            self.assertEqual(self.register(n).status_code, 302)
            self.client.logout()
        self.assertEqual(self.register(99).status_code, 429)
        self.assertEqual(User.objects.count(), views.SIGNUPS_PER_VISITOR)

    def test_an_advert_cannot_become_a_name(self):
        self.register()
        user = User.objects.get()
        for field, value in (('first_name', ADVERT), ('last_name', 'myxa.cc'), ('username', 'www.myxa.cc')):
            data = {'username': user.username, 'first_name': '', 'last_name': '', 'phone': '', 'address': '', 'city': ''}
            self.client.post(reverse('accounts:profile'), {**data, field: value})
            user.refresh_from_db()
            self.assertNotEqual(getattr(user, field), value)
        self.client.post(reverse('accounts:profile'), {**data, 'username': user.username, 'first_name': 'سارة'})
        user.refresh_from_db()
        self.assertEqual(user.first_name, 'سارة')

    def test_mail_to_an_unconfirmed_address_never_carries_the_name(self):
        self.register()
        User.objects.update(first_name='Advertname')
        self.client.post(reverse('accounts:resend_verification'))
        self.client.logout()
        self.client.post(reverse('accounts:password_reset'), {'email': 'n1@x.test'})
        self.assertEqual(len(mail.outbox), 3)
        for message in mail.outbox:
            self.assertNotIn('Advertname', message.body + message.alternatives[0][0])

    def test_nobody_can_flood_a_mailbox(self):
        self.register()
        for _ in range(views.VERIFICATIONS_PER_USER + 3):
            self.client.post(reverse('accounts:resend_verification'))
        self.assertEqual(len(mail.outbox), 1 + views.VERIFICATIONS_PER_USER)
        mail.outbox.clear()
        for _ in range(views.RESETS_PER_EMAIL + 3):
            response = self.client.post(reverse('accounts:password_reset'), {'email': 'N1@x.test'})
            self.assertRedirects(response, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), views.RESETS_PER_EMAIL)
