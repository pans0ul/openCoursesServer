#!/usr/bin/env python3
"""Public catalog metadata importer; never downloads videos or private data."""
import argparse
import hashlib
import json
import math
import os
import secrets
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.server import connect
from scripts.server import course_type_for
from taxonomy import TAXONOMY, classify_course, classics_tags

USER_AGENT = "OpenCourseIndex/0.1 (public catalog metadata only)"
OPEN_PAGES = ["https://open.163.com/ocw/", "https://open.163.com/cuvocw/"]
STUDY_HOME = "https://study.163.com/"


class Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.current = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            attrs = dict(attrs)
            self.current = {"href": attrs.get("href", ""), "label": attrs.get("data-name", ""), "text": ""}

    def handle_data(self, data):
        if self.current is not None:
            self.current["text"] += " " + data

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            label = self.current["label"] or self.current["text"]
            self.current["label"] = re.sub(r"\s+", " ", label).strip()
            self.items.append(self.current)
            self.current = None


def get_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return response.read(3_000_000).decode(response.headers.get_content_charset() or "utf-8", "replace")


def anchors(body):
    parser = Anchors()
    parser.feed(body)
    return parser.items


def record(platform, title, url, source_url, access_type="unknown"):
    title = re.sub(r"\s+", " ", title).strip(" ·|")
    if len(title) < 3 or len(title) > 140 or title in {"更多", "查看全部", "客户端下载", "个人中心"}:
        return None
    category, subcategory = classify_course(title)
    return {"id": hashlib.sha256((platform + "|" + url).encode()).hexdigest()[:24],
            "platform": platform, "title": title, "teacher": "", "institution": "",
            "category": category, "subcategory": subcategory, "tags": "",
            "course_type": course_type_for(title), "access_type": access_type,
            "rating_value": None, "rating_scale": None, "rating_count": None,
            "rating_source": "", "rating_checked_at": "",
            "url": url, "source_url": source_url,
            "summary": "", "cover_url": "", "updated_at": datetime.now(timezone.utc).isoformat()}


def course_from_json(course, source_url, lineno):
    if not isinstance(course, dict) or not all(
            isinstance(course.get(key), str) and course[key].strip()
            for key in ("platform", "title", "url")):
        raise ValueError(f"第 {lineno} 行必须包含 course.platform/title/url")
    access_type = course.get("access_type") or "unknown"
    if access_type == "paid":
        raise ValueError(f"第 {lineno} 行是付费课程，按收录规则不导入")
    if access_type not in {"free", "unknown"}:
        raise ValueError(f"第 {lineno} 行 course.access_type 必须为 free、paid 或 unknown")

    item = record(course["platform"], course["title"], course["url"], source_url, access_type)
    if item is None:
        raise ValueError(f"第 {lineno} 行课程标题不符合收录格式")
    item["id"] = course.get("id") or item["id"]
    for key in ("teacher", "institution", "summary", "cover_url"):
        if course.get(key):
            if not isinstance(course[key], str):
                raise ValueError(f"第 {lineno} 行 course.{key} 必须是字符串")
            item[key] = course[key]
    if course.get("course_type"):
        if course["course_type"] not in {"课程", "讲座", "系列讲座"}:
            raise ValueError(f"第 {lineno} 行 course.course_type 必须是课程、讲座或系列讲座")
        item["course_type"] = course["course_type"]

    supplied_category = course.get("category")
    if supplied_category in TAXONOMY:
        item["category"] = supplied_category
        supplied_subcategory = course.get("subcategory")
        if supplied_subcategory in TAXONOMY[supplied_category]:
            item["subcategory"] = supplied_subcategory

    tags = course.get("tags") or []
    if isinstance(tags, str):
        tags = [tag.strip() for tag in tags.replace("，", ",").split(",") if tag.strip()]
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise ValueError(f"第 {lineno} 行 course.tags 必须是字符串数组")
    tags = list(dict.fromkeys(tags + classics_tags(course["title"])))
    item["tags"] = json.dumps(tags, ensure_ascii=False)

    rating = course.get("rating")
    if rating is None:
        rating = {}
    if not isinstance(rating, dict):
        raise ValueError(f"第 {lineno} 行 rating 必须是对象")
    for key in ("source", "checked_at"):
        if rating.get(key) is not None and not isinstance(rating[key], str):
            raise ValueError(f"第 {lineno} 行 rating.{key} 必须是字符串")
    rating_value, rating_scale = rating.get("value"), rating.get("scale")
    rating_count = rating.get("count")
    if (rating_value is None) != (rating_scale is None):
        raise ValueError(f"第 {lineno} 行 rating.value 与 rating.scale 必须同时提供")
    if rating_value is not None:
        try:
            rating_value, rating_scale = float(rating_value), float(rating_scale)
        except (TypeError, ValueError):
            raise ValueError(f"第 {lineno} 行 rating.value 和 rating.scale 必须是数字")
        if (not math.isfinite(rating_value) or not math.isfinite(rating_scale)
                or rating_scale <= 0 or rating_value < 0 or rating_value > rating_scale):
            raise ValueError(f"第 {lineno} 行评分必须满足 0 <= value <= scale 且 scale > 0")
    if rating_count is not None:
        try:
            parsed_count = float(rating_count)
        except (TypeError, ValueError):
            raise ValueError(f"第 {lineno} 行 rating.count 必须是非负整数")
        if not math.isfinite(parsed_count) or not parsed_count.is_integer() or parsed_count < 0:
            raise ValueError(f"第 {lineno} 行 rating.count 必须是非负整数")
        rating_count = int(parsed_count)
    item.update({
        "rating_value": rating_value, "rating_scale": rating_scale,
        "rating_count": rating_count, "rating_source": rating.get("source", ""),
        "rating_checked_at": rating.get("checked_at", ""),
    })
    return item


