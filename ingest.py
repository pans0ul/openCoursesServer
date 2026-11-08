#!/usr/bin/env python3
"""Public catalog metadata importer; never downloads videos or private data."""
import argparse
import hashlib
import json
import os
import secrets
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode
from html.parser import HTMLParser

from server import connect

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


def category_for(title):
    text = title.lower()
    for category, words in [
        ("计算机", ("python", "人工智能", "计算机", "编程", "算法", "数据分析", "ai")),
        ("数学科学", ("数学", "物理", "化学", "科学", "统计", "微积分")),
        ("经管", ("经济", "金融", "管理", "商业", "市场", "投资")),
        ("人文社科", ("心理", "历史", "哲学", "文学", "法律", "社会")),
        ("艺术设计", ("艺术", "设计", "绘画", "摄影", "音乐", "美术")),
        ("语言", ("英语", "日语", "法语", "语言", "口语")),
    ]:
        if any(word in text for word in words):
            return category
    return "公开课"


def record(platform, title, url, source_url):
    title = re.sub(r"\s+", " ", title).strip(" ·|")
    if len(title) < 3 or len(title) > 140 or title in {"更多", "查看全部", "客户端下载", "个人中心"}:
        return None
    return {"id": hashlib.sha256((platform + "|" + url).encode()).hexdigest()[:24],
            "platform": platform, "title": title, "teacher": "", "institution": "",
            "category": category_for(title), "url": url, "source_url": source_url,
            "summary": "", "updated_at": datetime.now(timezone.utc).isoformat()}


def scrape_open163():
    result = []
    for page in OPEN_PAGES:
        for item in anchors(get_html(page)):
            url = urllib.parse.urljoin(page, item["href"])
            if "open.163.com/newview/movie/free?" in url and "pid=" in url and "mid=" in url:
                row = record("网易公开课", item["label"], url, page)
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
            db.execute("""INSERT INTO courses(id,platform,title,teacher,institution,category,url,source_url,summary,updated_at)
                VALUES(:id,:platform,:title,:teacher,:institution,:category,:url,:source_url,:summary,:updated_at)
                ON CONFLICT(id) DO UPDATE SET title=excluded.title,category=excluded.category,
                source_url=excluded.source_url,updated_at=excluded.updated_at""", item)
        now = datetime.now(timezone.utc).isoformat()
        status = [
            ("open163", "网易公开课", "live", "公开目录页课程元数据已同步"),
            ("study163", "网易云课堂", "live", "公开目录页课程元数据已同步"),
            ("icourse163", "中国大学MOOC", icourse_status[0], icourse_status[1]),
            ("icourses", "爱课程", "authorization_required", "目录由前端加载；公开抓取遇验证码，等待官方数据授权"),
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
            course = row.get("course", {})
            if not all((course.get("platform"), course.get("title"), course.get("url"), row.get("text"))) or not isinstance(row.get("start_ms"), int):
                raise ValueError(f"第 {lineno} 行必须包含 course.platform/title/url、text、整数 start_ms")
            cid = course.get("id") or hashlib.sha256((course["platform"] + "|" + course["url"]).encode()).hexdigest()[:24]
            now = datetime.now(timezone.utc).isoformat()
            db.execute("""INSERT INTO courses(id,platform,title,url,source_url,updated_at) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET title=excluded.title,url=excluded.url""",
                       (cid, course["platform"], course["title"], course["url"], row.get("source_url", ""), now))
            db.execute("INSERT INTO subtitles(course_id,video_id,text,start_ms,end_ms,source_url) VALUES(?,?,?,?,?,?)",
                       (cid, row.get("video_id", ""), row["text"], row["start_ms"], row.get("end_ms", 0), row.get("source_url", "")))
            db.execute("INSERT INTO subtitle_search(text,course_id,video_id,start_ms,end_ms) VALUES(?,?,?,?,?)",
                       (row["text"], cid, row.get("video_id", ""), row["start_ms"], row.get("end_ms", 0)))
            added += 1
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--captions", help="导入已获授权的字幕 JSONL 数据")
    args = parser.parse_args()
    if args.captions:
        print(f"已导入 {import_captions(args.captions)} 条授权字幕片段")
    else:
        icourse_rows, icourse_state, icourse_detail = scrape_icourse163()
        rows = {row["id"]: row for row in scrape_open163() + scrape_study163() + icourse_rows}
        store(list(rows.values()), (icourse_state, icourse_detail))
        print(f"已同步 {len(rows)} 条真实公开课程元数据；未下载视频或字幕")
