
from rest_framework import serializers
from .models import (
    CommunityCategory,
    Post,
    Comment,
    PostLike,
    BlogArticle,
    CommunityReport,
)


class CommunityCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = CommunityCategory
        fields = '__all__'


class CommentSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(
        source='author.username',
        read_only=True
    )

    class Meta:
        model = Comment
        fields = [
            'id', 'post', 'author', 'author_username',
            'parent', 'content', 'created_at'
        ]
        read_only_fields = ['author', 'created_at']


class PostSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(
        source='author.username',
        read_only=True
    )
    category_name = serializers.CharField(
        source='category.name',
        read_only=True
    )
    comments = CommentSerializer(many=True, read_only=True)
    likes_count = serializers.IntegerField(
        source='likes.count',
        read_only=True
    )

    class Meta:
        model = Post
        fields = [
            'id', 'author', 'author_username',
            'category', 'category_name',
            'title', 'content', 'status',
            'comments', 'likes_count',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['author', 'status', 'created_at', 'updated_at']


class PostLikeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PostLike
        fields = ['id', 'post', 'created_at']
        read_only_fields = ['created_at']


class BlogArticleSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(
        source='author.username',
        read_only=True
    )
    category_name = serializers.CharField(
        source='category.name',
        read_only=True
    )

    class Meta:
        model = BlogArticle
        fields = '__all__'
        read_only_fields = [
            'author', 'status', 'published_at',
            'created_at', 'updated_at'
        ]


class CommunityReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = CommunityReport
        fields = ['id', 'post', 'comment', 'reason', 'status', 'created_at']
        read_only_fields = ['status', 'created_at']
    
    def validate(self, attrs):
        if bool(attrs.get('post')) == bool(attrs.get('comment')):
            raise serializers.ValidationError(
                'Report either a post or a comment, not both.'
            )
        return attrs
