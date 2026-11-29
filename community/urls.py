
from django.urls import path

from .views import (
    CommunityCategoryListView,
    PostListCreateView,
    PostDetailView,
    CommentListCreateView,
    PostLikeView,
    BlogListView,
    BlogDetailView,
    BlogCreateView,
    CommunityReportCreateView,
    CommunityReportListView,
)

urlpatterns = [
    path('categories/', CommunityCategoryListView.as_view()),
    path('posts/', PostListCreateView.as_view()),
    path('posts/<uuid:pk>/', PostDetailView.as_view()),
    path('posts/<uuid:post_id>/comments/', CommentListCreateView.as_view()),
    path('posts/<uuid:post_id>/like/', PostLikeView.as_view()),

    path('blogs/', BlogListView.as_view()),
    path('blogs/create/', BlogCreateView.as_view()),
    path('blogs/<uuid:pk>/', BlogDetailView.as_view()),

    path('reports/', CommunityReportCreateView.as_view()),
    path('moderation/reports/', CommunityReportListView.as_view()),
]
