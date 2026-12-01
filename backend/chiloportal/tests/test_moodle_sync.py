"""Moodle との連携（トークン・問い合わせ・候補・非表示の連動）と、Moodle 5.2 以降のバッジの JSON の取り込み。

外の Moodle には接続せず、バッジの JSON は fixtures を、問い合わせ（プラグイン local_chiloportal）は偽の一覧を返す。
"""
import datetime
import json
import os
import re
from unittest import mock

import requests
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from .. import importer, moodle_sync, tokens
from ..models import ImportItem, ImportJob, KnowledgeBadges, Moodle, MoodleBadge, WisdomBadges
from .commands.test_import_badge import FIXTURE_DIR, PNG_BYTES, make_response
from .shibboleth import ShibbolethLoginMixin, shibboleth_settings
from .test_import_jobs import BADGE_URL, ImportTestCase, fake_get

KEY = Fernet.generate_key().decode()
NEW_BADGE_URL = "https://moodle.example.org/badges/json/badge.php?id=41"
STAMP_IDS = [36, 37, 38, 39]


def load_fixture(badge_id):
    with open(os.path.join(FIXTURE_DIR, f"badge_json_{badge_id}.json"), encoding="utf-8") as f:
        return json.load(f)


def new_format(data):
    """Moodle 5.2 以降のバッジの JSON の形にする（ID・関連づけ・画像の形が変わる）。"""
    data = dict(data)
    badge_id = re.search(r"id=(\d+)", data["id"]).group(1)
    data["id"] = f"https://moodle.example.org/badges/json/badge.php?id={badge_id}&obversion=v2p0"
    if "alignments" in data:
        data["alignment"] = data.pop("alignments")
    data["image"] = data["image"]["id"]
    return data


def fake_get_new(url, **kwargs):
    """Moodle 5.2 以降：badge_json.php は発行者の JSON を返し、バッジは json/badge.php から返す。"""
    match = re.fullmatch(r"https://moodle\.example\.org/badges/badge_json\.php\?id=(\d+)", url)
    if match:
        issuer = {"name": "テスト大学", "url": "https://moodle.example.org/", "type": "Issuer"}
        return make_response(url, json.dumps(issuer).encode(), "application/json")
    match = re.fullmatch(r"https://moodle\.example\.org/badges/json/badge\.php\?id=(\d+)", url)
    if match:
        data = new_format(load_fixture(match.group(1)))
        return make_response(url, json.dumps(data, ensure_ascii=False).encode(), "application/json")
    if re.fullmatch(r"https://moodle\.example\.org/pluginfile\.php/\d+/badges/badgeimage/\d+/f1", url):
        return make_response(url, PNG_BYTES, "image/png")
    raise requests.exceptions.ConnectionError(f"unexpected url: {url}")


def listed(badge_id, status="active", revision="r1", version="", alignment_count=0, new=False):
    path = "json/badge.php" if new else "badge_json.php"
    return {
        "id": badge_id,
        "name": f"バッジ {badge_id}",
        "status": status,
        "type": "site",
        "courseid": None,
        "coursename": None,
        "version": version,
        "alignment_count": alignment_count,
        "timemodified": 1000,
        "revision": revision,
        "badge_json_url": f"https://moodle.example.org/badges/{path}?id={badge_id}",
    }


def moodle_list(wisdom_status="active", wisdom_revision="r1", stamp_revision="s1", extra=()):
    """バッジ 41（能力バッジ）とスタンプ 36〜39 の一覧。"""
    badges = [listed(i, revision=stamp_revision) for i in STAMP_IDS]
    badges.append(listed(41, wisdom_status, wisdom_revision, version="1.0-wisdom", alignment_count=5))
    badges.extend(extra)
    return badges


class FakeMoodle:
    """プラグインの関数の偽物。受け取ったトークンと引数を覚える。"""

    def __init__(self, badges, page_size=500):
        self.badges = badges
        self.page_size = page_size
        self.calls = []

    def __call__(self, url, data=None, **kwargs):
        self.calls.append((url, dict(data), kwargs))
        start = int(data["limitfrom"])
        body = {"total": len(self.badges), "badges": self.badges[start : start + self.page_size]}
        return make_response(url, json.dumps(body).encode(), "application/json")


