#
# ポータルのページの作り直し（オンデマンド再生成）
#
# 機関ページ（/issuers/番号）・お知らせ・固定ページ・トップページは、フロントエンドが前もって作っておくページなので、
# 保存したら、フロントエンドに作り直すよう指示する。指示の単位は3つ。
# ・機関（issuer_ids）：機関ページと、その機関のお知らせのページ
# ・ページ（paths）：指定した URL のページ（例：/posts/20260401-01）
# ・すべて（all）：前もって作るすべてのページ（メニュー・フッターを変えたとき）
# 1回の保存（トランザクション）で予約されたものをまとめて、保存が確定してから1回だけ送る。
#
# REVALIDATE_URL（例：フロントエンドの /api/revalidate）と REVALIDATE_SECRET が設定されていなければ、何もしない。
# 指示が届かなくても、フロントエンドは一定の間隔でページを作り直す（REVALIDATE_INTERVAL_SECONDS）。
#
import json
import logging
import os
import threading
import urllib.request

from django.db import transaction

logger = logging.getLogger(__name__)

# カテゴリの保存では全機関のページを作り直すので、長めにする
TIMEOUT_SECONDS = 30

def _settings():
    return os.environ.get("REVALIDATE_URL", ""), os.environ.get("REVALIDATE_SECRET", "")


def send(issuer_ids=(), paths=(), all_pages=False):
    """フロントエンドに作り直しを指示する。失敗してもログに残すだけで、保存は止めない。"""
    url, secret = _settings()
    if not url or not secret or not (issuer_ids or paths or all_pages):
        return
    payload = {"issuer_ids": sorted(issuer_ids)}
    if paths:
        payload["paths"] = sorted(paths)
    if all_pages:
        payload["all"] = True
    body = json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}"},
    )
    target = "all pages" if all_pages else f"issuers: {sorted(issuer_ids)} paths: {sorted(paths)}"
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            result = json.loads(response.read() or b"{}")
        failed = result.get("failed") or []
        if failed:
            logger.warning(f"Revalidate failed for some pages: {failed}")
        else:
            logger.info(f"Revalidated {target}")
    except Exception as e:
        logger.error(f"Revalidate request failed: {target} ... {e}")


class _Pending:
    """保存が確定したときに呼ばれ、それまでに予約されたものをまとめて送る。

    確定待ちの処理（on_commit）そのものに予約を持たせるので、保存が取り消されたら予約も一緒に消える。
    """

    def __init__(self):
        self.issuer_ids = set()
        self.paths = set()
        self.all_pages = False

    def add(self, issuer_ids=(), paths=(), all_pages=False):
        self.issuer_ids.update(issuer_ids)
        self.paths.update(paths)
        self.all_pages = self.all_pages or all_pages

    def __call__(self):
        # 画面の応答を待たせないよう、別のスレッドで送る。
        # 取り込みのコマンドなどは送り終わるまで終了を待つ（daemon=False。送信は TIMEOUT_SECONDS で打ち切る）
        threading.Thread(
            target=send, args=(set(self.issuer_ids), set(self.paths), self.all_pages), daemon=False
        ).start()


def _reserve(issuer_ids=(), paths=(), all_pages=False):
    url, secret = _settings()
    if not url or not secret:
        return
    issuer_ids = {issuer_id for issuer_id in issuer_ids if issuer_id}
    paths = {path for path in paths if path}
    if not (issuer_ids or paths or all_pages):
        return
    connection = transaction.get_connection()
    if connection.in_atomic_block:
        # 同じトランザクションで予約済みなら、そこに足す（Django の内部の形が変わっていたら、まとめずに別に送る）
        try:
            for entry in connection.run_on_commit:
                func = entry[1]
                if isinstance(func, _Pending):
                    func.add(issuer_ids, paths, all_pages)
                    return
        except (AttributeError, IndexError, TypeError):
            pass
    pending = _Pending()
    pending.add(issuer_ids, paths, all_pages)
    transaction.on_commit(pending)


def request(*issuer_ids):
    """指定した機関のページ（機関ページと、その機関のお知らせ）の作り直しを予約する。"""
    _reserve(issuer_ids=issuer_ids)


def request_paths(*paths):
    """指定した URL のページの作り直しを予約する。"""
    _reserve(paths=paths)


def request_all():
    """前もって作るすべてのページの作り直しを予約する（メニュー・フッターを変えたとき）。"""
    _reserve(all_pages=True)
