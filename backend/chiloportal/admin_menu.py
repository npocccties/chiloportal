#
# 管理画面のメニュー。仕様（ポータル管理機能の仕様）の管理対象ごとに分類し、番号と「対象＋操作」の名前を付ける。
#
# - 番号は役割で変えない。機関管理者にも出る分類・項目を前に置き、全体管理者だけのものを後ろに置くので、
#   機関管理者のメニューも番号が飛ばない。
# - 何ができるかの説明（lead）はメニューには出さず、開いた先の画面の見出しの下に出す。
# - 見られない項目は出さない（見られるかは、それぞれの画面の判定のまま）。
#
from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class Entry:
    number: str
    label: str
    app_label: str
    model_name: str
    lead: str
    # "list" は一覧、"add" は追加の画面を開く（2-2 バッジの手動取り込みは、取り込みの依頼の追加の画面）
    view: str = "list"


@dataclass(frozen=True)
class Group:
    number: str
    name: str
    entries: tuple
    # ふだん変えない分類は、見た目を控えめにする
    quiet: bool = False


P = "chiloportal"

MENU = (
    Group("1", "バッジの掲載情報", (
        Entry("1-1", "バッジの掲載情報の設定", P, "wisdombadges",
              "公開・非表示を切り替え、カテゴリ・ラベル・表示用画像を設定します。再取り込みと、取り込み対象からの除外もここで行います。"),
        Entry("1-2", "スタンプの確認", P, "knowledgebadges",
              "バッジに含まれるスタンプを見ます。開くと、そのスタンプのクライテリアが並びます。Moodle から取り込むので、ポータルでは変えません。"),
        Entry("1-3", "クライテリアの確認", P, "criteria",
              "スタンプの取得条件（クライテリア）を見ます。Moodle から取り込むので、ポータルでは変えません。"),
    )),
    Group("2", "バッジの取り込み", (
        Entry("2-1", "取り込み候補からの取り込み", P, "moodlebadge",
              "Moodle にあって、まだ取り込んでいないバッジです。選んで取り込むと「ポータル非表示」で入ります。"),
        Entry("2-2", "バッジの手動取り込み", P, "importjob",
              "バッジの URL か CSV を指定して取り込みます。結果は「2-3 取り込み結果の確認」に出ます。", view="add"),
        Entry("2-3", "取り込み結果の確認", P, "importjob",
              "手動取り込み・再取り込み・Moodle への問い合わせの進み具合と結果です。開くと、バッジごとの結果とエラーの理由が出ます。"),
    )),
    Group("3", "機関ページの掲載情報", (
        Entry("3-1", "機関ページの編集", P, "issuerpage",
              "機関ページに出すロゴ・背景画像・学習コンテンツ（リンク集）を変えます。"),
        Entry("3-2", "お知らせの編集", P, "post",
              "機関ごとのお知らせを書きます。全体管理者は、全体向けのお知らせも書けます。"),
        Entry("3-3", "バッジ発行機関の登録", P, "issuer",
              "バッジ発行機関を登録し、機関ページに出す機関名・URL・連絡先を設定します。"),
    )),
    Group("4", "Moodle との連携", (
        Entry("4-1", "接続先の Moodle の登録", P, "moodle",
              "取り込み元の Moodle を登録し、トークン・問い合わせの時刻・担当機関を設定します。"),
        Entry("4-2", "組み合わせの対応づけ", P, "issuermapping",
              "バッジの issuer.name と issuer.url の組み合わせを、バッジ発行機関に対応づけます。対応づけると、そのバッジの担当機関が決まります。"),
    )),
    Group("5", "ポータル全体の掲載情報", (
        Entry("5-1", "トップページの編集", P, "toppage",
              "トップページの自由記述欄（ボタン・文章・バナー）を変えます。"),
        Entry("5-2", "固定ページ・フッターの編集", P, "sitepage",
              "固定ページの本文と外部リンク、メニューとフッターの並びを変えます。"),
        Entry("5-3", "ダッシュボードの案内の編集", P, "dashboardsection",
              "ダッシュボードの右側に出す見出しと、文章・リンクを変えます。"),
    )),
    Group("6", "ポータル共通の表示設定", (
        Entry("6-1", "カテゴリの設定", P, "portalcategory", "カテゴリの名称・説明・画像・表示順を設定します。"),
        Entry("6-2", "ラベルの種類の設定", P, "label", "バッジに付ける目印（ラベル）の文字と色を設定します。"),
        Entry("6-3", "NEW 表示期間・並び順の初期値の設定", P, "portalsettings",
              "NEW 表示期間と NEW の色、バッジ一覧の最初の並び順を設定します。"),
    )),
    Group("7", "教員育成指標", (
        Entry("7-1", "教育委員会の登録", P, "consumer", "教員育成指標を定めている教育委員会を登録します。"),
        Entry("7-2", "教員育成指標の登録", P, "framework", "教員育成指標の名前・説明・PDF の URL を登録します。"),
        Entry("7-3", "成長段階の登録", P, "stage", "教員育成指標の成長段階を登録します。ポータルではタブに並びます。"),
        Entry("7-4", "指標項目の登録", P, "field", "大・中・小の指標項目を登録します。"),
        Entry("7-5", "目標の登録", P, "goal", "成長段階と指標項目ごとの目標を登録します。"),
        Entry("7-6", "目標とバッジの対応づけ", P, "categorisedbadges", "目標ごとに、どのバッジを出すかを決めます。"),
    ), quiet=True),
    Group("8", "管理ユーザー", (
        Entry("8-1", "管理ユーザーの登録・停止", "auth", "user",
              "管理画面に入れる人を eppn で登録し、機関管理者には担当機関を指定します。止めるときは「有効」を外します。"),
        Entry("8-2", "API キーの発行", "rest_framework_api_key", "apikey",
              "ポートフォリオなどが API を使うための鍵を発行します。"),
    ), quiet=True),
)


