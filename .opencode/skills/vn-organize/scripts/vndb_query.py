#!/usr/bin/env python3
"""Read-only VNDB Kana queries using the request fields from VNDB-GUI-Rs."""

import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

API_BASE = "https://api.vndb.org/kana"
CANDIDATE_FIELDS = "id, title, alttitle, titles{lang, title, latin}"
VN_FIELDS = CANDIDATE_FIELDS + ", image{url,dims,sexual,violence,votecount}"
RELEASE_FIELDS = (
    "id, title, alttitle, released, platforms, languages{lang}, "
    "producers{id, name, original, developer, publisher}, "
    "media{medium, qty}, extlinks{url, label}"
)
VN_EXTRA = ", olang, aliases, released, titles{main,official}, developers{id,name,original}"
RELEASE_EXTRA = (
    ", patch, official, notes, engine, resolution, "
    "languages{mtl,main,title}, vns{id,title,rtype}"
)


def normalize_id(query):
    value = query.strip()
    url_match = re.fullmatch(r"https?://(?:www\.)?vndb\.org/(v[0-9]+)/?", value, re.I)
    if url_match:
        value = url_match.group(1)
    match = re.fullmatch(r"v?([0-9]+)", value, re.I)
    if not match or int(match.group(1)) <= 0:
        raise ValueError("VN ID 应为 v19073、19073 或 https://vndb.org/v19073")
    return "v" + str(int(match.group(1)))


def validate_response(data):
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("VNDB 响应缺少 results 数组")
    if not isinstance(data.get("more"), bool):
        raise ValueError("VNDB 响应缺少 more 布尔值，不能判断是否完整")
    if any(not isinstance(item, dict) for item in data["results"]):
        raise ValueError("VNDB results 中存在非对象条目")
    if data["more"] and not data["results"]:
        raise ValueError("VNDB 返回空页但 more=true，请停止并检查响应")
    return data


def retry_delay(header, attempt, status):
    if header:
        try:
            delay = float(header)
        except ValueError:
            try:
                delay = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                delay = None
        if delay is not None and math.isfinite(delay):
            return max(0.0, delay)
    return (30 if status == 429 else 2) * (2 ** attempt)


class Client:
    def __init__(self, *, proxy=None, timeout=20, interval=1.6):
        self.timeout = timeout
        self.interval = interval
        self.last_request = None
        if proxy is not None:
            parsed = urllib.parse.urlsplit(proxy)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise ValueError("--proxy 只支持有效的 HTTP(S) 代理 URL")
            self.opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
        else:
            self.opener = urllib.request.build_opener()

    def post(self, endpoint, payload):
        if endpoint not in ("vn", "release"):
            raise ValueError("只允许公开只读 vn / release 查询")
        request = urllib.request.Request(
            f"{API_BASE}/{endpoint}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        for attempt in range(3):
            if self.last_request is not None:
                time.sleep(max(0.0, self.interval - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                with self.opener.open(request, timeout=self.timeout) as response:
                    return validate_response(json.load(response))
            except urllib.error.HTTPError as exc:
                with exc:
                    body = exc.read(4096).decode("utf-8", errors="replace")
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    delay = retry_delay(exc.headers.get("Retry-After"), attempt, exc.code)
                    if delay > 120:
                        raise RuntimeError(
                            f"VNDB HTTP {exc.code}，要求至少等待 {delay:.0f} 秒；本次停止"
                        ) from exc
                    time.sleep(delay)
                    continue
                raise RuntimeError(f"VNDB HTTP {exc.code}：{body}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                raise RuntimeError(f"VNDB 网络请求失败（不是查无作品）：{exc}") from exc
        raise RuntimeError("VNDB 请求未完成")


def query_api(client, mode, query, *, page=1, max_pages=5, extended=False):
    if mode not in ("search", "vn", "releases"):
        raise ValueError("不支持的查询模式")
    if page < 1 or max_pages < 1:
        raise ValueError("page 和 max_pages 必须为正整数")
    if mode == "search":
        value = query.strip()
        if not value:
            raise ValueError("搜索标题不能为空")
        endpoint = "vn"
        payload = {"filters": ["search", "=", value], "fields": CANDIDATE_FIELDS,
                   "results": 10, "page": page}
        if extended:
            payload["fields"] += VN_EXTRA
        data = validate_response(client.post(endpoint, payload))
        return {"endpoint": endpoint, "query": value, "results": data["results"],
                "complete": page == 1 and not data["more"], "pages_fetched": 1,
                "start_page": page, "more": data["more"],
                "next_page": page + 1 if data["more"] else None}
    value = normalize_id(query)
    if mode == "vn":
        payload = {"filters": ["id", "=", value],
                   "fields": VN_FIELDS + (VN_EXTRA if extended else "")}
        data = validate_response(client.post("vn", payload))
        if not data["results"]:
            raise LookupError(f"未找到 VNDB ID {value}（API 返回空结果）")
        return {"endpoint": "vn", "query": value, "results": data["results"],
                "complete": not data["more"], "pages_fetched": 1}
    payload = {"filters": ["vn", "=", ["id", "=", value]],
               "fields": RELEASE_FIELDS + (RELEASE_EXTRA if extended else ""),
               "results": 100, "sort": "id"}
    results = []
    for current in range(page, page + max_pages):
        data = validate_response(client.post("release", {**payload, "page": current}))
        results.extend(data["results"])
        if not data["more"]:
            break
    return {"endpoint": "release", "query": value, "results": results,
            "complete": page == 1 and not data["more"],
            "pages_fetched": current - page + 1, "start_page": page, "more": data["more"],
            "next_page": current + 1 if data["more"] else None}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("search", "vn", "releases"))
    parser.add_argument("query")
    parser.add_argument("--proxy", help="本次 HTTP(S) 代理，不修改系统配置")
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--max-pages", type=int, default=5, help="发行列表最多读取页数")
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args(argv)
    if not math.isfinite(args.timeout) or args.timeout <= 0 or args.page <= 0 or args.max_pages <= 0:
        parser.error("timeout、page 和 max-pages 必须大于 0")
    try:
        client = Client(proxy=args.proxy, timeout=args.timeout)
        result = query_api(client, args.mode, args.query, page=args.page,
                           max_pages=args.max_pages, extended=args.extended)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, ValueError, LookupError) as exc:
        print(f"查询失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
