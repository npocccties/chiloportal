#
# 管理画面
#
# 役割は2つ。
# ・全体管理者：Django の superuser。すべての操作ができる。
# ・機関管理者：スタッフのユーザーで、バッジ発行機関の「機関管理者」に指定された人。
#   担当機関のバッジだけを見て、公開・非表示とカテゴリを変えられる。
# ログインは学認（auth.py・admin_site.py）。管理ユーザーは eppn をユーザー名にして、パスワードなしで登録する。
#
from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import AdminTimeWidget, FilteredSelectMultiple
from django.contrib.auth import admin as auth_admin  # noqa: F401  先に読み込んで、ユーザー・グループの画面を登録させる
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import models as django_models
from django.db import transaction
from django.db.models import Count, F, Q
from django.shortcuts import redirect
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

from . import models

# 権限はグループではなく役割（全体管理者・機関管理者）で分けるので、グループの画面は出さない
admin.site.unregister(Group)


def is_overall_admin(user):
    return user.is_active and user.is_superuser


def is_issuer_admin(user):
    return user.is_active and user.is_staff and not user.is_superuser


class OverallAdminOnly(admin.ModelAdmin):
    """全体管理者だけが使う画面。"""

    def has_module_permission(self, request):
        return is_overall_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return is_overall_admin(request.user)

    def has_add_permission(self, request):
        return is_overall_admin(request.user)

    def has_change_permission(self, request, obj=None):
        return is_overall_admin(request.user)

    def has_delete_permission(self, request, obj=None):
        return is_overall_admin(request.user)


class IssuerScoped(admin.ModelAdmin):
    """機関管理者には、担当機関のデータだけを見せる画面。"""

    # 担当機関をたどる経路（例：wisdom_badges__issuer）
    issuer_path = "issuer"

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if is_overall_admin(request.user):
            return queryset
        return queryset.filter(**{f"{self.issuer_path}__admins": request.user}).distinct()

    def in_scope(self, request, obj):
        if obj is None or is_overall_admin(request.user):
            return True
        return self.get_queryset(request).filter(pk=obj.pk).exists()

    def has_module_permission(self, request):
        return is_overall_admin(request.user) or is_issuer_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request) and self.in_scope(request, obj)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ---------------------------------------------------------------------------
# バッジ
# ---------------------------------------------------------------------------


