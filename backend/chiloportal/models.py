#
# テーブルの定義はマイグレーション（chiloportal/migrations/）で管理する。
# モデルを変えたら python manage.py makemigrations chiloportal でマイグレーションを作り、一緒にコミットしてください。
# 既存の本番の表（create_table.sql で作成）に合わせるため、ID は integer（apps.py の AutoField）にし、
# 外部キーの列には索引を作らない（db_index=False）。索引を足すときは、マイグレーションで明示的に足す。
#
# 注意事項：
# ・models.pyのrelated_nameはそのままにしておいてください。（クエリで使用しているため）
# ・models.pyのmanaged = True はそのままにしておいてください。（テストで動的にテーブル作成するため）
# ・外部キーは PROTECT にする。紐づくデータがあるものは削除できず、管理画面に理由が出る。
#
import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.utils import timezone

from . import revalidate
from .images import RandomName, validate_badge_image, validate_logo_image, validate_photo_image


def next_sort_key(model):
    """表示順を空のまま保存したときに入れる、末尾の番号。"""
    last = model.objects.aggregate(models.Max("sort_key"))["sort_key__max"]
    return (last or 0) + 1


class FileCleanupMixin(models.Model):
    """アップロードした画像を差し替えた・外した・データを消したときに、前の画像のファイルを消す（保存が確定してから）。

    消したファイルも、それまでの画像のバックアップ（server_media_backup.sh）には残る。
    """

    cleanup_file_fields = ()

    class Meta:
        abstract = True

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._loaded_files = {name: instance.__dict__.get(name) for name in cls.cleanup_file_fields}
        return instance

    def _delete_files_later(self, names):
        for field_name, name in names:
            storage = getattr(self, field_name).storage
            transaction.on_commit(lambda storage=storage, name=name: storage.delete(name))

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        loaded = getattr(self, "_loaded_files", {})
        replaced = []
        for field_name in self.cleanup_file_fields:
            old = str(loaded.get(field_name) or "")
            if old and old != getattr(self, field_name).name:
                replaced.append((field_name, old))
        self._delete_files_later(replaced)
        self._loaded_files = {name: getattr(self, name).name for name in self.cleanup_file_fields}

    def delete_files_later(self):
        """データを消したときに、画像のファイルも消す（signals.py の post_delete から呼ぶ。まとめて消したときも呼ばれる）。"""
        self._delete_files_later(
            [(name, getattr(self, name).name) for name in self.cleanup_file_fields if getattr(self, name)]
        )


SORT_KEY_HELP = "小さい順に表示する。空のまま保存すると末尾の番号が入る。"

# お知らせ・固定ページの URL に入る文字列（例：20240613-01、about_site）
slug_validator = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9_-]*$", "半角の英数字・ハイフン・アンダースコアで入力してください（先頭は英数字）。"
)


class CategorisedBadges(models.Model):
    wisdom_badges = models.ForeignKey(
        "WisdomBadges",
        models.PROTECT,
        db_index=False,
        related_name="categorised_badges_wisdom_badges",
        verbose_name="バッジ",
    )
    goal = models.ForeignKey(
        "Goal",
        models.PROTECT,
        db_index=False,
        related_name="categorised_badges_goal",
        verbose_name="目標",
    )
    description = models.TextField("説明", blank=True, null=True)

    class Meta:
        managed = True
        db_table = "categorised_badges"
        verbose_name = "目標とバッジの対応"
        verbose_name_plural = "目標とバッジの対応"

    def __str__(self):
        return f"{self.goal} - {self.wisdom_badges}"


class Field(models.Model):
    field1_name = models.CharField("指標項目（大）", max_length=128)
    field2_name = models.CharField("指標項目（中）", max_length=128)
    field3_name = models.CharField("指標項目（小）", max_length=128)
    sort_key = models.IntegerField("表示順")

    class Meta:
        managed = True
        db_table = "field"
        verbose_name = "指標項目"
        verbose_name_plural = "指標項目"

    def __str__(self):
        return " / ".join(n for n in [self.field1_name, self.field2_name, self.field3_name] if n)


class Goal(models.Model):
    framework = models.ForeignKey(
        "Framework",
        models.PROTECT,
        db_index=False,
        related_name="goal_framework",
        verbose_name="教員育成指標",
    )
    field = models.ForeignKey(
        Field,
        models.PROTECT,
        db_index=False,
        related_name="goal_field",
        verbose_name="指標項目",
    )
    stage = models.ForeignKey(
        "Stage",
        models.PROTECT,
        db_index=False,
        related_name="goal_stage",
        verbose_name="成長段階",
    )
    description = models.TextField("説明")

    class Meta:
        managed = True
        db_table = "goal"
        verbose_name = "目標"
        verbose_name_plural = "目標"

    def __str__(self):
        return self.description[:40]


class Consumer(models.Model):
    name = models.CharField("名前", max_length=256)
    url = models.TextField("URL", blank=True, null=True)
    email = models.CharField("メールアドレス", max_length=256, blank=True, null=True)

    class Meta:
        managed = True
        db_table = "consumer"
        verbose_name = "教育委員会"
        verbose_name_plural = "教育委員会"

    def __str__(self):
        return self.name


