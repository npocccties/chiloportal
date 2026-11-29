#
# Moodle のバッジを1つ取り込むコマンド（取り込みの本体は chiloportal/importer.py）
#
#   python manage.py import_badge --url=<バッジの JSON の URL> --pcid=<カテゴリの ID>
#
# 管理画面からは、URL・CSV・取り込み直しで取り込める（結果も残る）。
#
import logging

import requests  # noqa: F401  テストで requests.get を差し替えるため

from django.core.management.base import BaseCommand

from ...exceptions import AppException
from ...importer import BadgeImporter, normalize_host

logger = logging.getLogger(__name__)


class Command(BadgeImporter, BaseCommand):
    help = "Moodleのバッジのインポートコマンド"

    def add_arguments(self, parser):
        parser.add_argument(
            "--url", nargs="?", default="", type=str, help="バッジの取得URL"
        )
        parser.add_argument(
            "--pcid", nargs="?", default=0, type=int, help="ポータル独自カテゴリの主キー"
        )

    def report(self, message):
        super().report(message)
        self.stdout.write(message)

    def handle(self, *args, **options):
        logger.debug("------- Import start -------")
        # 指定した URL の Moodle からだけ取ってくる（スタンプ・画像・リダイレクト先も）
        self.source_host = normalize_host(options["url"]) or None
        try:
            json = self.request_badge_json(options["url"])
            self.do_import(json, options["pcid"])
            self.stdout.write("OK")
        except AppException as e:
            logger.error(str(e))
            self.stderr.write("NG")
        logger.debug("------- Import end -------")
