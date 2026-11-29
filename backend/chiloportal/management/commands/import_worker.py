#
# 取り込みのコンテナで動かし続け、管理画面からの取り込みの依頼（ImportJob）を順に処理する。
#
#   python manage.py import_worker          # 動かし続ける（docker compose の worker サービス）
#   python manage.py import_worker --once   # 待っている依頼を1回だけ処理して終える
#
import logging
import socket
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction
from django.utils import timezone

from ...importer import process_job
from ...models import ImportJob

logger = logging.getLogger(__name__)

# 依頼がないときに、次に見に行くまでの秒数
IDLE_SECONDS = 3
# Moodle からバッジや画像を取ってくるときに、待つ秒数の上限
REQUEST_TIMEOUT_SECONDS = 30


def take_job():
    """待っている依頼を1つ取り、取り込み中にする。複数のコンテナが同じ依頼を取らないよう、行を押さえる。"""
    with transaction.atomic():
        job = (
            ImportJob.objects.select_for_update(skip_locked=True)
            .filter(status=ImportJob.Status.QUEUED)
            .order_by("created_at", "pk")
            .first()
        )
        if job is None:
            return None
        job.status = ImportJob.Status.RUNNING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at"])
        return job


class Command(BaseCommand):
    help = "管理画面からの取り込みの依頼を処理する"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="待っている依頼を処理したら終える")

    def handle(self, *args, **options):
        # requests の通信が止まったままにならないよう、待つ時間の上限を決める
        socket.setdefaulttimeout(REQUEST_TIMEOUT_SECONDS)
        # 前に止まったときに取り込み中だった依頼は、残りを最初から続ける（取り込み済みの行はそのまま）
        resumed = ImportJob.objects.filter(status=ImportJob.Status.RUNNING).update(status=ImportJob.Status.QUEUED)
        if resumed:
            logger.info(f"Resumed {resumed} import job(s)")
        while True:
            job = take_job()
            if job is not None:
                logger.info(f"Import job {job.pk} start")
                process_job(job)
                logger.info(f"Import job {job.pk} end")
                continue
            if options["once"]:
                return
            # 長く動かし続けるので、待つ前に古くなった DB の接続を閉じる（次の問い合わせでつなぎ直す）
            close_old_connections()
            time.sleep(IDLE_SECONDS)