class Criteria(models.Model):
    knowledge_badges = models.ForeignKey(
        "KnowledgeBadges",
        models.PROTECT,
        db_index=False,
        related_name="criteria_knowledge_badges",
        verbose_name="スタンプ",
    )
    type = models.CharField("種類", max_length=32)
    name = models.CharField("名前", max_length=256)
    sort_key = models.IntegerField("表示順")

    class Meta:
        managed = True
        db_table = "criteria"
        verbose_name = "クライテリア"
        verbose_name_plural = "クライテリア"

    def __str__(self):
        return self.name


class Issuer(FileCleanupMixin, models.Model):
    """バッジ発行機関。ポータルに登録し、専用ページを持つ機関。"""

    cleanup_file_fields = ("logo", "background_image")

    name = models.CharField("名前", max_length=256, blank=True, null=True)
    url = models.TextField("URL", blank=True, null=True)
    email = models.TextField("連絡先", blank=True, null=True)
    # 機関ページに出す画像（ポータルで設定する。なければ代わりの画像を出す）
    logo = models.FileField(
        "ロゴ",
        upload_to=RandomName("issuers"),
        validators=[validate_logo_image],
        blank=True,
        help_text="SVG か PNG（2MB まで）。機関ページの名前の横に出す。",
    )
    background_image = models.FileField(
        "背景画像",
        upload_to=RandomName("issuers"),
        validators=[validate_photo_image],
        blank=True,
        help_text="JPEG・PNG・SVG（5MB まで）。機関ページの上部に出す。",
    )
    admins = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="assigned_issuers",
        verbose_name="機関管理者",
        help_text="この機関を担当する管理者。1人が複数の機関を担当でき、1つの機関に複数の管理者を置ける。",
    )

    class Meta:
        managed = True
        db_table = "issuer"
        verbose_name = "バッジ発行機関"
        verbose_name_plural = "バッジ発行機関"

    def __str__(self):
        return self.name or f"（名前なし #{self.id}）"


class IssuerPage(Issuer):
    """機関ページの掲載情報を編集する画面のための、バッジ発行機関の別名（表は同じ）。"""

    class Meta:
        proxy = True
        verbose_name = "機関ページ"
        verbose_name_plural = "機関ページ"


class IssuerMapping(models.Model):
    """バッジの issuer.name と issuer.url の組み合わせと、バッジ発行機関の対応。"""

    issuer_name = models.TextField("issuer.name")
    issuer_url = models.TextField("issuer.url")
    issuer = models.ForeignKey(
        Issuer,
        models.PROTECT,
        blank=True,
        null=True,
        related_name="mappings",
        verbose_name="バッジ発行機関",
        help_text="空のときは、まだ対応づけていない組み合わせ。この組み合わせのバッジは全体管理者が管理する。",
    )
    created_at = models.DateTimeField("最初に取り込んだ日時", auto_now_add=True)

    class Meta:
        managed = True
        db_table = "issuer_mapping"
        verbose_name = "組み合わせ（issuer.name と issuer.url）"
        verbose_name_plural = "組み合わせ（issuer.name と issuer.url）"
        constraints = [
            models.UniqueConstraint(
                fields=["issuer_name", "issuer_url"], name="issuer_mapping_unique"
            )
        ]

    def __str__(self):
        return f"{self.issuer_name}＠{self.issuer_url}"


class KnowledgeBadges(models.Model):
    wisdom_badges = models.ForeignKey(
        "WisdomBadges",
        models.PROTECT,
        db_index=False,
        related_name="knowledge_badges_wisdom_badges",
        verbose_name="バッジ",
    )
    badge_class_id = models.TextField("バッジクラスの ID")
    name = models.CharField("名前", max_length=512)
    description = models.TextField("説明", blank=True, null=True)
    tags = models.TextField("タグ", blank=True, null=True)
    criteria_narrative = models.TextField("クライテリア（原文）", blank=True, null=True)
    image_id = models.TextField("画像", blank=True, null=True)
    image_author = models.TextField("画像の作者", blank=True, null=True)
    version = models.TextField("版", blank=True, null=True)
    issuer = models.ForeignKey(
        Issuer,
        models.PROTECT,
        db_index=False,
        blank=True,
        null=True,
        related_name="knowledge_badges_issuer",
        verbose_name="バッジ発行機関",
    )
    issuer_name = models.TextField("issuer.name", blank=True, null=True)
    issuer_url = models.TextField("issuer.url", blank=True, null=True)

    class Meta:
        managed = True
        db_table = "knowledge_badges"
        verbose_name = "スタンプ"
        verbose_name_plural = "スタンプ"

    def __str__(self):
        return self.name