class SyncTestCase(ImportTestCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {tokens.KEY_ENV: KEY})
        env.start()
        self.addCleanup(env.stop)
        self.moodle.token = tokens.encrypt("secret-token-1234")
        self.moodle.save()

    def run_sync(self, badges, **kwargs):
        fake = FakeMoodle(badges, **kwargs)
        with mock.patch.object(moodle_sync.requests, "post", side_effect=fake):
            job = moodle_sync.queue_sync(self.moodle)
            importer.process_job(job)
        job.refresh_from_db()
        self.moodle.refresh_from_db()
        return job, fake

    def import_badge(self):
        badge = importer.import_url(BADGE_URL, self.category).badge
        badge.refresh_from_db()
        return badge


class TokenTest(SyncTestCase):
    def test_encrypt_and_decrypt(self):
        encrypted = tokens.encrypt("abc")
        self.assertNotIn("abc", encrypted)
        self.assertEqual(tokens.decrypt(encrypted), "abc")

    def test_missing_or_other_key(self):
        encrypted = tokens.encrypt("abc")
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: ""}):
            self.assertFalse(tokens.key_configured())
            with self.assertRaises(tokens.TokenKeyMissing):
                tokens.encrypt("abc")
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: "not-a-key"}):
            self.assertFalse(tokens.key_configured())
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: Fernet.generate_key().decode()}):
            with self.assertRaises(tokens.TokenUnreadable):
                tokens.decrypt(encrypted)


class NewMoodleJsonTest(ImportTestCase):
    """Moodle 5.2 以降のバッジの JSON（json/badge.php、alignment、画像が文字列）も取り込める。"""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(importer.requests, "get", side_effect=fake_get_new)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_import_new_format_with_old_stamp_links(self):
        outcome = importer.import_url(NEW_BADGE_URL, self.category)
        self.assertEqual(outcome.result, ImportItem.Result.CREATED)
        badge = outcome.badge
        self.assertEqual(badge.badge_class_id, "https://moodle.example.org/badges/json/badge.php?id=41&obversion=v2p0")
        self.assertEqual(badge.alignments_targetname, "テスト用コース")
        self.assertIsNone(badge.image_author)
        # スタンプへのリンクは badge_json.php のまま（発行者の JSON が返る）なので、json/badge.php から取り直す
        stamps = KnowledgeBadges.objects.filter(wisdom_badges=badge).order_by("badge_class_id")
        self.assertEqual(stamps.count(), 4)
        self.assertTrue(all("json/badge.php" in s.badge_class_id for s in stamps))
        self.assertTrue(all(s.criteria_knowledge_badges.exists() for s in stamps))

    def test_badge_json_url_returning_issuer_is_refetched(self):
        outcome = importer.import_url(BADGE_URL)
        self.assertEqual(outcome.result, ImportItem.Result.CREATED)
        self.assertIn("json/badge.php?id=41", outcome.badge.badge_class_id)

    def test_upgraded_moodle_updates_existing_badge(self):
        # Moodle 4.5 のときに取り込んだバッジを、5.2 以降に上げたあとに取り込み直しても、別のバッジにならない
        with mock.patch.object(importer.requests, "get", side_effect=fake_get):
            old = importer.import_url(BADGE_URL, self.category).badge
        outcome = importer.import_url(NEW_BADGE_URL)
        self.assertEqual(outcome.badge.pk, old.pk)
        self.assertEqual(WisdomBadges.objects.count(), 1)
        self.assertIn("json/badge.php", WisdomBadges.objects.get().badge_class_id)

    def test_moodle_badge_key(self):
        key = importer.moodle_badge_key
        self.assertEqual(key(BADGE_URL), ("moodle.example.org:443", "", 41))
        self.assertEqual(key(NEW_BADGE_URL + "&obversion=v2p0"), ("moodle.example.org:443", "", 41))
        self.assertEqual(key("https://example.org/moodle/badges/badge_json.php?id=3"), ("example.org:443", "/moodle", 3))
        self.assertIsNone(key("https://moodle.example.org/course/view.php?id=3"))
        self.assertIsNone(key("https://moodle.example.org/badges/badge_json.php?id=x"))


