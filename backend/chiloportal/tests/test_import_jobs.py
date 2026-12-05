"""管理画面からの取り込み（URL・CSV・取り込み直し）と、取り込みのコンテナ。外の Moodle には接続せず、fixtures の応答を返す。"""
import io
import os
import re
from datetime import timedelta
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .. import importer
from ..models import ImportItem, ImportJob, Issuer, IssuerMapping, Moodle, PortalCategory, WisdomBadges
from .commands.test_import_badge import FIXTURE_DIR, PNG_BYTES, make_response
from .shibboleth import ShibbolethLoginMixin, shibboleth_settings

BADGE_URL = "https://moodle.example.org/badges/badge_json.php?id=41"
STAMP_URL = "https://moodle.example.org/badges/badge_json.php?id=36"
OTHER_URL = "https://other.example.org/badges/badge_json.php?id=1"


def fake_get(url, **kwargs):
    match = re.fullmatch(r"https://moodle\.example\.org/badges/badge_json\.php\?id=(\d+)", url)
    if match:
        path = os.path.join(FIXTURE_DIR, f"badge_json_{match.group(1)}.json")
        if os.path.exists(path):
            with open(path, "rb") as f:
                return make_response(url, f.read(), "application/json")
    if re.fullmatch(r"https://moodle\.example\.org/pluginfile\.php/\d+/badges/badgeimage/\d+/f1", url):
        return make_response(url, PNG_BYTES, "image/png")
    raise requests.exceptions.ConnectionError(f"unexpected url: {url}")


class ImportTestCase(TestCase):
    def setUp(self):
        patcher = mock.patch.object(importer.requests, "get", side_effect=fake_get)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.category = PortalCategory.objects.create(name="カテゴリ", sort_key=1)
        self.univ = Issuer.objects.create(name="テスト大学", url="https://moodle.example.org/")
        IssuerMapping.objects.create(issuer_name="テスト大学", issuer_url="https://moodle.example.org/", issuer=self.univ)
        User = get_user_model()
        self.overall = User.objects.create(username="overall@example.org", is_staff=True, is_superuser=True)
        self.issuer_admin = User.objects.create(username="a@example.org", is_staff=True)
        self.other_admin = User.objects.create(username="b@example.org", is_staff=True)
        self.univ.admins.add(self.issuer_admin)
        self.moodle = Moodle.objects.create(name="テスト Moodle", url="https://moodle.example.org/")
        self.moodle.issuers.add(self.univ)


class ImportUrlTest(ImportTestCase):
    def test_created_unchanged_updated_excluded(self):
        outcome = importer.import_url(BADGE_URL, self.category)
        self.assertEqual(outcome.result, ImportItem.Result.CREATED)
        badge = outcome.badge
        self.assertEqual((badge.status, badge.portal_category, badge.issuer), (WisdomBadges.Status.HIDDEN, self.category, self.univ))
        self.assertEqual(importer.import_url(BADGE_URL).result, ImportItem.Result.UNCHANGED)
        # Moodle と違う名前になっていれば、取り込み直しで戻して「更新」
        WisdomBadges.objects.filter(pk=badge.pk).update(name="古い名前")
        self.assertEqual(importer.import_url(BADGE_URL).result, ImportItem.Result.UPDATED)
        # 除外したバッジは更新しない
        WisdomBadges.objects.filter(pk=badge.pk).update(name="古い名前", import_excluded=True)
        self.assertEqual(importer.import_url(BADGE_URL).result, ImportItem.Result.EXCLUDED)
        self.assertEqual(WisdomBadges.objects.get(pk=badge.pk).name, "古い名前")

    def test_stamp_is_rejected(self):
        with self.assertRaisesMessage(importer.AppException, "スタンプ"):
            importer.import_url(STAMP_URL)

    def test_unmapped_combination_is_noted(self):
        IssuerMapping.objects.all().delete()
        outcome = importer.import_url(BADGE_URL)
        self.assertIn("対応づけられていません", outcome.message)


class ImportErrorDetailTest(ImportTestCase):
    def test_error_shows_http_status_and_connection_failure(self):
        html = make_response(BADGE_URL, b"<html>login</html>", "text/html; charset=utf-8")
        html.status_code = 303
        with mock.patch.object(importer.requests, "get", return_value=html):
            job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, None, "")])
            importer.process_job(job)
        self.assertEqual(
            job.items.get().message, "JSONが取得できませんでした。（HTTP 303、text/html; charset=utf-8）"
        )
        job = importer.create_job(ImportJob.Kind.URL, self.overall, [(OTHER_URL, None, "")])
        importer.process_job(job)
        self.assertEqual(job.items.get().message, "JSONが取得できませんでした。（接続できませんでした：ConnectionError）")
        with mock.patch.object(
            importer.requests, "get", side_effect=requests.exceptions.SSLError("certificate has expired")
        ):
            job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, None, "")])
            importer.process_job(job)
        self.assertIn("SSL の証明書を確かめられませんでした", job.items.get().message)


