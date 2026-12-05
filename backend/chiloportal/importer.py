#
# バッジの取り込み（Moodle のバッジの JSON から、バッジ・スタンプ・クライテリアを登録する）
#
# 管理画面の取り込み（URL・CSV・取り込み直し）は ImportJob に依頼を入れ、取り込みのコンテナ（import_worker）が
# process_job で順に処理する。コマンドの import_badge も同じ BadgeImporter を使う。
#
# 取り込み直しで更新するのは Moodle から来る項目だけ。表示用画像・カテゴリ・ラベル・公開状態など、ポータルで
# 設定した項目は上書きしない（update_wisdom_badge）。
#
import csv
import logging
import os
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

import requests
from django.db import transaction
from django.utils import timezone

from .enums import *
from .exceptions import *
from .models import *
from .utils import *

logger = logging.getLogger(__name__)


# Moodle への通信の上限（つなぐまでの秒数、応答を待つ秒数）と、受け取る大きさ・リダイレクトの回数の上限
REQUEST_TIMEOUT = (10, 30)
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 3
DEFAULT_PORTS = {"http": 80, "https": 443}


# Moodle のバッジの JSON の場所。Moodle 5.2 から json/badge.php になり、badge_json.php は（action を付けないと）
# 発行者の JSON に転送される。CHiLO のバッジの関連づけ（スタンプへのリンク）には badge_json.php の URL が多い
OLD_BADGE_JSON_PATH = "/badges/badge_json.php"
NEW_BADGE_JSON_PATH = "/badges/json/badge.php"


def moodle_badge_key(url):
    """Moodle のバッジの JSON の URL から、(ホスト, Moodle の場所, バッジの番号) を返す。バッジの JSON の URL でなければ None。

    Moodle 4.5 までの badge_json.php?id=1 と、5.2 からの json/badge.php?id=1&obversion=v2p0 を同じバッジとみなす。
    """
    if not isinstance(url, str):
        return None
    parsed = urlparse(url)
    for path in (OLD_BADGE_JSON_PATH, NEW_BADGE_JSON_PATH):
        if parsed.path.endswith(path):
            base = parsed.path[: -len(path)]
            break
    else:
        return None
    ids = parse_qs(parsed.query).get("id", [])
    host = normalize_host(url)
    if len(ids) != 1 or not ids[0].isdigit() or not host:
        return None
    return (host, base.rstrip("/"), int(ids[0]))


def new_badge_json_url(url):
    """badge_json.php の URL を、Moodle 5.2 からの json/badge.php の URL にする。"""
    parsed = urlparse(url)
    base = parsed.path[: -len(OLD_BADGE_JSON_PATH)]
    query = urlencode({"id": parse_qs(parsed.query)["id"][0]})
    return urlunparse(parsed._replace(path=base + NEW_BADGE_JSON_PATH, query=query))


def get_alignments(json):
    """関連づけ。Moodle 4.5 までは alignments、5.2 からは alignment（Open Badges の名前）。なければ None。"""
    alignments = json.get("alignments")
    if alignments is None:
        alignments = json.get("alignment")
    return alignments if isinstance(alignments, list) and alignments else None


def find_badge(model, badge_class_id):
    """バッジクラスの ID で登録済みのバッジを探す。ID の形（badge_json.php・json/badge.php）が違っても同じバッジとみなす。"""
    found = model.objects.filter(badge_class_id=badge_class_id).first()
    if found is not None:
        return found
    key = moodle_badge_key(badge_class_id)
    if key is None:
        return None
    for candidate in model.objects.filter(badge_class_id__contains=f"id={key[2]}").order_by("pk"):
        if moodle_badge_key(candidate.badge_class_id) == key:
            return candidate
    return None


def normalize_host(url):
    """URL のホストとポートを、比べられる形（小文字・末尾のドットなし・IDN は punycode・ポート付き）にする。"""
    try:
        parsed = urlparse(url or "")
        host = parsed.hostname
        port = parsed.port or DEFAULT_PORTS.get(parsed.scheme)
    except ValueError:
        return ""
    if not host or port is None:
        return ""
    try:
        host = host.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""
    return f"{host}:{port}"


