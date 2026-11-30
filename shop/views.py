
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Category, Product, Cart, CartItem, Order, OrderItem
from .serializers import (
    CategorySerializer,
    ProductSerializer,
    CartSerializer,
    CartItemSerializer,
    OrderSerializer,
)


# Browse product categories
class CategoryListView(generics.ListAPIView):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [permissions.AllowAny]


# Browse and search products
class ProductListView(generics.ListAPIView):
    serializer_class = ProductSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        queryset = Product.objects.filter(
            is_active=True
        ).select_related('category')

        search = self.request.query_params.get('search')
        category = self.request.query_params.get('category')

        if search:
            queryset = queryset.filter(name__icontains=search)

        if category:
            queryset = queryset.filter(category_id=category)

        return queryset


# View an individual product
class ProductDetailView(generics.RetrieveAPIView):
    queryset = Product.objects.filter(is_active=True)
    serializer_class = ProductSerializer
    permission_classes = [permissions.AllowAny]


# View the logged-in user's cart
class CartView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        cart, created = Cart.objects.get_or_create(
            user=request.user
        )

        return Response(CartSerializer(cart).data)


# Add a product to the cart
class AddToCartView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = CartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        product_id = serializer.validated_data['product_id']
        quantity = serializer.validated_data['quantity']

        product = get_object_or_404(
            Product,
            id=product_id,
            is_active=True
        )

        if quantity > product.stock:
            return Response(
                {'error': 'Requested quantity is unavailable.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        cart, created = Cart.objects.get_or_create(
            user=request.user
        )

        item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            defaults={'quantity': quantity}
        )

        if not created:
            new_quantity = item.quantity + quantity

            if new_quantity > product.stock:
                return Response(
                    {'error': 'Not enough stock available.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            item.quantity = new_quantity
            item.save()

        return Response(
            CartItemSerializer(item).data,
            status=status.HTTP_201_CREATED
        )


# Update or remove a cart item
class CartItemDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, item_id):
        cart = get_object_or_404(
            Cart,
            user=request.user
        )

        item = get_object_or_404(
            CartItem,
            id=item_id,
            cart=cart
        )

        quantity = request.data.get('quantity')

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity < 1
        ):
            return Response(
                {'error': 'Quantity must be a positive whole number.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if quantity > item.product.stock:
            return Response(
                {'error': 'Requested quantity is unavailable.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        item.quantity = quantity
        item.save()

        return Response(CartItemSerializer(item).data)

    def delete(self, request, item_id):
        cart = get_object_or_404(
            Cart,
            user=request.user
        )

        item = get_object_or_404(
            CartItem,
            id=item_id,
            cart=cart
        )

        item.delete()

        return Response(
            status=status.HTTP_204_NO_CONTENT
        )


# Place an order
class CreateOrderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @transaction.atomic
    def post(self, request):

        shipping_address = request.data.get('shipping_address')
        phone_number = request.data.get('phone_number')

        if not shipping_address or not phone_number:
            return Response(
                {
                    'error': (
                        'Shipping address and phone number are required.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Lock the customer's cart during checkout
        cart = get_object_or_404(
            Cart.objects.select_for_update(),
            user=request.user
        )

        cart_items = list(
            cart.items.select_related('product').all()
        )

        if not cart_items:
            return Response(
                {'error': 'Your cart is empty.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Lock all involved products in a consistent order
        product_ids = {
            item.product_id for item in cart_items
        }

        products = Product.objects.select_for_update().filter(
            id__in=product_ids
        ).order_by('id')

        locked_products = {
            product.id: product for product in products
        }

        total = 0

        # Validate stock and calculate the total
        for item in cart_items:
            product = locked_products.get(item.product_id)

            if (
                product is None
                or not product.is_active
                or item.quantity > product.stock
            ):
                return Response(
                    {
                        'error': (
                            f'{item.product.name} is unavailable '
                            'in the requested quantity.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            total += product.price * item.quantity

        # Create the order
        order = Order.objects.create(
            user=request.user,
            shipping_address=shipping_address,
            phone_number=phone_number,
            total_amount=total
        )

        # Create order items and deduct product stock
        for item in cart_items:
            product = locked_products[item.product_id]

            OrderItem.objects.create(
                order=order,
                product=product,
                product_name=product.name,
                unit_price=product.price,
                quantity=item.quantity
            )

            product.stock -= item.quantity

            product.save(
                update_fields=['stock']
            )

        # Empty the cart after successful checkout
        cart.items.all().delete()

        return Response(
            OrderSerializer(order).data,
            status=status.HTTP_201_CREATED
        )


# View the logged-in user's orders
class OrderListView(generics.ListAPIView):
    serializer_class = OrderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Order.objects.filter(
            user=self.request.user
        ).prefetch_related(
            'items'
        ).order_by('-created_at')
