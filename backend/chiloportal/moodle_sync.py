#
# Moodle への問い合わせ（Moodle のプラグイン local_chiloportal から、バッジの一覧を受け取る）
#
# 問い合わせは取り込みの依頼（ImportJob の種類 SYNC）として入れ、取り込みのコンテナ（import_worker）が処理する。
#   1. 一覧を最後まで受け取る。途中で失敗したら、ポータルは何も変えない（途中までの一覧で「消えた」と判断しないため）
#   2. 一覧を MoodleBadge に写す（候補の一覧に使う）
#   3. 取り込み済みのバッジ（取り込み対象から除外したものは除く）について、
#      ・Moodle で無効・削除 → ポータル非表示（Moodle で無効・削除）
#      ・Moodle で有効に戻った → ポータル非表示
#      ・中身が変わった（revision が違う） → 取り込み直す
#   4. 「自動で取り込む」の Moodle では、まだ取り込んでいない有効な能力バッジを取り込む
# 3 と 4 の取り込みは、同じ依頼の行（ImportItem）として、ほかの取り込みと同じように処理する。
#
import hashlib
import logging
from urllib.parse import urlparse

import requests
from django.db import transaction
from django.utils import timezone

from . import tokens
from .enums import BadgeType
from .exceptions import AppException
from .importer import MAX_RESPONSE_BYTES, REQUEST_TIMEOUT, BadgeImporter, moodle_badge_key
from .models import ImportItem, ImportJob, Moodle, MoodleBadge, WisdomBadges

logger = logging.getLogger(__name__)

WS_PATH = "/webservice/rest/server.php"
WS_FUNCTION = "local_chiloportal_get_badges"
# 1回の問い合わせで受け取るバッジの数（プラグインの上限）
PAGE_SIZE = 500
# 一覧が多すぎるときは、途中で止める（設定の誤りなどで延々と続けないため）
MAX_BADGES = 100000


class SyncError(AppException):
    """問い合わせが失敗した（ポータルは何も変えない）。"""


def moodle_base(moodle):
    """Moodle の場所（バッジの JSON の URL と比べる。moodle_badge_key の2つ目と同じ形）。"""
    return urlparse(moodle.url).path.rstrip("/")


def belongs_to(moodle, badge_class_id):
    """そのバッジ（の ID）が、この Moodle のものか。"""
    key = moodle_badge_key(badge_class_id)
    return key is not None and key[0] == moodle.host and key[1] == moodle_base(moodle)


# ---------------------------------------------------------------------------
# 一覧を受け取る
# ---------------------------------------------------------------------------


def call_moodle(moodle, token, limitfrom):
    url = moodle.url.rstrip("/") + WS_PATH
    data = {
        "wstoken": token,
        "wsfunction": WS_FUNCTION,
        "moodlewsrestformat": "json",
        "since": 0,
        "limitfrom": limitfrom,
        "limitnum": PAGE_SIZE,
    }
    try:
        # トークンは本文で送る（URL に載せない）。リダイレクトはたどらない（トークンをほかへ送らないため）
        response = requests.post(url, data=data, timeout=REQUEST_TIMEOUT, allow_redirects=False)
    except requests.exceptions.SSLError:
        raise SyncError(
            "Moodle に接続できませんでした。",
            "SSL の証明書を確かめられませんでした。期限切れや名前の違いなど、相手のサーバーの証明書を確かめてください",
        )
    except requests.exceptions.RequestException as e:
        raise SyncError("Moodle に接続できませんでした。", e.__class__.__name__)
    if response.is_redirect:
        raise SyncError(
            "Moodle の URL が転送されました。登録した URL を確かめてください。", response.headers.get("Location", "")
        )
    if len(response.content) > MAX_RESPONSE_BYTES:
        raise SyncError("Moodle の応答が大きすぎます。")
    try:
        body = response.json()
    except ValueError:
        raise SyncError(
            "Moodle の応答を読めませんでした。",
            f"HTTP {response.status_code}、{response.headers.get('Content-Type', '')}",
        )
    if isinstance(body, dict) and "exception" in body:
        # トークンが無効、プラグインが入っていない、権限がない、など
        raise SyncError("Moodle がエラーを返しました。", f"{body.get('errorcode', '')}：{body.get('message', '')}")
    if not isinstance(body, dict) or not isinstance(body.get("total"), int) or not isinstance(body.get("badges"), list):
        raise SyncError("Moodle の応答が、バッジの一覧の形ではありません。")
    return body


