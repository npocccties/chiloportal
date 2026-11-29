#
# 取り込みのコンテナで動かし続け、管理画面からの取り込みの依頼（ImportJob）を順に処理する。
# Moodle の定期の問い合わせも、時刻になったらここで依頼に入れる（moodle_sync.queue_due_syncs）。
#
#   python manage.py import_worker          # 動かし続ける（docker compose の worker サービス）
#   python manage.py import_worker --once   # 待っている依頼を1回だけ処理して終える
#
import logging
import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from ...importer import process_job
from ...moodle_sync import queue_due_syncs
from ...models import ImportJob

logger = logging.getLogger(__name__)

# 依頼がないときに、次に見に行くまでの秒数
IDLE_SECONDS = 3
# 取り込み中のまま、この時間進んでいない依頼は、コンテナが止まったものとして待ちに戻す。
# 1件の取り込み（バッジ・スタンプ・画像の取得。1回の通信は importer.REQUEST_TIMEOUT で打ち切る）より十分長くする
STALE_AFTER = timedelta(minutes=15)


def resume_stale_jobs():
    """止まったコンテナが残した「取り込み中」の依頼を待ちに戻す（取り込み済みの行はそのまま、残りから続ける）。

    ほかのコンテナが今処理している依頼（最近進んでいるもの）は戻さない。
    """
    threshold = timezone.now() - STALE_AFTER
    stale = ImportJob.objects.filter(status=ImportJob.Status.RUNNING).filter(
        Q(heartbeat_at__lt=threshold) | Q(heartbeat_at__isnull=True, started_at__lt=threshold)
        | Q(heartbeat_at__isnull=True, started_at__isnull=True)
    )
    resumed = stale.update(status=ImportJob.Status.QUEUED)
    if resumed:
        logger.info(f"Resumed {resumed} import job(s)")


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
        job.started_at = job.heartbeat_at = timezone.now()
        job.save(update_fields=["status", "started_at", "heartbeat_at"])
        return job


class Command(BaseCommand):
    help = "管理画面からの取り込みの依頼を処理する"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="待っている依頼を処理したら終える")

    def handle(self, *args, **options):
        while True:
            resume_stale_jobs()
            # 定期の問い合わせの時刻になった Moodle を、依頼に入れる
            queue_due_syncs()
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
