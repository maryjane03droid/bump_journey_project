
from django.urls import path

from .views import (
    CategoryListView,
    ProductListView,
    ProductDetailView,
    CartView,
    AddToCartView,
    CartItemDetailView,
    CreateOrderView,
    OrderListView,
)

urlpatterns = [
    path('categories/', CategoryListView.as_view(), name='shop-categories'),
    path('products/', ProductListView.as_view(), name='shop-products'),
    path('products/<uuid:pk>/', ProductDetailView.as_view(), name='shop-product-detail'),

    path('cart/', CartView.as_view(), name='shop-cart'),
    path('cart/add/', AddToCartView.as_view(), name='shop-cart-add'),
    path('cart/items/<uuid:item_id>/', CartItemDetailView.as_view(), name='shop-cart-item'),

    path('orders/', OrderListView.as_view(), name='shop-orders'),
    path('orders/create/', CreateOrderView.as_view(), name='shop-create-order'),
]
