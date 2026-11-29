#
# 今の contents/（フロントエンドの静的コンテンツ）を、管理画面で編集できる掲載情報に移す。
#
#   python manage.py import_contents <contents のフォルダ> --public <public のフォルダ> [--logo-path <パス>]
#
# サーバーでは server_import_contents.sh から実行する（フロントエンドの contents/ と public/ を読めるようにする）。
# 読むのは、拡張子がちょうど .md・.yml・.yaml のファイルだけ（名前に日付などを付けた控えは読まない）。
# 以前のフロントエンドと同じく、contents/ にマークダウン（YAML）が1つもなければ、--examples のフォルダのものを読む。
#
# ・*.yml / *.yaml（issuerId のあるもの）：機関ページの背景画像（backgroundImage）と学習コンテンツ（learningContents）
# ・*.md の type: post：お知らせ（issuerId がなければ全体向け）
# ・*.md の type: menu / page：固定ページ。menu はメニュー・フッターに出し、order を表示順にする
# ・*.md の type: custom：トップページの文章。HTML を含むものは移さない（管理画面でボタン・文章・バナーに分けて入れる）
# ・--logo-path を付けると、各機関の URL にそのパスを足した画像を取ってきて、ロゴにする
#
# 何度実行しても同じ結果になる。お知らせと固定ページは URL の文字列（slug）で探して上書きし、
# 機関の学習コンテンツは入れ直す。contents/ にないものは消さない。
# お知らせの「下書き」は contents/ にない項目なので、すでにあるお知らせでは変えない（新しく作るときは公開）。
#
import re
from pathlib import Path
from urllib.parse import urljoin

import requests
import yaml
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...images import validate_logo_image, validate_photo_image
from ...models import RESERVED_PAGE_SLUGS, Issuer, LearningContent, Post, SitePage, TopPage, slug_validator

FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
HTML_TAG = re.compile(r"<[A-Za-z]")
LOGO_CONTENT_TYPES = {"image/png": ".png", "image/svg+xml": ".svg"}


def find_files(root, extensions):
    return sorted(path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in extensions)


def read_markdown(path):
    """フロントマター（--- で囲んだ YAML）と本文に分ける。"""
    text = path.read_text(encoding="utf-8")
    match = FRONTMATTER.match(text)
    if not match:
        return None, text
    return yaml.safe_load(match.group(1)) or {}, text[match.end():].strip() + "\n"


def blank_to_empty(value):
    """全角スペースだけの説明などは、空にする。"""
    value = "" if value is None else str(value)
    return value if value.strip(" 　\t\r\n") else ""


