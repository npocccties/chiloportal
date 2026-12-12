from collections import defaultdict
from datetime import datetime, timedelta
from typing import NamedTuple

from django.utils import timezone

from .enums import *
from .utils import *


def to_portal_categories(queryset):
    return [to_portal_category(pc) for pc in queryset]


def to_portal_category(pc):
    return {
        "portal_category_id": pc.id,
        "name": pc.name,
        "description": pc.description,
        "image_url_path": pc.image_url_path,
        "badges_count": pc.wisdom_badges_portal_category__count,
        "featured": pc.is_featured,
    }


def to_consumers(queryset):
    return [to_consumer(consumer) for consumer in queryset]


def to_consumer(consumer):
    return {
        "consumer_id": consumer.id,
        "name": consumer.name,
        "url": consumer.url,
        "email": consumer.email,
    }

def to_issuers(queryset):
    return [to_issuer(issuer) for issuer in queryset]

def to_issuer(issuer):
    return {
        "issuer_id": issuer.id,
        "name": issuer.name,
        "url": issuer.url,
        "email": issuer.email,
        # ポータルで設定する機関ページの画像（なければ null）と学習コンテンツ
        "logo": file_url(issuer.logo),
        "background_image": file_url(issuer.background_image),
        "learning_contents": [
            {"name": content.name, "url": content.url, "description": content.description}
            for content in issuer.learning_contents.all()
        ],
    }


def file_url(field):
    """アップロードした画像の URL（/media/...）。なければ None。"""
    return field.url if field else None


def to_post_summary(post):
    return {
        "issuer_id": post.issuer_id,
        "title": post.title,
        "slug": post.slug,
        "published_on": post.published_on.isoformat(),
    }


def to_post(post):
    return {**to_post_summary(post), "body": post.body}


def to_menu_item(page):
    """固定ページは slug、外部リンクは url を返す（もう片方は None）。"""
    if page.kind == page.Kind.PAGE:
        return {"title": page.title, "slug": page.slug, "url": None}
    return {"title": page.title, "slug": None, "url": page.url}


def to_site(menu, top, dashboard_sections, discover_links=(), settings=None):
    """すべてのページに共通の情報（メニュー・フッター）と、トップページ・ダッシュボード・研修コースを探すの掲載情報。"""
    return {
        "menu": [to_menu_item(page) for page in menu],
        # 研修コースを探すのサイドメニューに出すリンク（先頭・最後）と、教員育成指標を出すか
        "discover_links": [{**to_menu_item(page), "position": page.nav_position} for page in discover_links],
        "show_frameworks": settings.show_frameworks if settings is not None else True,
        "top": {
            "buttons": [{"label": button.label, "url": button.url} for button in top.buttons.all()] if top else [],
            "body": top.body if top else "",
            "banners": [
                {"image": file_url(banner.image), "alt": banner.alt, "url": banner.url} for banner in top.banners.all()
            ]
            if top
            else [],
        },
        "dashboard": [{"heading": section.heading, "body": section.body} for section in dashboard_sections],
    }

def to_criteria(criteria):
    return {
        "criteria_id": criteria.id,
        "type": criteria.type,
        "name": criteria.name,
    }


class NewMark(NamedTuple):
    """「NEW」の付け方。since より後に公開したバッジに、color の色で付ける。"""

    since: datetime
    color: str


def new_badge_mark():
    from .models import PortalSettings

    settings = PortalSettings.load()
    return NewMark(timezone.now() - timedelta(days=settings.new_badge_days), settings.new_color)


def to_pager_wisdom_badges(page, output_portal_category=False):
    new_mark = new_badge_mark()
    badge_array = []
    for wisdom_badge in page.object_list:
        badge_array.append(to_wisdom_badge(wisdom_badge, output_portal_category, new_mark=new_mark))
    return {
        "badges": badge_array,
        "total_count": page.paginator.object_list.count(),
        "start": page.start_index(),
        "end": page.end_index(),
    }


def to_pager_wisdom_badges_all(queryset, output_portal_category=False):
    new_mark = new_badge_mark()
    badge_array = [to_wisdom_badge(badge, output_portal_category, new_mark=new_mark) for badge in queryset]
    return {
        "badges": badge_array,
        "total_count": len(badge_array),
        "start": 1,
        "end": len(badge_array),
    }