def fetch_badges(moodle, progress=None):
    """Moodle のバッジを、すべて受け取る。失敗したら SyncError。progress は1回の問い合わせごとに呼ぶ（進んだ印）。"""
    if not moodle.token:
        raise SyncError("トークンが設定されていません。管理画面の「Moodle」でトークンを入れてください。")
    try:
        token = tokens.decrypt(moodle.token)
    except tokens.TokenKeyMissing as e:
        raise SyncError(str(e))
    except tokens.TokenUnreadable as e:
        raise SyncError(str(e))
    badges, total = [], None
    while True:
        body = call_moodle(moodle, token, len(badges))
        if progress is not None:
            progress()
        if total is None:
            total = body["total"]
        elif body["total"] != total:
            raise SyncError("問い合わせの途中で、Moodle のバッジの数が変わりました。次の問い合わせで取り直します。")
        page = body["badges"]
        badges.extend(page)
        if not page or len(badges) >= total or len(badges) >= MAX_BADGES:
            break
    ids = [b.get("id") for b in badges if isinstance(b, dict)]
    if len(badges) != total or len(ids) != total or len(set(ids)) != total:
        raise SyncError("Moodle のバッジの一覧を最後まで受け取れませんでした。次の問い合わせで取り直します。")
    for badge in badges:
        if not all(
            [
                isinstance(badge.get("id"), int),
                badge.get("status") in MoodleBadge.Status.values,
                isinstance(badge.get("revision"), str),
                isinstance(badge.get("badge_json_url"), str),
            ]
        ):
            raise SyncError(
                "Moodle の応答に、必要な項目がありません。Moodle のプラグイン（local_chiloportal）を新しくしてください。"
            )
        # 取り込むのは、登録した Moodle の、その番号のバッジの JSON だけ（応答の URL でほかのホストに接続させない）
        key = moodle_badge_key(badge["badge_json_url"])
        if not belongs_to(moodle, badge["badge_json_url"]) or key[2] != badge["id"]:
            raise SyncError(
                "Moodle の応答のバッジの URL が、登録した Moodle のものではありません。登録した URL を確かめてください。",
                badge["badge_json_url"][:200],
            )
    return badges


# ---------------------------------------------------------------------------
# 受け取った一覧を反映する
# ---------------------------------------------------------------------------


def is_wisdom(badge):
    """一覧の1件が能力バッジか（取り込みと同じ判定。関連づけは数だけ分かるので、ある・なしで判定する）。"""
    alignments = [None] * badge.get("alignment_count", 0) or None
    return BadgeImporter().judge_wisdom_badge(alignments, badge.get("version")) == BadgeType.WISDOM


