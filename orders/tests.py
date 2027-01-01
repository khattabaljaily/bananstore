"""Robots and the checkout: the order e-mail goes to any address typed, and an order takes stock."""
from unittest import mock

from django.core import mail
from django.core.cache import caches
from django.test import TestCase
from django.urls import reverse

from accounts.tests import NowThread
from cart.models import Cart
from products.models import Category, Product, Variant

from . import views
from .models import Order

PUBLIC_IP = '8.8.8.8'


class CheckoutRobotTests(TestCase):
    def setUp(self):
        caches['counters'].clear()
        for target, new in (('orders.emails.threading.Thread', NowThread), ('accounts.geoip.urllib.request.urlopen', mock.Mock(side_effect=OSError))):
            patcher = mock.patch(target, new)
            patcher.start()
            self.addCleanup(patcher.stop)
        product = Product.objects.create(category=Category.objects.create(name='C'), name='Cable', price=10)
        self.variant = Variant.objects.create(product=product, stock=500)

    def order(self, email='buyer@x.test', ip=PUBLIC_IP, **changes):
        self.client.get(reverse('cart:detail'))
        cart, _ = Cart.objects.get_or_create(session_key=self.client.session.session_key)
        cart.items.get_or_create(variant=self.variant, defaults={'quantity': 1})
        data = {'full_name': 'سارة علي / شركة النور', 'email': email, 'phone': '+974 5555 5555', 'address': 'Zone 45, Street 250, Bldg 57',
                'city': 'Doha', 'website': '', 'payment_method': 'cod'}
        return self.client.post(reverse('orders:checkout'), {**data, **changes}, REMOTE_ADDR=ip)

    def to_buyer(self):
        return [m for m in mail.outbox if m.to == ['buyer@x.test']]

    def test_a_real_order_goes_through(self):
        for address in ('شارع الستين، مبنى 12، قرب م.أحمد', 'Villa 3 https://maps.app.goo.gl/AbC123xyz',
                        'https://www.google.com/maps/place/25.2,51.5'):
            self.assertEqual(self.order(address=address).status_code, 302, address)
        self.assertEqual(Order.objects.count(), 3)
        self.assertEqual(len(self.to_buyer()), 3)

    def test_an_advert_or_a_robot_gets_no_order_no_mail_and_no_stock(self):
        for changes in ({'full_name': '*SCAM https://bad.example*'}, {'full_name': 'Win at myxa.cc'}, {'full_name': 'call 0123456789'},
                        {'address': 'visit www.bad.example'}, {'address': 'https://maps.app.goo.gl/x https://bad.example'},
                        {'city': 'bad.com'}, {'phone': 'bad.com'}, {'website': 'x'}):
            page = self.order(**changes)
            self.assertContains(page, 'form-errors', msg_prefix=str(changes))
        self.variant.refresh_from_db()
        self.assertEqual((Order.objects.count(), len(mail.outbox), self.variant.stock), (0, 0, 500))

    def test_one_visitor_cannot_empty_the_stock(self):
        for n in range(views.ORDERS_PER_VISITOR):
            self.assertEqual(self.order(email=f'n{n}@x.test').status_code, 302)
        self.assertEqual(self.order(email='last@x.test').status_code, 429)
        self.assertEqual(Order.objects.count(), views.ORDERS_PER_VISITOR)
        self.assertEqual(self.order(email='other@x.test', ip='1.1.1.1').status_code, 302)

    def test_shoppers_behind_a_silent_proxy_do_not_share_a_count(self):
        for n in range(views.ORDERS_PER_VISITOR + 2):
            self.assertEqual(self.order(email=f'n{n}@x.test', ip='127.0.0.1').status_code, 302)

    def test_one_mailbox_cannot_be_flooded(self):
        for n in range(views.ORDERS_PER_EMAIL + 2):
            self.order(ip=f'8.8.8.{n + 1}')
        self.assertEqual(len(self.to_buyer()), views.ORDERS_PER_EMAIL)
