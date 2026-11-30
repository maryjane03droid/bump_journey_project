
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Category, Product, Cart, CartItem, Order, OrderItem


User = get_user_model()


class ShopOrderTests(APITestCase):

    def setUp(self):
        # Create a patient account
        self.patient = User.objects.create_user(
            username='shop_patient',
            password='password123',
            role='PATIENT'
        )

        self.client.force_authenticate(user=self.patient)

        # Create a product category
        self.category = Category.objects.create(
            name='Baby Care',
            description='Products for baby care'
        )

        # Create a product
        self.product = Product.objects.create(
            category=self.category,
            name='Baby Lotion',
            description='Baby moisturizing lotion',
            price=Decimal('150.00'),
            stock=10,
            is_active=True
        )

        # Create the patient's cart
        self.cart = Cart.objects.create(
            user=self.patient
        )

        self.checkout_url = reverse('shop-create-order')

    def add_product_to_cart(self, quantity):
        return CartItem.objects.create(
            cart=self.cart,
            product=self.product,
            quantity=quantity
        )

    def checkout(self):
        return self.client.post(
            self.checkout_url,
            {
                'shipping_address': 'Karatina, Kenya',
                'phone_number': '0712345678'
            },
            format='json'
        )

    def test_successful_order_deducts_product_stock(self):
        self.add_product_to_cart(2)

        response = self.checkout()

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.product.refresh_from_db()

        self.assertEqual(self.product.stock, 8)

    def test_order_total_is_calculated_correctly(self):
        self.add_product_to_cart(2)

        response = self.checkout()

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            Decimal(str(response.data['total_amount'])),
            Decimal('300.00')
        )

    def test_cart_is_cleared_after_successful_order(self):
        self.add_product_to_cart(2)

        response = self.checkout()

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            self.cart.items.count(),
            0
        )

    def test_insufficient_stock_prevents_order(self):
        self.product.stock = 2
        self.product.save()

        self.add_product_to_cart(3)

        response = self.checkout()

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST
        )

        self.product.refresh_from_db()

        self.assertEqual(self.product.stock, 2)
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(OrderItem.objects.count(), 0)
        self.assertEqual(self.cart.items.count(), 1)

    def test_order_is_created_for_authenticated_patient(self):
        self.add_product_to_cart(1)

        response = self.checkout()

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            Order.objects.count(),
            1
        )

        order = Order.objects.get()

        self.assertEqual(order.user, self.patient)
        self.assertEqual(order.payment_status, 'UNPAID')
        self.assertEqual(order.status, 'PENDING')