class PortalCategory(models.Model):
    name = models.CharField("名前", max_length=128)
    description = models.TextField("説明", blank=True, null=True)
    image_url_path = models.TextField("画像のパス", blank=True, null=True)
    sort_key = models.IntegerField(
        "表示順", blank=True, help_text="小さい順に表示する。空のまま保存すると末尾の番号が入る。"
    )
    is_featured = models.BooleanField(
        "サイドメニューで目立たせる",
        default=False,
        help_text="「研修コースを探す」のサイドメニューで、「カテゴリ」の一覧から外し、単独の項目として出す。",
    )

    class Meta:
        managed = True
        db_table = "portal_category"
        verbose_name = "カテゴリ"
        verbose_name_plural = "カテゴリ"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            last = PortalCategory.objects.aggregate(models.Max("sort_key"))["sort_key__max"]
            self.sort_key = (last or 0) + 1
        super().save(*args, **kwargs)


class Stage(models.Model):
    name = models.CharField("名前", max_length=256)
    sub_name = models.TextField("副題", blank=True, null=True)
    description = models.TextField("説明", blank=True, null=True)
    sort_key = models.IntegerField("表示順")
    password = models.TextField("パスワード（ハッシュ）", blank=True, null=True)

    class Meta:
        managed = True
        db_table = "stage"
        verbose_name = "成長段階"
        verbose_name_plural = "成長段階"

    def __str__(self):
        return self.name


class Framework(models.Model):
    consumer = models.ForeignKey(
        Consumer,
        models.PROTECT,
        db_index=False,
        related_name="framework_consumer",
        verbose_name="教育委員会",
    )
    name = models.CharField("名前", max_length=256)
    description = models.TextField("説明", blank=True, null=True)
    supplementary = models.TextField("補足", blank=True, null=True)
    url = models.TextField("URL")
    sort_key = models.IntegerField("表示順")

    class Meta:
        managed = True
        db_table = "framework"
        verbose_name = "教員育成指標"
        verbose_name_plural = "教員育成指標"

    def __str__(self):
        return self.name