class FetchTest(SyncTestCase):
    def test_pages_and_sends_token_in_body(self):
        heartbeats = []
        original = moodle_sync.call_moodle

        def record(*args, **kwargs):
            heartbeats.append(ImportJob.objects.get(kind=ImportJob.Kind.SYNC).heartbeat_at)
            return original(*args, **kwargs)

        with mock.patch.object(moodle_sync, "call_moodle", side_effect=record):
            job, fake = self.run_sync(moodle_list(), page_size=2)
        # 問い合わせごとに「最後に進んだ日時」を進める（長い問い合わせを、止まったものと見なさない）
        self.assertEqual(heartbeats[0], None)
        self.assertTrue(all(heartbeats[1:]))
        self.assertEqual(job.error, "")
        self.assertEqual(len(fake.calls), 3)
        url, data, kwargs = fake.calls[0]
        self.assertEqual(url, "https://moodle.example.org/webservice/rest/server.php")
        self.assertEqual((data["wstoken"], data["wsfunction"], data["since"]), ("secret-token-1234", "local_chiloportal_get_badges", 0))
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(MoodleBadge.objects.filter(moodle=self.moodle).count(), 5)
        self.assertTrue(self.moodle.last_sync_ok)
        self.assertIn("バッジ 5 件", self.moodle.last_sync_message)

    def test_failed_sync_summary(self):
        from django.contrib import admin

        from ..admin import ImportJobAdmin

        with mock.patch.object(moodle_sync.requests, "post", side_effect=requests.exceptions.ConnectionError()):
            job = moodle_sync.queue_sync(self.moodle)
            importer.process_job(job)
        job.refresh_from_db()
        self.assertEqual(ImportJobAdmin(ImportJob, admin.site).summary(job), "失敗：Moodle に接続できませんでした。（ConnectionError）")

    def assert_sync_fails(self, response, expected):
        badge = self.import_badge()
        with mock.patch.object(moodle_sync.requests, "post", return_value=response):
            job = moodle_sync.queue_sync(self.moodle)
            importer.process_job(job)
        job.refresh_from_db()
        self.moodle.refresh_from_db()
        self.assertIn(expected, job.error)
        self.assertFalse(self.moodle.last_sync_ok)
        self.assertIn(expected, self.moodle.last_sync_message)
        # 失敗したら、ポータルのバッジは何も変えない
        self.assertFalse(job.items.exists())
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.HIDDEN)
        self.assertNotIn("secret-token", job.error)

    def body(self, data):
        return make_response("https://moodle.example.org/webservice/rest/server.php", json.dumps(data).encode(), "application/json")

    def test_moodle_error(self):
        error = {"exception": "moodle_exception", "errorcode": "invalidtoken", "message": "Invalid token"}
        self.assert_sync_fails(self.body(error), "invalidtoken")

    def test_redirect(self):
        response = self.body({})
        response.status_code = 303
        response.headers["Location"] = "https://moodle.example.org/login/index.php"
        self.assert_sync_fails(response, "転送されました")

    def test_old_plugin_without_revision(self):
        badges = moodle_list()
        del badges[0]["revision"]
        self.assert_sync_fails(self.body({"total": len(badges), "badges": badges}), "プラグイン")

    def test_badge_url_must_belong_to_registered_moodle(self):
        # 応答のバッジの URL で、ほかのホストに接続させない。番号の食い違いも受け付けない
        for url in [
            "https://other.example.org/badges/badge_json.php?id=41",
            "https://moodle.example.org/badges/badge_json.php?id=40",
            "https://moodle.example.org/elsewhere/badges/badge_json.php?id=41",
        ]:
            badges = moodle_list()
            badges[-1]["badge_json_url"] = url
            self.assert_sync_fails(self.body({"total": len(badges), "badges": badges}), "登録した Moodle のものではありません")

    def test_incomplete_list(self):
        self.assert_sync_fails(self.body({"total": 10, "badges": moodle_list()}), "最後まで受け取れませんでした")

    def test_empty_list_with_imported_badges(self):
        self.assert_sync_fails(self.body({"total": 0, "badges": []}), "1つも返しませんでした")

    def test_connection_error(self):
        badge = self.import_badge()
        with mock.patch.object(moodle_sync.requests, "post", side_effect=requests.exceptions.SSLError("expired")):
            job = moodle_sync.queue_sync(self.moodle)
            importer.process_job(job)
        job.refresh_from_db()
        self.assertIn("SSL の証明書", job.error)
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.HIDDEN)

    def test_token_problems(self):
        self.moodle.token = ""
        self.moodle.save()
        job, _ = self.run_sync(moodle_list())
        self.assertIn("トークンが設定されていません", job.error)
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: KEY}):
            self.moodle.token = tokens.encrypt("abc")
            self.moodle.save()
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: Fernet.generate_key().decode()}):
            job, _ = self.run_sync(moodle_list())
        self.assertIn("入れ直してください", job.error)


