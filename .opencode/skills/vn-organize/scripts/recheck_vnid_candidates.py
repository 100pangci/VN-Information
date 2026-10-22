#!/usr/bin/env python3
"""Second-pass, read-only VNDB review of unresolved Game-root matches."""

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vndb_query import Client, validate_response  # noqa: E402

FIELDS = (
    "id, title, alttitle, titles{lang,title,latin,main,official}, olang, aliases, released, "
    "developers{id,name,original}"
)
SUFFIX_RULES = [
    re.compile(r"\s*\[(?:official|unofficial|officialcn|unofficialcn|official\s*cn|unofficial\s*cn)\]\s*$", re.I),
    re.compile(r"\s*\[(?:官方中文|官中|全年龄|汉化硬盘版[^\]]*|[^\]]*汉化组[^\]]*)\]\s*$", re.I),
    re.compile(r"\s*(?:FHD(?:\s*SIZE\s*EDITION)?|HD\s*リマスター|HDリマスター|リマスター|censored\s+edition|uncensored\s+edition|VFB\s*オリジナル版|オリジナル版|original\s+edition|完全版|豪華版|special\s+contents)\s*$", re.I),
]
COMPOSITE_ID = re.compile(r"\[(v\d+(?:\+v\d+)+)\]$", re.I)


def strict_norm(text):
    value = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(ch for ch in value if not ch.isspace())


def loose_norm(text):
    value = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(ch for ch in value if ch.isalnum() or ch in "+#&")


def query_variants(query):
    """Keep the original first; stripped variants are manual-review fallbacks."""
    values = [query.strip()]
    current = query.strip()
    changed = True
    while changed:
        changed = False
        for rule in SUFFIX_RULES:
            candidate = rule.sub("", current).strip()
            if candidate and candidate != current:
                current = candidate
                values.append(current)
                changed = True
                break
    # A few upload names append an English translation after the Japanese title.
    # Keep that as a low-priority variant; do not treat it as confirmed by itself.
    english_tail = re.search(r"(?:～|~)(?=[A-Za-z][A-Za-z0-9 ,.'!~-]{12,}$)", current)
    if english_tail:
        prefix = current[:english_tail.start()].rstrip()
        if prefix:
            values.append(prefix)
    return list(dict.fromkeys(values))


def vn_titles(vn):
    values = []
    for key in ("title", "alttitle"):
        if isinstance(vn.get(key), str) and vn[key].strip():
            values.append(vn[key].strip())
    for row in vn.get("titles", []) or []:
        if isinstance(row, dict):
            for key in ("title", "latin"):
                if isinstance(row.get(key), str) and row[key].strip():
                    values.append(row[key].strip())
    values.extend(x.strip() for x in (vn.get("aliases") or []) if isinstance(x, str) and x.strip())
    return list(dict.fromkeys(values))


def title_matches(query, vn):
    q_strict = strict_norm(query)
    q_loose = loose_norm(query)
    values = vn_titles(vn)
    return {
        "strict": any(strict_norm(value) == q_strict for value in values),
        "loose": any(loose_norm(value) == q_loose for value in values),
    }


def developer_score(hint, vn):
    if not hint:
        return None
    raw = hint.strip().strip("[]")
    parts = [x.strip() for x in re.split(r"\s*(?:&|＆)\s*", raw) if x.strip()]
    names = []
    for producer in vn.get("developers", []) or []:
        if isinstance(producer, dict):
            names.extend(x for x in (producer.get("name"), producer.get("original")) if isinstance(x, str))
    keys = {loose_norm(name) for name in names}
    return sum(1 for part in parts if loose_norm(part) and loose_norm(part) in keys)


def choose_result(query, hint, results, complete):
    strict = [x for x in results if x.get("id") and title_matches(query, x)["strict"]]
    loose = [x for x in results if x.get("id") and title_matches(query, x)["loose"]]
    strict_by_id = {x["id"]: x for x in strict}
    loose_by_id = {x["id"]: x for x in loose}
    if len(strict_by_id) == 1:
        vn = next(iter(strict_by_id.values()))
        if not complete:
            status = "strict_exact_but_incomplete"
        else:
            status = "strict_exact_unique"
        return status, [vn], strict, loose
    if len(strict_by_id) > 1:
        scored = [(developer_score(hint, vn), vn) for vn in strict_by_id.values()]
        best = max((score for score, _ in scored if score is not None), default=0)
        winners = [vn for score, vn in scored if score == best and best > 0]
        if len(winners) == 1:
            if not complete:
                return "strict_exact_but_incomplete", winners, strict, loose
            return "strict_exact_developer_narrowed", winners, strict, loose
        return "strict_exact_ambiguous", list(strict_by_id.values()), strict, loose
    if len(loose_by_id) == 1:
        vn = next(iter(loose_by_id.values()))
        score = developer_score(hint, vn)
        if score and complete:
            return "punctuation_variant_developer_supported", [vn], strict, loose
        return "punctuation_variant_review", [vn], strict, loose
    if len(loose_by_id) > 1:
        scored = [(developer_score(hint, vn), vn) for vn in loose_by_id.values()]
        best = max((score for score, _ in scored if score is not None), default=0)
        winners = [vn for score, vn in scored if score == best and best > 0]
        if len(winners) == 1:
            if not complete:
                return "punctuation_variant_review", winners, strict, loose
            return "punctuation_variant_developer_narrowed", winners, strict, loose
        return "punctuation_variant_ambiguous", list(loose_by_id.values()), strict, loose
    if results:
        return "search_candidates_only", results[:10], strict, loose
    return "no_candidate", [], strict, loose