def badge_revision(badge, rows_by_id):
    """バッジとそのスタンプの、Moodle での中身の版（どれかが変わると変わる）。Moodle の一覧にないものがあれば空。"""
    key = moodle_badge_key(badge.badge_class_id)
    row = rows_by_id.get(key[2]) if key else None
    if row is None:
        return ""
    parts = [row.revision]
    for stamp_id in sorted(badge.knowledge_badges_wisdom_badges.values_list("badge_class_id", flat=True)):
        stamp_key = moodle_badge_key(stamp_id)
        stamp = rows_by_id.get(stamp_key[2]) if stamp_key and stamp_key[:2] == key[:2] else None
        parts.append(stamp.revision if stamp else f"missing:{stamp_id}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def imported_badges(moodle):
    """この Moodle から取り込んだバッジ（ID の形から判断する）。"""
    return [badge for badge in WisdomBadges.objects.order_by("pk") if belongs_to(moodle, badge.badge_class_id)]


def apply_badges(moodle, job, badges):
    """受け取った一覧を反映し、取り込み直し・自動の取り込みを依頼の行に入れる。結果のまとめを返す。"""
    now = timezone.now()
    imported = imported_badges(moodle)
    if not badges and imported:
        raise SyncError(
            "Moodle がバッジを1つも返しませんでした。取り込んだバッジがあるので、設定の誤りとみなして何も変えません。"
        )
    with transaction.atomic():
        # 管理画面での公開などと重ならないよう、取り込み済みのバッジを押さえ、今の状態を読み直す
        imported = list(WisdomBadges.objects.select_for_update().filter(pk__in=[b.pk for b in imported]).order_by("pk"))
        imported_by_id = {moodle_badge_key(b.badge_class_id)[2]: b for b in imported}
        # 1. 一覧を MoodleBadge に写す（Moodle で消えたものは消す）
        existing = {row.moodle_badge_id: row for row in MoodleBadge.objects.filter(moodle=moodle)}
        rows_by_id = {}
        for badge in badges:
            row = existing.pop(badge["id"], None) or MoodleBadge(moodle=moodle, moodle_badge_id=badge["id"])
            row.name = (badge.get("name") or "")[:512]
            row.status = badge["status"]
            row.course_name = (badge.get("coursename") or "")[:512]
            row.version = (badge.get("version") or "")[:256]
            row.alignment_count = max(0, int(badge.get("alignment_count") or 0))
            row.is_wisdom = is_wisdom(badge)
            row.revision = badge["revision"][:64]
            row.json_url = badge["badge_json_url"]
            row.wisdom_badge = imported_by_id.get(badge["id"])
            row.save()
            rows_by_id[row.moodle_badge_id] = row
        MoodleBadge.objects.filter(pk__in=[row.pk for row in existing.values()]).delete()

        # 2. 取り込み済みのバッジの非表示の連動と、取り込み直し
        items = []
        hidden = restored = reimport = 0
        for badge in imported:
            if badge.import_excluded:
                continue
            row = rows_by_id.get(moodle_badge_key(badge.badge_class_id)[2])
            if row is None or row.status != MoodleBadge.Status.ACTIVE:
                if badge.status != WisdomBadges.Status.AUTO_HIDDEN:
                    badge.status = WisdomBadges.Status.AUTO_HIDDEN
                    badge.save(update_fields=["status"])
                    items.append(done_item(job, badge, ImportItem.Result.HIDDEN, now))
                    hidden += 1
                continue
            if badge.status == WisdomBadges.Status.AUTO_HIDDEN:
                badge.status = WisdomBadges.Status.HIDDEN
                badge.save(update_fields=["status"])
                items.append(done_item(job, badge, ImportItem.Result.RESTORED, now))
                restored += 1
            if badge_revision(badge, rows_by_id) != badge.moodle_revision:
                items.append(ImportItem(job=job, url=row.json_url, wisdom_badge=badge))
                reimport += 1

        # 3. まだ取り込んでいない、有効な能力バッジ
        candidates = [
            row
            for row in rows_by_id.values()
            if row.is_wisdom and row.status == MoodleBadge.Status.ACTIVE and row.wisdom_badge_id is None
        ]
        auto = moodle.new_badges == Moodle.NewBadges.AUTO_IMPORT
        if auto:
            items.extend(ImportItem(job=job, url=row.json_url) for row in sorted(candidates, key=lambda r: r.moodle_badge_id))
        ImportItem.objects.bulk_create(items)

    parts = [f"バッジ {len(badges)} 件を受け取りました"]
    if reimport:
        parts.append(f"取り込み直し {reimport}")
    if hidden:
        parts.append(f"非表示 {hidden}")
    if restored:
        parts.append(f"有効に戻った {restored}")
    if candidates:
        parts.append(f"{'自動で取り込み' if auto else '候補'} {len(candidates)}")
    return "。".join([parts[0], "・".join(parts[1:])]) if len(parts) > 1 else parts[0] + "。"


def done_item(job, badge, result, now):
    return ImportItem(job=job, url=badge.badge_class_id, wisdom_badge=badge, result=result, processed_at=now)


def sync(job):
    """問い合わせの依頼の、問い合わせの部分（取り込みの行は、このあと process_job が処理する）。成功したら True。"""
    moodle = job.moodle
    if moodle is None:
        job.error = "Moodle の登録が削除されました。"
        return False
    try:
        # 一覧が大きい・Moodle が遅いときも、取り込み中のまま止まったと見なされないよう、問い合わせごとに印を付ける
        badges = fetch_badges(
            moodle, progress=lambda: ImportJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now())
        )
        message = apply_badges(moodle, job, badges)
        # 依頼の画面にも結果を出す（取り込む行がないときに、何もしなかったのか分かるように）
        job.note = message[:256]
        ok = True
    except AppException as e:
        message = e.describe()[:2000]
        job.error = message
        ok = False
    except Exception as e:  # 想定外の失敗でも、記録して取り込みのコンテナは動かし続ける
        logger.exception(f"Moodle sync failed: {moodle.pk}")
        message = f"問い合わせに失敗しました（{e.__class__.__name__}）。"
        job.error = message
        ok = False
    Moodle.objects.filter(pk=moodle.pk).update(
        last_synced_at=timezone.now(), last_sync_ok=ok, last_sync_message=message[:2000]
    )
    return ok