def to_pager_wisdom_badges_empty():
    return {
        "badges": [],
        "total_count": 0,
        "start": 0,
        "end": 0,
    }


def to_wisdom_badges(queryset, output_portal_category=False, output_alignments=False):
    new_mark = new_badge_mark()
    return [
        to_wisdom_badge(wisdom_badge, output_portal_category, output_alignments, new_mark=new_mark)
        for wisdom_badge in queryset
    ]


def to_wisdom_badge(
    wisdom_badge, output_portal_category=False, output_alignments=False, new_mark=None
):
    if new_mark is None:
        new_mark = new_badge_mark()
    knowledge_badges = wisdom_badge.knowledge_badges_wisdom_badges
    knowledge_badges_id_list = sorted(
        [knowledge_badge.id for knowledge_badge in knowledge_badges.all()]
    )
    issuer = wisdom_badge.issuer
    portal_category = wisdom_badge.portal_category
    result = {
        "badges_id": wisdom_badge.id,
        "type": BadgeType.WISDOM.name.lower(),
        "name": wisdom_badge.name,
        "description": wisdom_badge.description,
        "image": wisdom_badge.image_id,
        "image_author": wisdom_badge.image_author,
        "tags": wisdom_badge.tags,
        "issuer_name": issuer.name if issuer else None,
        "issuer_url": issuer.url if issuer else None,
        "issuer_email": issuer.email if issuer else None,
        "issuer_logo": file_url(issuer.logo) if issuer else None,
        "digital_badge_class_id": wisdom_badge.badge_class_id,
        "status": wisdom_badge.status,
        # ポータルで設定する表示用の画像（なければ null。そのときは image を使う）
        "display_image": wisdom_badge.display_image.url if wisdom_badge.display_image else None,
        # 公開した日から決まった日数のあいだ true（公開日の分からない既存のバッジと、NEW を外したバッジは false）
        "is_new": bool(
            wisdom_badge.published_at
            and not wisdom_badge.new_dismissed
            and wisdom_badge.published_at >= new_mark.since
        ),
        # NEW の色（管理画面の「6-3 NEW 表示期間・並び順の初期値の設定」で選ぶ。ラベルと同じ色の名前）
        "new_color": new_mark.color,
        "labels": [{"name": label.name, "color": label.color} for label in wisdom_badge.labels.all()],
        "detail": {
            "knowledge_badges_list": knowledge_badges_id_list,
        },
    }
    if output_portal_category and portal_category:
        result["portal_category_id"] = portal_category.id
        result["portal_category_name"] = portal_category.name
        result["portal_category_description"] = portal_category.description
        result["portal_category_image_url_path"] = portal_category.image_url_path
    if output_alignments:
        result["alignments_targetname"] = wisdom_badge.alignments_targetname
        result["alignments_targeturl"] = wisdom_badge.alignments_targeturl
    return result


def to_knowledge_badges(queryset):
    return [to_knowledge_badge(knowledge_badge) for knowledge_badge in queryset]


def to_knowledge_badge(knowledge_badge):
    criterias = knowledge_badge.criteria_knowledge_badges
    issuer = knowledge_badge.issuer
    return {
        "badges_id": knowledge_badge.id,
        "type": BadgeType.KNOWLEDGE.name.lower(),
        "name": knowledge_badge.name,
        "description": knowledge_badge.description,
        "image": knowledge_badge.image_id,
        "image_author": knowledge_badge.image_author,
        "tags": knowledge_badge.tags,
        "issuer_name": issuer.name if issuer else None,
        "issuer_url": issuer.url if issuer else None,
        "issuer_email": issuer.email if issuer else None,
        "issuer_logo": file_url(issuer.logo) if issuer else None,
        "digital_badge_class_id": knowledge_badge.badge_class_id,
        "detail": [to_criteria(criteria) for criteria in criterias.all()],
    }


def to_frameworks(query_set):
    return [to_framework(framework) for framework in query_set]


def to_framework(framework):
    return {
        "framework_id": framework.id,
        "name": framework.name,
        "description": framework.description,
        "url": framework.url,
        "supplementary": framework.supplementary,
    }


def to_stages(query_set):
    return [to_stage(stage) for stage in query_set]