def query_candidates(client, query, hint):
    pages = []
    for page in range(1, 4):
        response = validate_response(client.post("vn", {
            "filters": ["search", "=", query], "fields": FIELDS,
            "results": 100, "page": page,
        }))
        pages.append(response)
        if not response["more"]:
            break
    results = [vn for response in pages for vn in response["results"]]
    complete = not pages[-1]["more"]
    status, picks, strict, loose = choose_result(query, hint, results, complete)
    return {
        "query_used": query, "status": status, "complete": complete,
        "pages_fetched": len(pages), "more": not complete,
        "strict_ids": list(dict.fromkeys(x["id"] for x in strict)),
        "loose_ids": list(dict.fromkeys(x["id"] for x in loose)),
        "selected_vns": picks, "candidate_vns": results[:10],
    }


def review_queries(client, query, hint):
    """Query the full title first. Never confirm a stripped edition by itself."""
    variants = query_variants(query)
    original = query_candidates(client, variants[0], hint)
    attempts = [original.copy()]
    if original["strict_ids"] or original["loose_ids"] or not original["complete"]:
        return {**original, "query_attempts": attempts}
    fallback = None
    for variant in variants[1:]:
        result = query_candidates(client, variant, hint)
        attempts.append(result.copy())
        if result["strict_ids"] or result["loose_ids"]:
            return {
                **result, "status": "fallback_candidate_review",
                "strict_ids": [], "loose_ids": [], "selected_vns": [],
                "candidate_vns": result["selected_vns"],
                "query_attempts": attempts,
                "note": "候选仅匹配删减后的标题；原名中的版本/语言线索尚未核实，不得当作确认结果。",
            }
        if result["candidate_vns"] and fallback is None:
            fallback = result
        if not result["complete"]:
            break
    if not original["candidate_vns"] and fallback is not None:
        return {
            **fallback, "status": "fallback_candidate_review", "selected_vns": [],
            "query_attempts": attempts,
            "note": "仅为删减标题的搜索候选，尚未匹配原名及版本。",
        }
    return {**original, "query_attempts": attempts}


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def save_progress(path, data):
    counts = {}
    for item in data["items"]:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    data["summary"] = counts
    data["traversal_complete"] = data["processed"] == len(data["items"])
    data["complete"] = data["traversal_complete"] and not any(
        item["status"] in ("pending", "query_failed") for item in data["items"]
    )
    atomic_json(path, data)


