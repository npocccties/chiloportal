#
# 保存・削除したときに、ポータルのページの作り直しを予約する（revalidate.py）。
# バッジの保存は models.WisdomBadges.save で扱う（前の担当機関も分かるため）。
#
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from . import revalidate
from .models import (
    Banner,
    Issuer,
    IssuerPage,
    LearningContent,
    PortalCategory,
    Post,
    SitePage,
    TopButton,
    TopPage,
    WisdomBadges,
)


@receiver(post_delete, sender=WisdomBadges)
def wisdom_badge_deleted(sender, instance, **kwargs):
    revalidate.request(instance.issuer_id)


@receiver([post_save, post_delete], sender=Issuer)
@receiver([post_save, post_delete], sender=IssuerPage)
def issuer_changed(sender, instance, **kwargs):
    revalidate.request(instance.id)


@receiver([post_save, post_delete], sender=PortalCategory)
def portal_category_changed(sender, instance, **kwargs):
    # カテゴリの名前とバッジの数は、すべての機関ページに出る
    revalidate.request(*Issuer.objects.values_list("id", flat=True))


@receiver([post_save, post_delete], sender=LearningContent)
def learning_content_changed(sender, instance, **kwargs):
    revalidate.request(instance.issuer_id)


@receiver([post_save, post_delete], sender=Post)
def post_changed(sender, instance, **kwargs):
    # 前の URL（機関や URL の文字列を変えたとき）と今の URL のページ、一覧を作り直す
    loaded_issuer_id, loaded_slug = getattr(instance, "_loaded_path", (None, None))
    paths = {Post.path_of(instance.issuer_id, instance.slug)}
    if loaded_slug:
        paths.add(Post.path_of(loaded_issuer_id, loaded_slug))
    for issuer_id in {loaded_issuer_id, instance.issuer_id} if loaded_slug else {instance.issuer_id}:
        if issuer_id:
            # 機関のお知らせは、機関ページに一覧で出る
            revalidate.request(issuer_id)
        else:
            paths.add("/posts")
    revalidate.request_paths(*paths)
    instance._loaded_path = (instance.issuer_id, instance.slug)


@receiver([post_save, post_delete], sender=SitePage)
def site_page_changed(sender, instance, **kwargs):
    # 固定ページと外部リンクは、すべてのページのメニュー・フッターに出る。
    # すべてのページは今ある固定ページから数えるので、URL を変えた・消した固定ページの前の URL は別に指定する
    revalidate.request_all()
    loaded_slug = getattr(instance, "_loaded_slug", None)
    if loaded_slug and (kwargs.get("signal") is post_delete or loaded_slug != instance.slug):
        revalidate.request_paths(f"/{loaded_slug}")
    instance._loaded_slug = instance.slug


@receiver(post_delete, sender=Issuer)
@receiver(post_delete, sender=IssuerPage)
@receiver(post_delete, sender=Banner)
def files_deleted(sender, instance, **kwargs):
    instance.delete_files_later()


@receiver([post_save, post_delete], sender=TopPage)
@receiver([post_save, post_delete], sender=TopButton)
@receiver([post_save, post_delete], sender=Banner)
def top_changed(sender, instance, **kwargs):
    revalidate.request_paths("/")