class ImportSafetyTest(ImportTestCase):
    """ほかの機関のバッジの上書きや、ほかのホストへの接続をさせない。"""

    def json_response(self, url, **changes):
        import json

        with open(os.path.join(FIXTURE_DIR, "badge_json_41.json"), "rb") as f:
            data = json.load(f)
        data.update(changes)
        return make_response(url, json.dumps(data).encode(), "application/json")

    def test_badge_without_course_alignment_is_explained(self):
        # コースへの関連づけがないバッジは、DB のエラーではなく、直し方の分かる理由で断る
        response = self.json_response(
            BADGE_URL,
            alignments=[{"targetUrl": STAMP_URL, "targetName": "スタンプ"}],
        )
        with mock.patch.object(
            importer.requests, "get", side_effect=lambda url, **kwargs: response if url == BADGE_URL else fake_get(url)
        ):
            job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, self.category, "")])
            importer.process_job(job)
        item = job.items.get()
        self.assertEqual(item.result, ImportItem.Result.ERROR)
        self.assertIn("コースへの関連づけがないため取り込めません", item.message)
        self.assertFalse(WisdomBadges.objects.exists())

    def test_badge_id_must_belong_to_source_moodle(self):
        # 取り込み元とは別の Moodle のバッジの ID を名乗る JSON は取り込まない
        response = self.json_response(BADGE_URL, id="https://other.example.org/badges/badge_json.php?id=41")
        with mock.patch.object(importer.requests, "get", return_value=response):
            with self.assertRaises(importer.AppException) as e:
                importer.import_url(BADGE_URL)
        self.assertIn("取り込み元の Moodle のものではありません", e.exception.describe())

    def test_issuer_admin_cannot_update_other_issuers_badge(self):
        badge = importer.import_url(BADGE_URL, self.category).badge
        other = Issuer.objects.create(name="B大学")
        WisdomBadges.objects.filter(pk=badge.pk).update(issuer=other, name="B大学のバッジ")
        job = importer.create_job(ImportJob.Kind.REIMPORT, self.issuer_admin, [(badge.badge_class_id, None, "")])
        importer.process_job(job)
        self.assertEqual(job.items.get().result, ImportItem.Result.ERROR)
        self.assertIn("担当機関のバッジではない", job.items.get().message)
        self.assertEqual(WisdomBadges.objects.get(pk=badge.pk).name, "B大学のバッジ")
        # 全体管理者は取り込み直せる
        job = importer.create_job(ImportJob.Kind.REIMPORT, self.overall, [(badge.badge_class_id, None, "")])
        importer.process_job(job)
        self.assertEqual(job.items.get().result, ImportItem.Result.UPDATED)

    def test_reimport_checks_assigned_moodles_for_issuer_admin(self):
        job = importer.create_job(ImportJob.Kind.REIMPORT, self.other_admin, [(BADGE_URL, None, "")])
        self.assertEqual(job.items.get().result, ImportItem.Result.ERROR)

    def test_redirect_and_stamp_urls_must_stay_on_source_host(self):
        redirect = make_response(BADGE_URL, b"", "text/html")
        redirect.status_code = 302
        redirect.headers["Location"] = "http://169.254.169.254/latest/meta-data/"
        with mock.patch.object(importer.requests, "get", return_value=redirect) as get:
            with self.assertRaises(importer.AppException) as e:
                importer.import_url(BADGE_URL)
        self.assertIn("違うホストには接続しません", e.exception.describe())
        get.assert_called_once()
        # バッジの JSON にある、ほかのホストのスタンプの URL も取りに行かない
        response = self.json_response(
            BADGE_URL,
            alignments=[
                {"targetUrl": "https://moodle.example.org/course/view.php?id=52", "targetName": "コース"},
                {"targetUrl": "https://other.example.org/badges/badge_json.php?id=36", "targetName": "スタンプ"},
            ],
        )
        with mock.patch.object(
            importer.requests, "get", side_effect=lambda url, **kwargs: response if url == BADGE_URL else fake_get(url)
        ) as get:
            with self.assertRaises(importer.AppException) as e:
                importer.import_url(BADGE_URL)
        self.assertIn("違うホストには接続しません", e.exception.describe())
        self.assertNotIn("other.example.org", " ".join(call.args[0] for call in get.call_args_list))
        # 途中で止まったバッジは、登録しない（1件の取り込みは丸ごと取り消す）
        self.assertFalse(WisdomBadges.objects.exists())

    def test_requests_use_timeout_and_no_automatic_redirects(self):
        with mock.patch.object(importer.requests, "get", side_effect=fake_get) as get:
            importer.import_url(BADGE_URL)
        for call in get.call_args_list:
            self.assertEqual(call.kwargs, {"allow_redirects": False, "timeout": importer.REQUEST_TIMEOUT})

    def test_host_comparison_includes_port_and_normalizes(self):
        self.assertEqual(importer.normalize_host("https://LMS.Example.org./x"), "lms.example.org:443")
        self.assertEqual(importer.normalize_host("https://lms.example.org:8443/x"), "lms.example.org:8443")
        hosts = importer.allowed_hosts(self.issuer_admin)
        self.assertEqual(importer.check_url("https://moodle.example.org:8443/badges/badge_json.php?id=41", hosts),
                         "担当機関に割り当てられた Moodle のバッジではありません。")
        self.assertEqual(importer.check_url("https://MOODLE.example.org/badges/badge_json.php?id=41", hosts), "")