def record_revision(badge):
    """取り込めたバッジに、Moodle での中身の版を記録し、Moodle のバッジの一覧とつなぐ（次の問い合わせで比べる）。"""
    key = moodle_badge_key(badge.badge_class_id)
    if key is None:
        return
    for moodle in Moodle.objects.all():
        if moodle.host != key[0] or moodle_base(moodle) != key[1]:
            continue
        rows_by_id = {row.moodle_badge_id: row for row in MoodleBadge.objects.filter(moodle=moodle)}
        if key[2] not in rows_by_id:
            continue
        MoodleBadge.objects.filter(pk=rows_by_id[key[2]].pk).update(wisdom_badge=badge)
        WisdomBadges.objects.filter(pk=badge.pk).update(moodle_revision=badge_revision(badge, rows_by_id))
        return


# ---------------------------------------------------------------------------
# 依頼を入れる（定期・今すぐ）
# ---------------------------------------------------------------------------


def queue_sync(moodle, user=None):
    """問い合わせを依頼する。同じ Moodle の問い合わせが待ち・取り込み中なら、それを返す。"""
    with transaction.atomic():
        # 同時に押されても二重に作らないよう、Moodle の行を押さえてから確かめる
        Moodle.objects.select_for_update().filter(pk=moodle.pk).first()
        running = ImportJob.objects.filter(
            kind=ImportJob.Kind.SYNC, moodle=moodle, status__in=[ImportJob.Status.QUEUED, ImportJob.Status.RUNNING]
        ).first()
        if running is not None:
            return running
        return ImportJob.objects.create(kind=ImportJob.Kind.SYNC, moodle=moodle, created_by=user)


def queue_due_syncs(now=None):
    """時刻になった Moodle の問い合わせを依頼し、次の日時を翌日にする。止まっていて何日分過ぎていても1回だけ。"""
    now = now or timezone.now()
    queued = []
    due = Moodle.objects.filter(sync_enabled=True, next_sync_at__lte=now).values_list("pk", flat=True)
    for pk in due:
        with transaction.atomic():
            moodle = Moodle.objects.select_for_update(skip_locked=True).filter(pk=pk, next_sync_at__lte=now).first()
            if moodle is None:
                continue
            queued.append(queue_sync(moodle))
            moodle.schedule_next_sync(now)
            moodle.save(update_fields=["next_sync_at"])
    return queued