class UnmappedFilter(admin.SimpleListFilter):
    title = "担当機関"
    parameter_name = "unmapped"

    def lookups(self, request, model_admin):
        return [("yes", "決まっていない"), ("no", "決まっている")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(issuer__isnull=True)
        if self.value() == "no":
            return queryset.filter(issuer__isnull=False)
        return queryset


def locked(queryset):
    """一覧で選んだバッジを、更新のためにロックして取り直す（一覧の絞り込みは DISTINCT を含むことがある）。"""
    return models.WisdomBadges.objects.filter(pk__in=queryset.values("pk")).order_by("pk").select_for_update()


class ReadOnlyInline(admin.TabularInline):
    """Moodle から取り込んだ子のデータを、親の画面に見るだけで並べる。

    見られるかは、その子のデータの画面（ModelAdmin）と同じ判定にする。インラインの既定の判定は Django の権限
    （view）を見るので、権限を付けていない機関管理者には表が出なくなる。
    """

    extra = 0
    can_delete = False
    # 最初の列（名前）を、その子のデータの画面へのリンクにする（Django の既定の表は名前を2回出すので使わない）
    template = "admin/chiloportal/edit_inline/readonly_tabular.html"

    def has_view_permission(self, request, obj=None):
        model_admin = self.admin_site._registry.get(self.model)
        return model_admin is not None and model_admin.has_view_permission(request)

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class KnowledgeBadgesInline(ReadOnlyInline):
    model = models.KnowledgeBadges
    fk_name = "wisdom_badges"
    fields = ["name", "badge_class_id"]
    readonly_fields = fields
    verbose_name_plural = "スタンプ（Moodle の順番）"

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("pk")


class WisdomBadgesForm(forms.ModelForm):
    class Meta:
        model = models.WisdomBadges
        fields = ["status", "portal_category", "labels", "new_dismissed", "display_image", "import_excluded"]
        widgets = {"labels": forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        status = self.fields.get("status")
        if status is None:
            return
        if self.instance.status == models.WisdomBadges.Status.AUTO_HIDDEN:
            # Moodle で無効・削除されたバッジは、Moodle で有効にして再取り込みするまで公開できない
            status.disabled = True
            status.help_text = "Moodle で無効・削除されているため、ここでは変えられません。Moodle で有効にしてから再取り込みしてください。"
        else:
            # 「自動で非表示」は Moodle との連携だけが設定する。手で選べるのは公開と非表示
            status.choices = [c for c in status.choices if c[0] != models.WisdomBadges.Status.AUTO_HIDDEN]


@admin.register(models.WisdomBadges)
class WisdomBadgesAdmin(IssuerScoped):
    form = WisdomBadgesForm
    # Moodle から取り込む項目は、ポータルでは書き換えない（Moodle で直して再取り込みする）
    moodle_fields = [
        "name",
        "description",
        "tags",
        "image_id",
        "image_author",
        "version",
        "badge_class_id",
        "alignments_targetname",
        "alignments_targeturl",
        "issuer_name",
        "issuer_url",
    ]
    fieldsets = [
        (
            "ポータルでの掲載",
            {"fields": ["status", "portal_category", "labels", "new_dismissed", "issuer", "published_at"]},
        ),
        (
            "表示用の画像（再取り込みしても変わらない）",
            {"fields": ["image_preview", "display_image"]},
        ),
        ("Moodle から取り込んだ内容", {"fields": ["import_excluded", *moodle_fields]}),
    ]
    readonly_fields = ["issuer", "published_at", "image_preview", *moodle_fields]
    list_display = [
        "name", "status", "portal_category", "label_names", "issuer", "published_at", "issuer_name", "excluded_mark",
    ]
    list_display_links = ["name"]
    list_filter = ["status", UnmappedFilter, "issuer", "portal_category", "labels", "import_excluded"]
    list_select_related = ["issuer", "portal_category"]
    search_fields = ["name", "description", "tags", "alignments_targetname", "issuer_name", "issuer_url", "badge_class_id"]
    ordering = ["-pk"]
    actions = ["publish", "hide", "reimport", "exclude_from_import", "include_in_import"]
    inlines = [KnowledgeBadgesInline]
    list_per_page = 50

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # 不要になったバッジは削除せず、ポータル非表示にする
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("labels")

    @admin.display(description="ラベル")
    def label_names(self, obj):
        return "、".join(label.name for label in obj.labels.all())

    @admin.display(description="ポータルで表示する画像")
    def image_preview(self, obj):
        if obj.display_image:
            return format_html(
                '<img src="{}" alt="" style="max-width:160px;max-height:160px"><br>表示用の画像を表示しています。',
                obj.display_image.url,
            )
        if obj.image_id:
            return format_html(
                '<img src="/images/{}" alt="" style="max-width:160px;max-height:160px"><br>Moodle から取り込んだ画像を表示しています。',
                obj.image_id,
            )
        return "（画像なし）"

    def get_list_filter(self, request):
        if is_overall_admin(request.user):
            return self.list_filter
        return ["status", "portal_category"]

    @admin.action(description="選んだバッジを公開する")
    def publish(self, request, queryset):
        published, skipped, disabled = 0, [], []
        with transaction.atomic():
            for badge in locked(queryset):
                if badge.status == models.WisdomBadges.Status.PUBLISHED:
                    continue
                if badge.status == models.WisdomBadges.Status.AUTO_HIDDEN:
                    disabled.append(badge.name)
                    continue
                if badge.portal_category_id is None:
                    skipped.append(badge.name)
                    continue
                badge.status = models.WisdomBadges.Status.PUBLISHED
                badge.save(update_fields=["status"])
                self.log_change(request, badge, "公開にしました。")
                published += 1
        if published:
            self.message_user(request, f"{published} 件のバッジを公開しました。", messages.SUCCESS)
        if skipped:
            self.message_user(
                request,
                f"カテゴリが設定されていないので、次の {len(skipped)} 件は公開していません：" + "、".join(skipped),
                messages.WARNING,
            )
        if disabled:
            self.message_user(
                request,
                f"Moodle で無効・削除されているので、次の {len(disabled)} 件は公開していません：" + "、".join(disabled),
                messages.WARNING,
            )

    @admin.action(description="選んだバッジをポータル非表示にする")
    def hide(self, request, queryset):
        hidden = 0
        with transaction.atomic():
            for badge in locked(queryset):
                if badge.status != models.WisdomBadges.Status.PUBLISHED:
                    continue
                badge.status = models.WisdomBadges.Status.HIDDEN
                badge.save(update_fields=["status"])
                self.log_change(request, badge, "ポータル非表示にしました。")
                hidden += 1
        self.message_user(request, f"{hidden} 件のバッジをポータル非表示にしました。", messages.SUCCESS)

    @admin.display(description="取り込み対象から除外", ordering="import_excluded")
    def excluded_mark(self, obj):
        return check_mark(obj.import_excluded)

    @admin.action(description="選んだバッジを Moodle から再取り込みする")
    def reimport(self, request, queryset):
        from .importer import create_job

        badges = list(queryset.order_by("pk"))
        job = create_job(
            models.ImportJob.Kind.REIMPORT,
            request.user,
            [(badge.badge_class_id, None, "") for badge in badges],
        )
        url = reverse("admin:chiloportal_importjob_change", args=[job.pk])
        self.message_user(
            request,
            format_html('{} 件のバッジの再取り込みを依頼しました。<a href="{}">進み具合と結果</a>', len(badges), url),
            messages.SUCCESS,
        )

    @admin.action(description="選んだバッジを取り込み対象から除外する")
    def exclude_from_import(self, request, queryset):
        count = queryset.update(import_excluded=True)
        self.message_user(request, f"{count} 件のバッジを取り込み対象から除外しました。", messages.SUCCESS)

    @admin.action(description="選んだバッジの取り込み対象からの除外を外す")
    def include_in_import(self, request, queryset):
        count = queryset.update(import_excluded=False)
        self.message_user(request, f"{count} 件のバッジの除外を外しました。", messages.SUCCESS)


class CriteriaInline(ReadOnlyInline):
    """スタンプの画面に、そのスタンプのクライテリアを Moodle の順番で並べる（開くとクライテリアの画面に移る）。"""

    model = models.Criteria
    fk_name = "knowledge_badges"
    fields = ["name", "type"]
    readonly_fields = fields
    verbose_name_plural = "クライテリア（Moodle の順番）"

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("sort_key", "pk")


@admin.register(models.KnowledgeBadges)
class KnowledgeBadgesAdmin(IssuerScoped):
    issuer_path = "wisdom_badges__issuer"
    list_display = ["name", "wisdom_badges", "issuer_name"]
    list_select_related = ["wisdom_badges"]
    search_fields = ["name", "description", "tags", "wisdom_badges__name", "badge_class_id"]
    ordering = ["-pk"]
    inlines = [CriteriaInline]

    def has_change_permission(self, request, obj=None):
        # 中身はすべて Moodle から取り込むので、見るだけにする
        return False


@admin.register(models.Criteria)
class CriteriaAdmin(IssuerScoped):
    # スタンプと同じく、機関管理者には担当機関のバッジのクライテリアだけを見せる（見るだけ）
    issuer_path = "knowledge_badges__wisdom_badges__issuer"
    list_display = ["name", "type", "knowledge_badges", "sort_key"]
    list_select_related = ["knowledge_badges"]
    search_fields = ["name", "knowledge_badges__name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# ---------------------------------------------------------------------------
# バッジ発行機関と、issuer.name・issuer.url の組み合わせの対応
# ---------------------------------------------------------------------------


class IssuerMappingInline(admin.TabularInline):
    model = models.IssuerMapping
    fields = ["issuer_name", "issuer_url", "created_at"]
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True
    verbose_name_plural = "対応づけた issuer.name と issuer.url の組み合わせ"

    def has_add_permission(self, request, obj=None):
        return False


class LearningContentInline(admin.TabularInline):
    model = models.LearningContent
    fields = ["name", "url", "description", "sort_key"]
    extra = 0
    verbose_name_plural = "学習コンテンツ（機関ページに出すリンク。表示順の小さい順）"

    # 機関管理者も、担当機関の学習コンテンツを編集できる。
    # この欄は「機関ページ」の画面の中にしか出ず、担当機関かどうかはその画面（IssuerPageAdmin.in_scope）で確かめている。
    # 登録済みの行を読み出すときは機関が渡されない（obj が None）ので、そのときは機関管理者なら許す。
    def _allowed(self, request, obj):
        if is_overall_admin(request.user):
            return True
        if not is_issuer_admin(request.user):
            return False
        return obj is None or obj.admins.filter(pk=request.user.pk).exists()

    def has_view_permission(self, request, obj=None):
        return self._allowed(request, obj)

    def has_add_permission(self, request, obj=None):
        return self._allowed(request, obj)

    def has_change_permission(self, request, obj=None):
        return self._allowed(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self._allowed(request, obj)


def check_mark(value):
    """一覧で、当てはまるときだけ ✓ を出す（当てはまらないときは空欄。✖ だと「だめ」に見えるため）。"""
    if not value:
        return ""
    return format_html('<img src="{}" alt="はい">', static("admin/img/icon-yes.svg"))


def image_tag(field, size=160):
    """管理画面で見せる、アップロードした画像の縮小表示。"""
    if not field:
        return "（画像なし）"
    return format_html('<img src="{}" alt="" style="max-width:{}px;max-height:{}px">', field.url, size, size)


@admin.register(models.IssuerPage)
class IssuerPageAdmin(OverallAdminOnly):
    """機関ページの掲載情報（ロゴ・背景画像・学習コンテンツ）。機関管理者は担当機関の分だけを変えられる。

    機関の基本情報（名前・URL・連絡先・機関管理者・組み合わせ）は、全体管理者が「バッジ発行機関」で管理する。
    """

    list_display = ["name", "logo_thumbnail", "has_background", "content_count"]
    search_fields = ["name"]
    fields = ["name", "logo", "logo_preview", "background_image", "background_preview"]
    readonly_fields = ["name", "logo_preview", "background_preview"]
    inlines = [LearningContentInline]

    def get_queryset(self, request):
        queryset = super().get_queryset(request).annotate(_content_count=Count("learning_contents"))
        if is_overall_admin(request.user):
            return queryset
        return queryset.filter(admins=request.user)

    @admin.display(description="ロゴ")
    def logo_thumbnail(self, obj):
        return image_tag(obj.logo, 40)

    @admin.display(description="背景画像", boolean=True)
    def has_background(self, obj):
        return bool(obj.background_image)

    @admin.display(description="学習コンテンツの数", ordering="_content_count")
    def content_count(self, obj):
        return obj._content_count

    @admin.display(description="ロゴ（今の画像）")
    def logo_preview(self, obj):
        return image_tag(obj.logo)

    @admin.display(description="背景画像（今の画像）")
    def background_preview(self, obj):
        return image_tag(obj.background_image, 320)

    def in_scope(self, request, obj):
        if obj is None or is_overall_admin(request.user):
            return True
        return obj.admins.filter(pk=request.user.pk).exists()

    def has_module_permission(self, request):
        return is_overall_admin(request.user) or is_issuer_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request) and self.in_scope(request, obj)

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_add_permission(self, request):
        # 機関は「バッジ発行機関」で登録する
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(models.Issuer)
class IssuerAdmin(OverallAdminOnly):
    list_display = ["name", "url", "admin_names", "mapping_count", "badge_count"]
    search_fields = ["name", "url", "email", "mappings__issuer_name", "mappings__issuer_url"]
    filter_horizontal = ["admins"]
    fields = ["name", "url", "email", "admins"]
    inlines = [IssuerMappingInline]

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                _mapping_count=Count("mappings", distinct=True),
                _badge_count=Count("wisdom_badges_issuer", distinct=True),
            )
            .prefetch_related("admins")
        )

    @admin.display(description="機関管理者")
    def admin_names(self, obj):
        return "、".join(user.get_username() for user in obj.admins.all())

    @admin.display(description="組み合わせの数", ordering="_mapping_count")
    def mapping_count(self, obj):
        return obj._mapping_count

    @admin.display(description="バッジの数", ordering="_badge_count")
    def badge_count(self, obj):
        return obj._badge_count

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "admins":
            from django.contrib.auth import get_user_model

            # 全体管理者はすべての機関を操作できるので、選択肢には出さない
            kwargs["queryset"] = get_user_model().objects.filter(is_staff=True, is_superuser=False).order_by("username")
        return super().formfield_for_manytomany(db_field, request, **kwargs)


class MappingUnmappedFilter(admin.SimpleListFilter):
    title = "対応づけ"
    parameter_name = "mapped"

    def lookups(self, request, model_admin):
        return [("no", "まだ対応づけていない"), ("yes", "対応づけ済み")]

    def queryset(self, request, queryset):
        if self.value() == "no":
            return queryset.filter(issuer__isnull=True)
        if self.value() == "yes":
            return queryset.filter(issuer__isnull=False)
        return queryset


def combination_filter(issuer_name, issuer_url):
    """組み合わせに当たるバッジの条件。空の値は "" と NULL のどちらでも当てる（古いデータに NULL が残っていても漏らさない）。"""

    def field(name, value):
        condition = Q(**{name: value})
        return condition | Q(**{f"{name}__isnull": True}) if value == "" else condition

    return field("issuer_name", issuer_name) & field("issuer_url", issuer_url)


def badges_of_mapping(mapping):
    return models.WisdomBadges.objects.filter(combination_filter(mapping.issuer_name, mapping.issuer_url))


class IssuerMappingForm(forms.ModelForm):
    # 確認の画面を出したときの内容（署名付き）。もう一度保存したときに、同じ内容かを照合する
    confirmation = forms.CharField(required=False, widget=forms.HiddenInput)

    CONFIRMATION_SALT = "chiloportal.issuer-mapping-confirmation"
    CONFIRMATION_MAX_AGE = 60 * 60

    class Meta:
        model = models.IssuerMapping
        fields = ["issuer_name", "issuer_url", "issuer"]

    def clean(self):
        cleaned = super().clean()
        if self.instance.pk is None or "issuer" not in self.changed_data:
            return cleaned
        new_issuer = cleaned.get("issuer")
        badges = badges_of_mapping(self.instance).exclude(issuer=new_issuer)
        count = badges.count()
        if count == 0:
            return cleaned
        names = [user.get_username() for user in new_issuer.admins.order_by("username")] if new_issuer else []
        published = badges.filter(status=models.WisdomBadges.Status.PUBLISHED).count()
        summary = [self.instance.pk, new_issuer.pk if new_issuer else None, count, published, names]
        try:
            confirmed = signing.loads(
                cleaned.get("confirmation") or "", salt=self.CONFIRMATION_SALT, max_age=self.CONFIRMATION_MAX_AGE
            )
        except signing.BadSignature:
            confirmed = None
        if confirmed == summary:
            return cleaned
        # 確認の画面を出す。表示した内容を署名して持たせ、もう一度保存したときに照合する
        self.data = self.data.copy()
        self.data[self.add_prefix("confirmation")] = signing.dumps(summary, salt=self.CONFIRMATION_SALT)
        if new_issuer is None:
            who = "担当機関が決まっていない状態になり、全体管理者だけが管理します。"
        else:
            who = (
                f"「{new_issuer}」の担当になり、次の機関管理者が管理できるようになります："
                + ("、".join(names) if names else "（機関管理者がいません）")
                + "。"
            )
        raise forms.ValidationError(
            f"この組み合わせのバッジ {count} 件が、{who}"
            f"公開中の {published} 件はポータル非表示に戻り、新しい担当機関の公開待ちになります。"
            "よければ、もう一度「保存」を押してください。"
        )


@admin.register(models.IssuerMapping)
class IssuerMappingAdmin(OverallAdminOnly):
    form = IssuerMappingForm
    list_display = ["issuer_name", "issuer_url", "issuer", "badge_count", "created_at"]
    list_filter = [MappingUnmappedFilter, "issuer"]
    list_select_related = ["issuer"]
    search_fields = ["issuer_name", "issuer_url", "issuer__name"]
    # まだ対応づけていない組み合わせを先に出す
    ordering = [F("issuer").asc(nulls_first=True), "issuer_name", "issuer_url"]

    def get_fields(self, request, obj=None):
        fields = ["issuer_name", "issuer_url", "issuer"]
        if obj is not None:
            fields.append("confirmation")
        return fields

    def get_readonly_fields(self, request, obj=None):
        # 組み合わせそのものは、取り込んだバッジの値なので変えない
        return ["issuer_name", "issuer_url"] if obj is not None else []

    @admin.display(description="バッジの数")
    def badge_count(self, obj):
        return badges_of_mapping(obj).count()

    def has_delete_permission(self, request, obj=None):
        if obj is not None and badges_of_mapping(obj).exists():
            return False
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            super().save_model(request, obj, form, change)
            if change and "issuer" in form.changed_data:
                moved = reassign_badges(obj)
                if moved:
                    self.message_user(
                        request,
                        f"バッジ {moved} 件の担当機関を「{obj.issuer or '決まっていない'}」に変え、ポータル非表示にしました。",
                        messages.SUCCESS,
                    )

    def construct_change_message(self, request, form, formsets, add=False):
        message = super().construct_change_message(request, form, formsets, add)
        if not add and "issuer" in form.changed_data:
            before = form.initial.get("issuer")
            before = models.Issuer.objects.filter(pk=before).first() if before else None
            message.append(
                {"changed": {"fields": [f"バッジ発行機関（{before or 'なし'} → {form.instance.issuer or 'なし'}）"]}}
            )
        return message


def reassign_badges(mapping):
    """組み合わせの対応づけを変えたときに、その組み合わせのバッジの担当機関を付け替え、非表示に戻す。"""
    moved = 0
    for badge in badges_of_mapping(mapping).exclude(issuer=mapping.issuer).select_for_update():
        badge.issuer = mapping.issuer
        if badge.status == models.WisdomBadges.Status.PUBLISHED:
            badge.status = models.WisdomBadges.Status.HIDDEN
        badge.save(update_fields=["issuer", "status"])
        moved += 1
    models.KnowledgeBadges.objects.filter(
        combination_filter(mapping.issuer_name, mapping.issuer_url)
    ).exclude(issuer=mapping.issuer).update(issuer=mapping.issuer)
    return moved


# ---------------------------------------------------------------------------
# マスタ（全体管理者だけ）
# ---------------------------------------------------------------------------


@admin.register(models.Label)
class LabelAdmin(OverallAdminOnly):
    list_display = ["name", "sample", "color", "sort_key", "badge_count"]
    list_editable = ["color", "sort_key"]
    search_fields = ["name"]
    fields = ["name", "color", "preview", "sort_key"]
    readonly_fields = ["preview"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_badge_count=Count("badges"))

    @admin.display(description="見え方")
    def sample(self, obj):
        # 一覧の見本。同じ行の色を選び直すと、保存する前に見本も変わる（admin-preview.js）
        return format_html(
            '<span class="chiloportal-label chiloportal-label--{}" data-preview-row-color="color">{}</span>',
            obj.color,
            obj.name,
        )

    @admin.display(description="見え方")
    def preview(self, obj):
        # 編集の画面の見本。名前や色を変えると、保存する前に見本も変わる（admin-preview.js）
        return format_html(
            '<span class="chiloportal-label chiloportal-label--{}" data-preview-color="id_color"'
            ' data-preview-text="id_name" data-preview-placeholder="ラベル">{}</span>',
            obj.color,
            obj.name or "ラベル",
        )

    @admin.display(description="付けているバッジの数", ordering="_badge_count")
    def badge_count(self, obj):
        return obj._badge_count

    class Media:
        css = {"all": ["chiloportal/admin.css"]}
        js = ["chiloportal/admin-preview.js"]


@admin.register(models.PortalSettings)
class PortalSettingsAdmin(OverallAdminOnly):
    fields = ["new_badge_days", "new_color", "new_sample", "default_sort", "show_frameworks"]
    readonly_fields = ["new_sample"]

    @admin.display(description="NEW の見え方")
    def new_sample(self, obj):
        # 色を変えると、保存する前に見本も変わる（admin-preview.js）
        return format_html(
            '<span class="chiloportal-label chiloportal-label--{}" data-preview-color="id_new_color">NEW</span>',
            obj.new_color,
        )

    class Media:
        css = {"all": ["chiloportal/admin.css"]}
        js = ["chiloportal/admin-preview.js"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # 1件だけなので、一覧を出さずに設定の画面を開く
        if not self.has_view_permission(request):
            raise PermissionDenied
        settings = models.PortalSettings.load()
        return redirect("admin:chiloportal_portalsettings_change", settings.pk)


@admin.register(models.PortalCategory)
class PortalCategoryAdmin(OverallAdminOnly):
    list_display = ["name", "sort_key", "is_featured", "badge_count"]
    list_editable = ["sort_key", "is_featured"]
    ordering = ["sort_key"]
    search_fields = ["name", "description"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_badge_count=Count("wisdom_badges_portal_category"))

    @admin.display(description="バッジの数", ordering="_badge_count")
    def badge_count(self, obj):
        return obj._badge_count


@admin.register(models.Consumer)
class ConsumerAdmin(OverallAdminOnly):
    list_display = ["name", "url", "email"]
    search_fields = ["name", "url"]


@admin.register(models.Framework)
class FrameworkAdmin(OverallAdminOnly):
    list_display = ["name", "consumer", "sort_key"]
    list_filter = ["consumer"]
    list_select_related = ["consumer"]
    search_fields = ["name", "description"]
    ordering = ["consumer", "sort_key"]


@admin.register(models.Stage)
class StageAdmin(OverallAdminOnly):
    list_display = ["name", "sub_name", "sort_key"]
    search_fields = ["name", "sub_name"]
    ordering = ["sort_key"]
    exclude = ["password"]


@admin.register(models.Field)
class FieldAdmin(OverallAdminOnly):
    list_display = ["field1_name", "field2_name", "field3_name", "sort_key"]
    search_fields = ["field1_name", "field2_name", "field3_name"]
    ordering = ["sort_key"]


@admin.register(models.Goal)
class GoalAdmin(OverallAdminOnly):
    list_display = ["__str__", "framework", "stage", "field"]
    list_filter = ["framework", "stage"]
    list_select_related = ["framework", "stage", "field"]
    search_fields = ["description"]


@admin.register(models.CategorisedBadges)
class CategorisedBadgesAdmin(OverallAdminOnly):
    list_display = ["goal", "wisdom_badges"]
    list_select_related = ["goal", "wisdom_badges"]
    search_fields = ["wisdom_badges__name", "goal__description"]
    autocomplete_fields = ["wisdom_badges"]


# ---------------------------------------------------------------------------
# 管理ユーザー（全体管理者だけ）
# ---------------------------------------------------------------------------

User = get_user_model()
admin.site.unregister(User)


class AdminUserForm(forms.ModelForm):
    issuers = forms.ModelMultipleChoiceField(
        queryset=models.Issuer.objects.order_by("name"),
        required=False,
        label="担当機関",
        widget=FilteredSelectMultiple("担当機関", is_stacked=False),
        help_text="機関管理者が操作できるバッジ発行機関。全体管理者は、指定しなくてもすべての機関を操作できる。",
    )

    class Meta:
        model = User
        fields = ["username", "first_name", "is_active", "is_superuser"]
        labels = {
            "username": "eppn",
            "first_name": "表示名",
            "is_active": "有効",
            "is_superuser": "全体管理者",
        }
        help_texts = {
            "username": "学認の eppn（例：user@example.ac.jp）。この eppn で学認にログインした人が、管理画面を使えるようになる。",
            "first_name": "学認でログインしたときに、学認の表示名で上書きされる。",
            "is_active": "外すと、管理画面を使えなくなる（停止）。",
            "is_superuser": "すべての機関とポータル全体の設定を操作できる。外すと機関管理者になり、担当機関だけを操作できる。",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["issuers"].initial = self.instance.assigned_issuers.all()


class RoleFilter(admin.SimpleListFilter):
    title = "役割"
    parameter_name = "role"

    def lookups(self, request, model_admin):
        return [("overall", "全体管理者"), ("issuer", "機関管理者")]

    def queryset(self, request, queryset):
        if self.value() == "overall":
            return queryset.filter(is_superuser=True)
        if self.value() == "issuer":
            return queryset.filter(is_superuser=False)
        return queryset


@admin.register(User)
class AdminUserAdmin(OverallAdminOnly):
    form = AdminUserForm
    fields = ["username", "first_name", "is_active", "is_superuser", "issuers", "last_login"]
    readonly_fields = ["last_login"]
    list_display = ["username", "display_name", "role", "is_active", "issuer_names", "last_login"]
    list_filter = [RoleFilter, "is_active"]
    search_fields = ["username", "first_name", "assigned_issuers__name"]
    ordering = ["username"]

    def get_queryset(self, request):
        # 管理画面のユーザーだけを出す
        return super().get_queryset(request).filter(is_staff=True).prefetch_related("assigned_issuers")

    @admin.display(description="表示名", ordering="first_name")
    def display_name(self, obj):
        return obj.first_name

    @admin.display(description="役割", ordering="is_superuser")
    def role(self, obj):
        return "全体管理者" if obj.is_superuser else "機関管理者"

    @admin.display(description="担当機関")
    def issuer_names(self, obj):
        return "、".join(str(issuer) for issuer in obj.assigned_issuers.all())

    def save_model(self, request, obj, form, change):
        obj.is_staff = True
        if not change:
            # パスワードでのログインはしない
            obj.set_unusable_password()
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.assigned_issuers.set(form.cleaned_data["issuers"])


# ---------------------------------------------------------------------------
# 掲載情報（お知らせ・固定ページ・トップページ・ダッシュボードの案内）
# ---------------------------------------------------------------------------


class PostForm(forms.ModelForm):
    class Meta:
        model = models.Post
        fields = ["issuer", "title", "slug", "published_on", "is_draft", "body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 24, "cols": 100})}


@admin.register(models.Post)
class PostAdmin(IssuerScoped):
    """全体管理者はすべてのお知らせを、機関管理者は担当機関のお知らせだけを扱う。全体向け（機関が空）は全体管理者だけ。"""

    form = PostForm
    list_display = ["title", "issuer_or_all", "published_on", "draft_mark", "updated_at"]
    list_filter = ["is_draft", "issuer"]
    search_fields = ["title", "slug", "body"]
    date_hierarchy = "published_on"

    @admin.display(description="下書き", ordering="is_draft")
    def draft_mark(self, obj):
        return check_mark(obj.is_draft)

    @admin.display(description="対象", ordering="issuer__name")
    def issuer_or_all(self, obj):
        return obj.issuer or "全体"

    def get_list_filter(self, request):
        return self.list_filter if is_overall_admin(request.user) else ["is_draft"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "issuer" and not is_overall_admin(request.user):
            kwargs["queryset"] = models.Issuer.objects.filter(admins=request.user)
            kwargs["required"] = True
            kwargs["empty_label"] = None
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)


class SitePageForm(forms.ModelForm):
    class Meta:
        model = models.SitePage
        fields = ["kind", "title", "slug", "body", "url", "in_menu", "nav_position", "sort_key"]
        widgets = {"body": forms.Textarea(attrs={"rows": 24, "cols": 100})}


@admin.register(models.SitePage)
class SitePageAdmin(OverallAdminOnly):
    form = SitePageForm
    list_display = ["title", "kind", "address", "in_menu", "nav_position", "sort_key", "updated_at"]
    list_editable = ["in_menu", "nav_position", "sort_key"]
    list_filter = ["kind", "in_menu", "nav_position"]
    search_fields = ["title", "slug", "url", "body"]

    @admin.display(description="URL")
    def address(self, obj):
        return f"/{obj.slug}" if obj.kind == obj.Kind.PAGE else obj.url


class TopButtonInline(admin.TabularInline):
    model = models.TopButton
    fields = ["label", "url", "sort_key"]
    extra = 0
    verbose_name_plural = "ボタン（「研修コースを探す」の下に、表示順の小さい順に並ぶ）"


class BannerInline(admin.TabularInline):
    model = models.Banner
    fields = ["image", "preview", "alt", "url", "sort_key"]
    readonly_fields = ["preview"]
    extra = 0
    verbose_name_plural = "バナー（文章の下に、表示順の小さい順に並ぶ）"

    @admin.display(description="今の画像")
    def preview(self, obj):
        return image_tag(obj.image, 120)


@admin.register(models.TopPage)
class TopPageAdmin(OverallAdminOnly):
    fields = ["body"]
    inlines = [TopButtonInline, BannerInline]
    formfield_overrides = {django_models.TextField: {"widget": forms.Textarea(attrs={"rows": 12, "cols": 100})}}

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        # 1件だけなので、一覧を出さずに編集の画面を開く
        if not self.has_view_permission(request):
            raise PermissionDenied
        return redirect("admin:chiloportal_toppage_change", models.TopPage.load().pk)


@admin.register(models.DashboardSection)
class DashboardSectionAdmin(OverallAdminOnly):
    list_display = ["heading", "sort_key"]
    list_editable = ["sort_key"]
    fields = ["heading", "body", "sort_key"]
    formfield_overrides = {django_models.TextField: {"widget": forms.Textarea(attrs={"rows": 10, "cols": 100})}}


# ---------------------------------------------------------------------------
# 取り込み（Moodle の登録、URL・CSV の取り込みと結果）
# ---------------------------------------------------------------------------


class MoodleForm(forms.ModelForm):
    """Moodle の登録。トークンは入れたときだけ暗号化して保存し、画面には出さない。"""

    token_input = forms.CharField(
        label="トークン",
        required=False,
        strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off", "size": 40}),
        help_text="Moodle で作った、サービス「CHiLO-Portal」のトークン。入れたときだけ変える（空のままなら今のトークンのまま）。",
    )
    clear_token = forms.BooleanField(label="トークンを消す", required=False)

    class Meta:
        model = models.Moodle
        fields = ["name", "url", "issuers", "sync_enabled", "sync_time", "new_badges"]
        # 問い合わせは分の単位なので、時刻は「時:分」で出す
        widgets = {"sync_time": AdminTimeWidget(format="%H:%M")}

    def clean_sync_time(self):
        # 「現在」のボタンは秒まで入れるので、秒を落とす
        value = self.cleaned_data.get("sync_time")
        return value.replace(second=0, microsecond=0) if value else value

    def clean(self):
        from . import tokens

        data = super().clean()
        token = data.get("token_input")
        if token and not tokens.key_configured():
            raise forms.ValidationError(
                f"トークンを保存するには、サーバーの環境変数 {tokens.KEY_ENV} を設定してください（サーバーの管理者に依頼してください）。"
            )
        has_token = bool(token) or (bool(self.instance.token) and not data.get("clear_token"))
        if data.get("sync_enabled") and not has_token:
            self.add_error("sync_enabled", "定期の問い合わせには、トークンが必要です。")
        return data


def token_status(moodle):
    """トークンの状態（画面に出す。トークンそのものは出さない）。"""
    from . import tokens

    if not moodle.token:
        return "未設定"
    try:
        token = tokens.decrypt(moodle.token)
    except tokens.TokenKeyMissing as e:
        return f"読めません：{e}"
    except tokens.TokenUnreadable:
        return "入れ直しが必要（今の鍵で読めません）"
    return f"設定済み（末尾 …{token[-4:]}）"


@admin.register(models.Moodle)
class MoodleAdmin(OverallAdminOnly):
    form = MoodleForm
    change_form_template = "admin/chiloportal/moodle/change_form.html"
    list_display = ["name", "url", "issuer_names", "sync_summary", "candidate_count", "last_sync"]
    search_fields = ["name", "url", "issuers__name"]
    filter_horizontal = ["issuers"]
    readonly_fields = ["token_state", "next_sync_at", "last_sync", "badge_list_link"]
    actions = ["sync_now"]
    fieldsets = [
        (None, {"fields": ["name", "url", "issuers"]}),
        (
            "Moodle との連携（Moodle にプラグイン local_chiloportal を入れて使う）",
            {
                "fields": [
                    "token_state", "token_input", "clear_token", "sync_enabled", "sync_time", "new_badges",
                    "next_sync_at", "last_sync", "badge_list_link",
                ]
            },
        ),
    ]

    def get_queryset(self, request):
        candidates = Q(
            badges__is_wisdom=True, badges__status=models.MoodleBadge.Status.ACTIVE, badges__wisdom_badge__isnull=True
        )
        return (
            super()
            .get_queryset(request)
            .prefetch_related("issuers")
            .annotate(candidates=Count("badges", filter=candidates, distinct=True))
        )

    @admin.display(description="使うバッジ発行機関")
    def issuer_names(self, obj):
        return "、".join(str(issuer) for issuer in obj.issuers.all())

    @admin.display(description="取り込み候補", ordering="candidates")
    def candidate_count(self, obj):
        url = reverse("admin:chiloportal_moodlebadge_changelist") + f"?moodle__id__exact={obj.pk}"
        return format_html('<a href="{}">{} 件</a>', url, obj.candidates)

    @admin.display(description="トークン")
    def token_state(self, obj):
        return token_status(obj)

    @admin.display(description="定期の問い合わせ")
    def sync_summary(self, obj):
        return f"毎日 {obj.sync_time:%H:%M}" if obj.sync_enabled else "オフ"

    @admin.display(description="最後の問い合わせ")
    def last_sync(self, obj):
        if obj.last_synced_at is None:
            return "－"
        job = obj.import_jobs.filter(kind=models.ImportJob.Kind.SYNC).order_by("-created_at", "-pk").first()
        mark = "成功" if obj.last_sync_ok else "失敗"
        text = f"{timezone.localtime(obj.last_synced_at):%Y-%m-%d %H:%M} {mark}：{obj.last_sync_message}"
        if job is None:
            return text
        return format_html('<a href="{}">{}</a>', reverse("admin:chiloportal_importjob_change", args=[job.pk]), text)

    @admin.display(description="Moodle のバッジ")
    def badge_list_link(self, obj):
        if obj.pk is None:
            return "－"
        url = reverse("admin:chiloportal_moodlebadge_changelist") + f"?moodle__id__exact={obj.pk}"
        return format_html('<a href="{}">候補とバッジの一覧</a>', url)

    def save_model(self, request, obj, form, change):
        from . import tokens

        if form.cleaned_data.get("token_input"):
            obj.token = tokens.encrypt(form.cleaned_data["token_input"])
        elif form.cleaned_data.get("clear_token"):
            obj.token = ""
        if not obj.sync_enabled:
            obj.next_sync_at = None
        elif not change or obj.next_sync_at is None or {"sync_enabled", "sync_time"} & set(form.changed_data):
            obj.schedule_next_sync()
        super().save_model(request, obj, form, change)

    def queue_syncs(self, request, moodles):
        from .moodle_sync import queue_sync

        for moodle in moodles:
            if not moodle.token:
                self.message_user(request, f"{moodle} はトークンが設定されていないので、問い合わせません。", messages.WARNING)
                continue
            job = queue_sync(moodle, request.user)
            url = reverse("admin:chiloportal_importjob_change", args=[job.pk])
            self.message_user(
                request, format_html('{} への問い合わせを依頼しました。<a href="{}">進み具合と結果</a>', moodle, url), messages.SUCCESS
            )

    @admin.action(description="選んだ Moodle に今すぐ問い合わせる")
    def sync_now(self, request, queryset):
        self.queue_syncs(request, queryset)

    def response_change(self, request, obj):
        if "_sync_now" in request.POST:
            self.queue_syncs(request, [obj])
            return redirect("admin:chiloportal_moodle_change", obj.pk)
        return super().response_change(request, obj)


class MoodleBadgeShowFilter(admin.SimpleListFilter):
    """既定は、取り込み候補（まだ取り込んでいない、有効な能力バッジ）だけを出す。"""

    title = "表示"
    parameter_name = "show"

    def lookups(self, request, model_admin):
        return [("wisdom", "能力バッジすべて"), ("all", "すべてのバッジ")]

    def choices(self, changelist):
        yield {
            "selected": self.value() is None,
            "query_string": changelist.get_query_string(remove=[self.parameter_name]),
            "display": "取り込み候補",
        }
        for value, label in self.lookup_choices:
            yield {
                "selected": self.value() == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        if self.value() == "all":
            return queryset
        if self.value() == "wisdom":
            return queryset.filter(is_wisdom=True)
        return models.MoodleBadge.candidates(queryset)


@admin.register(models.MoodleBadge)
class MoodleBadgeAdmin(admin.ModelAdmin):
    """Moodle に問い合わせて分かったバッジ。候補を選んで取り込む。機関管理者は、担当機関に割り当てた Moodle のものだけを見る。"""

    list_display = ["name", "moodle", "status", "course_name", "version", "wisdom_mark", "imported", "updated_at"]
    # Moodle の絞り込みには、その人が見られるバッジの Moodle だけを出す（機関管理者に、ほかの Moodle の名前を見せない）
    list_filter = [MoodleBadgeShowFilter, ("moodle", admin.RelatedOnlyFieldListFilter), "status"]
    list_select_related = ["moodle", "wisdom_badge"]
    search_fields = ["name", "course_name", "version"]
    actions = ["import_badges"]
    list_per_page = 100

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if is_overall_admin(request.user):
            return queryset
        return queryset.filter(moodle__issuers__admins=request.user).distinct()

    def has_module_permission(self, request):
        return is_overall_admin(request.user) or is_issuer_admin(request.user)

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="能力バッジ", ordering="is_wisdom")
    def wisdom_mark(self, obj):
        return check_mark(obj.is_wisdom)

    @admin.display(description="取り込んだバッジ")
    def imported(self, obj):
        if obj.wisdom_badge_id is None:
            return "－"
        url = reverse("admin:chiloportal_wisdombadges_change", args=[obj.wisdom_badge_id])
        return format_html('<a href="{}">{}</a>', url, obj.wisdom_badge)

    @admin.action(description="選んだバッジを取り込む")
    def import_badges(self, request, queryset):
        from .importer import create_job

        rows = list(queryset.select_related("moodle").order_by("moodle", "moodle_badge_id"))
        # 選んだ候補がすべて同じ Moodle のものなら、依頼にその Moodle を記録する（依頼の画面に出す）
        moodles = {row.moodle for row in rows}
        job = create_job(
            models.ImportJob.Kind.CANDIDATE,
            request.user,
            [(row.json_url, None, "") for row in rows],
            moodle=moodles.pop() if len(moodles) == 1 else None,
        )
        url = reverse("admin:chiloportal_importjob_change", args=[job.pk])
        self.message_user(
            request,
            format_html('{} 件のバッジの取り込みを依頼しました。<a href="{}">進み具合と結果</a>', len(rows), url),
            messages.SUCCESS,
        )


class ImportJobAddForm(forms.ModelForm):
    """取り込みの依頼。URL を1つ入れるか、CSV をアップロードする。"""

    url = forms.CharField(
        label="バッジの URL",
        required=False,
        widget=forms.TextInput(attrs={"size": 80}),
        help_text="Moodle のバッジの JSON の URL。例：https://lms.example.org/badges/badge_json.php?id=1",
    )
    portal_category = forms.ModelChoiceField(
        label="カテゴリ",
        queryset=models.PortalCategory.objects.order_by("sort_key", "pk"),
        required=False,
        help_text="URL で取り込むときのカテゴリ。新しく取り込むバッジに設定する（再取り込みでは変えない）。あとで管理画面で設定してもよい。",
    )
    csv_file = forms.FileField(
        label="CSV",
        required=False,
        help_text="1行ごとに「バッジの URL,カテゴリの ID」（カテゴリの ID は省略できる）。UTF-8 で保存する。",
    )

    class Meta:
        model = models.ImportJob
        fields = []

    def clean(self):
        from .importer import MAX_CSV_ROWS, parse_csv

        data = super().clean()
        url = (data.get("url") or "").strip()
        csv_file = data.get("csv_file")
        if bool(url) == bool(csv_file):
            raise forms.ValidationError("バッジの URL か CSV の、どちらか一方を指定してください。")
        if url:
            self.entries = [(url, data.get("portal_category"), "")]
            self.kind, self.note = models.ImportJob.Kind.URL, ""
            return data
        if csv_file.size > 1024 * 1024:
            raise forms.ValidationError("CSV は 1MB までにしてください。")
        try:
            text = csv_file.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise forms.ValidationError("CSV を UTF-8 で保存してください。")
        rows = parse_csv(text)
        if not rows:
            raise forms.ValidationError("CSV に取り込むバッジがありません。")
        if len(rows) > MAX_CSV_ROWS:
            raise forms.ValidationError(f"1回の CSV で取り込めるのは {MAX_CSV_ROWS} 件までです。")
        categories = {str(c.pk): c for c in models.PortalCategory.objects.all()}
        self.entries = []
        for number, row_url, category_id in rows:
            category, error = None, ""
            if category_id:
                category = categories.get(category_id)
                if category is None:
                    error = f"{number} 行目：カテゴリの ID（{category_id}）が見つかりません。"
            self.entries.append((row_url, category, error))
        self.kind, self.note = models.ImportJob.Kind.CSV, csv_file.name[:256]
        return data


class ImportItemInline(admin.TabularInline):
    model = models.ImportItem
    fields = ["url", "portal_category", "result", "message", "badge_link"]
    readonly_fields = fields
    extra = 0
    can_delete = False
    verbose_name_plural = "結果"

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_view_permission(self, request, obj=None):
        return is_overall_admin(request.user) or is_issuer_admin(request.user)

    @admin.display(description="バッジ")
    def badge_link(self, obj):
        if obj.wisdom_badge_id is None:
            return "－"
        url = reverse("admin:chiloportal_wisdombadges_change", args=[obj.wisdom_badge_id])
        return format_html('<a href="{}">{}</a>', url, obj.wisdom_badge)


def result_counts(job):
    """結果ごとの件数（例：新規 2・更新 1・エラー 1）。"""
    counts = (
        job.items.values("result").annotate(count=Count("pk")).order_by()
    )
    labels = dict(models.ImportItem.Result.choices)
    order = {value: index for index, value in enumerate(labels)}
    parts = sorted(counts, key=lambda c: order.get(c["result"], len(order)))
    return "・".join(f"{labels.get(c['result'], c['result'])} {c['count']}" for c in parts) or "－"


@admin.register(models.ImportJob)
class ImportJobAdmin(admin.ModelAdmin):
    """取り込みの依頼と結果。機関管理者は、自分が依頼したものだけを見る。"""

    change_form_template = "admin/chiloportal/importjob/change_form.html"
    form = ImportJobAddForm
    list_display = ["__str__", "kind", "note", "created_by", "status", "summary"]
    list_filter = ["status", "kind"]
    inlines = [ImportItemInline]
    detail_fields = [
        "kind", "status", "moodle", "created_by", "created_at", "started_at", "finished_at", "note", "error", "summary",
    ]

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("created_by")
        if is_overall_admin(request.user):
            return queryset
        return queryset.filter(created_by=request.user)

    def get_fields(self, request, obj=None):
        return self.detail_fields if obj else ["url", "portal_category", "csv_file"]

    def get_readonly_fields(self, request, obj=None):
        return self.detail_fields if obj else []

    def get_inlines(self, request, obj):
        return self.inlines if obj else []

    @admin.display(description="結果")
    def summary(self, obj):
        counts = result_counts(obj)
        if obj.kind != models.ImportJob.Kind.SYNC or obj.status != models.ImportJob.Status.DONE:
            return counts
        # Moodle への問い合わせは、受け取った件数や候補の数（または失敗の理由）も出す
        head = f"失敗：{obj.error}" if obj.error else f"成功：{obj.note}"
        return head if counts == "－" else f"{head}（{counts}）"

    def has_module_permission(self, request):
        return is_overall_admin(request.user) or is_issuer_admin(request.user)

    def has_view_permission(self, request, obj=None):
        if not self.has_module_permission(request):
            return False
        return obj is None or is_overall_admin(request.user) or obj.created_by_id == request.user.pk

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        # 結果は書き換えない（見るだけ）
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        from .importer import create_job

        # 依頼と1件ごとの行は create_job がまとめて作る。管理画面の履歴と、結果の画面に移るために、作った依頼を obj に写す
        job = create_job(form.kind, request.user, form.entries, note=form.note)
        obj.pk = job.pk
        obj.created_at = job.created_at
        obj.kind = job.kind

    def save_related(self, request, form, formsets, change):
        # 結果の行（ImportItem）は create_job で作ったので、ここでは何もしない
        pass

    def response_add(self, request, obj, post_url_continue=None):
        # 依頼したら、進み具合と結果の画面を開く
        return redirect("admin:chiloportal_importjob_change", obj.pk)

    def add_view(self, request, form_url="", extra_context=None):
        # 取り込める Moodle を、画面の上に出す（機関管理者は、担当機関に割り当てた Moodle だけ）
        extra_context = extra_context or {}
        if is_overall_admin(request.user):
            extra_context["moodle_scope"] = "all"
        else:
            extra_context["moodle_scope"] = "assigned"
            extra_context["allowed_moodles"] = (
                models.Moodle.objects.filter(issuers__admins=request.user).distinct().order_by("name", "pk")
            )
        return super().add_view(request, form_url, extra_context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        job = self.get_object(request, object_id)
        extra_context = extra_context or {}
        if job is not None and job.status != models.ImportJob.Status.DONE:
            # 取り込み中は、3秒ごとに画面を読み直して進み具合を出す
            extra_context["auto_refresh"] = True
            if job.status == models.ImportJob.Status.QUEUED and timezone.now() - job.created_at > timedelta(minutes=1):
                self.message_user(
                    request,
                    "取り込みが始まっていません。取り込みのコンテナ（worker）が動いているか、サーバーの管理者に確かめてください。",
                    messages.WARNING,
                )
        return super().change_view(request, object_id, form_url, extra_context)