class BadgeImporter:
    """Moodle のバッジを1つ取り込む。

    source_host を決めると、バッジの JSON・スタンプ・画像・リダイレクト先のどれも、そのホスト（取り込み元の Moodle）
    からしか取ってこない（ほかのホストや内側のサーバーに接続させないため）。
    """

    wisdom_badge_id = 0
    judge_badge = os.getenv("JUDGE_BADGE", JudgeBadge.ALIGNMENTS.name.lower())

    def __init__(self, *args, source_host=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.messages = []
        self.source_host = source_host

    def report(self, message):
        """取り込みの記録に残すメッセージ（コマンドでは画面にも出す）。"""
        self.messages.append(message)

    def find_portal_category(self, portal_category_id):
        queryset = PortalCategory.objects.filter(id=portal_category_id)
        if queryset.exists() == False:
            return None
        return queryset.first()

    def do_import(self, json, portal_category_id):
        portal_category = self.find_portal_category(portal_category_id)
        if portal_category == None:
            raise AppException(
                f"ポータル独自カテゴリに存在しないIDが指定されましたので処理継続できません。pcid: {portal_category_id}"
            )
        alignments = get_alignments(json)
        version = json.get("version")
        badge_class = self.judge_wisdom_badge(alignments, version)
        if badge_class == BadgeType.NONE:
            raise AppException("バッジ種別が判断できないので処理を中断します。")
        elif badge_class == BadgeType.KNOWLEDGE:
            raise AppException("スタンプのため処理継続できません。バッジを指定してください。")
        elif badge_class == BadgeType.WISDOM:
            with transaction.atomic():
                self.update_wisdom_badge(json, portal_category)

    def judge_wisdom_badge(self, alignments, version):
        badge_class = BadgeType.NONE
        if self.judge_badge.lower() == JudgeBadge.ALIGNMENTS.name.lower():
            if alignments == None:
                badge_class = BadgeType.KNOWLEDGE
            else:
                badge_class = BadgeType.WISDOM
        elif self.judge_badge.lower() == JudgeBadge.VERSION.name.lower():
            if version:
                if version.endswith(BadgeType.KNOWLEDGE.name.lower()):
                    badge_class = BadgeType.KNOWLEDGE
                elif version.endswith(BadgeType.WISDOM.name.lower()):
                    badge_class = BadgeType.WISDOM
            else:
                badge_class = BadgeType.NONE
        return badge_class

    def request_get_json(self, url):
        try:
            response = self.request_get(url)
        except AppException as e:
            raise AppException("JSONが取得できませんでした。", e.detail)
        try:
            json = response.json()
        except ValueError:
            # 取り込みの結果に、どんな応答だったかを残す（ログインの画面に回された、など）
            content_type = response.headers.get("Content-Type", "")
            raise AppException("JSONが取得できませんでした。", f"HTTP {response.status_code}、{content_type}")
        if not isinstance(json, dict):
            raise AppException("JSONが取得できませんでした。", "バッジの JSON ではありません")
        error = json.get("error")
        if error != None:
            raise AppException(f"APIのレスポンスにエラーが含まれるため処理を中断します。エラー内容: {error}")
        return json

    def request_badge_json(self, url):
        """バッジの JSON を取ってくる。Moodle 5.2 からの badge_json.php が発行者の JSON を返したら、json/badge.php から取り直す。"""
        json = self.request_get_json(url)
        if json.get("type") == "Issuer" and urlparse(url).path.endswith(OLD_BADGE_JSON_PATH) and moodle_badge_key(url):
            json = self.request_get_json(new_badge_json_url(url))
        return json

    def request_get(self, url):
        logger.debug("--- request ---")
        logger.debug("url: " + url)
        # リダイレクトは自分でたどり、行き先のホストも毎回確かめる
        for _ in range(MAX_REDIRECTS + 1):
            self.check_source_host(url)
            response = self.request_get_once(url)
            if not response.is_redirect:
                return response
            url = urljoin(url, response.headers.get("Location", ""))
        raise AppException("APIへのリクエストでエラーが発生しました。", "リダイレクトが多すぎます")

    def check_source_host(self, url):
        if self.source_host is not None and normalize_host(url) != self.source_host:
            raise AppException(
                "APIへのリクエストでエラーが発生しました。", f"取り込み元の Moodle と違うホストには接続しません：{url}"
            )

    def request_get_once(self, url):
        try:
            response = requests.get(url, allow_redirects=False, timeout=REQUEST_TIMEOUT)
        except requests.exceptions.SSLError as e:
            # 証明書の確かめは外さない（なりすましたサーバーから取り込まないため）
            logger.error(str(e))
            raise AppException(
                "APIへのリクエストでエラーが発生しました。",
                "SSL の証明書を確かめられませんでした。期限切れや名前の違いなど、相手のサーバーの証明書を確かめてください",
            )
        except requests.exceptions.RequestException as e:
            logger.error(str(e))
            raise AppException("APIへのリクエストでエラーが発生しました。", f"接続できませんでした：{e.__class__.__name__}")
        length = response.headers.get("Content-Length")
        if (length and length.isdigit() and int(length) > MAX_RESPONSE_BYTES) or len(response.content) > MAX_RESPONSE_BYTES:
            raise AppException("APIへのリクエストでエラーが発生しました。", "応答が大きすぎます")
        return response

    def get_badge_data(self, json):
        id = json.get("id")
        name = json.get("name")
        description = json.get("description")
        # Moodle 5.2 からは、クライテリアの文がなければ criteria が URL の文字列、画像の説明がなければ image が URL の文字列になる
        criteria = json.get("criteria")
        criteria_narrative = criteria.get("narrative") if isinstance(criteria, dict) else None
        image = json.get("image")
        image_id = image.get("id") if isinstance(image, dict) else image
        image_author = image.get("author") if isinstance(image, dict) else None
        version = json.get("@context")
        issuer = json.get("issuer")
        if isinstance(issuer, str):
            # 発行者が JSON の URL だけのときは、その JSON を取ってくる（取り込み元の Moodle からだけ）
            issuer = self.request_get_json(issuer)
        issuer = issuer if isinstance(issuer, dict) else {}
        issuer_name = issuer.get("name")
        issuer_url = issuer.get("url")
        issuer_email = issuer.get("email")
        return (
            id,
            name,
            description,
            criteria_narrative,
            image_id,
            image_author,
            version,
            issuer_name,
            issuer_url,
            issuer_email,
        )

    def download_file(self, image_id, image_dir="/workspace/output/images/"):
        try:
            response = self.request_get(image_id)
            content_type = response.headers.get("Content-Type")
        except Exception as e:
            logger.error(str(e))
            raise AppException("image.idのURLの画像取得時にエラーが発生しました。")
        array = content_type.split("/")
        if len(array) != 2 or array[0].lower() != "image":
            logger.error(f"処理対象外のContent-Type: {content_type}")
            raise AppException("image.idのURLのContent-Typeがimageではありません。")
        ext = array[1]
        urlparsed = urlparse(image_id)
        netloc = urlparsed.netloc
        urlpath = urlparsed.path
        fname = netloc.replace(":", ".").replace("/", ".")
        fname += urlpath.replace("/", ".")
        filename = f"{fname}.{ext}"
        path = os.path.join(image_dir, filename)
        if os.path.exists(image_dir) == False:
            os.makedirs(image_dir)
        with open(path, "wb") as f:
            f.write(response.content)
            return path

    def update_wisdom_badge(self, json, portal_category):
        (
            id,
            name,
            description,
            criteria_narrative,
            image_id,
            image_author,
            version,
            issuer_name,
            issuer_url,
            issuer_email,
        ) = self.get_badge_data(json)
        alignments = get_alignments(json) or []
        target_name = None
        target_url = None
        for alignment in alignments:
            url = alignment.get("targetUrl") or ""
            if "/course/view.php" in url:
                target_url = url
                target_name = alignment.get("targetName") or ""
                break
        if target_url is None:
            # コース名とコースの URL は、ポータルの詳細ページに出すので必須（なければ DB に保存できない）
            raise AppException(
                "コースへの関連づけがないため取り込めません。"
                "Moodle でバッジの「関連づけ」に、コースの URL（/course/view.php?id=…）を入れてください。"
            )
        image_path = self.download_file(image_id)
        image_fname = os.path.basename(image_path)
        # 対応表と同じく、空のときは "" にそろえる（NULL のままだと対応表と照合できない）
        issuer_name, issuer_url = issuer_name or "", issuer_url or ""
        mapping = self.find_issuer_mapping(issuer_name, issuer_url)
        wisdom_badge = find_badge(WisdomBadges, id)
        if wisdom_badge is not None:
            logger.debug("--- update ---")
            # Moodle を 5.2 以降に上げると ID の形が変わるので、今の形にそろえる
            wisdom_badge.badge_class_id = id
            # 洗い替えが可能なスタンプとコースはDELETE/INSERTとする
            knowledge_badge_set = KnowledgeBadges.objects.filter(
                wisdom_badges=wisdom_badge
            )
            if knowledge_badge_set.exists():
                for knowledge_badge in knowledge_badge_set:
                    criteria_set = Criteria.objects.filter(
                        knowledge_badges=knowledge_badge
                    )
                    if criteria_set.exists():
                        criteria_set.all().delete()
            knowledge_badge_set.all().delete()
            wisdom_badge.name = name
            wisdom_badge.description = description
            wisdom_badge.image_id = image_fname
            wisdom_badge.image_author = image_author
            wisdom_badge.version = version
            wisdom_badge.issuer_name = issuer_name
            wisdom_badge.issuer_url = issuer_url
            wisdom_badge.alignments_targetname = target_name
            wisdom_badge.alignments_targeturl = target_url
            # 担当機関は組み合わせの対応から決める。対応づけていない組み合わせなら、今の担当機関と公開状態のまま
            if mapping.issuer_id is not None and mapping.issuer_id != wisdom_badge.issuer_id:
                wisdom_badge.issuer_id = mapping.issuer_id
                # 担当機関が変わったら、新しい担当機関が公開するまで非表示にする
                if wisdom_badge.status == WisdomBadges.Status.PUBLISHED:
                    wisdom_badge.status = WisdomBadges.Status.HIDDEN
            # カテゴリはポータル（管理画面）で設定したものを残す。まだなければ指定のカテゴリにする
            if wisdom_badge.portal_category_id is None:
                wisdom_badge.portal_category = portal_category
            wisdom_badge.save()
            self.wisdom_badge_id = wisdom_badge.id
        else:
            logger.debug("--- insert ---")
            wisdom_badge = WisdomBadges.objects.create(
                badge_class_id=id,
                name=name,
                description=description,
                image_id=image_fname,
                image_author=image_author,
                version=version,
                issuer_id=mapping.issuer_id,
                issuer_name=issuer_name,
                issuer_url=issuer_url,
                alignments_targeturl=target_url,
                alignments_targetname=target_name,
                portal_category=portal_category,
                # 取り込んだバッジは、担当機関の管理者が公開するまでポータルに出さない
                status=WisdomBadges.Status.HIDDEN,
            )
            self.wisdom_badge_id = wisdom_badge.id
        self.create_knowledge_badges(alignments, wisdom_badge)
        logger.info("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        msg = f"wisdom_badge.id: {self.wisdom_badge_id}"
        logger.info(msg)
        self.report(msg)
        if mapping.issuer_id is None:
            msg = (
                "issuer.name と issuer.url の組み合わせが、まだバッジ発行機関に対応づけられていません。"
                f"管理画面で対応づけてください。issuer.name: {issuer_name} issuer.url: {issuer_url}"
            )
            logger.warning(msg)
            self.report(msg)
        logger.info("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")

    def find_issuer_mapping(self, issuer_name, issuer_url):
        """issuer.name と issuer.url の組み合わせの対応を返す。初めての組み合わせは、対応づけていない状態で登録する。

        バッジ発行機関（Issuer）のデータは書き換えない（名前・URL・ロゴはポータルで管理する）。
        """
        mapping, created = IssuerMapping.objects.get_or_create(
            issuer_name=issuer_name or "", issuer_url=issuer_url or ""
        )
        if created:
            logger.info(f"New issuer mapping: issuer.name: {issuer_name} issuer.url: {issuer_url}")
        return mapping

    def create_knowledge_badges(self, alignments, wisdom_badge):
        for alignment in alignments:
            target_url = alignment.get("targetUrl", "")
            if moodle_badge_key(target_url) is not None:
                knowledge_json = self.request_badge_json(target_url)
                image = knowledge_json.get("image")
                image_id = image.get("id") if isinstance(image, dict) else image
                image_path = self.download_file(image_id)
                knowledge_badge, criteria_list = self.create_knowledge_badge(
                    knowledge_json, wisdom_badge, image_path
                )
                criteria_sort_key = 1
                self.create_criterias(knowledge_badge, criteria_list, criteria_sort_key)

    def create_criterias(self, knowledge_badge, criteria_list, criteria_sort_key):
        for criteria in criteria_list:
            if len(criteria) < 2:
                continue
            self.create_criteria(
                criteria[0], criteria[1], knowledge_badge, criteria_sort_key
            )
            criteria_sort_key += 1

    def create_knowledge_badge(self, json, wisdom_badge, image_path):
        (
            id,
            name,
            description,
            criteria_narrative,
            image_id,
            image_author,
            version,
            issuer_name,
            issuer_url,
            issuer_email,
        ) = self.get_badge_data(json)
        issuer_name, issuer_url = issuer_name or "", issuer_url or ""
        mapping = self.find_issuer_mapping(issuer_name, issuer_url)
        knowledge_badge = KnowledgeBadges.objects.create(
            badge_class_id=id,
            name=name,
            description=description,
            criteria_narrative=criteria_narrative,
            image_id=os.path.basename(image_path),
            image_author=image_author,
            version=version,
            issuer_id=mapping.issuer_id,
            issuer_name=issuer_name,
            issuer_url=issuer_url,
            wisdom_badges=wisdom_badge,
        )
        logger.debug(f"knowledge_badge.id: {knowledge_badge.id}")
        criteria_list = self.parse_narrative(criteria_narrative)
        return knowledge_badge, criteria_list

    def parse_narrative(self, criteria_narrative):
        criteria_list = []
        delimiter = " - "
        if criteria_narrative != None:
            nlist = criteria_narrative.replace('"', "").split("\n")
            for n in nlist:
                index = n.find(delimiter)
                if index == -1:
                    continue
                criteria_type = n[:index]
                criteria_name = n[index + len(delimiter) :]
                if not criteria_type or not criteria_name:
                    continue
                criteria_list.append([criteria_type, criteria_name])
        return criteria_list

    def create_criteria(self, type, name, knowledge_badge, sort_key):
        criteria = Criteria.objects.create(
            type=type, name=name, knowledge_badges=knowledge_badge, sort_key=sort_key
        )
        logger.debug(f"criteria.id: {criteria.id}")


# ---------------------------------------------------------------------------
# 管理画面からの取り込み（依頼・確認・処理）
# ---------------------------------------------------------------------------

# 1回の CSV で依頼できるバッジの数
MAX_CSV_ROWS = 1000


@dataclass
class Outcome:
    result: str
    badge: "WisdomBadges | None" = None
    message: str = ""


def snapshot(badge):
    """Moodle から来る項目の今の値（取り込みの前後で比べて「変更なし」を判定する）。"""
    knowledge = []
    for kb in badge.knowledge_badges_wisdom_badges.all().order_by("badge_class_id"):
        criteria = list(kb.criteria_knowledge_badges.order_by("sort_key").values_list("type", "name", "sort_key"))
        knowledge.append(
            (
                kb.badge_class_id, kb.name, kb.description, kb.criteria_narrative, kb.image_id,
                kb.image_author, kb.version, kb.issuer_name, kb.issuer_url, kb.issuer_id, criteria,
            )
        )
    return (
        badge.name, badge.description, badge.image_id, badge.image_author, badge.version,
        badge.issuer_id, badge.issuer_name, badge.issuer_url, badge.alignments_targetname,
        badge.alignments_targeturl, badge.status, badge.portal_category_id, knowledge,
    )


def import_url(url, portal_category=None, user=None):
    """バッジの JSON の URL から、バッジを1つ取り込む。取り込めないときは AppException。

    user が機関管理者なら、担当機関のバッジ（と、まだ登録されていないバッジ）しか更新しない。
    """
    source_host = normalize_host(url)
    if not source_host:
        raise AppException("http:// または https:// から始まる URL ではありません。")
    importer = BadgeImporter(source_host=source_host)
    json = importer.request_badge_json(url)
    badge_class_id = json.get("id")
    # バッジの ID（badge_class_id）は、取り込み元の Moodle のものに限る（ほかの Moodle のバッジを名乗らせない）
    if not isinstance(badge_class_id, str) or normalize_host(badge_class_id) != source_host:
        raise AppException("取り込めません。", "バッジの ID が、取り込み元の Moodle のものではありません")
    badge_class = importer.judge_wisdom_badge(get_alignments(json), json.get("version"))
    if badge_class == BadgeType.NONE:
        raise AppException("バッジ種別が判断できません。")
    if badge_class == BadgeType.KNOWLEDGE:
        raise AppException("スタンプのため取り込めません。バッジの URL を指定してください。")
    existing = find_badge(WisdomBadges, badge_class_id)
    if existing is not None and user is not None and not user.is_superuser:
        if not existing.issuer_id or not existing.issuer.admins.filter(pk=user.pk).exists():
            raise AppException("担当機関のバッジではないので、取り込み直せません。")
    if existing is not None and existing.import_excluded:
        return Outcome(ImportItem.Result.EXCLUDED, existing)
    before = snapshot(existing) if existing is not None else None
    with transaction.atomic():
        importer.update_wisdom_badge(json, portal_category)
    badge = WisdomBadges.objects.get(pk=importer.wisdom_badge_id)
    # 取り込みの記録には、バッジの ID 以外のメッセージ（対応づけていない組み合わせなど）を残す
    message = "\n".join(m for m in importer.messages if not m.startswith("wisdom_badge.id"))
    if existing is None:
        result = ImportItem.Result.CREATED
    elif snapshot(badge) == before:
        result = ImportItem.Result.UNCHANGED
    else:
        result = ImportItem.Result.UPDATED
    return Outcome(result, badge, message)


def allowed_hosts(user):
    """その人が取り込める Moodle のホスト（normalize_host の形）。全体管理者は制限なし（None）。"""
    if user.is_superuser:
        return None
    moodles = Moodle.objects.filter(issuers__admins=user).distinct()
    return {moodle.host for moodle in moodles if moodle.host}


def check_url(url, hosts):
    """取り込める URL か確かめる。取り込めなければ理由を返す（取り込めるなら空）。"""
    parsed = urlparse(url)
    host = normalize_host(url)
    if parsed.scheme not in ("http", "https") or not host:
        return "http:// または https:// から始まる URL ではありません。"
    if hosts is not None and host not in hosts:
        return "担当機関に割り当てられた Moodle のバッジではありません。"
    return ""


def parse_csv(text):
    """CSV（1行ごとに「URL,カテゴリID」。カテゴリは省略できる）を読む。(行番号, URL, カテゴリID) のリスト。"""
    rows = []
    for number, fields in enumerate(csv.reader(text.splitlines()), start=1):
        fields = [field.strip() for field in fields]
        if not fields or not fields[0] or fields[0].startswith("#"):
            continue
        rows.append((number, fields[0], fields[1] if len(fields) > 1 else ""))
    return rows


def create_job(kind, user, entries, note="", moodle=None):
    """取り込みの依頼を作る。entries は (URL, カテゴリ, 先に分かったエラー) のリスト。

    機関管理者は、担当機関に割り当てた Moodle のバッジだけを取り込める（取り込み直しも同じ）。
    """
    hosts = allowed_hosts(user)
    with transaction.atomic():
        job = ImportJob.objects.create(kind=kind, created_by=user, note=note, moodle=moodle)
        items = []
        for url, portal_category, error in entries:
            error = error or check_url(url, hosts)
            items.append(
                ImportItem(
                    job=job,
                    url=url,
                    portal_category=portal_category,
                    result=ImportItem.Result.ERROR if error else ImportItem.Result.PENDING,
                    message=error,
                    processed_at=timezone.now() if error else None,
                )
            )
        ImportItem.objects.bulk_create(items)
        if not any(item.result == ImportItem.Result.PENDING for item in items):
            # 取り込めるものがなければ、その場で終える
            job.status = ImportJob.Status.DONE
            job.finished_at = timezone.now()
            job.save(update_fields=["status", "finished_at"])
    return job


def process_job(job):
    """取り込みの依頼を処理する（取り込みのコンテナから呼ぶ）。1件ずつ取り込み、失敗しても次に進む。"""
    from . import moodle_sync

    if job.kind == ImportJob.Kind.SYNC and not job.items.exists() and not job.error:
        # Moodle への問い合わせ。失敗したら取り込む行はなく、理由を job.error に残して終える
        moodle_sync.sync(job)
        ImportJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now(), error=job.error, note=job.note)
    for item in job.items.filter(result=ImportItem.Result.PENDING).order_by("pk"):
        try:
            outcome = import_url(item.url, item.portal_category, job.created_by)
        except AppException as e:
            outcome = Outcome(ImportItem.Result.ERROR, message=e.describe())
        except Exception as e:  # 想定外の失敗でも、ほかのバッジの取り込みは続ける
            logger.exception(f"Import failed: {item.url}")
            outcome = Outcome(ImportItem.Result.ERROR, message=f"取り込めませんでした（{e.__class__.__name__}）。")
        if outcome.badge is not None and outcome.result != ImportItem.Result.EXCLUDED:
            # 取り込めたら、Moodle での中身の版を記録する（次の問い合わせで、変わっていなければ取り込み直さない）
            moodle_sync.record_revision(outcome.badge)
        item.result = outcome.result
        item.wisdom_badge = outcome.badge
        item.message = outcome.message
        item.processed_at = timezone.now()
        item.save(update_fields=["result", "wisdom_badge", "message", "processed_at"])
        ImportJob.objects.filter(pk=job.pk).update(heartbeat_at=timezone.now())
    job.status = ImportJob.Status.DONE
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "finished_at"])