def make_markdown(data):
    lines = [
        "# VNDB 未决条目二次复核（只读）", "",
        f"- 根目录预览：`{data['input']}`", f"- 复核时间：{data['created']}",
        "- 只复查原预览中的 ambiguous/candidate/incomplete/not-found 项；保留原名，不改文件。",
        "- 先查完整原名；删减版本/语言标签后的匹配仅标为 fallback_candidate_review，不能据此确认版本。", "",
        "## 复核汇总", "", "| 结果 | 数量 |", "|---|---:|",
    ]
    for status, count in sorted(data.get("summary", {}).items()):
        lines.append(f"| `{status}` | {count} |")
    lines += ["", "## 逐项结果", "",
              "| 目录 | 实际查询顺序 | 复核结果 | 精确/候选 VNDB ID | 开发商线索 |",
              "|---|---|---|---|---|"]
    for item in data.get("items", []):
        variants = [attempt["query_used"] for attempt in item.get("query_attempts", [])]
        q = " → ".join(f"`{v}`" for v in variants) or "—"
        ids = item.get("strict_ids") or item.get("loose_ids") or [v.get("id") for v in item.get("candidate_vns", [])[:5]]
        ids = [x for x in ids if x]
        chosen = [v.get("id") for v in item.get("selected_vns", []) if v.get("id")]
        if chosen:
            ids = [f"待审候选 `{x}`" for x in chosen] + [f"其他 `{x}`" for x in ids if x not in chosen]
        note = item.get("note") or item.get("error") or ""
        if item.get("more"):
            note += "；仍有后续结果，匹配集不完整"
        lines.append(f"| `{item['source']}` | {q} | `{item['status']}`<br>{note} | {', '.join(ids) or '—'} | `{item.get('developer_hint') or '—'}` |")
    lines += ["", "此报告用于审阅候选；不会自动将候选当作授权执行或重命名。", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="原始 bulk VNID 预览 JSON")
    parser.add_argument("--output", type=Path, required=True, help="人工复核 JSON")
    parser.add_argument("--progress", type=Path, required=True, help="复核进度 JSON")
    parser.add_argument("--proxy", help="本次 HTTP(S) 代理")
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--resume", action="store_true", help="重试失败项，然后继续未处理项")
    args = parser.parse_args(argv)
    if args.interval < 1.6:
        parser.error("为遵守 VNDB 限速，interval 不能小于 1.6 秒")
    if not args.input.is_file():
        parser.error("输入预览 JSON 不存在")
    original = json.loads(args.input.read_text(encoding="utf-8"))
    target_statuses = {"ambiguous_exact", "candidate_review", "exact_but_incomplete", "not_found"}
    selected = [x for x in original.get("items", []) if x.get("status") in target_statuses]

    review_items = []
    for item in selected:
        composite = COMPOSITE_ID.search(item["source"])
        if composite:
            ids = re.findall(r"v\d+", composite.group(1), flags=re.I)
            review_items.append({
                "source": item["source"], "original_status": item["status"],
                "status": "already_has_composite_vndb_ids", "ids": ids,
                "note": "目录名已含多个 VNDB ID；不追加第二组 ID。",
                "queries": [], "candidate_vns": [],
            })
            continue
        variants = query_variants(item.get("query", ""))
        review_items.append({
            "source": item["source"], "original_query": item.get("query", ""),
            "developer_hint": item.get("developer_hint"), "original_status": item["status"],
            "query_variants": variants, "query_used": variants[0],
            "status": "pending", "candidate_vns": [], "strict_ids": [], "loose_ids": [],
        })

    plan = [{"source": x["source"], "query_used": x.get("query_used"),
             "developer_hint": x.get("developer_hint"), "status": x["status"]}
            for x in review_items]
    if args.resume:
        if not args.progress.is_file():
            parser.error("--resume 时 progress 文件必须存在")
        data = json.loads(args.progress.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 2:
            parser.error("progress 格式过旧或无效；请用新文件名重新生成复核")
        if data.get("plan") != plan or data.get("input") != str(args.input):
            parser.error("progress 计划与当前输入不匹配")
        start = int(data.get("processed", 0))
        review_items = data["items"]
        if (not 0 <= start <= len(plan) or len(review_items) != len(plan)
                or [x.get("source") for x in review_items] != [x["source"] for x in plan]):
            parser.error("progress 检查点无效")
        if data.get("complete"):
            parser.error("progress 已完整；不需要 resume")
    else:
        if args.output.exists() or args.progress.exists():
            parser.error("输出文件已存在；请换文件名或显式 --resume")
        start = 0
        data = {
            "schema_version": 2,
            "created": datetime.now().astimezone().isoformat(), "input": str(args.input),
            "processed": 0, "complete": False, "items": review_items, "plan": plan,
        }
    try:
        client = Client(proxy=args.proxy, timeout=20, interval=args.interval)
    except ValueError as exc:
        parser.error(str(exc))

    consecutive_errors = 0
    pending = [i for i in range(start) if review_items[i]["status"] == "query_failed"]
    pending.extend(range(start, len(review_items)))
    for key in ("paused", "pause_reason", "fatal_error"):
        data.pop(key, None)
    try:
        save_progress(args.progress, data)
        for index in pending:
            item = review_items[index]
            if item["status"] != "already_has_composite_vndb_ids":
                try:
                    result = review_queries(client, item["original_query"], item.get("developer_hint"))
                    item.update(result)
                    item.pop("error", None)
                    consecutive_errors = 0
                except Exception as exc:
                    item["status"] = "query_failed"
                    item["error"] = str(exc)
                    consecutive_errors += 1
            data["processed"] = max(data["processed"], index + 1)
            save_progress(args.progress, data)
            if data["processed"] % 10 == 0 or data["processed"] == len(review_items):
                print(f"rechecked {data['processed']}/{len(review_items)}", flush=True)
            if consecutive_errors >= 5:
                data["paused"] = True
                data["pause_reason"] = "5 consecutive VNDB/network errors"
                break
        save_progress(args.progress, data)
        atomic_json(args.output, data)
        Path(args.output).with_suffix(".md").write_text(make_markdown(data), encoding="utf-8")
    except KeyboardInterrupt:
        data["paused"] = True
        data["pause_reason"] = "interrupted by operator; no game paths were changed"
        save_progress(args.progress, data)
        print("Interrupted; local progress saved. No game files were changed.", file=sys.stderr)
        return 130
    except Exception as exc:
        data["fatal_error"] = str(exc)
        save_progress(args.progress, data)
        print(f"Recheck failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"complete":data["complete"],"processed":data["processed"],"summary":data["summary"],
                      "output":str(args.output)},ensure_ascii=False))
    return 0 if data["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