class ApplyTest(SyncTestCase):
    def results(self, job):
        return sorted(job.items.values_list("result", flat=True))

    def test_first_sync_reimports_then_only_changes(self):
        badge = self.import_badge()
        self.assertEqual(badge.moodle_revision, "")
        # 初めての問い合わせでは、取り込んであるバッジを一度取り込み直し、中身の版を記録する
        job, _ = self.run_sync(moodle_list())
        self.assertEqual(self.results(job), [ImportItem.Result.UNCHANGED])
        badge.refresh_from_db()
        self.assertNotEqual(badge.moodle_revision, "")
        row = MoodleBadge.objects.get(moodle=self.moodle, moodle_badge_id=41)
        self.assertEqual(row.wisdom_badge, badge)
        self.assertTrue(row.is_wisdom)
        # 変わっていなければ、取り込み直さない
        job, _ = self.run_sync(moodle_list())
        self.assertFalse(job.items.exists())
        # バッジの関連づけ・クライテリアが変わった（revision が変わった）
        job, _ = self.run_sync(moodle_list(wisdom_revision="r2"))
        self.assertEqual(self.results(job), [ImportItem.Result.UNCHANGED])
        # スタンプだけが変わった
        job, _ = self.run_sync(moodle_list(wisdom_revision="r2", stamp_revision="s2"))
        self.assertEqual(job.items.get().wisdom_badge, badge)
        job, _ = self.run_sync(moodle_list(wisdom_revision="r2", stamp_revision="s2"))
        self.assertFalse(job.items.exists())

    def test_failed_reimport_is_retried(self):
        self.import_badge()
        with mock.patch.object(importer.requests, "get", side_effect=requests.exceptions.ConnectionError()):
            job, _ = self.run_sync(moodle_list())
        self.assertEqual(self.results(job), [ImportItem.Result.ERROR])
        job, _ = self.run_sync(moodle_list())
        self.assertEqual(self.results(job), [ImportItem.Result.UNCHANGED])

    def test_hide_and_restore(self):
        badge = self.import_badge()
        badge.status = WisdomBadges.Status.PUBLISHED
        badge.save()
        self.run_sync(moodle_list())
        for status in ["inactive", "archived"]:
            job, _ = self.run_sync(moodle_list(wisdom_status=status))
            badge.refresh_from_db()
            self.assertEqual(badge.status, WisdomBadges.Status.AUTO_HIDDEN, status)
        self.assertEqual(self.results(job), [])  # すでに非表示なら、何もしない
        # Moodle で有効に戻ったら「ポータル非表示」に戻す（公開し直すのは管理者）
        job, _ = self.run_sync(moodle_list())
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.HIDDEN)
        self.assertEqual(self.results(job), [ImportItem.Result.RESTORED])
        # Moodle で完全に削除された（一覧にない）
        badges = [b for b in moodle_list() if b["id"] != 41]
        job, _ = self.run_sync(badges)
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.AUTO_HIDDEN)
        self.assertEqual(self.results(job), [ImportItem.Result.HIDDEN])
        self.assertFalse(MoodleBadge.objects.filter(moodle_badge_id=41).exists())

    def test_excluded_badge_is_left_alone(self):
        badge = self.import_badge()
        badge.status = WisdomBadges.Status.PUBLISHED
        badge.import_excluded = True
        badge.save()
        job, _ = self.run_sync(moodle_list(wisdom_status="archived", wisdom_revision="r9"))
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.PUBLISHED)
        self.assertFalse(job.items.exists())

    def test_candidates_and_auto_import(self):
        job, _ = self.run_sync(moodle_list(extra=[listed(50, "inactive", version="1.0-wisdom", alignment_count=1)]))
        self.assertFalse(job.items.exists())
        self.assertIn("候補 1", self.moodle.last_sync_message)
        candidates = MoodleBadge.objects.filter(is_wisdom=True, status="active", wisdom_badge__isnull=True)
        self.assertEqual(list(candidates.values_list("moodle_badge_id", flat=True)), [41])
        self.moodle.new_badges = Moodle.NewBadges.AUTO_IMPORT
        self.moodle.save()
        job, _ = self.run_sync(moodle_list())
        self.assertEqual(self.results(job), [ImportItem.Result.CREATED])
        badge = WisdomBadges.objects.get()
        # 自動で取り込んだバッジは、ポータル非表示・カテゴリなしで入る
        self.assertEqual((badge.status, badge.portal_category), (WisdomBadges.Status.HIDDEN, None))
        self.assertEqual(MoodleBadge.objects.get(moodle_badge_id=41).wisdom_badge, badge)
        job, _ = self.run_sync(moodle_list())
        self.assertFalse(job.items.exists())

    def test_judge_by_version(self):
        with mock.patch.object(importer.BadgeImporter, "judge_badge", "version"):
            self.run_sync(moodle_list(extra=[listed(51, version="1.0-knowledge", alignment_count=2)]))
        wisdom = dict(MoodleBadge.objects.values_list("moodle_badge_id", "is_wisdom"))
        self.assertEqual((wisdom[41], wisdom[51], wisdom[36]), (True, False, False))

    def test_other_moodle_badges_are_untouched(self):
        other = Moodle.objects.create(name="ほかの Moodle", url="https://other.example.org/")
        badge = self.import_badge()
        with mock.patch.object(moodle_sync.requests, "post", side_effect=FakeMoodle([listed(1)])):
            job = moodle_sync.queue_sync(other)
            with mock.patch.dict(os.environ, {tokens.KEY_ENV: KEY}):
                other.token = tokens.encrypt("t")
                other.save()
            importer.process_job(job)
        badge.refresh_from_db()
        self.assertEqual(badge.status, WisdomBadges.Status.HIDDEN)


