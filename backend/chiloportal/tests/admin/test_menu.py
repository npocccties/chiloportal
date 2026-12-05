"""管理画面のメニュー（番号付きの分類、役割ごとの出し分け、「やること」、見出しとパンくず）。"""
from django.urls import reverse

from ...models import IssuerMapping, Moodle, MoodleBadge
from .test_admin import AdminTestBase, Status


def menu_numbers(response):
    return [model["number"] for app in response.context["app_list"] for model in app["models"]]


class AdminMenuTest(AdminTestBase):
    def test_overall_admin_sees_all_groups_in_order(self):
        self.login(self.overall)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        groups = [app["name"] for app in response.context["app_list"]]
        self.assertEqual(
            groups,
            [
                "1 バッジの掲載情報",
                "2 バッジの取り込み",
                "3 機関ページの掲載情報",
                "4 Moodle との連携",
                "5 ポータル全体の掲載情報",
                "6 ポータル共通の表示設定",
                "7 教員育成指標",
                "8 管理ユーザー",
            ],
        )
        numbers = menu_numbers(response)
        self.assertEqual(numbers[:3], ["1-1", "1-2", "1-3"])
        self.assertIn("8-2", numbers)
        # メニューに載せていない画面は残っていない（「その他」が出ない）
        self.assertNotContains(response, "その他")
        # 2-2 は追加の画面、2-3 は一覧を開く
        items = {m["number"]: m for app in response.context["app_list"] for m in app["models"]}
        self.assertEqual(items["2-2"]["admin_url"], reverse("admin:chiloportal_importjob_add"))
        self.assertEqual(items["2-3"]["admin_url"], reverse("admin:chiloportal_importjob_changelist"))
        self.assertContains(response, "1-1 バッジの掲載情報の設定")

    def test_issuer_admin_numbers_do_not_skip(self):
        self.login(self.admin_a)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(menu_numbers(response), ["1-1", "1-2", "1-3", "2-1", "2-2", "2-3", "3-1", "3-2"])
        self.assertEqual(
            [app["name"] for app in response.context["app_list"]],
            ["1 バッジの掲載情報", "2 バッジの取り込み", "3 機関ページの掲載情報"],
        )

    def test_todo_counts_only_what_the_user_can_handle(self):
        IssuerMapping.objects.create(issuer_name="C大学", issuer_url="https://lms.c.example.org")
        self.login(self.overall)
        todo = {item["label"]: item["count"] for item in self.client.get(reverse("admin:index")).context["todo"]}
        hidden = 3  # a1・a3・b1（a2 は公開）
        self.assertEqual(todo, {"公開待ちのバッジ": hidden, "取り込み候補": 0, "対応づけていない組み合わせ": 1})
        # 機関管理者には、担当機関のバッジだけを数え、全体管理者の作業（対応づけ）は出さない
        self.login(self.admin_a)
        todo = {item["label"]: item["count"] for item in self.client.get(reverse("admin:index")).context["todo"]}
        self.assertEqual(todo, {"公開待ちのバッジ": 2, "取り込み候補": 0})

    def test_todo_link_opens_filtered_list(self):
        self.login(self.admin_a)
        url = next(i["url"] for i in self.client.get(reverse("admin:index")).context["todo"] if i["label"] == "公開待ちのバッジ")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({b.status for b in response.context["cl"].result_list}, {Status.HIDDEN})

    def test_list_and_form_titles_follow_menu(self):
        self.login(self.admin_a)
        response = self.client.get(reverse("admin:chiloportal_wisdombadges_changelist"))
        self.assertContains(response, "<h1>1-1 バッジの掲載情報の設定</h1>", html=True)
        # 何ができるかは、見出しの下に出す
        self.assertContains(response, "公開・非表示を切り替え")
        self.assertContains(response, "1 バッジの掲載情報")
        response = self.client.get(reverse("admin:chiloportal_wisdombadges_change", args=[self.badge_a1.pk]))
        self.assertContains(response, "<h1>1-1 バッジの掲載情報の設定</h1>", html=True)

    def test_manual_import_page_is_2_2_and_marked_current(self):
        self.login(self.admin_a)
        response = self.client.get(reverse("admin:chiloportal_importjob_add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<h1>2-2 バッジの手動取り込み</h1>", html=True)
        content = response.content.decode()
        # サイドバーで「今の項目」になるのは 2-2 だけ（同じ取り込みの依頼の一覧である 2-3 にはしない）
        self.assertEqual(content.count('aria-current="page"'), 1)
        self.assertIn('aria-current="page">2-2 バッジの手動取り込み', content)

    def test_app_index_still_opens(self):
        self.login(self.overall)
        self.assertEqual(self.client.get(reverse("admin:app_list", args=["chiloportal"])).status_code, 200)

    def test_sidebar_shows_todo_instead_of_filter(self):
        self.login(self.admin_a)
        response = self.client.get(reverse("admin:chiloportal_wisdombadges_changelist"))
        content = response.content.decode()
        # サイドバーには絞り込みの入力を出さず（見えない入力だけ残す）、「やること」を出す
        self.assertIn('<input type="hidden" id="nav-filter" value="">', content)
        self.assertNotIn('type="search" id="nav-filter"', content)
        sidebar = content[content.index('id="nav-sidebar"'):]
        self.assertLess(sidebar.index("やること"), sidebar.index("1 バッジの掲載情報"))
        self.assertIn("公開待ちのバッジ", sidebar)

    def test_issuer_admin_without_issuers_sees_empty_counts(self):
        from django.contrib.auth import get_user_model

        # 管理ユーザーだが、まだ担当機関がない
        lonely = get_user_model().objects.create(username="c@example.org", is_staff=True)
        self.login(lonely)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        todo = {item["label"]: item["count"] for item in response.context["todo"]}
        self.assertEqual(todo, {"公開待ちのバッジ": 0, "取り込み候補": 0})

    def test_add_pages_outside_chiloportal_still_render(self):
        self.login(self.overall)
        for name in ["admin:auth_user_add", "admin:rest_framework_api_key_apikey_add", "admin:chiloportal_issuer_add"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_view_only_page_says_so_in_title(self):
        from ...models import KnowledgeBadges

        stamp = KnowledgeBadges.objects.get(wisdom_badges=self.badge_a1)
        self.login(self.admin_a)
        response = self.client.get(reverse("admin:chiloportal_knowledgebadges_change", args=[stamp.pk]))
        self.assertContains(response, "<h1>1-2 スタンプの確認（見るだけ）</h1>", html=True)

    def test_candidate_count_follows_assigned_moodles(self):
        # 機関管理者は、担当機関に割り当てた Moodle の取り込み候補だけを数える
        mine = Moodle.objects.create(name="A大学の Moodle", url="https://lms1.a.example.org/")
        mine.issuers.add(self.univ_a)
        other = Moodle.objects.create(name="B大学の Moodle", url="https://lms.b.example.org/")
        other.issuers.add(self.univ_b)

        def candidate(moodle, number, **changes):
            values = dict(
                moodle=moodle, moodle_badge_id=number, name=f"候補{number}", status=MoodleBadge.Status.ACTIVE,
                is_wisdom=True, revision="r", json_url=f"{moodle.url}badges/json/badge.php?id={number}",
            )
            values.update(changes)
            return MoodleBadge.objects.create(**values)

        candidate(mine, 1)
        candidate(other, 2)
        # 候補に数えないもの：無効・スタンプ・取り込み済み
        candidate(mine, 3, status=MoodleBadge.Status.INACTIVE)
        candidate(mine, 4, is_wisdom=False)
        candidate(mine, 5, wisdom_badge=self.badge_a1)

        def count(user):
            self.login(user)
            todo = self.client.get(reverse("admin:index")).context["todo"]
            return next(i["count"] for i in todo if i["label"] == "取り込み候補")

        self.assertEqual(count(self.overall), 2)
        self.assertEqual(count(self.admin_a), 1)
        # リンク先の一覧（既定の絞り込み）とも件数が合う
        response = self.client.get(reverse("admin:chiloportal_moodlebadge_changelist"))
        self.assertEqual([b.name for b in response.context["cl"].result_list], ["候補1"])