def upsert_course(db, item):
    db.execute("""INSERT INTO courses(
        id,platform,title,teacher,institution,category,subcategory,tags,course_type,access_type,
        rating_value,rating_scale,rating_count,rating_source,rating_checked_at,
        url,source_url,summary,cover_url,updated_at
    ) VALUES(
        :id,:platform,:title,:teacher,:institution,:category,:subcategory,:tags,:course_type,:access_type,
        :rating_value,:rating_scale,:rating_count,:rating_source,:rating_checked_at,
        :url,:source_url,:summary,:cover_url,:updated_at
    ) ON CONFLICT(id) DO UPDATE SET
        title=excluded.title,teacher=CASE WHEN excluded.teacher!='' THEN excluded.teacher ELSE courses.teacher END,
        institution=CASE WHEN excluded.institution!='' THEN excluded.institution ELSE courses.institution END,
        category=excluded.category,subcategory=excluded.subcategory,
        tags=CASE WHEN excluded.tags!='[]' AND excluded.tags!='' THEN excluded.tags ELSE courses.tags END,
        course_type=excluded.course_type,
        access_type=CASE WHEN excluded.access_type!='unknown' THEN excluded.access_type ELSE courses.access_type END,
        source_url=excluded.source_url,updated_at=excluded.updated_at,
        summary=CASE WHEN excluded.summary!='' THEN excluded.summary ELSE courses.summary END,
        cover_url=CASE WHEN excluded.cover_url!='' THEN excluded.cover_url ELSE courses.cover_url END,
        rating_value=COALESCE(excluded.rating_value,courses.rating_value),
        rating_scale=COALESCE(excluded.rating_scale,courses.rating_scale),
        rating_count=COALESCE(excluded.rating_count,courses.rating_count),
        rating_source=CASE WHEN excluded.rating_source!='' THEN excluded.rating_source ELSE courses.rating_source END,
        rating_checked_at=CASE WHEN excluded.rating_checked_at!='' THEN excluded.rating_checked_at ELSE courses.rating_checked_at END""", item)


def scrape_open163():
    result = []
    for page in OPEN_PAGES:
        for item in anchors(get_html(page)):
            url = urllib.parse.urljoin(page, item["href"])
            if "open.163.com/newview/movie/free?" in url and "pid=" in url and "mid=" in url:
                row = record("网易公开课", item["label"], url, page, "free")
                if row:
                    result.append(row)
        time.sleep(.6)
    return result


def scrape_study163():
    home = get_html(STUDY_HOME)
    pages = [STUDY_HOME]
    for item in anchors(home):
        href = item["href"]
        if href.startswith("/category/") or "study.163.com/category/" in href:
            url = urllib.parse.urljoin(STUDY_HOME, href)
            if url not in pages:
                pages.append(url)
        if len(pages) == 12:
            break
    result = []
    for page in pages:
        try:
            body = home if page == STUDY_HOME else get_html(page)
            for item in anchors(body):
                url = urllib.parse.urljoin(page, item["href"])
                if ("study.163.com/course/introduction/" in url or
                        "study.163.com/course/introduction.htm?courseId=" in url):
                    row = record("网易云课堂", item["label"], url, page)
                    if row:
                        result.append(row)
            time.sleep(.6)
        except Exception as exc:
            print(f"跳过目录页 {page}: {exc}")
    return result