class Label(models.Model):
    """バッジ名の横に出す目印（例：受講者限定）。"""

    class Color(models.TextChoices):
        GRAY = "gray", "灰"
        BLUE = "blue", "青"
        GREEN = "green", "緑"
        ORANGE = "orange", "橙"
        RED = "red", "赤"
        PURPLE = "purple", "紫"

    name = models.CharField("表示する文字", max_length=32, unique=True)
    color = models.CharField("色", max_length=16, choices=Color.choices, default=Color.GRAY)
    sort_key = models.IntegerField(
        "表示順", blank=True, help_text="小さい順に表示する。空のまま保存すると末尾の番号が入る。"
    )

    class Meta:
        managed = True
        db_table = "label"
        verbose_name = "ラベル"
        verbose_name_plural = "ラベル"
        ordering = ["sort_key", "pk"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            last = Label.objects.aggregate(models.Max("sort_key"))["sort_key__max"]
            self.sort_key = (last or 0) + 1
        super().save(*args, **kwargs)


class PortalSettings(models.Model):
    """ポータル共通の表示設定（1件だけ）。"""

    class Sort(models.TextChoices):
        NEWEST = "newest", "新しい順"
        OLDEST = "oldest", "古い順"

    new_badge_days = models.PositiveIntegerField(
        "NEW 表示期間（日数）", default=180, help_text="バッジを公開した日から、この日数のあいだ「NEW」を表示する。"
    )
    default_sort = models.CharField(
        "バッジ一覧の最初の並び順",
        max_length=16,
        choices=Sort.choices,
        default=Sort.OLDEST,
        help_text="利用者が並び順を選ぶ前の並び順。新しい順は、公開した日の新しい順（公開日の分からない既存のバッジは後ろ）。",
    )
    new_color = models.CharField(
        "NEW の色", max_length=16, choices=Label.Color.choices, default=Label.Color.RED
    )
    show_frameworks = models.BooleanField(
        "教員育成指標を出す",
        default=True,
        help_text="外すと、ポータルに教員育成指標を出さない（「研修コースを探す」のサイドメニュー・教員育成指標の一覧・"
        "バッジの詳細の「認定している教育委員会を見る」）。データは消さない。",
    )

    class Meta:
        managed = True
        db_table = "portal_settings"
        verbose_name = "ポータル共通の表示設定"
        verbose_name_plural = "ポータル共通の表示設定"

    def __str__(self):
        return "ポータル共通の表示設定"

    def save(self, *args, **kwargs):
        # 1件だけにする
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        settings, _ = cls.objects.get_or_create(pk=1)
        return settings


class WisdomBadges(models.Model):
    class Status(models.TextChoices):
        PUBLISHED = "published", "公開"
        HIDDEN = "hidden", "ポータル非表示"
        AUTO_HIDDEN = "auto_hidden", "ポータル非表示（Moodle で無効・削除）"

    portal_category = models.ForeignKey(
        PortalCategory,
        models.PROTECT,
        db_index=False,
        blank=True,
        null=True,
        related_name="wisdom_badges_portal_category",
        verbose_name="カテゴリ",
    )
    badge_class_id = models.TextField("バッジクラスの ID")
    name = models.CharField("名前", max_length=512)
    description = models.TextField("説明", blank=True, null=True)
    tags = models.TextField("タグ", blank=True, null=True)
    image_id = models.TextField("画像", blank=True, null=True)
    image_author = models.TextField("画像の作者", blank=True, null=True)
    version = models.TextField("版", blank=True, null=True)
    issuer = models.ForeignKey(
        Issuer,
        models.PROTECT,
        db_index=False,
        blank=True,
        null=True,
        related_name="wisdom_badges_issuer",
        verbose_name="バッジ発行機関",
        help_text="issuer.name と issuer.url の組み合わせの対応から自動で決まる。",
    )
    issuer_name = models.TextField("issuer.name", blank=True, null=True)
    issuer_url = models.TextField("issuer.url", blank=True, null=True)
    alignments_targetname = models.TextField("コース名")
    alignments_targeturl = models.TextField("コースの URL")
    status = models.CharField(
        "公開状態",
        max_length=16,
        choices=Status.choices,
        default=Status.HIDDEN,
    )
    published_at = models.DateTimeField("公開した日時", blank=True, null=True)
    # ポータルで設定する項目（再取り込みしても変わらない）
    display_image = models.FileField(
        "表示用の画像",
        upload_to=RandomName("badges"),
        validators=[validate_badge_image],
        blank=True,
        help_text="SVG か PNG（2MB まで）。設定するとポータルではこの画像を表示する。スクリプトを含む SVG は受け付けない。",
    )
    new_dismissed = models.BooleanField(
        "NEW を外す", default=False, help_text="公開した日から決まった日数のあいだ出る「NEW」を、このバッジだけ外す。"
    )
    labels = models.ManyToManyField(Label, blank=True, related_name="badges", verbose_name="ラベル")
    import_excluded = models.BooleanField(
        "取り込み対象から除外",
        default=False,
        help_text="除外したバッジは、再取り込みや取り込みで更新しない。Moodle で無効・削除されても、ポータルの表示は変わらない。",
    )
    # 最後に取り込んだときの、Moodle での中身の版（バッジとスタンプの revision から作る。moodle_sync.badge_revision）。
    # Moodle への問い合わせで違っていたら再取り込みする。空なら、次の問い合わせで一度再取り込みする
    moodle_revision = models.CharField("Moodle での中身の版", max_length=64, blank=True, editable=False)

    class Meta:
        managed = True
        db_table = "wisdom_badges"
        verbose_name = "バッジ"
        verbose_name_plural = "バッジ"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.status == self.Status.PUBLISHED and self.portal_category_id is None:
            raise ValidationError({"status": "カテゴリを設定しないと公開できません。"})
        if self.status == self.Status.PUBLISHED and getattr(self, "_loaded_status", None) == self.Status.AUTO_HIDDEN:
            raise ValidationError(
                {"status": "Moodle で無効・削除されているため公開できません。Moodle で有効にしてから再取り込みしてください。"}
            )

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        # 読み込んだ時点の公開状態。公開に切り替わったかどうかを save で判定する
        instance._loaded_status = instance.__dict__.get("status")
        instance._loaded_issuer_id = instance.__dict__.get("issuer_id")
        instance._loaded_display_image = instance.__dict__.get("display_image")
        return instance

    def save(self, *args, **kwargs):
        # 非表示から公開に切り替えたときに、最初に公開した日時を記録する（NEW の表示に使う）。
        # すでに公開中のバッジを保存しても記録しないので、公開日が分からない既存のバッジは空のまま。
        loaded_status = getattr(self, "_loaded_status", None)
        if (
            self.status == self.Status.PUBLISHED
            and loaded_status != self.Status.PUBLISHED
            and self.published_at is None
        ):
            self.published_at = timezone.now()
            update_fields = kwargs.get("update_fields")
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "published_at"}
        super().save(*args, **kwargs)
        # 機関ページのバッジの数が変わるので、前と今の担当機関のページを作り直す
        revalidate.request(getattr(self, "_loaded_issuer_id", None), self.issuer_id)
        # 表示用の画像を差し替えた・外したときは、前の画像のファイルを消す（保存が確定してから）。
        # 消したファイルも、画像のバックアップ（server_media_backup.sh）には残る
        old_image = str(getattr(self, "_loaded_display_image", None) or "")
        if old_image and old_image != self.display_image.name:
            storage = self.display_image.storage
            transaction.on_commit(lambda: storage.delete(old_image))
        self._loaded_status = self.status
        self._loaded_issuer_id = self.issuer_id
        self._loaded_display_image = self.display_image.name


# ---------------------------------------------------------------------------
# 掲載情報（機関ページ・お知らせ・固定ページ・トップの欄・ダッシュボードの案内）
# どれも保存したら、ポータルの該当するページの作り直しを予約する（signals.py）。
# ---------------------------------------------------------------------------