class ScheduleTest(SyncTestCase):
    def at(self, hour, minute=0, day=1):
        return timezone.make_aware(datetime.datetime(2026, 12, day, hour, minute))

    def test_schedule_next_sync(self):
        self.moodle.sync_enabled = True
        self.moodle.sync_time = datetime.time(4, 0)
        self.moodle.schedule_next_sync(self.at(3, 59))
        self.assertEqual(self.moodle.next_sync_at, self.at(4))
        self.moodle.schedule_next_sync(self.at(4))
        self.assertEqual(self.moodle.next_sync_at, self.at(4, day=2))
        self.moodle.sync_enabled = False
        self.moodle.schedule_next_sync(self.at(3))
        self.assertIsNone(self.moodle.next_sync_at)

    def test_queue_due_syncs_once_and_no_duplicates(self):
        self.moodle.sync_enabled = True
        self.moodle.next_sync_at = self.at(4, day=1)
        self.moodle.save()
        # 何日分も過ぎていても、1回だけ依頼して、次は翌日の時刻
        queued = moodle_sync.queue_due_syncs(self.at(9, day=5))
        self.assertEqual(len(queued), 1)
        self.moodle.refresh_from_db()
        self.assertEqual(self.moodle.next_sync_at, self.at(4, day=6))
        self.assertEqual(moodle_sync.queue_due_syncs(self.at(10, day=5)), [])
        # 待っている問い合わせがあれば、新しく作らない
        self.assertEqual(moodle_sync.queue_sync(self.moodle).pk, queued[0].pk)

    def test_worker_queues_and_runs_due_sync(self):
        self.moodle.sync_enabled = True
        self.moodle.next_sync_at = timezone.now() - datetime.timedelta(minutes=1)
        self.moodle.save()
        with mock.patch.object(moodle_sync.requests, "post", side_effect=FakeMoodle(moodle_list())):
            call_command("import_worker", "--once")
        job = ImportJob.objects.get(kind=ImportJob.Kind.SYNC)
        self.assertEqual(job.status, ImportJob.Status.DONE)
        self.assertEqual(job.created_by, None)
        self.assertEqual(MoodleBadge.objects.count(), 5)


