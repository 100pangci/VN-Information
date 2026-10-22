#!/usr/bin/env python3
"""Read-only, rate-limited VNDB matching for immediate Game-root directories.

This script never renames, moves, or opens game contents. It writes a local JSON
progress file and a final Markdown/JSON preview. Automatic suggestions require
an exact normalized title/alias match to one VNDB ID and a complete result page.
"""

import argparse
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from vndb_query import Client, validate_response  # noqa: E402

FIELDS = (
    "id, title, alttitle, titles{lang,title,latin,main,official}, olang, aliases, "
    "developers{id,name,original}"
)
ID_MARKER = re.compile(r"\[v\d+\]", re.IGNORECASE)
LEADING_BRACKETS = re.compile(r"^(?:\[[^\]]+\]\s*)+")
SPECIAL_DIRS = {"Inbox", "Deferred"}


def normalize(text):
    """Ignore case, width and spacing, but preserve meaningful punctuation."""
    value = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(ch for ch in value if not ch.isspace())


def query_from_dirname(name):
    """Remove leading [developer] tags while preserving the existing basename."""
    title = LEADING_BRACKETS.sub("", name).strip()
    return title or name.strip(), (name[:len(name) - len(LEADING_BRACKETS.sub("", name))].strip() or None)


def variants(vn):
    values = []
    for key in ("title", "alttitle"):
        if isinstance(vn.get(key), str) and vn[key].strip():
            values.append(vn[key].strip())
    for title in vn.get("titles", []) or []:
        if not isinstance(title, dict):
            continue
        for key in ("title", "latin"):
            value = title.get(key)
            if isinstance(value, str) and value.strip():
                values.append(value.strip())
    for alias in vn.get("aliases", []) or []:
        if isinstance(alias, str) and alias.strip():
            values.append(alias.strip())
    return list(dict.fromkeys(values))


def exact_vn_matches(query, results):
    q = normalize(query)
    if not q:
        return []
    matches = []
    seen = set()
    for vn in results:
        if not isinstance(vn, dict) or not isinstance(vn.get("id"), str):
            continue
        if vn["id"] in seen:
            continue
        if any(normalize(value) == q for value in variants(vn)):
            matches.append(vn)
            seen.add(vn["id"])
    return matches


def developer_match(hint, vn):
    if not hint:
        return None
    hint_key = normalize(hint.strip().strip("[]"))
    names = []
    for producer in vn.get("developers", []) or []:
        if isinstance(producer, dict):
            names.extend(x for x in (producer.get("name"), producer.get("original")) if isinstance(x, str))
    return any(normalize(name) == hint_key for name in names)


def classify(query, hint, results, more):
    matches = exact_vn_matches(query, results)
    if len(matches) > 1:
        return "ambiguous_exact", matches
    if len(matches) == 1:
        if more:
            return "exact_but_incomplete", matches
        return "exact_unique", matches
    if results:
        return "candidate_review", results[:5]
    return "not_found", []


def scan_root(root, excluded_directories=None):
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Game 根目录不存在或是符号链接：{root}")
    excluded = SPECIAL_DIRS | set(excluded_directories or [])
    with os.scandir(root) as iterator:
        entries = sorted(iterator, key=lambda e: e.name.casefold())
    candidates, skipped, files = [], [], []
    for entry in entries:
        if entry.is_file(follow_symlinks=False) or not entry.is_dir(follow_symlinks=False):
            files.append(entry.name)
            continue
        if entry.name in excluded:
            skipped.append({"source": entry.name, "reason": "特殊待整理目录，不递归处理"})
        elif ID_MARKER.search(entry.name):
            skipped.append({"source": entry.name, "reason": "目录名已含 VNDB ID"})
        else:
            query, developer = query_from_dirname(entry.name)
            candidates.append({"source": entry.name, "query": query, "developer_hint": developer})
    return entries, candidates, skipped, files


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def save_progress(path, data):
    data["summary"] = {s: sum(x["status"] == s for x in data["items"])
                       for s in sorted({x["status"] for x in data["items"]})}
    data["errors"] = [{"source": x["source"], "error": x.get("error", "")}
                      for x in data["items"] if x["status"] == "query_failed"]
    data["traversal_complete"] = data["processed"] == len(data["plan"])
    data["complete"] = data["traversal_complete"] and not data["errors"]
    atomic_json(path, data)


def candidates_summary(item):
    output = []
    for vn in item.get("candidate_vns", []):
        output.append({
            "id": vn.get("id"), "title": vn.get("title"), "alttitle": vn.get("alttitle"),
            "developers": vn.get("developers", []),
            "exact_title_match": vn.get("id") in item.get("exact_ids", []),
        })
    return output