def to_stage(stage):
    return {
        "stage_id": stage.id,
        "name": stage.name,
        "sub_name": stage.sub_name,
        "description": stage.description,
    }


delimiter = "____$$$____"


def make_field2_key(field):
    return f"{field.field1_name}{delimiter}{field.field2_name}"


def make_field3_key(field):
    return f"{make_field2_key(field)}{delimiter}{field.field3_name}"


def split_field2_key(key):
    return key.split(delimiter)


def get_fields_detail_keys(categorised_badge_set):
    field1keys = dict()
    field2keys = dict()
    field_dict = defaultdict(list)
    wisdom_dict = defaultdict(list)
    for cb in categorised_badge_set:
        field = cb.goal.field
        if field.field1_name not in field1keys.values():
            field1keys[field.sort_key] = field.field1_name
        field2_key = make_field2_key(field)
        if field2_key not in field2keys.values():
            field2keys[field.sort_key] = field2_key
        field_result = list(
            filter(
                lambda f: True if f.id == field.id else False, field_dict[field2_key]
            )
        )
        if len(field_result) == 0:
            field_dict[field2_key].append(field)
        field3_key = make_field3_key(field)
        if cb.wisdom_badges.id not in wisdom_dict[field3_key]:
            wisdom_dict[field3_key].append(cb.wisdom_badges.id)
    return field1keys, field2keys, field_dict, wisdom_dict


def to_fields_detail(categorised_badge_set):
    field1keys, field2keys, field_dict, wisdom_dict = get_fields_detail_keys(
        categorised_badge_set
    )
    field1_list = []
    for field1key, field1value in sorted(field1keys.items()):
        field1_list.append(
            _to_field_detail(field_dict, field1value, field2keys, wisdom_dict)
        )
    return {"field1": field1_list}


def _to_field_detail(field_dict, field1value, field2keys, wisdom_dict):
    field2_array = []
    for field2key, field2value in sorted(field2keys.items()):
        if not field2value.startswith(field1value):
            continue
        fields = sorted(field_dict[field2value], key=lambda f: f.sort_key)
        field3_array = []
        for field in fields:
            field3_key = make_field3_key(field)
            wisdom_badge_id_array = sorted(wisdom_dict[field3_key])
            field3_array.append(
                {
                    "field_id": field.id,
                    "field3_name": field.field3_name,
                    "wisdom_badges": wisdom_badge_id_array,
                }
            )
        field2_array.append(
            {"field2_name": split_field2_key(field2value)[1], "field3": field3_array}
        )
    return {"field1_name": field1value, "field2": field2_array}

def to_consumer_goal_list(goal_set):
    return [to_consumer_goal(goal) for goal in goal_set]

def to_consumer_goal(goal):
    return {
        "consumer_id": goal['framework__consumer__id'],
        "consumer_name": goal['framework__consumer__name'],
        "framework_id": goal['framework__id'],
        "framework_name": goal['framework__name'],
        "stage_id": goal['stage__id'],
        "stage_name": goal['stage__name'],
        "field1_name": goal['field__field1_name'],
    }

def to_consumer_badges_list(wisdom_badge_set):
    return [to_consumer_badges(wisdom_badge) for wisdom_badge in wisdom_badge_set]

def to_consumer_badges(wisdom_badge):
    return {
        "consumer_id": wisdom_badge['categorised_badges_wisdom_badges__goal__framework__consumer__id'],
        "consumer_name": wisdom_badge['categorised_badges_wisdom_badges__goal__framework__consumer__name'],
        "framework_id": wisdom_badge['categorised_badges_wisdom_badges__goal__framework__id'],
        "framework_name": wisdom_badge['categorised_badges_wisdom_badges__goal__framework__name'],
        "stage_id": wisdom_badge['categorised_badges_wisdom_badges__goal__stage__id'],
        "stage_name": wisdom_badge['categorised_badges_wisdom_badges__goal__stage__name'],
        "field1_name": wisdom_badge['categorised_badges_wisdom_badges__goal__field__field1_name'],
        "digital_badge_class_id": wisdom_badge['badge_class_id'],
        "wisdom_badges_id": wisdom_badge['id'],
        "wisdom_badges_name": wisdom_badge['name'],
        "wisdom_badges_description": wisdom_badge['description'],
        "knowledge_badges_count": wisdom_badge['knowledge_badges_count'],
    }
