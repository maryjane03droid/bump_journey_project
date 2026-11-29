
from django.contrib import admin
from .models import (
    CommunityCategory,
    Post,
    Comment,
    PostLike,
    BlogArticle,
    CommunityReport,
)


admin.site.register(CommunityCategory)
admin.site.register(Post)
admin.site.register(Comment)
admin.site.register(PostLike)
admin.site.register(BlogArticle)
admin.site.register(CommunityReport)