def make_markdown(data):
    exact_items = [x for x in data.get("items", []) if x.get("status") == "exact_unique"]
    dev_true = sum(x.get("developer_hint_match") is True for x in exact_items)
    dev_false = sum(x.get("developer_hint_match") is False for x in exact_items)
    lines = [
        "# Game 根目录 VNDB ID 预览（只读）", "",
        f"- 根目录：`{data['root']}`", f"- 检查时间：{data['created']}",
        f"- 根级条目：{data['inventory']['root_entries']}；目录候选：{data['inventory']['directories_without_id']}；已带 ID 目录跳过：{data['inventory']['directories_with_id']}；特殊目录跳过：{data['inventory']['special_directories']}；文件/其他条目：{data['inventory']['files_or_other']}。",
        "- 自动建议仅表示：目录名（去除开头的 `[developer]`）与唯一 VNDB 条目的标题/别名精确匹配（忽略大小写、宽度和空白，保留标点），且第一页结果完整。其余候选须人工确认。",
        "- 建议目标只是在原目录名末尾追加 `[vID]`，不改开发商、标题、分卷或内部文件。此报告不会执行重命名。", "",
        "## 汇总", "",
        "| 状态 | 数量 |", "|---|---:|",
    ]
    for status, count in sorted(data.get("summary", {}).items()):
        lines.append(f"| `{status}` | {count} |")
    lines += [
        "",
        f"`exact_unique` 中有 {dev_true} 项开发商线索与 VNDB 开发商直接匹配，{dev_false} 项不直接匹配（可能是别名、发行商/汉化标签或错误候选，建议审阅）。",
        "`target_exists` 表示追加 ID 后的目标名已经存在；禁止覆盖，应单独决定是否移入冲突目录。",
        "",
        "## 每个目录的匹配与建议", "",
        "| 当前目录名 | 查询标题 | 状态/建议 | VNDB 候选 | 开发商线索 | 开发商核对 |", "|---|---|---|---|---|---|"]
    for item in data.get("items", []):
        target = item.get("suggested_target") or "—"
        cand = "<br>".join(
            f"`{v.get('id')}` {v.get('alttitle') or v.get('title') or ''} ({', '.join((p.get('original') or p.get('name') or '') for p in v.get('developers', []) if isinstance(p, dict))})"
            for v in item.get("candidate_vns", [])[:5]
        ) or "—"
        exact_ids = item.get("exact_ids", [])
        if exact_ids:
            cand = "精确标题匹配 ID：" + ", ".join(f"`{vnid}`" for vnid in exact_ids) + "<br>搜索候选（前 5）：" + cand
        if item.get("more"):
            cand += "<br>仍有后续结果，匹配集不完整"
        hint = item.get("developer_hint") or "—"
        devmatch = item.get("developer_hint_match")
        if devmatch is True:
            dev_check = "匹配"
        elif devmatch is False:
            dev_check = "不直接匹配，需核对"
        else:
            dev_check = "未判定"
        extra = ""
        if item["status"] == "target_exists":
            extra = "；目标已存在，不能覆盖"
        elif item["status"] == "exact_but_incomplete":
            extra = "；搜索结果未取完"
        lines.append(f"| `{item['source']}` | `{item.get('query','')}` | `{item['status']}`<br>`{target}`{extra} | {cand} | `{hint}` | {dev_check} |")
    lines += ["", "## 跳过项", "", "| 目录 | 原因 |", "|---|---|"]
    for item in data.get("skipped", []):
        lines.append(f"| `{item['source']}` | {item['reason']} |")
    lines += ["", "**真正重命名前必须先审阅本表；本工具从不自动重命名。**", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Game 根目录；只扫描一层目录名")
    parser.add_argument("--output", type=Path, required=True, help="最终只读预览 JSON")
    parser.add_argument("--progress", type=Path, required=True, help="本地进度 JSON")
    parser.add_argument("--proxy", help="本次 HTTP(S) 代理，例如 http://127.0.0.1:8080")
    parser.add_argument("--exclude-dir", action="append", default=[], help="额外跳过的根级目录名，可重复；默认跳过 Inbox/Deferred")
    parser.add_argument("--limit", type=int, help="仅查询排序后的前 N 项（用于验证）")
    parser.add_argument("--all", action="store_true", help="明确允许查询全部无 ID 目录（会受 VNDB 限速）")
    parser.add_argument("--resume", action="store_true", help="重试已有检查点中的失败项，然后继续未处理项")
    parser.add_argument("--interval", type=float, default=1.6, help="两次请求最小间隔秒数")
    args = parser.parse_args(argv)
    if (args.limit is None) == (not args.all):
        parser.error("请指定 --limit N 做小批验证，或指定 --all 查询全部目录")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit 必须为正整数")
    if args.interval < 1.6:
        parser.error("为遵守 VNDB 限速，--interval 不能小于 1.6 秒")
    if any(not name or name in (".", "..") or "/" in name or "\\" in name for name in args.exclude_dir):
        parser.error("--exclude-dir 只能是单个根级目录名，不能是路径")
    try:
        entries, todo, skipped, files = scan_root(args.root, args.exclude_dir)
        existing_names = {entry.name.casefold() for entry in entries}
        candidate_count = len(todo)
        if args.limit is not None:
            todo = todo[:args.limit]
        client = Client(proxy=args.proxy, timeout=20, interval=args.interval)
    except (OSError, ValueError) as exc:
        print(f"预览初始化失败：{exc}", file=sys.stderr)
        return 2

    plan = [{"source": item["source"], "query": item["query"],
             "developer_hint": item["developer_hint"]} for item in todo]
    if args.resume:
        if not args.progress.exists():
            parser.error("--resume 指定时 progress 文件必须存在")
        try:
            data = json.loads(args.progress.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            parser.error(f"无法读取 progress 文件：{exc}")
        if not isinstance(data, dict) or data.get("schema_version") != 2:
            parser.error("progress 格式过旧或无效；请用新文件名重新生成预览")
        if data.get("plan") != plan or data.get("root") != str(args.root):
            parser.error("progress 文件的目录/查询计划与当前 Game 根不一致")
        if data.get("complete"):
            parser.error("progress 已完整；不需要 resume")
        start_index = int(data.get("processed", 0))
        if (start_index != len(data.get("items", [])) or not 0 <= start_index <= len(todo)
                or [x.get("source") for x in data["items"]] != [x["source"] for x in plan[:start_index]]):
            parser.error("progress 检查点条目数不一致，请先人工检查文件")
    else:
        if args.progress.exists() or args.output.exists():
            parser.error("progress/output 已存在；为避免覆盖，请使用新的文件名或显式 --resume")
        start_index = 0
        data = {
            "schema_version": 2,
            "created": datetime.now().astimezone().isoformat(), "root": str(args.root),
            "plan": plan,
            "inventory": {
                "root_entries": len(entries), "directories_without_id": candidate_count,
                "directories_with_id": sum(x["reason"] == "目录名已含 VNDB ID" for x in skipped),
                "special_directories": sum(x["reason"] == "特殊待整理目录，不递归处理" for x in skipped),
                "files_or_other": len(files),
            },
            "complete": False, "processed": 0, "items": [], "skipped": skipped,
            "summary": {}, "errors": [],
        }
    consecutive_errors = 0
    pending = [i for i in range(start_index) if data["items"][i]["status"] == "query_failed"]
    pending.extend(range(start_index, len(todo)))
    for key in ("paused", "pause_reason", "fatal_error"):
        data.pop(key, None)
    try:
        save_progress(args.progress, data)
        for index in pending:
            source = todo[index]
            payload = {
                "filters": ["search", "=", source["query"]], "fields": FIELDS,
                "results": 25, "page": 1,
            }
            item = {**source, "status": "query_failed", "candidate_vns": [], "more": None}
            try:
                response = validate_response(client.post("vn", payload))
                status, matched = classify(source["query"], source["developer_hint"],
                                           response["results"], response["more"])
                item.update({
                    "status": status, "more": response["more"],
                    "candidate_vns": response["results"][:5],
                    "exact_ids": [vn["id"] for vn in exact_vn_matches(source["query"], response["results"])],
                })
                if status == "exact_unique":
                    target = source["source"] + f"[{matched[0]['id']}]"
                    if len(target.encode("utf-8")) > 255:
                        item["status"] = "target_name_too_long"
                    elif target.casefold() in existing_names:
                        item["status"] = "target_exists"
                        item["suggested_target"] = target
                    else:
                        item["suggested_target"] = target
                    item["developer_hint_match"] = developer_match(source["developer_hint"], matched[0])
            except Exception as exc:  # preserve per-directory errors in the review report
                item = {**source, "status": "query_failed", "candidate_vns": [],
                        "more": None, "error": str(exc)}
                consecutive_errors += 1
            else:
                consecutive_errors = 0
            if index < len(data["items"]):
                data["items"][index] = item
            else:
                data["items"].append(item)
            data["processed"] = max(data["processed"], index + 1)
            save_progress(args.progress, data)
            if (index + 1) % 20 == 0 or index + 1 == len(todo):
                print(f"processed {data['processed']}/{len(todo)}", flush=True)
            if consecutive_errors >= 5:
                data["paused"] = True
                data["pause_reason"] = "5 consecutive VNDB/network errors; stopped to avoid repeated requests"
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
        print(f"Bulk preview failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"complete": data["complete"], "processed": data["processed"],
                      "summary": data["summary"], "output": str(args.output)}, ensure_ascii=False))
    return 0 if data["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