def find_entry(app_label, model_name, add=False):
    """画面（モデル）に当たるメニューの項目と分類。追加の画面に専用の項目があればそちらを返す。なければ (None, None)。"""
    found = (None, None)
    for group in MENU:
        for entry in group.entries:
            if entry.app_label != app_label or entry.model_name != model_name:
                continue
            if entry.view == "add":
                if add:
                    return entry, group
                continue
            found = (entry, group)
    return found


def build(app_list):
    """Django の既定のアプリの一覧（見られるモデルだけが入っている）を、メニューの分類に組み直す。"""
    models = {
        (app["app_label"], model["object_name"].lower()): model
        for app in app_list
        for model in app["models"]
    }
    used = set()
    groups = []
    for group in MENU:
        items = []
        for entry in group.entries:
            model = models.get((entry.app_label, entry.model_name))
            if model is None:
                continue
            used.add((entry.app_label, entry.model_name))
            if entry.view == "add":
                if not model.get("add_url"):
                    continue
                url = model["add_url"]
            else:
                url = model.get("admin_url")
            has_add_entry = any(
                e.view == "add" and (e.app_label, e.model_name) == (entry.app_label, entry.model_name)
                for e in group.entries
            )
            items.append({
                **model,
                "name": f"{entry.number} {entry.label}",
                "number": entry.number,
                "label": entry.label,
                "admin_url": url,
                "add_url": None,
                "is_add_entry": entry.view == "add",
                # 追加の画面に別の項目がある一覧（2-3）は、追加の画面を開いているときは「今の項目」にしない
                "add_path": model.get("add_url") if entry.view != "add" and has_add_entry else None,
            })
        if items:
            groups.append({
                "name": f"{group.number} {group.name}",
                "number": group.number,
                "label": group.name,
                "app_label": f"menu{group.number}",
                "app_url": None,
                "quiet": group.quiet,
                "has_module_perms": True,
                "models": items,
            })
    # メニューに載せていない画面があれば、最後に「その他」として出す（出し忘れで画面に入れなくならないように）
    rest = [model for key, model in models.items() if key not in used]
    if rest:
        groups.append({
            "name": "その他", "number": "", "label": "その他", "app_label": "menu-other", "app_url": None,
            "quiet": True, "has_module_perms": True,
            "models": [{**model, "add_url": None, "is_add_entry": False} for model in rest],
        })
    return groups


def todo(request, site):
    """トップの「やること」。開いた人が操作できるものだけを、その人の範囲で数える。"""
    from . import models

    items = []

    def add(model, label, count, url):
        model_admin = site._registry.get(model)
        if model_admin is None or not model_admin.has_view_permission(request):
            return
        items.append({"label": label, "count": count(model_admin), "url": url})

    changelist = lambda name: reverse(f"admin:chiloportal_{name}_changelist")  # noqa: E731
    add(
        models.WisdomBadges,
        "公開待ちのバッジ",
        lambda ma: ma.get_queryset(request).filter(status=models.WisdomBadges.Status.HIDDEN).count(),
        changelist("wisdombadges") + "?status__exact=" + models.WisdomBadges.Status.HIDDEN,
    )
    add(
        models.MoodleBadge,
        "取り込み候補",
        lambda ma: ma.get_queryset(request)
        .filter(is_wisdom=True, status=models.MoodleBadge.Status.ACTIVE, wisdom_badge__isnull=True)
        .count(),
        changelist("moodlebadge"),
    )
    add(
        models.IssuerMapping,
        "対応づけていない組み合わせ",
        lambda ma: ma.get_queryset(request).filter(issuer__isnull=True).count(),
        changelist("issuermapping") + "?mapped=no",
    )
    return items