class LearningContent(models.Model):
    """機関ページの「学習コンテンツ」（外部の教材などへのリンク）。"""

    issuer = models.ForeignKey(
        Issuer, models.CASCADE, related_name="learning_contents", verbose_name="バッジ発行機関", db_index=False
    )
    name = models.CharField("名前", max_length=256)
    url = models.CharField(
        "リンク先",
        max_length=2048,
        help_text="URL、またはポータルの中の / から始まるパス（例：/wisdom_badges/1）。ポータルの中は同じタブ、外は新しいタブで開く。",
    )
    description = models.TextField("説明", blank=True)
    sort_key = models.IntegerField("表示順", blank=True, help_text=SORT_KEY_HELP)

    class Meta:
        managed = True
        db_table = "learning_content"
        verbose_name = "学習コンテンツ"
        verbose_name_plural = "学習コンテンツ"
        ordering = ["sort_key", "pk"]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        validate_link(self.url, "url")

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            self.sort_key = next_sort_key(LearningContent)
        super().save(*args, **kwargs)


class Post(models.Model):
    """お知らせ。バッジ発行機関が空なら全体向け（/posts/slug）、あれば機関ページに出す（/issuers/番号/posts/slug）。"""

    issuer = models.ForeignKey(
        Issuer,
        models.PROTECT,
        related_name="posts",
        verbose_name="バッジ発行機関",
        blank=True,
        null=True,
        db_index=False,
        help_text="空なら全体向けのお知らせ。",
    )
    title = models.CharField("タイトル", max_length=256)
    slug = models.CharField(
        "URL の文字列",
        max_length=64,
        validators=[slug_validator],
        help_text="お知らせの URL の末尾に入る。例：20260401-01",
    )
    published_on = models.DateField("公開日", help_text="一覧の並び（新しい順）に使う。")
    body = models.TextField("本文", blank=True, help_text="Markdown で書く。HTML は使えない。")
    is_draft = models.BooleanField("下書き", default=False, help_text="下書きはポータルに出さない。")
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        managed = True
        db_table = "post"
        verbose_name = "お知らせ"
        verbose_name_plural = "お知らせ"
        ordering = ["-published_on", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["issuer", "slug"], name="post_issuer_slug_unique"),
            models.UniqueConstraint(
                fields=["slug"], condition=models.Q(issuer__isnull=True), name="post_global_slug_unique"
            ),
        ]

    def __str__(self):
        return self.title

    def validate_unique(self, exclude=None):
        super().validate_unique(exclude)
        # 全体向け（機関が空）どうしの重複も、保存する前に分かるようにする
        duplicates = Post.objects.filter(issuer_id=self.issuer_id, slug=self.slug).exclude(pk=self.pk)
        if self.slug and duplicates.exists():
            raise ValidationError({"slug": "同じ URL の文字列のお知らせがすでにあります。"})

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        # 読み込んだ時点の URL。変えたときは、前の URL のページも作り直す
        instance._loaded_path = (instance.__dict__.get("issuer_id"), instance.__dict__.get("slug"))
        return instance

    @staticmethod
    def path_of(issuer_id, slug):
        """ポータルでのお知らせのページの URL。"""
        return f"/issuers/{issuer_id}/posts/{slug}" if issuer_id else f"/posts/{slug}"


# 固定ページの URL に使えない文字列（ポータルのほかのページと重なるもの）
RESERVED_PAGE_SLUGS = {
    "posts", "issuers", "dashboard", "discover", "search", "wisdom_badges",
    "api", "admin", "media", "static", "images", "_next", "404", "500", "index",
}


class SitePage(models.Model):
    """固定ページ（/slug）と、メニュー・フッターに並べる外部リンク。"""

    class Kind(models.TextChoices):
        PAGE = "page", "固定ページ"
        LINK = "link", "外部リンク"

    kind = models.CharField("種類", max_length=8, choices=Kind.choices, default=Kind.PAGE)
    title = models.CharField("タイトル", max_length=256, help_text="ページの見出しと、メニュー・フッターに出す文字。")
    slug = models.CharField(
        "URL の文字列",
        max_length=64,
        blank=True,
        validators=[slug_validator],
        help_text="固定ページの URL（/文字列）。例：about_site。外部リンクでは使わない。",
    )
    body = models.TextField("本文", blank=True, help_text="Markdown で書く。HTML は使えない。外部リンクでは使わない。")
    url = models.CharField(
        "リンク先",
        max_length=2048,
        blank=True,
        help_text="外部リンクの URL、またはポータルの中の / から始まるパス（例：/discover）。固定ページでは使わない。",
    )
    in_menu = models.BooleanField("メニュー・フッターに出す", default=False)

    class NavPosition(models.TextChoices):
        NONE = "", "出さない"
        TOP = "top", "先頭（「すべてのコース」の上）"
        BOTTOM = "bottom", "最後（教員育成指標の下）"

    nav_position = models.CharField(
        "研修コースを探すのサイドメニュー",
        max_length=8,
        choices=NavPosition.choices,
        default=NavPosition.NONE,
        blank=True,
        help_text="マニュアルなどへのリンクを、「研修コースを探す」のサイドメニューに出す。同じ位置のものは表示順に並ぶ。",
    )
    sort_key = models.IntegerField("表示順", blank=True, help_text=SORT_KEY_HELP)
    updated_at = models.DateTimeField("更新日時", auto_now=True)

    class Meta:
        managed = True
        db_table = "site_page"
        verbose_name = "固定ページ・外部リンク"
        verbose_name_plural = "固定ページ・外部リンク"
        ordering = ["sort_key", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["slug"], condition=models.Q(kind="page"), name="site_page_slug_unique"
            ),
        ]

    def __str__(self):
        return self.title

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        # 読み込んだ時点の URL。変えたとき・消したときは、前の URL のページも作り直す
        instance._loaded_slug = instance.__dict__.get("slug")
        return instance

    def clean(self):
        super().clean()
        if self.kind == self.Kind.PAGE:
            if not self.slug:
                raise ValidationError({"slug": "固定ページには URL の文字列が必要です。"})
            if self.slug.lower() in RESERVED_PAGE_SLUGS:
                raise ValidationError({"slug": "ポータルのほかのページと重なるので使えません。"})
            if SitePage.objects.filter(kind=self.Kind.PAGE, slug=self.slug).exclude(pk=self.pk).exists():
                raise ValidationError({"slug": "同じ URL の文字列の固定ページがすでにあります。"})
        elif not self.url:
            raise ValidationError({"url": "外部リンクにはリンク先が必要です。"})
        else:
            validate_link(self.url, "url")

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            self.sort_key = next_sort_key(SitePage)
        # 種類に合わない項目は残さない
        if self.kind == self.Kind.LINK:
            self.slug = ""
            self.body = ""
        else:
            self.url = ""
        super().save(*args, **kwargs)


