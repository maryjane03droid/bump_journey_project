
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    CommunityCategory,
    Post,
    Comment,
    PostLike,
    BlogArticle,
    CommunityReport,
)

from .serializers import (
    CommunityCategorySerializer,
    PostSerializer,
    CommentSerializer,
    BlogArticleSerializer,
    CommunityReportSerializer,
)


def is_admin(user):
    return user.is_authenticated and (
        user.is_superuser or user.role == 'ADMIN'
    )


# Community categories
class CommunityCategoryListView(generics.ListAPIView):
    queryset = CommunityCategory.objects.all()
    serializer_class = CommunityCategorySerializer
    permission_classes = [permissions.AllowAny]


# Discussions
class PostListCreateView(generics.ListCreateAPIView):
    serializer_class = PostSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        queryset = Post.objects.filter(
            status=Post.Status.PUBLISHED
        ).select_related('author', 'category').prefetch_related(
            'comments__author', 'likes'
        )

        if self.request.user.is_authenticated:
            queryset = Post.objects.filter(
                status=Post.Status.PUBLISHED
            ) | Post.objects.filter(author=self.request.user)

        return queryset.distinct()

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


class PostDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = PostSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        queryset = Post.objects.filter(
            status=Post.Status.PUBLISHED
        )
        if self.request.user.is_authenticated:
            queryset = queryset | Post.objects.filter(author=self.request.user)
        return queryset.distinct()

    def perform_update(self, serializer):
        post = self.get_object()
        if post.author != self.request.user and not is_admin(self.request.user):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You cannot edit this post.')
        serializer.save()

    def perform_destroy(self, instance):
        if instance.author != self.request.user and not is_admin(self.request.user):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied('You cannot delete this post.')
        instance.status = Post.Status.REMOVED
        instance.save(update_fields=['status'])


# Comments and replies
class CommentListCreateView(generics.ListCreateAPIView):
    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        post = get_object_or_404(
            Post,
            id=self.kwargs['post_id'],
            status=Post.Status.PUBLISHED
        )
        return Comment.objects.filter(post=post).select_related('author')

    def perform_create(self, serializer):
        post = get_object_or_404(
            Post,
            id=self.kwargs['post_id'],
            status=Post.Status.PUBLISHED
        )
        parent = serializer.validated_data.get('parent')

        if parent and parent.post_id != post.id:
            from rest_framework.exceptions import ValidationError
            raise ValidationError('The reply must belong to the same post.')

        serializer.save(post=post, author=self.request.user)


# Like or unlike a post
class PostLikeView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, post_id):
        post = get_object_or_404(
            Post,
            id=post_id,
            status=Post.Status.PUBLISHED
        )

        like, created = PostLike.objects.get_or_create(
            user=request.user,
            post=post
        )

        if not created:
            like.delete()
            return Response({'liked': False})

        return Response(
            {'liked': True},
            status=status.HTTP_201_CREATED
        )


# Published blogs
class BlogListView(generics.ListAPIView):
    serializer_class = BlogArticleSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return BlogArticle.objects.filter(
            status=BlogArticle.Status.PUBLISHED
        ).select_related('author', 'category')


class BlogDetailView(generics.RetrieveAPIView):
    serializer_class = BlogArticleSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        return BlogArticle.objects.filter(
            status=BlogArticle.Status.PUBLISHED
        )


# Blog publishing: approved staff and admins only
class BlogCreateView(generics.CreateAPIView):
    serializer_class = BlogArticleSerializer
    permission_classes = [permissions.IsAuthenticated]

    def create(self, request, *args, **kwargs):
        if not (
            is_admin(request.user)
            or (
                request.user.role in [
                    'DOCTOR', 'PEDIATRICIAN', 'NURSE',
                    'MIDWIFE', 'NUTRITIONIST',
                    'LAB_TECHNICIAN', 'THERAPIST'
                ]
                and request.user.is_approved
            )
        ):
            return Response(
                {'error': 'Only approved staff can publish blog articles.'},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(
            author=self.request.user,
            status=BlogArticle.Status.PUBLISHED,
            published_at=timezone.now()
        )


# Report a post or comment
class CommunityReportCreateView(generics.CreateAPIView):
    serializer_class = CommunityReportSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(reporter=self.request.user)


# Admin moderation
class CommunityReportListView(generics.ListAPIView):
    serializer_class = CommunityReportSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        return CommunityReport.objects.select_related(
            'reporter', 'post', 'comment'
        ).order_by('-created_at')
