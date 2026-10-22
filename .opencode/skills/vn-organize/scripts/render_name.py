#!/usr/bin/env python3
"""Render one custom basename. Never modify the game library or configuration."""

import argparse
import json
import re
import string
import sys
from pathlib import Path

FIELDS = frozenset(
    ("developer", "date", "title", "vid", "platform", "group", "patch_date", "language")
)
CHAR_MAP = str.maketrans(
    {":": "：", "?": "？", "/": "／", "\\": "＼", "*": "＊", '"': "”",
     "<": "《", ">": "》", "|": "｜"}
)
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "naming.json"


def validate_basename(name, windows_compatible=True):
    if not name or name in (".", ".."):
        raise ValueError("名称不能为空或为 . / ..")
    if "/" in name or any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ValueError("名称不能包含路径分隔符、NUL 或控制字符")
    if len(name.encode("utf-8")) > 255:
        raise ValueError("名称超过保守的 255 UTF-8 字节限制，请缩短模板；不会自动截断")
    if windows_compatible:
        if re.search(r'[:?\\*"<>|]', name):
            raise ValueError("模板固定文本或后缀包含 Windows 非法字符")
        if name.endswith((" ", ".")):
            raise ValueError("兼容模式下名称不能以空格或点结尾")
        stem = name.split(".", 1)[0].upper()
        if stem in ("CON", "PRN", "AUX", "NUL", "CLOCK$") or re.fullmatch(
            r"(?:COM|LPT)[1-9¹²³]", stem
        ):
            raise ValueError("兼容模式下不能使用 Windows 设备保留名")


def render_name(template, data, *, sanitize=True, unknown="NO DATA",
                omit_empty_brackets=True, suffix=""):
    if not isinstance(template, str) or not isinstance(unknown, str):
        raise ValueError("模板和 unknown 必须是字符串")
    if not isinstance(data, dict):
        raise ValueError("元数据必须是 JSON 对象")
    if not isinstance(suffix, str):
        raise ValueError("后缀必须是字符串")
    unknown_keys = set(data) - FIELDS
    if unknown_keys:
        raise ValueError("不支持的元数据变量：" + ", ".join(sorted(unknown_keys)))
    parts = []
    for literal, field, spec, conversion in string.Formatter().parse(template):
        parts.append(literal)
        if field is None:
            continue
        if field not in FIELDS or spec or conversion is not None:
            raise ValueError(f"不支持的变量/格式：{{{field}}}；只允许八个 GUI 变量")
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"变量 {field} 必须是字符串或 null")
        value = (value or "").strip()
        if not value:
            value = "" if field == "patch_date" else unknown
        parts.append(value.translate(CHAR_MAP) if sanitize else value)
    name = "".join(parts)
    if omit_empty_brackets:
        name = re.sub(r"\[\s*\]", "", name)
    name += suffix
    validate_basename(name, windows_compatible=sanitize)
    return name


def choose_template(config, kind, preset=None, override=None):
    if override is not None:
        return override
    selected = preset if preset is not None else config.get("active_template")
    templates = config.get("templates")
    if not isinstance(templates, list) or not selected:
        raise ValueError("配置必须包含 templates 数组和活动模板名称")
    names = set()
    result = None
    for item in templates:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("每个模板必须有字符串 name")
        if item["name"] in names:
            raise ValueError("预设名称重复：" + item["name"])
        names.add(item["name"])
        if item["name"] == selected:
            result = item.get(kind)
    if not isinstance(result, str):
        raise ValueError(f"找不到预设 {selected!r} 的 {kind} 模板")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="已解析的八个字段 JSON")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--kind", choices=("folder", "archive"), default="folder")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--preset", help="使用指定保存模板")
    selection.add_argument("--template", help="本次临时模板，不保存配置")
    parser.add_argument("--suffix", default="", help="保留的扩展名/完整分卷后缀")
    parser.add_argument("--no-sanitize", action="store_true", help="关闭 Windows 字符替换")
    args = parser.parse_args(argv)
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        data = json.loads(args.data.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("配置必须是 JSON 对象")
        for key in ("sanitize", "omit_empty_brackets"):
            if key in config and not isinstance(config[key], bool):
                raise ValueError(f"配置 {key} 必须是布尔值")
        template = choose_template(config, args.kind, args.preset, args.template)
        name = render_name(
            template, data,
            sanitize=config.get("sanitize", True) and not args.no_sanitize,
            unknown=config.get("unknown", "NO DATA"),
            omit_empty_brackets=config.get("omit_empty_brackets", True),
            suffix=args.suffix,
        )
        print(name)
    except (OSError, ValueError, UnicodeError) as exc:
        print(f"命名失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