@shibboleth_settings
class MoodleAdminTest(ShibbolethLoginMixin, SyncTestCase):
    def form_data(self, **changes):
        data = {
            "name": self.moodle.name,
            "url": self.moodle.url,
            "issuers": [self.univ.pk],
            "sync_time": "04:00",
            "new_badges": "candidates",
            "token_input": "",
        }
        data.update(changes)
        return data

    def test_token_is_encrypted_and_not_shown(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_moodle_change", args=[self.moodle.pk])
        response = self.client.post(url, self.form_data(token_input="new-token-abcd", sync_enabled="on"))
        self.assertEqual(response.status_code, 302)
        self.moodle.refresh_from_db()
        self.assertNotIn("new-token", self.moodle.token)
        self.assertEqual(tokens.decrypt(self.moodle.token), "new-token-abcd")
        self.assertIsNotNone(self.moodle.next_sync_at)
        page = self.client.get(url).content.decode()
        self.assertNotIn("new-token-abcd", page)
        self.assertIn("設定済み（末尾 …abcd）", page)
        # 空のまま保存しても、トークンは変わらない
        self.client.post(url, self.form_data(sync_enabled="on"))
        self.moodle.refresh_from_db()
        self.assertEqual(tokens.decrypt(self.moodle.token), "new-token-abcd")

    def test_sync_time_is_minutes(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_moodle_change", args=[self.moodle.pk])
        self.client.post(url, self.form_data(sync_time="10:01:21"))
        self.moodle.refresh_from_db()
        self.assertEqual(self.moodle.sync_time, datetime.time(10, 1))
        self.assertContains(self.client.get(url), 'value="10:01"')

    def test_sync_needs_token_and_key(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_moodle_change", args=[self.moodle.pk])
        response = self.client.post(url, self.form_data(clear_token="on", sync_enabled="on"))
        self.assertContains(response, "定期の問い合わせには、トークンが必要です。")
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: ""}):
            response = self.client.post(url, self.form_data(token_input="abc"))
        self.assertContains(response, "MOODLE_TOKEN_KEY")

    def test_unreadable_token_is_shown(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_moodle_change", args=[self.moodle.pk])
        with mock.patch.dict(os.environ, {tokens.KEY_ENV: Fernet.generate_key().decode()}):
            self.assertContains(self.client.get(url), "入れ直しが必要")

    def test_sync_now(self):
        self.login(self.overall)
        url = reverse("admin:chiloportal_moodle_change", args=[self.moodle.pk])
        response = self.client.post(url, self.form_data(_sync_now="1"), follow=True)
        self.assertContains(response, "問い合わせを依頼しました")
        self.assertEqual(ImportJob.objects.filter(kind=ImportJob.Kind.SYNC, moodle=self.moodle).count(), 1)
        changelist = reverse("admin:chiloportal_moodle_changelist")
        self.client.post(changelist, {"action": "sync_now", "_selected_action": [self.moodle.pk]})
        self.assertEqual(ImportJob.objects.filter(kind=ImportJob.Kind.SYNC, moodle=self.moodle).count(), 1)
        # 問い合わせの結果が、一覧と取り込みの画面に出る
        with mock.patch.object(moodle_sync.requests, "post", side_effect=FakeMoodle(moodle_list())):
            importer.process_job(ImportJob.objects.get(kind=ImportJob.Kind.SYNC))
        page = self.client.get(changelist)
        self.assertContains(page, "成功：バッジ 5 件を受け取りました")
        # 取り込める候補の数と、候補の一覧へのリンク
        self.assertContains(page, f'?moodle__id__exact={self.moodle.pk}">1 件</a>')
        # 取り込む行がなくても、問い合わせの依頼の画面に結果が出る
        job = ImportJob.objects.get(kind=ImportJob.Kind.SYNC)
        self.assertFalse(job.items.exists())
        detail = self.client.get(reverse("admin:chiloportal_importjob_change", args=[job.pk]))
        self.assertContains(detail, "成功：バッジ 5 件を受け取りました。候補 1")

    def test_candidates_for_issuer_admin(self):
        other = Moodle.objects.create(name="ほかの Moodle", url="https://other.example.org/")
        self.run_sync(moodle_list())
        MoodleBadge.objects.create(
            moodle=other, moodle_badge_id=1, name="ほかのバッジ", status="active", is_wisdom=True, revision="x",
            json_url="https://other.example.org/badges/badge_json.php?id=1",
        )
        self.login(self.issuer_admin)
        changelist = reverse("admin:chiloportal_moodlebadge_changelist")
        response = self.client.get(changelist)
        self.assertContains(response, "バッジ 41")
        self.assertNotContains(response, "バッジ 36")  # スタンプは候補に出ない
        self.assertNotContains(response, "ほかのバッジ")  # 担当機関に割り当てていない Moodle
        self.assertNotContains(response, "ほかの Moodle")  # 絞り込みにも、その Moodle の名前を出さない
        self.assertContains(self.client.get(changelist + "?show=all"), "バッジ 36")
        row = MoodleBadge.objects.get(moodle_badge_id=41)
        self.client.post(changelist, {"action": "import_badges", "_selected_action": [row.pk]})
        job = ImportJob.objects.get(kind=ImportJob.Kind.CANDIDATE)
        self.assertEqual((job.created_by, job.items.get().url, job.moodle), (self.issuer_admin, row.json_url, self.moodle))
        importer.process_job(job)
        row.refresh_from_db()
        self.assertIsNotNone(row.wisdom_badge)
        self.assertNotContains(self.client.get(changelist), "バッジ 41")
        # Moodle の登録は全体管理者だけ
        self.assertEqual(self.client.get(reverse("admin:chiloportal_moodle_changelist")).status_code, 403)
