#
# 掲載情報（お知らせ・固定ページ・メニュー・トップの欄・ダッシュボードの案内）を返す API。
# ポータルのフロントエンドが、ページを作るときに読む。下書きのお知らせは返さない。
#
from rest_framework.exceptions import NotFound, ParseError
from rest_framework.response import Response

from .. import utils
from ..models import DashboardSection, PortalSettings, Post, SitePage, TopPage
from ..responses import to_post, to_post_summary, to_site
from ..swagger import SwaggerQueryParam, SwaggerQueryParamFilter
from .base_api_view import BaseAPIView


class ContentsAPIView(BaseAPIView):
    filter_backends = (SwaggerQueryParamFilter,)

    def get_issuer_id(self, request):
        """機関の指定。指定がなければ None（全体向け）。"""
        issuer_id = request.GET.get("issuer_id")
        if issuer_id is None:
            return None
        if not utils.is_int(issuer_id):
            self.logger.error(f"Invalid issuer_id: {issuer_id}")
            raise ParseError("Invalid parameters supplied")
        return int(issuer_id)

    def get_slug(self, request):
        slug = request.GET.get("slug")
        if not slug:
            self.logger.error("Not exist slug")
            raise ParseError("Invalid parameters supplied")
        return slug


class SiteDetail(BaseAPIView):
    """メニュー・フッター、トップページの欄、ダッシュボードの案内。"""

    def _get(self, request):
        menu = SitePage.objects.filter(in_menu=True).order_by("sort_key", "pk")
        # 読むだけの API なので、トップページの行がなくても作らない（まだ一度も保存していなければ空）
        top = TopPage.objects.prefetch_related("buttons", "banners").filter(pk=1).first()
        sections = DashboardSection.objects.order_by("sort_key", "pk")
        discover_links = SitePage.objects.exclude(nav_position="").order_by("sort_key", "pk")
        return Response(to_site(menu, top, sections, discover_links, PortalSettings.load()))


class PostList(ContentsAPIView):
    """公開中のお知らせの一覧（公開日の新しい順）。issuer_id がなければ全体向け。"""

    swagger_query_params = [SwaggerQueryParam("issuer_id", False)]

    def _get(self, request):
        issuer_id = self.get_issuer_id(request)
        posts = Post.objects.filter(issuer_id=issuer_id, is_draft=False).order_by("-published_on", "-pk")
        return Response([to_post_summary(post) for post in posts])


class PostDetail(ContentsAPIView):
    """お知らせ。issuer_id がなければ全体向け。下書き・見つからないときは 404。"""

    swagger_query_params = [SwaggerQueryParam("slug", True, schema="string"), SwaggerQueryParam("issuer_id", False)]

    def _get(self, request):
        slug = self.get_slug(request)
        issuer_id = self.get_issuer_id(request)
        post = Post.objects.filter(issuer_id=issuer_id, slug=slug, is_draft=False).first()
        if post is None:
            raise NotFound("Post not found")
        return Response(to_post(post))


class PageList(ContentsAPIView):
    """固定ページの一覧（外部リンクは含めない）。"""

    def _get(self, request):
        pages = SitePage.objects.filter(kind=SitePage.Kind.PAGE).order_by("sort_key", "pk")
        return Response([{"title": page.title, "slug": page.slug} for page in pages])


class PageDetail(ContentsAPIView):
    """固定ページ。見つからないときは 404。"""

    swagger_query_params = [SwaggerQueryParam("slug", True, schema="string")]

    def _get(self, request):
        slug = self.get_slug(request)
        page = SitePage.objects.filter(kind=SitePage.Kind.PAGE, slug=slug).first()
        if page is None:
            raise NotFound("Page not found")
        return Response({"title": page.title, "slug": page.slug, "body": page.body})
