#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本机档案服务自测（需在 Linux / 支持 AF_UNIX 的环境运行）。

用法：python3 tools/test_server.py [--server app/ui/server.py]
覆盖：
- 静态文件分发（网关前缀 / 根路径）、MIME 与缓存头、目录穿越拒绝
- 身份只认 X-Trim-Userid：缺失/非法/重复 → 401；不读其他身份头/query/body
- 写操作同源头校验；载荷范围校验（拒绝多余字段与原型污染键）
- 读写、revision 冲突 409、按 uid 隔离分文件、0700/0600 权限、原子写
- 超 10 MB 拒绝（413）、DELETE 幂等、停止后清理 socket
"""
import argparse
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOST = "10.0.0.1:5666"
PREFIX = "/app/cn-math-taxonomy"
failures = []


def check(cond, msg):
    if cond:
        print("  PASS", msg)
    else:
        failures.append(msg)
        print("  FAIL", msg)


def raw(sock_path, method, path, headers=None, body=None, host=HOST):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(10)
    s.connect(sock_path)
    hdrs = {"Host": host, "Connection": "close"}
    if headers:
        hdrs.update(headers)
    if body is not None and isinstance(body, (dict, list)):
        body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    if body is not None and isinstance(body, str):
        body = body.encode("utf-8")
    if body is not None:
        hdrs["Content-Length"] = str(len(body))
    lines = ["%s %s HTTP/1.1" % (method, path),]
    for k, v in hdrs.items():
        lines.append("%s: %s" % (k, v))
    data = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + (body or b"")
    s.sendall(data)
    resp = http.client.HTTPResponse(s, method=method)
    resp.begin()
    out = resp.read() if method != 'HEAD' else b''
    status = resp.status
    rh = {k.lower(): v for k, v in resp.getheaders()}
    resp.close()
    s.close()
    return status, rh, out


def api(sock_path, method, uid="1000", payload=None, extra_hdrs=None):
    h = {"X-CNM-Request": "children-sync"}
    if uid is not None:
        h["X-Trim-Userid"] = uid
    if method in ("PUT", "DELETE"):
        h["Origin"] = "http://" + HOST
    if extra_hdrs:
        h.update(extra_hdrs)
    status, rh, body = raw(sock_path, method, PREFIX + "/api/children", h, payload)
    try:
        js = json.loads(body.decode("utf-8")) if body else None
    except Exception:
        js = None
    return status, rh, js, body


def sample_payload(name="小满"):
    return {
        "profiles": {
            "v": 1, "current": "c1",
            "children": [{
                "id": "c1", "name": name, "grade": "三年级",
                "textbook": "人教版", "createdAt": "2026-12-16T00:00:00.000Z",
            }],
        },
        "records": {
            "c1": [{
                "key": "math|seed|cnm_p1", "subject": "math", "label": "测试",
                "mode": "target", "asked": 2, "targets": ["cnm_p1"], "weak": [],
                "roots": [], "shaky": [], "mastered": ["cnm_p1"],
                "counts": {"weak": 0, "shaky": 0, "mastered": 1, "untested": 0},
                "savedAt": "2026-12-16T01:00:00.000Z",
            }],
        },
    }


def wait_socket(path, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if os.path.exists(path):
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(path)
                s.close()
                return True
            except OSError:
                pass
        time.sleep(0.05)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", default=str(Path(__file__).resolve().parent.parent / "app/ui/server.py"))
    args = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="cnmath-selftest-")
    www = os.path.join(tmp, "www")
    data = os.path.join(tmp, "data")
    sock = os.path.join(tmp, "app.sock")
    os.makedirs(os.path.join(www, "assets"))
    os.makedirs(os.path.join(www, "children"))
    with open(os.path.join(www, "index.html"), "w", encoding="utf-8") as f:
        f.write("<!doctype html><title>首页</title>OK")
    with open(os.path.join(www, "assets", "x.js"), "w", encoding="utf-8") as f:
        f.write("var x=1;")
    with open(os.path.join(www, "children", "index.html"), "w", encoding="utf-8") as f:
        f.write("children")
    env = dict(os.environ)
    env.update({
        "WWW_DIR": www, "DATA_DIR": data, "SOCKET_PATH": sock,
        "GATEWAY_PREFIX": PREFIX, "PYTHONUNBUFFERED": "1",
    })
    proc = subprocess.Popen([sys.executable, args.server], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        check(wait_socket(sock), "Unix Socket 启动就绪")
        if not os.path.exists(sock):
            print(proc.stdout.read().decode("utf-8", "replace"))
            return 1
        check((os.stat(sock).st_mode & 0o777) == 0o600, "socket 权限 0600")

        # ---- 静态文件 ----
        st, rh, b = raw(sock, "GET", "/")
        check(st == 200 and b"OK" in b and rh.get("cache-control") == "no-cache", "根路径静态首页 200 + no-cache")
        st, rh, b = raw(sock, "GET", PREFIX + "/assets/x.js")
        check(st == 200 and b"var x=1;" in b and "javascript" in rh.get("content-type", ""), "网关前缀静态 JS 200")
        st, rh, b = raw(sock, "GET", PREFIX + "/children")
        check(st == 301 and rh.get("location", "").startswith(PREFIX + "/children/"), "目录无斜杠 301")
        st, rh, b = raw(sock, "GET", PREFIX)
        check(st == 301 and rh.get("location") == PREFIX + "/",
              "入口无尾斜杠 301 补斜杠（否则相对资源解析到 /app/assets 404）")
        st, rh, b = raw(sock, "GET", PREFIX + "?from=home")
        check(st == 301 and rh.get("location") == PREFIX + "/?from=home", "入口 301 保留查询串")
        st, rh, b = raw(sock, "GET", PREFIX + "/children/")
        check(st == 200 and b == b"children", "子目录 index.html 200")
        st, rh, b = raw(sock, "GET", PREFIX + "/../server.py")
        check(st == 400, "明文 ../ 目录穿越 400")
        st, rh, b = raw(sock, "GET", PREFIX + "/%2e%2e/%2e%2e/etc/passwd")
        check(st == 400, "URL 编码穿越 400")
        st, rh, b = raw(sock, "GET", PREFIX + "/no-such-file")
        check(st == 404, "不存在文件 404")
        st, rh, b = raw(sock, "HEAD", PREFIX + "/")
        check(st == 200 and b == b"", "HEAD 无响应体")

        # ---- 身份校验 ----
        st, rh, js, _ = api(sock, "GET", uid=None)
        check(st == 401 and js and js.get("ok") is False, "缺少 X-Trim-Userid → 401")
        st, rh, js, _ = api(sock, "GET", uid="../evil")
        check(st == 401, "非法 X-Trim-Userid → 401")
        st, rh, b = raw(sock, "GET", PREFIX + "/api/children", {"X-Trim-Username": "angel"})
        check(st == 401, "只有 X-Trim-Username 不认 → 401")
        # 重复头
        st, rh, b = raw(sock, "GET", PREFIX + "/api/children", None,
                        None)
        # (raw() 的 dict 无法重复头；单独发原始请求)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(sock)
        s.sendall(("GET %s/api/children HTTP/1.1\r\nHost: %s\r\n"
                   "X-Trim-Userid: 1000\r\nX-Trim-Userid: 1001\r\nConnection: close\r\n\r\n"
                   % (PREFIX, HOST)).encode())
        resp = http.client.HTTPResponse(s)
        resp.begin()
        resp.read()
        check(resp.status == 401, "重复 X-Trim-Userid → 401")
        resp.close(); s.close()
        st, rh, js, _ = api(sock, "GET", uid="1000")
        check(st == 200 and js.get("exists") is False and js.get("revision") == 0, "首次 GET：不存在，revision 0")

        # ---- 写操作来源校验 ----
        st, rh, js, _ = api(sock, "PUT", extra_hdrs={"X-CNM-Request": "wrong"}, payload={"baseRevision": 0, **sample_payload()})
        check(st == 403, "缺少正确 X-CNM-Request → 403")
        st, rh, js, _ = api(sock, "PUT", extra_hdrs={"Origin": "http://evil.example"}, payload={"baseRevision": 0, **sample_payload()})
        check(st == 403, "跨站 Origin → 403")
        st, rh, b = raw(sock, "PUT", PREFIX + "/api/children",
                        {"X-Trim-Userid": "1000", "X-CNM-Request": "children-sync",
                         "Origin": "http://10.0.0.1:5666", "Content-Type": "application/json"},
                        "{}", host="10.0.0.1")
        check(st == 400, "网关剥掉 Host 端口后同源判定通过（Origin 带端口）→ 载荷校验 400 而非 403")
        st, rh, b = raw(sock, "PUT", PREFIX + "/api/children",
                        {"X-Trim-Userid": "1000", "X-CNM-Request": "children-sync", "Content-Type": "text/plain"},
                        "{}")
        check(st == 415, "非 JSON Content-Type → 415")

        # ---- 载荷范围校验 ----
        bad1 = {"baseRevision": 0, **sample_payload()}
        bad1["extra"] = "错题本数据"
        st, rh, js, _ = api(sock, "PUT", payload=bad1)
        check(st == 400, "PUT 多余字段（范围外数据）→ 400")
        bad2 = {"baseRevision": 0, **sample_payload()}
        bad2["profiles"]["__proto__"] = {"polluted": True}
        st, rh, js, _ = api(sock, "PUT", payload=bad2)
        check(st == 400, "原型污染键 → 400")
        bad3 = {"baseRevision": 0, **sample_payload()}
        bad3["records"]["c1"][0]["subject"] = "politics"
        st, rh, js, _ = api(sock, "PUT", payload=bad3)
        check(st == 400, "未知学科记录 → 400")

        # ---- 正常读写 ----
        st, rh, js, _ = api(sock, "PUT", payload={"baseRevision": 0, **sample_payload("小满")})
        check(st == 200 and js.get("ok") is True and js.get("revision") == 1, "PUT 首次写入 → revision 1")
        apath = os.path.join(data, "archive", "children-1000.json")
        check(os.path.isfile(apath), "档案落盘于 archive/children-1000.json")
        check((os.stat(apath).st_mode & 0o777) == 0o600, "档案文件权限 0600")
        check((os.stat(os.path.join(data, "archive")).st_mode & 0o777) == 0o700, "档案目录权限 0700")
        check(not any(n.startswith(".children-") for n in os.listdir(os.path.join(data, "archive"))),
              "原子写后无残留临时文件")

        st, rh, js, _ = api(sock, "GET")
        check(st == 200 and js.get("exists") is True and js.get("revision") == 1 and
              js["profiles"]["children"][0]["name"] == "小满" and len(js["records"]["c1"]) == 1,
              "GET 读回完整数据")
        check(rh.get("cache-control") == "no-store", "API 响应 no-store")

        # 冲突
        payload2 = {"baseRevision": 0, **sample_payload("小满2")}
        st, rh, js, _ = api(sock, "PUT", payload=payload2)
        check(st == 409 and js.get("code") == "conflict" and js.get("revision") == 1 and
              js["profiles"]["children"][0]["name"] == "小满", "过期 baseRevision → 409 返回服务器当前数据")
        st, rh, js, _ = api(sock, "PUT", payload={"baseRevision": 1, **sample_payload("小满2")})
        check(st == 200 and js.get("revision") == 2, "按最新 revision 重试成功 → revision 2")

        # 按 uid 隔离
        st, rh, js, _ = api(sock, "GET", uid="1001")
        check(st == 200 and js.get("exists") is False, "另一 NAS 用户（uid 1001）看不到 uid 1000 档案")
        st, rh, js, _ = api(sock, "PUT", uid="1001", payload={"baseRevision": 0, **sample_payload("别人家")})
        check(st == 200 and js.get("revision") == 1, "uid 1001 独立写入成功")
        st, rh, js, _ = api(sock, "GET", uid="1000")
        check(js["profiles"]["children"][0]["name"] == "小满2", "uid 1000 档案未被 uid 1001 覆盖")
        files = sorted(os.listdir(os.path.join(data, "archive")))
        check(files == ["children-1000.json", "children-1001.json"], "按 uid 分文件存放：%s" % files)

        # 超限
        st, rh, b = raw(sock, "PUT", PREFIX + "/api/children",
                        {"X-Trim-Userid": "1000", "X-CNM-Request": "children-sync",
                         "Origin": "http://" + HOST, "Content-Type": "application/json",
                         "Content-Length": str(10 * 1024 * 1024 + 1)})
        check(st == 413, "超过 10 MB → 413")

        # DELETE
        st, rh, js, _ = api(sock, "DELETE", extra_hdrs={"X-CNM-Request": "wrong"})
        check(st == 403, "DELETE 缺少来源头 → 403")
        st, rh, js, _ = api(sock, "DELETE")
        check(st == 200 and js.get("deleted") is True and not os.path.exists(apath), "DELETE 删除当前 uid 档案")
        check(os.path.exists(os.path.join(data, "archive", "children-1001.json")), "DELETE 不影响其他 uid")
        st, rh, js, _ = api(sock, "GET")
        check(st == 200 and js.get("exists") is False, "DELETE 后 GET 不存在")
        st, rh, js, _ = api(sock, "DELETE")
        check(st == 200 and js.get("deleted") is False, "DELETE 幂等")

        # 源码头只在服务端出现，不落库
        raw_content = open(apath, "rb").read() if os.path.exists(apath) else b""
        check(b"X-Trim" not in raw_content, "档案文件不保存身份头")

        # ---- 已服务不可用测试略；检查源代码不含 TCP 监听 ----
        src = Path(args.server).read_text(encoding="utf-8")
        check("AF_INET" not in src and "HTTPServer" not in src and "TCPServer" not in src,
              "服务端代码不含 TCP 监听实现")
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()
        check(not os.path.exists(sock), "停止后清理 Unix Socket")
        shutil.rmtree(tmp, ignore_errors=True)

    print("\nRESULT=%s（失败 %d 项）" % ("PASS" if not failures else "FAIL", len(failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