class TopPage(models.Model):
    """トップページの自由記述欄（1件だけ）。ボタン・文章・バナーの順に出す。"""

    body = models.TextField(
        "文章", blank=True, help_text="Markdown で書く。HTML は使えない。ボタンとバナーの間に出す。"
    )

    class Meta:
        managed = True
        db_table = "top_page"
        verbose_name = "トップページ"
        verbose_name_plural = "トップページ"

    def __str__(self):
        return "トップページ"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def load(cls):
        top, _ = cls.objects.get_or_create(pk=1)
        return top


class TopButton(models.Model):
    """トップページのボタン（「研修コースを探す」と同じ見た目で、その下に並べる）。"""

    top = models.ForeignKey(TopPage, models.CASCADE, related_name="buttons", default=1, db_index=False)
    label = models.CharField("表示する文字", max_length=64)
    url = models.CharField(
        "リンク先", max_length=2048, help_text="ポータルの中なら / から始まるパス（例：/posts/20260401-01）、外なら URL。"
    )
    sort_key = models.IntegerField("表示順", blank=True, help_text=SORT_KEY_HELP)

    class Meta:
        managed = True
        db_table = "top_button"
        verbose_name = "ボタン"
        verbose_name_plural = "ボタン"
        ordering = ["sort_key", "pk"]

    def __str__(self):
        return self.label

    def clean(self):
        super().clean()
        validate_link(self.url, "url")

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            self.sort_key = next_sort_key(TopButton)
        super().save(*args, **kwargs)


class Banner(FileCleanupMixin, models.Model):
    """トップページのバナー（画像とリンク）。"""

    cleanup_file_fields = ("image",)

    top = models.ForeignKey(TopPage, models.CASCADE, related_name="banners", default=1, db_index=False)
    image = models.FileField(
        "画像", upload_to=RandomName("banners"), validators=[validate_logo_image], help_text="SVG か PNG（2MB まで）。"
    )
    alt = models.CharField("画像の説明", max_length=256, help_text="画像が見えない人に読み上げる文字。例：〇〇大学")
    url = models.CharField("リンク先", max_length=2048, help_text="URL、またはポータルの中の / から始まるパス。")
    sort_key = models.IntegerField("表示順", blank=True, help_text=SORT_KEY_HELP)

    class Meta:
        managed = True
        db_table = "banner"
        verbose_name = "バナー"
        verbose_name_plural = "バナー"
        ordering = ["sort_key", "pk"]

    def __str__(self):
        return self.alt

    def clean(self):
        super().clean()
        validate_link(self.url, "url")

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            self.sort_key = next_sort_key(Banner)
        super().save(*args, **kwargs)


class DashboardSection(models.Model):
    """ダッシュボード右側の案内（見出しと本文）。「お知らせ」の欄は自動で出すので、ここには入れない。"""

    heading = models.CharField("見出し", max_length=64)
    body = models.TextField(
        "本文", blank=True, help_text="Markdown で書く。リンクは箇条書きにする（例：- [マニュアル](https://example.org/)）。"
    )
    sort_key = models.IntegerField("表示順", blank=True, help_text=SORT_KEY_HELP)

    class Meta:
        managed = True
        db_table = "dashboard_section"
        verbose_name = "ダッシュボードの案内"
        verbose_name_plural = "ダッシュボードの案内"
        ordering = ["sort_key", "pk"]

    def __str__(self):
        return self.heading

    def save(self, *args, **kwargs):
        if self.sort_key is None:
            self.sort_key = next_sort_key(DashboardSection)
        super().save(*args, **kwargs)