class CreateJobTest(ImportTestCase):
    def test_issuer_admin_limited_to_assigned_moodles(self):
        job = importer.create_job(
            ImportJob.Kind.CSV, self.issuer_admin, [(BADGE_URL, None, ""), (OTHER_URL, None, ""), ("ftp://x", None, "")]
        )
        results = list(job.items.order_by("pk").values_list("result", flat=True))
        self.assertEqual(results, [ImportItem.Result.PENDING, ImportItem.Result.ERROR, ImportItem.Result.ERROR])
        self.assertEqual(job.status, ImportJob.Status.QUEUED)
        # 割り当てのない機関管理者は、どの Moodle のバッジも取り込めない（全部エラーならその場で終わる）
        job = importer.create_job(ImportJob.Kind.URL, self.other_admin, [(BADGE_URL, None, "")])
        self.assertEqual(job.items.get().result, ImportItem.Result.ERROR)
        self.assertEqual(job.status, ImportJob.Status.DONE)
        # 全体管理者は制限なし
        job = importer.create_job(ImportJob.Kind.URL, self.overall, [(OTHER_URL, None, "")])
        self.assertEqual(job.items.get().result, ImportItem.Result.PENDING)

    def test_parse_csv(self):
        text = '# コメント\nhttps://a.example.org/1,3\n\n https://a.example.org/2 \n"https://a.example.org/3?x=1,2",4\n'
        self.assertEqual(
            importer.parse_csv(text),
            [(2, "https://a.example.org/1", "3"), (4, "https://a.example.org/2", ""), (5, "https://a.example.org/3?x=1,2", "4")],
        )


class WorkerTest(ImportTestCase):
    def test_worker_processes_queued_jobs_and_keeps_going_after_errors(self):
        job = importer.create_job(
            ImportJob.Kind.CSV, self.overall, [(STAMP_URL, None, ""), (BADGE_URL, self.category, ""), (OTHER_URL, None, "")]
        )
        call_command("import_worker", "--once", stdout=io.StringIO())
        job.refresh_from_db()
        self.assertEqual(job.status, ImportJob.Status.DONE)
        self.assertIsNotNone(job.finished_at)
        results = list(job.items.order_by("pk").values_list("result", flat=True))
        self.assertEqual(results, [ImportItem.Result.ERROR, ImportItem.Result.CREATED, ImportItem.Result.ERROR])
        self.assertIsNotNone(job.items.get(result=ImportItem.Result.CREATED).wisdom_badge)

    def test_worker_resumes_interrupted_job(self):
        # 15 分以上進んでいない取り込み中の依頼は、止まったものとして続きから処理する
        job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, None, "")])
        old = timezone.now() - timedelta(minutes=30)
        ImportJob.objects.filter(pk=job.pk).update(status=ImportJob.Status.RUNNING, started_at=old, heartbeat_at=old)
        call_command("import_worker", "--once", stdout=io.StringIO())
        job.refresh_from_db()
        self.assertEqual(job.status, ImportJob.Status.DONE)
        self.assertEqual(job.items.get().result, ImportItem.Result.CREATED)

    def test_worker_leaves_job_running_elsewhere(self):
        # ほかのコンテナが今処理している依頼（最近進んでいるもの）は取らない
        job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, None, "")])
        now = timezone.now()
        ImportJob.objects.filter(pk=job.pk).update(status=ImportJob.Status.RUNNING, started_at=now, heartbeat_at=now)
        call_command("import_worker", "--once", stdout=io.StringIO())
        job.refresh_from_db()
        self.assertEqual(job.status, ImportJob.Status.RUNNING)
        self.assertEqual(job.items.get().result, ImportItem.Result.PENDING)


