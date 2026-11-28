"""Portable case-bank schema. Only public fields enter model prompts."""
from __future__ import annotations

import csv
import io
import json
import re

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}\Z")


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} 必须是非空字符串")
    return value


def _id(value, name):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"{name} 必须是 1–100 位字母、数字、点、下划线或短横线，并以字母或数字开头")
    return value


def _unique_list(value, name, *, identifiers=False, allow_empty=False):
    if not isinstance(value, list) or (not value and not allow_empty):
        raise ValueError(f"{name} 必须是{'可为空的' if allow_empty else '非空'}数组")
    check = _id if identifiers else _text
    for item in value:
        check(item, name)
    if len(set(value)) != len(value):
        raise ValueError(f"{name} 包含重复值")
    return value


def _objects(value, name):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} 必须是非空数组")
    seen = set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(f"{name} 各项必须是对象")
        key = _id(item.get("id"), f"{name}.id")
        if key in seen:
            raise ValueError(f"{name} 中有重复 id: {key}")
        seen.add(key)
    return value


def validate_suite(data):
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int or data["schemaVersion"] != 1:
        raise ValueError("需要 schemaVersion=1 的 JSON 题库")
    _id(data.get("id"), "id")
    _text(data.get("title"), "title")
    _text(data.get("instructions"), "instructions")
    choices = _unique_list(data.get("choices"), "choices")
    grading = data.get("grading", "exact")
    if grading not in ("exact", "oneOf"):
        raise ValueError("grading 必须是 exact 或 oneOf")
    required = set()
    for variant in _objects(data.get("variants"), "variants"):
        _text(variant.get("title"), "variant.title")
        keys = _unique_list(variant.get("materials"), "variant.materials", identifiers=True, allow_empty=True)
        required.update(keys)
    if required.intersection({"id", "question", "expected", "accepted"}):
        raise ValueError("资料键不能使用 CSV 保留列 id、question、expected、accepted")
    for case in _objects(data.get("cases"), "cases"):
        _text(case.get("question"), "case.question")
        if case.get("expected") not in choices:
            raise ValueError(f"{case['id']} 的 expected 必须属于 choices")
        materials = case.get("materials")
        if not isinstance(materials, dict):
            raise ValueError("case.materials 必须是一个资料字典")
        for key, value in materials.items():
            _id(key, "资料键")
            _text(value, "资料内容")
        missing = required.difference(materials)
        if missing:
            raise ValueError(f"{case['id']} 缺少资料 {sorted(missing)}")
        if grading == "oneOf":
            accepted = _unique_list(case.get("accepted"), "case.accepted")
            if case["expected"] not in accepted or not set(accepted).issubset(choices):
                raise ValueError("accepted 必须包含 expected，且每个值都属于 choices")
        elif "accepted" in case:
            raise ValueError("多答案题库需声明 grading=oneOf")
    return data


def import_cases_csv(template, text):
    """Replace template cases. Material columns are named after the template's keys."""
    validate_suite(template)
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    keys = list(dict.fromkeys(key for group in template["variants"] for key in group["materials"]))
    columns = ["id", "question", "expected", *keys]
    if template.get("grading") == "oneOf":
        columns.append("accepted")
    if sorted(reader.fieldnames or []) != sorted(columns):
        raise ValueError(f"CSV 表头应为 {', '.join(columns)}（顺序不限）")
    cases = []
    try:
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV 第 {reader.line_num} 行列数与表头不一致")
            case = {k: row[k] for k in ("id", "question", "expected")}
            case["materials"] = {k: row[k] for k in keys}
            if "accepted" in columns:
                case["accepted"] = json.loads(row["accepted"])
            cases.append(case)
    except csv.Error as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行格式无效") from exc
    return validate_suite({**template, "cases": cases})


def build_prompt(suite, case, variant):
    parts = [suite["instructions"], case["question"]]
    parts.extend(case["materials"][key] for key in variant["materials"])
    choices = json.dumps(suite["choices"], ensure_ascii=False)
    parts.append('请从以下选项中选择一个，原样填入仅含 "answer" 的 JSON 对象，不要输出其他文字。选项：' + choices)
    return "\n\n".join(parts)


def _unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("JSON 包含重复字段")
    return value


def load_suite_json(text):
    return validate_suite(json.loads(text, object_pairs_hook=_unique_fields))


def parse_answer(content, choices):
    try:
        value = json.loads(content, object_pairs_hook=_unique_fields)
    except (ValueError, TypeError):
        return None
    if not isinstance(value, dict) or set(value) != {"answer"} or value["answer"] not in choices:
        return None
    return value["answer"]