def validate_link(value, field):
    """リンク先は、ポータルの中のパス（/ から始まる）か、http(s) の URL だけにする。"""
    # 空白・制御文字・バックスラッシュは、ブラウザが読み飛ばしたり / に置き換えたりして、外のサイトへのリンクになりうる
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 or ch == "\\" for ch in value):
        raise ValidationError({field: "空白やバックスラッシュ（\\）は使えません。"})
    if value.startswith("/") and not value.startswith("//"):
        return
    if value.startswith(("https://", "http://")):
        return
    raise ValidationError({field: "/ から始まるパスか、http:// または https:// から始まる URL を入力してください。"})


# ---------------------------------------------------------------------------
# 取り込み（Moodle の登録、取り込みの依頼と結果）
# 取り込みの依頼は、裏で動く取り込みのコンテナ（import_worker）が順に処理する。
# ---------------------------------------------------------------------------


class Moodle(models.Model):
    """バッジを取り込む Moodle。機関管理者は、担当機関に割り当てた Moodle のバッジだけを取り込める。"""

    name = models.CharField("名前", max_length=256)
    url = models.URLField("URL", max_length=2048, help_text="Moodle のトップの URL。例：https://lms.example.org/")
    issuers = models.ManyToManyField(
        Issuer,
        blank=True,
        related_name="moodles",
        verbose_name="使うバッジ発行機関",
        help_text="この Moodle のバッジを取り込める機関。機関管理者は、担当機関に割り当てた Moodle のバッジだけを取り込める。",
    )

    class NewBadges(models.TextChoices):
        CANDIDATES = "candidates", "候補に出すだけ"
        AUTO_IMPORT = "auto_import", "自動で取り込む"

    # Moodle との連携（プラグイン local_chiloportal に問い合わせる）。トークンは tokens.py で暗号化して置く
    token = models.TextField("トークン（暗号化）", blank=True, editable=False)
    sync_enabled = models.BooleanField(
        "定期の問い合わせ",
        default=False,
        help_text="毎日決まった時刻に Moodle に問い合わせ、変わったバッジの再取り込みと、Moodle で無効・削除されたバッジの非表示を行う。",
    )
    sync_time = models.TimeField("問い合わせる時刻", default=datetime.time(4, 0), help_text="毎日この時刻（日本時間）に問い合わせる。")
    new_badges = models.CharField(
        "まだ取り込んでいない能力バッジ",
        max_length=16,
        choices=NewBadges.choices,
        default=NewBadges.CANDIDATES,
        help_text="「候補に出すだけ」は「Moodle のバッジ」の画面に出し、選んで取り込む。「自動で取り込む」は問い合わせのときに取り込む（ポータル非表示で入るので、公開は管理者が行う）。",
    )
    next_sync_at = models.DateTimeField("次に問い合わせる日時", null=True, blank=True, editable=False)
    last_synced_at = models.DateTimeField("最後に問い合わせた日時", null=True, blank=True, editable=False)
    last_sync_ok = models.BooleanField("最後の問い合わせの成否", null=True, blank=True, editable=False)
    last_sync_message = models.TextField("最後の問い合わせの結果", blank=True, editable=False)

    class Meta:
        managed = True
        db_table = "moodle"
        verbose_name = "接続先の Moodle"
        verbose_name_plural = "接続先の Moodle"
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name

    @property
    def host(self):
        """取り込める URL と比べるホスト（小文字・ポート付き。importer.normalize_host と同じ形）。"""
        from .importer import normalize_host

        return normalize_host(self.url)

    def schedule_next_sync(self, now=None):
        """次に問い合わせる日時を、今より後の最初の「問い合わせる時刻」にする（定期の問い合わせがオフなら空）。"""
        if not self.sync_enabled:
            self.next_sync_at = None
            return
        now = timezone.localtime(now or timezone.now())
        candidate = now.replace(hour=self.sync_time.hour, minute=self.sync_time.minute, second=0, microsecond=0)
        if candidate <= now:
            candidate = timezone.localtime(candidate + datetime.timedelta(days=1)).replace(
                hour=self.sync_time.hour, minute=self.sync_time.minute
            )
        self.next_sync_at = candidate


