#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时校验：路由双向比对 + OpenAPI 3.0 结构完整性。用后即删。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# router.go 中已被注释、但按用户要求保留契约条目的路由
INTENTIONALLY_EXTRA = {("get", "/test/login")}

methods = ("get", "post", "put", "delete", "patch")

# ---------- 1. 从 router.go 解析真实路由 ----------
src = (ROOT / "router" / "router.go").read_text(encoding="utf-8")
prefix, routes = {}, set()
group_re = re.compile(r'(\w+)\s*:=\s*(\w+)\.Group\("([^"]*)"\)')
verb_re = re.compile(r'(\w+)\.(GET|POST|PUT|DELETE|PATCH)\("([^"]*)"')
for line in src.splitlines():
    line = line.strip()
    if line.startswith("//"):
        continue
    m = group_re.search(line)
    if m:
        var, parent, seg = m.group(1), m.group(2), m.group(3)
        prefix[var] = (prefix.get(parent) or "") + seg
        continue
    m = verb_re.search(line)
    if m:
        var, verb, seg = m.group(1), m.group(2).lower(), m.group(3)
        full = (prefix.get(var) or "") + seg
        if not full.startswith("/api"):
            print("[FAIL] 路由不在 /api 下: %s" % full)
            sys.exit(1)
        routes.add((verb, re.sub(r":(\w+)", r"{\1}", full[len("/api"):]) or "/"))

# ---------- 2. spec ----------
spec = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
schemas = spec["components"]["schemas"]
spec_ops = {(m, p) for p, item in spec["paths"].items() for m in methods if m in item}

errors = []


def check(cond, msg):
    if not cond:
        errors.append(msg)


check(spec["openapi"] == "3.0.3", "openapi 版本应为 3.0.3")
for name in ("cookieAuth", "sessionIdAuth"):
    check(name in spec["components"]["securitySchemes"], "缺少 securityScheme %s" % name)

for label in sorted(routes - spec_ops):
    errors.append("router.go 有而 spec 缺失: %s %s" % (label[0].upper(), label[1]))
for label in sorted(spec_ops - routes - INTENTIONALLY_EXTRA):
    errors.append("spec 有而 router.go 没有: %s %s" % (label[0].upper(), label[1]))
for label in sorted(spec_ops - routes):
    if label not in INTENTIONALLY_EXTRA:
        continue
    op = spec["paths"][label[1]][label[0]]
    check(op.get("deprecated") is True, "故意保留的 %s 未标记 deprecated" % label[1])
    check(op.get("x-enabled") is False, "故意保留的 %s 未标记 x-enabled=false" % label[1])

ops = 0
for path, item in spec["paths"].items():
    tmpl = set(re.findall(r"\{(\w+)\}", path))
    for m in methods:
        op = item.get(m)
        if op is None:
            continue
        ops += 1
        label = "%s %s" % (m.upper(), path)
        check("security" in op, "%s 缺少 security" % label)
        check(bool(op.get("tags")), "%s 缺少 tags" % label)
        check(bool(op.get("operationId")), "%s 缺少 operationId" % label)

        declared = set()
        for prm in op.get("parameters", []):
            check("name" in prm and "in" in prm, "%s 参数缺少 name/in" % label)
            check("schema" in prm, "%s 参数 %s 缺少 schema" % (label, prm.get("name")))
            if prm.get("in") == "path":
                declared.add(prm["name"])
                check(prm.get("required") is True, "%s 路径参数 %s 须 required" % (label, prm["name"]))
        for pname in tmpl - declared:
            errors.append("%s 路径模板 {%s} 未声明 path 参数" % (label, pname))
        for pname in declared - tmpl:
            errors.append("%s 声明了不存在的路径参数 %s" % (label, pname))

        body = op.get("requestBody")
        if body is not None:
            for ctype, media in body.get("content", {}).items():
                sch = media.get("schema", {})
                for req in sch.get("required", []):
                    check(req in sch.get("properties", {}),
                          "%s %s required 字段 %s 不在 properties 中" % (label, ctype, req))

        responses = op.get("responses") or {}
        check(bool(responses), "%s 无 responses" % label)
        for code, resp in responses.items():
            check(re.fullmatch(r"[1-5]\d\d", code), "%s 状态码非法: %s" % (label, code))
            check(bool(resp.get("description")), "%s 响应 %s 缺少 description" % (label, code))

for name, sch in schemas.items():
    if "$ref" in sch and "nullable" in sch:
        errors.append("schema %s 在 $ref 旁使用 nullable（3.0 中会被忽略）" % name)
    for req in sch.get("required", []):
        if "properties" in sch:
            check(req in sch["properties"], "schema %s required %s 不在 properties 中" % (name, req))

if errors:
    for e in errors:
        print("[FAIL] " + e)
    print("校验失败：%d 个问题" % len(errors))
    sys.exit(1)

print("路由比对通过：router.go %d 条 + 1 条已注释条目 = spec %d 个 operation"
      % (len(routes), len(spec_ops)))
print("结构校验通过：%d 个 operation，%d 个 schema" % (ops, len(schemas)))