@shibboleth_settings
class ImportAdminTest(ShibbolethLoginMixin, ImportTestCase):
    def test_issuer_admin_imports_url_and_sees_only_own_jobs(self):
        self.login(self.issuer_admin)
        response = self.client.post(
            reverse("admin:chiloportal_importjob_add"), {"url": BADGE_URL, "portal_category": self.category.pk}
        )
        job = ImportJob.objects.get()
        self.assertRedirects(response, reverse("admin:chiloportal_importjob_change", args=[job.pk]), fetch_redirect_response=False)
        self.assertEqual((job.kind, job.created_by), (ImportJob.Kind.URL, self.issuer_admin))
        # 取り込み中は、画面を読み直して進み具合を出す
        response = self.client.get(reverse("admin:chiloportal_importjob_change", args=[job.pk]))
        self.assertContains(response, 'http-equiv="refresh"')
        # ほかの人の依頼は見えない
        other = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, None, "")])
        response = self.client.get(reverse("admin:chiloportal_importjob_changelist"))
        self.assertEqual([j.pk for j in response.context["cl"].result_list], [job.pk])
        response = self.client.get(reverse("admin:chiloportal_importjob_change", args=[other.pk]))
        self.assertRedirects(response, reverse("admin:index"), fetch_redirect_response=False)

    def test_csv_upload(self):
        self.login(self.overall)
        csv = f"{BADGE_URL},{self.category.pk}\n{OTHER_URL},9999\n".encode()
        response = self.client.post(
            reverse("admin:chiloportal_importjob_add"), {"csv_file": SimpleUploadedFile("badges.csv", csv)}
        )
        self.assertEqual(response.status_code, 302)
        job = ImportJob.objects.get()
        self.assertEqual((job.kind, job.note), (ImportJob.Kind.CSV, "badges.csv"))
        items = list(job.items.order_by("pk"))
        self.assertEqual((items[0].result, items[0].portal_category), (ImportItem.Result.PENDING, self.category))
        self.assertEqual(items[1].result, ImportItem.Result.ERROR)
        self.assertIn("カテゴリの ID（9999）が見つかりません", items[1].message)

    def test_url_or_csv_is_required(self):
        self.login(self.overall)
        response = self.client.post(reverse("admin:chiloportal_importjob_add"), {})
        self.assertContains(response, "どちらか一方を指定してください")
        self.assertFalse(ImportJob.objects.exists())

    def test_finished_job_shows_results_without_refresh(self):
        job = importer.create_job(ImportJob.Kind.URL, self.overall, [(BADGE_URL, self.category, "")])
        call_command("import_worker", "--once", stdout=io.StringIO())
        self.login(self.overall)
        response = self.client.get(reverse("admin:chiloportal_importjob_change", args=[job.pk]))
        self.assertNotContains(response, 'http-equiv="refresh"')
        self.assertContains(response, "新規 1")

    def test_reimport_and_exclude_actions(self):
        badge = importer.import_url(BADGE_URL, self.category).badge
        self.login(self.issuer_admin)
        changelist = reverse("admin:chiloportal_wisdombadges_changelist")
        self.client.post(changelist, {"action": "exclude_from_import", "_selected_action": [badge.pk]})
        self.assertTrue(WisdomBadges.objects.get(pk=badge.pk).import_excluded)
        # 除外しているかは、一覧の列（除外しているときだけ ✓）とバッジの画面で分かる
        response = self.client.get(changelist)
        self.assertContains(response, "column-excluded_mark")
        self.assertContains(response, 'alt="はい"')
        response = self.client.get(reverse("admin:chiloportal_wisdombadges_change", args=[badge.pk]))
        self.assertIs(response.context["adminform"].form["import_excluded"].value(), True)
        self.client.post(changelist, {"action": "include_in_import", "_selected_action": [badge.pk]})
        self.assertFalse(WisdomBadges.objects.get(pk=badge.pk).import_excluded)
        self.client.post(changelist, {"action": "reimport", "_selected_action": [badge.pk]})
        job = ImportJob.objects.get(kind=ImportJob.Kind.REIMPORT)
        self.assertEqual((job.created_by, job.items.get().url), (self.issuer_admin, badge.badge_class_id))

    def test_add_form_shows_importable_moodles(self):
        self.login(self.issuer_admin)
        response = self.client.get(reverse("admin:chiloportal_importjob_add"))
        self.assertContains(response, "テスト Moodle（https://moodle.example.org/）")
        self.login(self.other_admin)
        response = self.client.get(reverse("admin:chiloportal_importjob_add"))
        self.assertContains(response, "取り込める Moodle がまだありません")
        self.login(self.overall)
        response = self.client.get(reverse("admin:chiloportal_importjob_add"))
        self.assertContains(response, "どの URL のバッジでも取り込めます")

    def test_moodle_admin_is_overall_only(self):
        self.login(self.issuer_admin)
        self.assertEqual(self.client.get(reverse("admin:chiloportal_moodle_changelist")).status_code, 403)
        self.login(self.overall)
        self.assertEqual(self.client.get(reverse("admin:chiloportal_moodle_changelist")).status_code, 200)