def scrape_icourse163():
    """Use MOOC's partner API only when platform-issued credentials are configured."""
    app_id, app_secret = os.environ.get("ICOURSE_APP_ID"), os.environ.get("ICOURSE_APP_SECRET")
    if not app_id or not app_secret:
        return [], "authorization_required", "缺少平台分配的 ICOURSE_APP_ID / ICOURSE_APP_SECRET"
    endpoint = "https://www.icourse163.org/mm-open-api/open/courses/permission"
    result = []
    page = 1
    try:
        while page <= 10000:
            timestamp = str(int(time.time() * 1000))
            nonce = str(secrets.randbelow(899999999999999) + 100000000000000)
            signature = hashlib.sha1(f"{app_secret}{nonce}{timestamp}".encode()).hexdigest()
            query = urlencode({"appId": app_id, "nonce": nonce, "timestamp": timestamp,
                               "signature": signature, "pageSize": 100, "pageIndex": page,
                               "isNeedAppId": "false"})
            req = urllib.request.Request(endpoint + "?" + query,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
            if data.get("code") != 200:
                return result, "authorization_required", f"MOOC API 返回 code={data.get('code')}"
            payload = data.get("result") or {}
            items = payload.get("list") or []
            for item in items:
                course_url = item.get("ctUrl") or f"https://www.icourse163.org/course/{item.get('id')}"
                instructors = item.get("ctLectorAdo") or []
                teacher = "、".join(x.get("realName") or x.get("name", "") for x in instructors if x.get("realName") or x.get("name"))
                institution = (item.get("schoolInfo") or {}).get("schoolName", "")
                row = record("中国大学MOOC", item.get("name", ""), course_url, endpoint)
                if row:
                    row["teacher"], row["institution"] = teacher, institution
                    row["summary"] = re.sub(r"<[^>]*>", " ", item.get("jsonContent", ""))[:1200]
                    result.append(row)
            total = int((payload.get("queryMeta") or {}).get("totalPageCount", page))
            if page >= total or not items:
                break
            page += 1
            time.sleep(.3)
        return result, "live", "MOOC 官方接口已同步当前 appId 有权访问的学校云课程"
    except Exception as exc:
        # Do not print credentials or signed query strings.
        return result, "authorization_required", f"MOOC 接口同步失败：{type(exc).__name__}"


def store(records, icourse_status=("authorization_required", "尚未配置平台凭据")):
    with connect() as db:
        for item in records:
            if item.get("access_type") == "paid":
                continue
            upsert_course(db, item)
        now = datetime.now(timezone.utc).isoformat()
        status = [
            ("open163", "网易公开课", "live", "公开目录页课程元数据已同步"),
            ("study163", "网易云课堂", "live", "公开目录页课程元数据已同步"),
            ("icourse163", "中国大学MOOC", icourse_status[0], icourse_status[1]),
            ("xuetangx", "学堂在线", "authorization_required", "课程详情和字幕数据需按平台授权接入"),
        ]
        # bilibili/youtube 状态由各自适配器维护，此处不覆盖
        for sid, label, state, detail in status:
            db.execute("""INSERT INTO sources(id,label,status,last_sync,detail) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET status=excluded.status,last_sync=excluded.last_sync,detail=excluded.detail""",
                       (sid, label, state, now, detail))


def import_captions(path):
    added = 0
    with open(path, encoding="utf-8") as fp, connect() as db:
        for lineno, line in enumerate(fp, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"第 {lineno} 行必须是 JSON 对象")
            course = row.get("course", {})
            if not row.get("text") or not isinstance(row.get("start_ms"), int):
                raise ValueError(f"第 {lineno} 行必须包含 course.platform/title/url、text、整数 start_ms")
            item = course_from_json(course, row.get("source_url", ""), lineno)
            cid = item["id"]
            upsert_course(db, item)
            db.execute("INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,source_url) VALUES(?,?,?,?,?,?)",
                       (cid, row.get("video_id", ""), row["text"], row["start_ms"], row.get("end_ms", 0), row.get("source_url", "")))
            db.execute("INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms) VALUES(?,?,?,?,?)",
                       (row["text"], cid, row.get("video_id", ""), row["start_ms"], row.get("end_ms", 0)))
            added += 1
    return added


def import_courses(path):
    records = []
    with open(path, encoding="utf-8") as fp:
        for lineno, line in enumerate(fp, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            course = row.get("course", row) if isinstance(row, dict) else None
            source_url = row.get("source_url", "") if isinstance(row, dict) else ""
            records.append(course_from_json(course, source_url, lineno))
    with connect() as db:
        for item in records:
            upsert_course(db, item)
    return len(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--captions", help="导入已获授权的字幕 JSONL 数据")
    parser.add_argument("--courses", help="导入课程元数据 JSONL 数据（可含评价汇总）")
    args = parser.parse_args()
    if args.captions and args.courses:
        parser.error("--captions 和 --courses 不能同时使用")
    if args.captions:
        print(f"已导入 {import_captions(args.captions)} 条授权字幕片段")
    elif args.courses:
        print(f"已导入 {import_courses(args.courses)} 门课程元数据")
    else:
        icourse_rows, icourse_state, icourse_detail = scrape_icourse163()
        rows = {row["id"]: row for row in scrape_open163() + scrape_study163() + icourse_rows}
        store(list(rows.values()), (icourse_state, icourse_detail))
        print(f"已同步 {len(rows)} 条真实公开课程元数据；未下载视频或字幕")