class Command(BaseCommand):
    help = "contents/ の機関ページの設定・お知らせ・固定ページ・トップの文章を、管理画面の掲載情報に移す"

    def add_arguments(self, parser):
        parser.add_argument("contents", help="contents のフォルダ")
        parser.add_argument("--public", help="public のフォルダ（背景画像を読むため）")
        parser.add_argument(
            "--examples",
            help="以前の examples のフォルダ。contents にマークダウン（YAML）がなければ、こちらを読む（以前のフロントエンドと同じ）",
        )
        parser.add_argument(
            "--logo-path",
            help="各機関の URL に足すと機関のロゴになるパス（フロントエンドの NEXT_PUBLIC_BADGES_ISSUER_IMAGE_PATH の値）",
        )

    def handle(self, *args, **options):
        root = Path(options["contents"])
        if not root.is_dir():
            raise CommandError(f"フォルダがありません：{root}")
        self.public = Path(options["public"]) if options["public"] else None
        self.warnings = []
        self.counts = {"機関の設定": 0, "学習コンテンツ": 0, "背景画像": 0, "お知らせ": 0, "固定ページ": 0, "トップの文章": 0, "ロゴ": 0}
        # 1つのトランザクションにまとめる（ポータルのページの作り直しも、最後に1回だけ送る）
        examples = Path(options["examples"]) if options["examples"] else None
        config_root, configs = self.choose(root, examples, {".yml", ".yaml"}, "YAML")
        markdown_root, markdowns = self.choose(root, examples, {".md"}, "マークダウン")
        with transaction.atomic():
            for path in configs:
                self.import_config(config_root, path)
            menu_orders = []
            pages = []
            for path in markdowns:
                self.import_markdown(markdown_root, path, menu_orders, pages)
            self.order_pages(menu_orders, pages)
        # ロゴは外のサイトから取ってくるので、時間がかかってもほかの保存を待たせないよう、別に保存する
        if options["logo_path"]:
            self.import_logos(options["logo_path"])
        for name, count in self.counts.items():
            self.stdout.write(f"{name}：{count} 件")
        for warning in self.warnings:
            self.stdout.write(self.style.WARNING(f"注意：{warning}"))

    def choose(self, root, examples, extensions, name):
        """contents にファイルがなければ examples を読む（以前のフロントエンドと同じ切り替え）。"""
        files = find_files(root, extensions)
        if files or examples is None:
            return root, files
        if not examples.is_dir():
            raise CommandError(f"フォルダがありません：{examples}")
        self.stdout.write(f"contents に{name}がないので、{examples} の{name}を読みます。")
        return examples, find_files(examples, extensions)

    def warn(self, root, path, message):
        self.warnings.append(f"{path.relative_to(root)}：{message}")

    # --- 機関の設定（YAML） ---

    def import_config(self, root, path):
        config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        issuer_id = config.get("issuerId")
        if issuer_id is None:
            self.warn(root, path, "issuerId がないので移しません（機関を指定しない設定は、ポータルで使われていません）。")
            return
        issuer = Issuer.objects.filter(pk=issuer_id).first()
        if issuer is None:
            self.warn(root, path, f"バッジ発行機関（{issuer_id}）が登録されていないので移しません。")
            return
        self.counts["機関の設定"] += 1
        background = config.get("backgroundImage")
        if background:
            self.import_background(root, path, issuer, background)
        contents = config.get("learningContents") or []
        issuer.learning_contents.all().delete()
        for sort_key, content in enumerate(contents, start=1):
            LearningContent.objects.create(
                issuer=issuer,
                name=content.get("name", ""),
                url=content.get("url", ""),
                description=blank_to_empty(content.get("description")),
                sort_key=sort_key,
            )
            self.counts["学習コンテンツ"] += 1

    def import_background(self, root, path, issuer, background):
        if self.public is None:
            self.warn(root, path, f"--public がないので、背景画像（{background}）を移しません。")
            return
        image = self.public / background.lstrip("/")
        if not image.is_file():
            self.warn(root, path, f"背景画像のファイルがありません：{background}")
            return
        file = ContentFile(image.read_bytes(), name=image.name)
        try:
            validate_photo_image(file)
        except ValidationError as e:
            self.warn(root, path, f"背景画像（{background}）を移せません：{' '.join(e.messages)}")
            return
        issuer.background_image.save(image.name, file, save=False)
        issuer.save(update_fields=["background_image"])
        self.counts["背景画像"] += 1

    # --- マークダウン ---

    def import_markdown(self, root, path, menu_orders, pages):
        matter, body = read_markdown(path)
        if not isinstance(matter, dict) or "type" not in matter:
            self.warn(root, path, "フロントマター（type）がないので移しません。")
            return
        kind = matter["type"]
        if kind in ("post", "menu", "page"):
            required = ["title", "slug", "datePublished"] if kind == "post" else ["title", "slug"]
            missing = [key for key in required if not matter.get(key)]
            if missing:
                self.warn(root, path, f"フロントマターに {'・'.join(missing)} がないので移しません。")
                return
            try:
                slug_validator(str(matter["slug"]))
            except ValidationError:
                self.warn(root, path, f"URL の文字列（{matter['slug']}）に使えない文字があるので移しません。")
                return
            if kind != "post" and str(matter["slug"]).lower() in RESERVED_PAGE_SLUGS:
                self.warn(root, path, f"URL の文字列（{matter['slug']}）はポータルのほかのページと重なるので移しません。")
                return
        if kind in ("post", "menu", "page") and HTML_TAG.search(body):
            self.warn(root, path, "本文に HTML があります。ポータルでは HTML を表示しないので、管理画面で Markdown に直してください。")
        if kind == "post":
            self.import_post(root, path, matter, body)
        elif kind in ("menu", "page"):
            page, _ = SitePage.objects.update_or_create(
                kind=SitePage.Kind.PAGE,
                slug=str(matter["slug"]),
                defaults={"title": matter["title"], "body": body, "in_menu": kind == "menu", "sort_key": 0},
            )
            self.counts["固定ページ"] += 1
            if kind == "menu":
                order = matter.get("order")
                menu_orders.append((order if isinstance(order, (int, float)) else 0, page.pk))
            else:
                pages.append(page.pk)
        elif kind == "custom":
            if matter.get("issuerId"):
                self.warn(root, path, "機関ごとのトップの欄は、ポータルで使われていないので移しません。")
            elif HTML_TAG.search(body):
                self.warn(
                    root,
                    path,
                    "トップの欄に HTML があるので移しません。管理画面の「トップページ」で、ボタン・文章・バナーに分けて入れてください。",
                )
            else:
                top = TopPage.load()
                top.body = body
                top.save()
                self.counts["トップの文章"] += 1
        else:
            self.warn(root, path, f"知らない種類（{kind}）なので移しません。")

    def import_post(self, root, path, matter, body):
        issuer = None
        if matter.get("issuerId"):
            issuer = Issuer.objects.filter(pk=matter["issuerId"]).first()
            if issuer is None:
                self.warn(root, path, f"バッジ発行機関（{matter['issuerId']}）が登録されていないので移しません。")
                return
        Post.objects.update_or_create(
            issuer=issuer,
            slug=str(matter["slug"]),
            defaults={"title": matter["title"], "published_on": matter["datePublished"], "body": body},
            create_defaults={
                "title": matter["title"],
                "published_on": matter["datePublished"],
                "body": body,
                "is_draft": False,
            },
        )
        self.counts["お知らせ"] += 1

    def order_pages(self, menu_orders, pages):
        """メニューに出すページは order の順、出さないページはその後ろに並べる。"""
        sort_key = 0
        for _, pk in sorted(menu_orders):
            sort_key += 1
            SitePage.objects.filter(pk=pk).update(sort_key=sort_key)
        for pk in pages:
            sort_key += 1
            SitePage.objects.filter(pk=pk).update(sort_key=sort_key)

    # --- 機関のロゴ ---

    def import_logos(self, logo_path):
        for issuer in Issuer.objects.exclude(url__isnull=True).exclude(url="").order_by("pk"):
            url = urljoin(issuer.url, logo_path)
            try:
                response = requests.get(url, timeout=30)
                response.raise_for_status()
            except requests.RequestException as e:
                self.warnings.append(f"{issuer}：ロゴを取得できませんでした（{url}）：{e}")
                continue
            content_type = response.headers.get("Content-Type", "").split(";")[0].strip()
            extension = LOGO_CONTENT_TYPES.get(content_type)
            if extension is None:
                self.warnings.append(f"{issuer}：ロゴが SVG・PNG ではありません（{url}、{content_type}）")
                continue
            file = ContentFile(response.content, name=f"logo{extension}")
            try:
                validate_logo_image(file)
            except ValidationError as e:
                self.warnings.append(f"{issuer}：ロゴを移せません（{url}）：{' '.join(e.messages)}")
                continue
            issuer.logo.save(file.name, file, save=False)
            issuer.save(update_fields=["logo"])
            self.counts["ロゴ"] += 1