class MoodleBadge(models.Model):
    """Moodle に問い合わせて分かったバッジ（Moodle で削除されたものは、次の問い合わせで消える）。"""

    class Status(models.TextChoices):
        ACTIVE = "active", "有効"
        INACTIVE = "inactive", "無効"
        ARCHIVED = "archived", "削除（発行済みのため残っている）"

    @classmethod
    def candidates(cls, queryset=None):
        """取り込み候補（まだ取り込んでいない、有効な能力バッジ）。一覧の既定の絞り込みと「やること」の件数で使う。"""
        queryset = cls.objects.all() if queryset is None else queryset
        return queryset.filter(is_wisdom=True, status=cls.Status.ACTIVE, wisdom_badge__isnull=True)

    # (moodle, moodle_badge_id) の一意の制約で引けるので、外部キーの索引は作らない
    moodle = models.ForeignKey(Moodle, models.CASCADE, related_name="badges", verbose_name="Moodle", db_index=False)
    moodle_badge_id = models.PositiveIntegerField("Moodle のバッジの ID")
    name = models.CharField("名前", max_length=512)
    status = models.CharField("Moodle での状態", max_length=16, choices=Status.choices)
    course_name = models.CharField("コース", max_length=512, blank=True)
    version = models.CharField("版", max_length=256, blank=True)
    alignment_count = models.PositiveIntegerField("関連づけの数", default=0)
    is_wisdom = models.BooleanField("能力バッジ", default=False, help_text="取り込みと同じ判定（JUDGE_BADGE）で決める。")
    revision = models.CharField("Moodle での中身の版", max_length=64, help_text="バッジ・関連づけ・クライテリアの文が変わると変わる。")
    json_url = models.TextField("バッジの JSON の URL")
    wisdom_badge = models.ForeignKey(
        "WisdomBadges",
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="moodle_badges",
        verbose_name="取り込んだバッジ",
        db_index=False,
    )
    updated_at = models.DateTimeField("問い合わせた日時", auto_now=True)

    class Meta:
        managed = True
        db_table = "moodle_badge"
        verbose_name = "Moodle のバッジ"
        verbose_name_plural = "Moodle のバッジ"
        ordering = ["moodle", "moodle_badge_id"]
        constraints = [
            models.UniqueConstraint(fields=["moodle", "moodle_badge_id"], name="moodle_badge_unique")
        ]

    def __str__(self):
        return self.name


class ImportJob(models.Model):
    """取り込みの依頼（URL・CSV・再取り込み）。1件ごとの結果は ImportItem に入る。"""

    class Kind(models.TextChoices):
        URL = "url", "URL"
        CSV = "csv", "CSV"
        REIMPORT = "reimport", "再取り込み"
        CANDIDATE = "candidate", "Moodle の候補"
        SYNC = "sync", "Moodle への問い合わせ"

    class Status(models.TextChoices):
        QUEUED = "queued", "待ち"
        RUNNING = "running", "取り込み中"
        DONE = "done", "終わり"

    kind = models.CharField("種類", max_length=16, choices=Kind.choices)
    status = models.CharField("状態", max_length=16, choices=Status.choices, default=Status.QUEUED)
    # 依頼の記録なので、ユーザーやカテゴリを消しても残す（SET_NULL）
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        models.SET_NULL,
        null=True,
        blank=True,
        related_name="import_jobs",
        verbose_name="実行者",
        db_index=False,
    )
    created_at = models.DateTimeField("依頼した日時", auto_now_add=True)
    started_at = models.DateTimeField("始めた日時", null=True, blank=True)
    # 取り込みのコンテナが、この依頼を処理していることを示す時刻（1件ごとに更新する）。
    # 長く更新されない取り込み中の依頼は、コンテナが止まったものとして待ちに戻す（import_worker）
    heartbeat_at = models.DateTimeField("最後に進んだ日時", null=True, blank=True)
    finished_at = models.DateTimeField("終えた日時", null=True, blank=True)
    note = models.CharField("メモ", max_length=256, blank=True, help_text="CSV のファイル名、Moodle への問い合わせの結果など。")
    # Moodle への問い合わせ（定期・今すぐ）の依頼。問い合わせが失敗したときは error に理由を残す
    moodle = models.ForeignKey(
        Moodle, models.SET_NULL, null=True, blank=True, related_name="import_jobs", verbose_name="Moodle", db_index=False
    )
    error = models.TextField("エラー", blank=True)

    class Meta:
        managed = True
        db_table = "import_job"
        verbose_name = "取り込み"
        verbose_name_plural = "取り込み"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_kind_display()}（{timezone.localtime(self.created_at):%Y-%m-%d %H:%M}）"


class ImportItem(models.Model):
    """取り込みの1件（1つのバッジの URL）と、その結果。"""

    class Result(models.TextChoices):
        PENDING = "pending", "待ち"
        CREATED = "created", "新規"
        UPDATED = "updated", "更新"
        UNCHANGED = "unchanged", "変更なし"
        EXCLUDED = "excluded", "除外中のため取り込まず"
        HIDDEN = "hidden", "Moodle で無効・削除のため非表示"
        RESTORED = "restored", "Moodle で有効に戻ったため「ポータル非表示」に"
        ERROR = "error", "エラー"

    job = models.ForeignKey(ImportJob, models.CASCADE, related_name="items", verbose_name="取り込み", db_index=False)
    url = models.TextField("バッジの URL")
    portal_category = models.ForeignKey(
        PortalCategory, models.SET_NULL, null=True, blank=True, verbose_name="カテゴリ", db_index=False
    )
    result = models.CharField("結果", max_length=16, choices=Result.choices, default=Result.PENDING)
    message = models.TextField("理由・メモ", blank=True)
    wisdom_badge = models.ForeignKey(
        WisdomBadges, models.SET_NULL, null=True, blank=True, verbose_name="バッジ", db_index=False
    )
    processed_at = models.DateTimeField("取り込んだ日時", null=True, blank=True)

    class Meta:
        managed = True
        db_table = "import_item"
        verbose_name = "取り込みの結果"
        verbose_name_plural = "取り込みの結果"
        ordering = ["pk"]
        indexes = [models.Index(fields=["job", "result"], name="import_item_job_result_idx")]

    def __str__(self):
        return self.url
