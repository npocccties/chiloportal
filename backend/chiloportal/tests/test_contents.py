"""掲載情報（機関ページ・お知らせ・固定ページ・トップの欄・ダッシュボードの案内）の管理画面・API・作り直し・移すコマンド。"""
import io
import shutil
import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .. import revalidate
from ..images import validate_photo_image
from ..models import (
    Banner,
    DashboardSection,
    Issuer,
    LearningContent,
    PortalCategory,
    PortalSettings,
    Post,
    SitePage,
    TopButton,
    TopPage,
)
from .shibboleth import ShibbolethLoginMixin, shibboleth_settings

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'


class MediaTestCase(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.media_root)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)


class ImageValidationTest(TestCase):
    def test_photo_accepts_jpeg_png_svg(self):
        validate_photo_image(SimpleUploadedFile("bg.jpg", JPEG))
        validate_photo_image(SimpleUploadedFile("bg.png", PNG))
        validate_photo_image(SimpleUploadedFile("bg.svg", SVG))

    def test_photo_rejects_fake_jpeg_and_script_svg(self):
        with self.assertRaises(ValidationError):
            validate_photo_image(SimpleUploadedFile("bg.jpg", PNG))
        with self.assertRaises(ValidationError):
            validate_photo_image(SimpleUploadedFile("bg.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="x()"/>'))


class ContentsModelTest(TestCase):
    def test_site_page_needs_slug_or_url(self):
        with self.assertRaises(ValidationError):
            SitePage(kind=SitePage.Kind.PAGE, title="ページ").full_clean()
        with self.assertRaises(ValidationError):
            SitePage(kind=SitePage.Kind.LINK, title="リンク").full_clean()
        SitePage(kind=SitePage.Kind.LINK, title="リンク", url="https://example.org/").full_clean()

    def test_site_page_slug_rules(self):
        SitePage.objects.create(kind=SitePage.Kind.PAGE, title="このサイトについて", slug="about")
        for slug in ["about", "posts", "a/b", "日本語"]:
            with self.assertRaises(ValidationError, msg=slug):
                SitePage(kind=SitePage.Kind.PAGE, title="ページ", slug=slug, body="x").full_clean()

    def test_link_drops_page_fields(self):
        page = SitePage.objects.create(kind=SitePage.Kind.LINK, title="リンク", slug="x", body="x", url="https://example.org/")
        self.assertEqual((page.slug, page.body), ("", ""))

    def test_post_slug_unique_per_issuer_and_global(self):
        univ = Issuer.objects.create(name="A大学")
        Post.objects.create(title="全体", slug="20260401-01", published_on=date(2026, 4, 1))
        Post.objects.create(issuer=univ, title="機関", slug="20260401-01", published_on=date(2026, 4, 1))
        with self.assertRaises(ValidationError):
            Post(title="重複", slug="20260401-01", published_on=date(2026, 4, 1)).full_clean()
        with self.assertRaises(ValidationError):
            Post(issuer=univ, title="重複", slug="20260401-01", published_on=date(2026, 4, 1)).full_clean()

    def test_learning_content_and_menu_link_accept_portal_paths(self):
        univ = Issuer.objects.create(name="A大学")
        for url in ["/wisdom_badges/1", "https://example.org/"]:
            LearningContent(issuer=univ, name="教材", url=url, sort_key=1).full_clean()
            SitePage(kind=SitePage.Kind.LINK, title="リンク", url=url).full_clean()
        for url in ["javascript:alert(1)", "//example.org/", "example.org", "/\\example.org", "/\t/example.org", "/a b"]:
            with self.assertRaises(ValidationError, msg=url):
                LearningContent(issuer=univ, name="教材", url=url, sort_key=1).full_clean()
            with self.assertRaises(ValidationError, msg=url):
                SitePage(kind=SitePage.Kind.LINK, title="リンク", url=url).full_clean()

    def test_link_target_rules(self):
        for url in ["/posts/1", "https://example.org/"]:
            TopButton(label="ボタン", url=url).full_clean(exclude=["top"])
        for url in ["javascript:alert(1)", "//example.org/", "example.org"]:
            with self.assertRaises(ValidationError, msg=url):
                TopButton(label="ボタン", url=url).full_clean(exclude=["top"])


class ContentsApiTest(MediaTestCase):
    def setUp(self):
        super().setUp()
        self.univ = Issuer.objects.create(name="A大学", url="https://lms.example.org/")
        LearningContent.objects.create(issuer=self.univ, name="教材", url="https://example.org/oer", sort_key=2)
        LearningContent.objects.create(issuer=self.univ, name="研修", url="https://example.org/fd", sort_key=1)
        Post.objects.create(title="古い", slug="old", published_on=date(2026, 1, 1), body="# 古い")
        Post.objects.create(title="新しい", slug="new", published_on=date(2026, 4, 1))
        Post.objects.create(title="下書き", slug="draft", published_on=date(2026, 5, 1), is_draft=True)
        Post.objects.create(issuer=self.univ, title="機関", slug="univ", published_on=date(2026, 2, 1))
        SitePage.objects.create(kind=SitePage.Kind.PAGE, title="お問い合わせ", slug="contact", body="本文", in_menu=True, sort_key=2)
        SitePage.objects.create(kind=SitePage.Kind.LINK, title="マニュアル", url="https://example.org/manual", in_menu=True, sort_key=3)
        SitePage.objects.create(kind=SitePage.Kind.PAGE, title="バッジとは", slug="about_badges", body="本文", sort_key=4)
        SitePage.objects.create(kind=SitePage.Kind.PAGE, title="このサイトについて", slug="about", body="本文", in_menu=True, sort_key=1)
        top = TopPage.load()
        top.body = "[お知らせ](/posts)"
        top.save()
        TopButton.objects.create(label="受講する", url="/posts/new", sort_key=2)
        TopButton.objects.create(label="探す", url="/discover", sort_key=1)
        Banner.objects.create(image=SimpleUploadedFile("b.svg", SVG), alt="A大学", url="https://example.org/", sort_key=1)
        # マイグレーションで入れた今までの「マニュアル」の欄は、ここでは使わない
        DashboardSection.objects.all().delete()
        DashboardSection.objects.create(heading="マニュアル", body="- [マニュアル](https://example.org/manual)")

    def test_issuer_list_has_page_info(self):
        issuer = self.client.get("/api/v1/issuer/list/").json()[0]
        self.assertIsNone(issuer["logo"])
        self.assertIsNone(issuer["background_image"])
        self.assertEqual([c["name"] for c in issuer["learning_contents"]], ["研修", "教材"])

    def test_post_list_and_detail(self):
        posts = self.client.get("/api/v1/posts/list/").json()
        self.assertEqual([p["slug"] for p in posts], ["new", "old"])
        posts = self.client.get("/api/v1/posts/list/", {"issuer_id": self.univ.pk}).json()
        self.assertEqual([p["slug"] for p in posts], ["univ"])
        post = self.client.get("/api/v1/posts/", {"slug": "old"}).json()
        self.assertEqual((post["title"], post["body"], post["published_on"]), ("古い", "# 古い", "2026-01-01"))
        self.assertEqual(self.client.get("/api/v1/posts/", {"slug": "draft"}).status_code, 404)
        self.assertEqual(self.client.get("/api/v1/posts/", {"slug": "univ"}).status_code, 404)
        self.assertEqual(self.client.get("/api/v1/posts/", {"slug": "univ", "issuer_id": self.univ.pk}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/posts/").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/posts/list/", {"issuer_id": "x"}).status_code, 400)

    def test_pages(self):
        pages = self.client.get("/api/v1/pages/list/").json()
        self.assertEqual([p["slug"] for p in pages], ["about", "contact", "about_badges"])
        self.assertEqual(self.client.get("/api/v1/pages/", {"slug": "contact"}).json()["body"], "本文")
        self.assertEqual(self.client.get("/api/v1/pages/", {"slug": "none"}).status_code, 404)

    def test_site_without_top_page(self):
        # トップページを一度も保存していなくても、読むだけで行を作らずに空を返す
        TopPage.objects.all().delete()
        site = self.client.get("/api/v1/site/").json()
        self.assertEqual(site["top"], {"buttons": [], "body": "", "banners": []})
        self.assertFalse(TopPage.objects.exists())

    def test_site(self):
        site = self.client.get("/api/v1/site/").json()
        self.assertEqual(
            site["menu"],
            [
                {"title": "このサイトについて", "slug": "about", "url": None},
                {"title": "お問い合わせ", "slug": "contact", "url": None},
                {"title": "マニュアル", "slug": None, "url": "https://example.org/manual"},
            ],
        )
        self.assertEqual([b["label"] for b in site["top"]["buttons"]], ["探す", "受講する"])
        self.assertEqual(site["top"]["body"], "[お知らせ](/posts)")
        self.assertRegex(site["top"]["banners"][0]["image"], r"^/media/banners/[0-9a-f]{32}\.svg$")
        self.assertEqual(site["dashboard"], [{"heading": "マニュアル", "body": "- [マニュアル](https://example.org/manual)"}])


class DiscoverNavSettingsTest(TestCase):
    """研修コースを探すのサイドメニューの設定（リンクの位置・目立たせるカテゴリ・教員育成指標を出すか）。"""

    def test_discover_links_by_position_and_order(self):
        SitePage.objects.create(kind=SitePage.Kind.LINK, title="マニュアル", url="https://example.org/manual",
                                nav_position=SitePage.NavPosition.TOP, sort_key=2)
        SitePage.objects.create(kind=SitePage.Kind.PAGE, title="使い方", slug="howto", body="本文",
                                nav_position=SitePage.NavPosition.TOP, sort_key=1)
        SitePage.objects.create(kind=SitePage.Kind.LINK, title="問い合わせ", url="https://example.org/contact",
                                nav_position=SitePage.NavPosition.BOTTOM, sort_key=3)
        # 出さないもの（メニュー・フッターだけに出すもの）は入らない
        SitePage.objects.create(kind=SitePage.Kind.LINK, title="フッターだけ", url="https://example.org/f",
                                in_menu=True, sort_key=4)
        site = self.client.get("/api/v1/site/").json()
        self.assertEqual(
            site["discover_links"],
            [
                {"title": "使い方", "slug": "howto", "url": None, "position": "top"},
                {"title": "マニュアル", "slug": None, "url": "https://example.org/manual", "position": "top"},
                {"title": "問い合わせ", "slug": None, "url": "https://example.org/contact", "position": "bottom"},
            ],
        )
        self.assertEqual([m["title"] for m in site["menu"]], ["フッターだけ"])

    def test_show_frameworks_follows_settings(self):
        self.assertTrue(self.client.get("/api/v1/site/").json()["show_frameworks"])
        settings = PortalSettings.load()
        settings.show_frameworks = False
        settings.save()
        self.assertFalse(self.client.get("/api/v1/site/").json()["show_frameworks"])

    def test_portal_category_has_featured(self):
        PortalCategory.objects.create(name="通常", sort_key=1)
        PortalCategory.objects.create(name="セミナー", sort_key=2, is_featured=True)
        categories = self.client.get("/api/v1/portalCategory/list/").json()
        self.assertEqual({c["name"]: c["featured"] for c in categories}, {"通常": False, "セミナー": True})


class DashboardMigrationTest(TestCase):
    def test_current_manual_is_kept(self):
        # 今まで画面に直接書いていた「マニュアル」の欄は、マイグレーションで案内として入る
        section = DashboardSection.objects.get()
        self.assertEqual(section.heading, "マニュアル")
        self.assertEqual(section.body.count("- ["), 2)


class ContentsRevalidateTest(TestCase):
    """保存したときに、該当するページの作り直しを予約する。"""

    def setUp(self):
        self.univ = Issuer.objects.create(name="A大学")
        patcher = mock.patch.object(revalidate, "_reserve")
        self.reserve = patcher.start()
        self.addCleanup(patcher.stop)

    def reserved(self):
        issuer_ids, paths, all_pages = set(), set(), False
        for call in self.reserve.call_args_list:
            issuer_ids.update(call.kwargs.get("issuer_ids", ()))
            paths.update(call.kwargs.get("paths", ()))
            all_pages = all_pages or call.kwargs.get("all_pages", False)
        return issuer_ids, paths, all_pages

    def test_global_post(self):
        post = Post.objects.create(title="お知らせ", slug="a", published_on=date(2026, 4, 1))
        self.reserve.reset_mock()
        post = Post.objects.get(pk=post.pk)
        post.slug = "b"
        post.save()
        self.assertEqual(self.reserved(), (set(), {"/posts", "/posts/a", "/posts/b"}, False))

    def test_issuer_post(self):
        Post.objects.create(issuer=self.univ, title="お知らせ", slug="a", published_on=date(2026, 4, 1))
        self.assertEqual(self.reserved(), ({self.univ.pk}, {f"/issuers/{self.univ.pk}/posts/a"}, False))

    def test_site_page_rebuilds_all(self):
        SitePage.objects.create(kind=SitePage.Kind.LINK, title="リンク", url="https://example.org/")
        self.assertTrue(self.reserved()[2])

    def test_site_page_renamed_or_deleted_rebuilds_old_path(self):
        page = SitePage.objects.create(kind=SitePage.Kind.PAGE, title="ページ", slug="about", body="x")
        page = SitePage.objects.get(pk=page.pk)
        self.reserve.reset_mock()
        page.slug = "about2"
        page.save()
        self.assertEqual(self.reserved()[1], {"/about"})
        page = SitePage.objects.get(pk=page.pk)
        self.reserve.reset_mock()
        page.delete()
        self.assertEqual(self.reserved()[1], {"/about2"})
        self.assertTrue(self.reserved()[2])


    def test_top_and_learning_content(self):
        TopButton.objects.create(top=TopPage.load(), label="ボタン", url="/discover")
        LearningContent.objects.create(issuer=self.univ, name="教材", url="https://example.org/")
        self.assertEqual(self.reserved(), ({self.univ.pk}, {"/"}, False))


class ContentsRevalidateMergeTest(TestCase):
    """1回の保存で予約された機関・ページ・すべてを、保存が確定してから1回にまとめて送る。"""

    def test_merged_into_one_request(self):
        # 準備のデータでは予約しない（テストのトランザクションは確定しないので、予約が残ってしまう）
        univ = Issuer.objects.create(name="A大学")
        env = {"REVALIDATE_URL": "http://frontend.example.org/api/revalidate", "REVALIDATE_SECRET": "s"}
        with mock.patch.dict("os.environ", env), mock.patch.object(revalidate, "send") as send, mock.patch.object(
            revalidate.threading, "Thread", side_effect=lambda target, args, daemon: mock.Mock(start=lambda: target(*args))
        ):
            with self.captureOnCommitCallbacks(execute=True):
                Post.objects.create(issuer=univ, title="お知らせ", slug="a", published_on=date(2026, 4, 1))
                Post.objects.create(title="全体", slug="b", published_on=date(2026, 4, 1))
                SitePage.objects.create(kind=SitePage.Kind.LINK, title="リンク", url="https://example.org/")
        send.assert_called_once()
        issuer_ids, paths, all_pages = send.call_args.args
        self.assertIn(univ.pk, issuer_ids)
        self.assertEqual(paths, {f"/issuers/{univ.pk}/posts/a", "/posts/b", "/posts"})
        self.assertTrue(all_pages)

@shibboleth_settings
class ContentsAdminTest(ShibbolethLoginMixin, MediaTestCase):
    def setUp(self):
        super().setUp()
        User = get_user_model()
        self.overall = User.objects.create(username="overall@example.org", is_staff=True, is_superuser=True)
        self.issuer_admin = User.objects.create(username="a@example.org", is_staff=True)
        self.univ = Issuer.objects.create(name="A大学")
        self.other = Issuer.objects.create(name="B大学")
        self.univ.admins.add(self.issuer_admin)

    def inline(self, prefix, total=0):
        return {
            f"{prefix}-TOTAL_FORMS": str(total),
            f"{prefix}-INITIAL_FORMS": "0",
            f"{prefix}-MIN_NUM_FORMS": "0",
            f"{prefix}-MAX_NUM_FORMS": "1000",
        }

    def test_discover_link_is_saved_and_unsafe_url_is_rejected(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_sitepage_add")
        data = {"kind": "link", "title": "マニュアル", "nav_position": "top", "sort_key": 1}
        # javascript: などの URL は、サイドメニューに出すリンクでも保存できない
        response = self.client.post(url, {**data, "url": "javascript:alert(1)"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(SitePage.objects.exists())
        response = self.client.post(url, {**data, "url": "https://example.org/manual"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SitePage.objects.get().nav_position, SitePage.NavPosition.TOP)

    def test_overall_admin_sets_featured_and_frameworks(self):
        self.login(self.overall)
        category = PortalCategory.objects.create(name="セミナー", sort_key=1)
        response = self.client.post(
            reverse("admin:chiloportal_portalcategory_change", args=[category.pk]),
            {"name": "セミナー", "sort_key": 1, "is_featured": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(PortalCategory.objects.get(pk=category.pk).is_featured)
        settings = PortalSettings.load()
        url = reverse("admin:chiloportal_portalsettings_change", args=[settings.pk])
        data = {"new_badge_days": 180, "new_color": settings.new_color, "default_sort": settings.default_sort}
        # チェックを外して保存すると、教員育成指標を出さない。付けて保存すると、出す
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertFalse(PortalSettings.load().show_frameworks)
        self.assertEqual(self.client.post(url, {**data, "show_frameworks": "on"}).status_code, 302)
        self.assertTrue(PortalSettings.load().show_frameworks)

    def test_issuer_admin_edits_own_issuer_page(self):
        self.login(self.issuer_admin)
        url = reverse("admin:chiloportal_issuerpage_change", args=[self.univ.pk])
        response = self.client.post(
            url,
            {
                "logo": SimpleUploadedFile("logo.png", PNG),
                "background_image": SimpleUploadedFile("bg.jpg", JPEG),
                **self.inline("learning_contents", 1),
                "learning_contents-0-name": "教材",
                "learning_contents-0-url": "https://example.org/oer",
                "learning_contents-0-description": "",
                "learning_contents-0-sort_key": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        univ = Issuer.objects.get(pk=self.univ.pk)
        self.assertTrue(univ.logo.name.startswith("issuers/"))
        self.assertTrue(univ.background_image.name.endswith(".jpg"))
        self.assertEqual(list(univ.learning_contents.values_list("name", flat=True)), ["教材"])
        # 機関の基本情報は変えられない
        self.assertEqual(univ.name, "A大学")

    def test_issuer_admin_sees_and_edits_existing_learning_contents(self):
        content = LearningContent.objects.create(issuer=self.univ, name="登録済みの教材", url="https://example.org/oer")
        self.login(self.issuer_admin)
        url = reverse("admin:chiloportal_issuerpage_change", args=[self.univ.pk])
        response = self.client.get(url)
        self.assertContains(response, "登録済みの教材")
        response = self.client.post(
            url,
            {
                "learning_contents-TOTAL_FORMS": "1",
                "learning_contents-INITIAL_FORMS": "1",
                "learning_contents-MIN_NUM_FORMS": "0",
                "learning_contents-MAX_NUM_FORMS": "1000",
                "learning_contents-0-id": str(content.pk),
                "learning_contents-0-issuer": str(self.univ.pk),
                "learning_contents-0-name": "直した教材",
                "learning_contents-0-url": "/wisdom_badges/1",
                "learning_contents-0-description": "",
                "learning_contents-0-sort_key": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        content.refresh_from_db()
        self.assertEqual((content.name, content.url), ("直した教材", "/wisdom_badges/1"))

    def test_issuer_admin_cannot_open_other_issuer_or_overall_pages(self):
        self.login(self.issuer_admin)
        # 担当外の機関は、見つからないものとして管理画面のトップに戻される
        response = self.client.get(reverse("admin:chiloportal_issuerpage_change", args=[self.other.pk]))
        self.assertRedirects(response, reverse("admin:index"), fetch_redirect_response=False)
        names = {i.name for i in self.client.get(reverse("admin:chiloportal_issuerpage_changelist")).context["cl"].result_list}
        self.assertEqual(names, {"A大学"})
        for name in ["sitepage", "toppage", "dashboardsection"]:
            self.assertEqual(self.client.get(reverse(f"admin:chiloportal_{name}_changelist")).status_code, 403, name)

    def test_issuer_admin_posts_only_for_own_issuer(self):
        Post.objects.create(title="全体", slug="g", published_on=date(2026, 4, 1))
        Post.objects.create(issuer=self.other, title="B", slug="b", published_on=date(2026, 4, 1))
        self.login(self.issuer_admin)
        response = self.client.get(reverse("admin:chiloportal_post_changelist"))
        self.assertEqual(list(response.context["cl"].result_list), [])
        data = {"title": "お知らせ", "slug": "a", "published_on": "2026-04-01", "body": "本文"}
        # 全体向け・他の機関には作れない
        self.assertEqual(self.client.post(reverse("admin:chiloportal_post_add"), data).status_code, 200)
        self.assertEqual(
            self.client.post(reverse("admin:chiloportal_post_add"), {**data, "issuer": self.other.pk}).status_code, 200
        )
        response = self.client.post(reverse("admin:chiloportal_post_add"), {**data, "issuer": self.univ.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(Post.objects.filter(issuer=self.univ).values_list("slug", flat=True)), ["a"])

    def test_overall_admin_edits_top_page(self):
        self.login(self.overall)
        response = self.client.get(reverse("admin:chiloportal_toppage_changelist"))
        self.assertRedirects(response, reverse("admin:chiloportal_toppage_change", args=[1]), fetch_redirect_response=False)
        response = self.client.post(
            reverse("admin:chiloportal_toppage_change", args=[1]),
            {
                "body": "文章",
                **self.inline("buttons", 1),
                "buttons-0-label": "受講する",
                "buttons-0-url": "/posts/a",
                "buttons-0-sort_key": "",
                **self.inline("banners", 1),
                "banners-0-image": SimpleUploadedFile("b.svg", SVG),
                "banners-0-alt": "A大学",
                "banners-0-url": "https://example.org/",
                "banners-0-sort_key": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(TopPage.load().body, "文章")
        self.assertEqual(list(TopButton.objects.values_list("label", flat=True)), ["受講する"])
        self.assertEqual(Banner.objects.get().alt, "A大学")

    def test_banner_files_deleted_with_bulk_delete(self):
        banner = Banner.objects.create(
            top=TopPage.load(), image=SimpleUploadedFile("b.svg", SVG), alt="A大学", url="https://example.org/"
        )
        name, storage = banner.image.name, banner.image.storage
        with self.captureOnCommitCallbacks(execute=True):
            Banner.objects.all().delete()
        self.assertFalse(storage.exists(name))

    def test_replaced_logo_file_is_deleted(self):
        self.univ.logo = SimpleUploadedFile("logo.png", PNG)
        self.univ.save()
        first = self.univ.logo.name
        storage = self.univ.logo.storage
        univ = Issuer.objects.get(pk=self.univ.pk)
        with self.captureOnCommitCallbacks(execute=True):
            univ.logo = SimpleUploadedFile("logo.svg", SVG)
            univ.save()
        self.assertFalse(storage.exists(first))
        self.assertTrue(storage.exists(univ.logo.name))


class ImportContentsTest(MediaTestCase):
    """contents/ を移すコマンド。架空の内容で確かめる。"""

    def setUp(self):
        super().setUp()
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.contents = self.dir / "contents"
        self.public = self.dir / "public"
        self.univ = Issuer.objects.create(name="A大学", url="https://lms.example.org/")
        files = {
            "config.yaml": "learningContents:\n  - name: Example\n    type: public\n    url: https://example.org/\n    description: x\n",
            "univ/univ.yaml": (
                f"issuerId: {self.univ.pk}\nbackgroundImage: /issuer/bg.jpg\nlearningContents:\n"
                "  - name: 教材\n    type: public\n    url: https://example.org/oer\n    description: 　\n"
                "  - name: 研修\n    type: private\n    url: https://example.org/fd\n    description: 先生向け\n"
            ),
            "univ/univ.yaml_20250101": "issuerId: 999\n",
            "univ/20260401-01.md": (
                f"---\ntitle: 機関のお知らせ\nissuerId: {self.univ.pk}\ntype: post\nslug: 20260401-01\n"
                'datePublished: "2026-04-01"\n---\n\n本文\n'
            ),
            "all/20260301-01.md": "---\ntitle: 全体のお知らせ\nslug: 20260301-01\ntype: post\ndatePublished: 2026-03-01\n---\n\n## 見出し\n",
            "all/20260301-01.md_bak": "---\ntitle: 控え\ntype: post\nslug: bak\ndatePublished: 2026-03-01\n---\n",
            "contact.md": "---\ntitle: お問い合わせ\ntype: menu\nslug: contact\norder: 2\n---\n\n連絡先\n",
            "about.md": "---\ntitle: このサイトについて\ntype: menu\nslug: about\norder: 1\n---\n\n説明\n",
            "about_badges.md": "---\ntitle: バッジとは\ntype: page\nslug: about_badges\n---\n\n![image](https://example.org/x.png)\n",
            "custom-top.md": "---\ntype: custom\n---\n\n[マニュアル](https://example.org/manual)\n",
        }
        for name, text in files.items():
            path = self.contents / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (self.public / "issuer").mkdir(parents=True)
        (self.public / "issuer" / "bg.jpg").write_bytes(JPEG)

    def run_command(self, *args):
        out = io.StringIO()
        call_command("import_contents", str(self.contents), "--public", str(self.public), *args, stdout=out)
        return out.getvalue()

    def test_import(self):
        output = self.run_command()
        univ = Issuer.objects.get(pk=self.univ.pk)
        self.assertTrue(univ.background_image.name.endswith(".jpg"))
        self.assertEqual(
            list(univ.learning_contents.values_list("name", "description")), [("教材", ""), ("研修", "先生向け")]
        )
        self.assertEqual(
            set(Post.objects.values_list("issuer_id", "slug", "title")),
            {(univ.pk, "20260401-01", "機関のお知らせ"), (None, "20260301-01", "全体のお知らせ")},
        )
        self.assertEqual(Post.objects.get(slug="20260301-01").body, "## 見出し\n")
        self.assertEqual(
            list(SitePage.objects.values_list("slug", "in_menu", "sort_key")),
            [("about", True, 1), ("contact", True, 2), ("about_badges", False, 3)],
        )
        self.assertEqual(TopPage.load().body, "[マニュアル](https://example.org/manual)\n")
        # 機関を指定しない設定は移さず、そのことを表示する
        self.assertIn("config.yaml：issuerId がない", output)

    def test_import_twice_gives_same_result(self):
        self.run_command()
        self.run_command()
        self.assertEqual(Post.objects.count(), 2)
        self.assertEqual(SitePage.objects.count(), 3)
        self.assertEqual(LearningContent.objects.count(), 2)

    def test_reimport_keeps_draft_and_skips_broken_files(self):
        self.run_command()
        Post.objects.filter(slug="20260301-01").update(is_draft=True)
        (self.contents / "broken.md").write_text("---\ntitle: タイトルだけ\ntype: post\n---\n\n本文\n", encoding="utf-8")
        (self.contents / "posts.md").write_text("---\ntitle: 重なる\ntype: page\nslug: posts\n---\n\n本文\n", encoding="utf-8")
        output = self.run_command()
        # 管理画面で下書きにしたお知らせは、移し直しても下書きのまま
        self.assertTrue(Post.objects.get(slug="20260301-01").is_draft)
        self.assertIn("broken.md：フロントマターに slug・datePublished がない", output)
        self.assertIn("posts.md：URL の文字列（posts）はポータルのほかのページと重なる", output)
        self.assertFalse(SitePage.objects.filter(slug="posts").exists())

    def test_top_with_html_is_skipped(self):
        (self.contents / "custom-top.md").write_text(
            '---\ntype: custom\n---\n\n<div className="flex"><a href="/posts">お知らせ</a></div>\n', encoding="utf-8"
        )
        output = self.run_command()
        self.assertEqual(TopPage.load().body, "")
        self.assertIn("トップの欄に HTML があるので移しません", output)

    def test_examples_used_when_contents_has_no_markdown(self):
        # contents にマークダウンがなく YAML だけある環境：マークダウンは examples、YAML は contents から読む
        for path in self.contents.rglob("*.md"):
            path.unlink()
        examples = self.dir / "examples"
        examples.mkdir()
        (examples / "concept.md").write_text(
            "---\ntitle: サイトについて\ntype: menu\nslug: concept\norder: 1\n---\n\n説明\n", encoding="utf-8"
        )
        (examples / "issuer-1.yaml").write_text(
            f"issuerId: {self.univ.pk}\nlearningContents:\n  - name: 見本\n    type: public\n    url: https://example.org/\n    description: x\n",
            encoding="utf-8",
        )
        self.run_command("--examples", str(examples))
        self.assertEqual(list(SitePage.objects.values_list("slug", "title")), [("concept", "サイトについて")])
        self.assertEqual(
            list(LearningContent.objects.values_list("name", flat=True)), ["教材", "研修"]
        )

    def test_logos(self):
        response = mock.Mock(content=SVG, headers={"Content-Type": "image/svg+xml"})
        response.raise_for_status.return_value = None
        with mock.patch("chiloportal.management.commands.import_contents.requests.get", return_value=response) as get:
            self.run_command("--logo-path", "/logo.svg")
        get.assert_called_once_with("https://lms.example.org/logo.svg", timeout=30)
        self.assertTrue(Issuer.objects.get(pk=self.univ.pk).logo.name.endswith(".svg"))
