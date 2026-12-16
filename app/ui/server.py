#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""中小学知识图谱（本地版）· 本机档案服务。

形态边界（2026-12-16 原作者书面同意 + 4 项附加条件）：
- 只监听飞牛统一网关转发的 Unix Domain Socket（${TRIM_APPDEST}/app.sock），
  **不创建任何 TCP 监听**（不创建 TCP 套接字、不绑定 IP 端口）。
- 身份只取自飞牛统一网关注入的请求头 `X-Trim-Userid`；不接受 query / body /
  其他请求头传入的用户身份。缺失、重复或格式非法的头一律 401，不提供匿名兜底。
- 落盘范围仅「孩子档案 + 诊断记录」一份 JSON：按 uid 分文件存于
  `${DATA_DIR}/archive/children-<uid>.json`；目录 0700、文件 0600；临时文件
  + fsync + os.replace 原子写入；不写应用数据目录以外的位置，不出网。
- 服务不读取/写入错题本、盲区、冲刺计划、试卷设置等其他本地数据。
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from socketserver import ThreadingMixIn, UnixStreamServer
from urllib.parse import unquote, urlsplit

PREFIX = os.environ.get("GATEWAY_PREFIX", "/app/cn-math-taxonomy").rstrip("/")
WWW_DIR = os.path.realpath(
    os.environ.get("WWW_DIR")
    or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "www")
)
SOCKET_PATH = os.environ.get("SOCKET_PATH") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "app.sock"
)
DATA_DIR = os.environ.get("DATA_DIR") or os.environ.get("TRIM_PKGVAR") or ""
if not DATA_DIR:
    sys.stderr.write("FATAL: DATA_DIR / TRIM_PKGVAR 未设置，拒绝启动。\n")
    sys.exit(1)

ARCHIVE_DIR = os.path.join(DATA_DIR, "archive")
MAX_BODY = 10 * 1024 * 1024  # 单份档案上限 10 MB（与前端备份上限一致）
MAX_CHILDREN = 8
MAX_RECORDS_PER_CHILD = 500
SUBJECTS = {
    "math", "chinese", "science", "morality", "history", "geography",
    "biology", "chemistry", "english", "physics",
}
UID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
DANGEROUS_KEYS = {"__proto__", "constructor", "prototype"}
STORE_LOCK = threading.Lock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def archive_path(uid):
    return os.path.join(ARCHIVE_DIR, "children-%s.json" % uid)


def ensure_archive_dir():
    os.makedirs(ARCHIVE_DIR, mode=0o700, exist_ok=True)
    if os.path.islink(ARCHIVE_DIR) or not os.path.isdir(ARCHIVE_DIR):
        raise ApiError(500, "storage_error", "archive dir invalid")
    try:
        os.chmod(ARCHIVE_DIR, 0o700)
    except OSError:
        pass


def check_safe_tree(value, depth=0):
    """拒绝原型污染键、异常深度/体量与不可序列化值。"""
    if depth > 12:
        raise ApiError(400, "invalid_archive", "档案嵌套过深。")
    if isinstance(value, dict):
        if len(value) > 5000:
            raise ApiError(400, "invalid_archive", "档案对象字段过多。")
        for k, v in value.items():
            if (not isinstance(k, str)) or (len(k) > 256) or (k in DANGEROUS_KEYS):
                raise ApiError(400, "invalid_archive", "档案包含不允许的字段。")
            check_safe_tree(v, depth + 1)
    elif isinstance(value, list):
        if len(value) > 5000:
            raise ApiError(400, "invalid_archive", "档案列表过长。")
        for x in value:
            check_safe_tree(x, depth + 1)
    elif isinstance(value, str):
        if len(value) > 200000:
            raise ApiError(400, "invalid_archive", "档案文本过长。")
    elif isinstance(value, bool) or value is None:
        return
    elif isinstance(value, (int, float)):
        return
    else:
        raise ApiError(400, "invalid_archive", "档案包含不支持的数据类型。")


def validate_archive(profiles, records):
    """校验范围仅限「孩子档案 + 诊断记录」结构；不存任何其他数据。"""
    if not isinstance(profiles, dict) or profiles.get("v") != 1:
        raise ApiError(400, "invalid_archive", "孩子档案格式不正确。")
    if not isinstance(records, dict):
        raise ApiError(400, "invalid_archive", "诊断记录格式不正确。")
    check_safe_tree(profiles)
    check_safe_tree(records)
    children = profiles.get("children")
    if not isinstance(children, list) or len(children) > MAX_CHILDREN:
        raise ApiError(400, "invalid_archive", "孩子档案数量不正确。")
    ids = set()
    for c in children:
        if not isinstance(c, dict):
            raise ApiError(400, "invalid_archive", "孩子资料格式不正确。")
        cid = c.get("id")
        if not isinstance(cid, str) or not ID_RE.match(cid) or cid in ids:
            raise ApiError(400, "invalid_archive", "孩子档案标识不正确。")
        name = c.get("name")
        if not isinstance(name, str) or not (0 < len(name) <= 64):
            raise ApiError(400, "invalid_archive", "孩子昵称不正确。")
        if not isinstance(c.get("grade"), str) or len(c["grade"]) > 32:
            raise ApiError(400, "invalid_archive", "年级字段不正确。")
        if not isinstance(c.get("textbook"), str) or len(c["textbook"]) > 32:
            raise ApiError(400, "invalid_archive", "教材版本字段不正确。")
        if not isinstance(c.get("createdAt"), str) or len(c["createdAt"]) > 64:
            raise ApiError(400, "invalid_archive", "创建时间字段不正确。")
        ids.add(cid)
    cur = profiles.get("current")
    if cur is not None and (not isinstance(cur, str) or cur not in ids):
        raise ApiError(400, "invalid_archive", "当前孩子字段不正确。")
    if len(records) > 64:
        raise ApiError(400, "invalid_archive", "诊断记录数量不正确。")
    for cid, arr in records.items():
        if cid not in ids or not isinstance(arr, list) or len(arr) > MAX_RECORDS_PER_CHILD:
            raise ApiError(400, "invalid_archive", "诊断记录结构不正确。")
        for r in arr:
            if not isinstance(r, dict):
                raise ApiError(400, "invalid_archive", "诊断记录格式不正确。")
            key = r.get("key")
            if not isinstance(key, str) or not (0 < len(key) <= 256):
                raise ApiError(400, "invalid_archive", "诊断记录标识不正确。")
            if r.get("subject") not in SUBJECTS:
                raise ApiError(400, "invalid_archive", "诊断记录学科不正确。")
            if not isinstance(r.get("savedAt"), str) or len(r["savedAt"]) > 64:
                raise ApiError(400, "invalid_archive", "诊断记录时间不正确。")


def read_archive(uid):
    """读取当前 uid 的档案；不存在返回 None。文件损坏时显式报错，不静默覆盖。"""
    path = archive_path(uid)
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ApiError(500, "archive_unreadable", "服务器上的档案文件无法读取。")
    if not isinstance(doc, dict) or doc.get("schema") != 1:
        raise ApiError(500, "archive_unreadable", "服务器上的档案文件格式异常。")
    validate_archive(doc.get("profiles"), doc.get("records"))
    try:
        rev = int(doc.get("revision", 0))
    except (TypeError, ValueError):
        raise ApiError(500, "archive_unreadable", "服务器上的档案版本号异常。")
    return {
        "revision": rev,
        "updatedAt": doc.get("updatedAt") or "",
        "profiles": doc["profiles"],
        "records": doc["records"],
    }


def write_archive_atomic(uid, profiles, records, revision):
    ensure_archive_dir()
    path = archive_path(uid)
    doc = {
        "schema": 1,
        "revision": revision,
        "updatedAt": now_iso(),
        "profiles": profiles,
        "records": records,
    }
    payload = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_BODY:
        raise ApiError(413, "too_large", "档案超过 10 MB 上限，未保存。")
    tmp = os.path.join(
        ARCHIVE_DIR,
        ".children-%s.json.tmp.%d.%d" % (uid, os.getpid(), int(time.time() * 1000)),
    )
    fd = None
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "wb") as f:
            fd = None
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        dirfd = os.open(ARCHIVE_DIR, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        except OSError:
            pass
        finally:
            os.close(dirfd)
    except OSError:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise ApiError(500, "storage_error", "档案写入失败。")
    return doc["updatedAt"]


class Server(ThreadingMixIn, UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "cnmath-local"
    sys_version = ""
    timeout = 60

    # ---------- 基础响应 ----------
    def log_message(self, fmt, *args):
        try:
            sys.stdout.write("%s %s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), fmt % args))
            sys.stdout.flush()
        except Exception:
            pass

    def address_string(self):
        return "unix"

    def _send(self, status, content_type, body, cache="no-store", extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        self.close_connection = True

    def _json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send(status, "application/json; charset=utf-8", body)

    def _api_error(self, status, code, message, **extra):
        payload = {"ok": False, "code": code, "error": message}
        payload.update(extra)
        self._json(status, payload)

    # ---------- 身份：只信网关转发的 X-Trim-Userid ----------
    def _gateway_uid(self):
        values = self.headers.get_all("X-Trim-Userid") or []
        if len(values) != 1:
            return None
        uid = values[0].strip()
        if not UID_RE.fullmatch(uid):
            return None
        return uid

    def _require_same_origin_mutation(self):
        """写操作必须带同源脚本自定义头；有 Origin 时必须与 Host 一致（防 CSRF）。"""
        if self.headers.get("X-CNM-Request") != "children-sync":
            raise ApiError(403, "forbidden", "请求来源不允许。")
        origin = self.headers.get("Origin")
        if origin:
            host = self.headers.get("Host") or ""
            try:
                o = urlsplit(origin)
                o_host = (o.hostname or "").lower()
                h_host = (urlsplit("//" + host).hostname or "").lower()
                # 飞牛统一网关转发到本机 Socket 时会把 Host 的端口去掉
                # （浏览器 Origin 仍是 http://nas:5666，应用收到的 Host 是 nas），
                # 因此只比对主机名；跨站仍因主机名不同被拒，加上自定义头需 CORS 预检。
                ok = (o.scheme in ("http", "https")
                      and bool(o_host) and bool(h_host) and o_host == h_host)
            except Exception:
                ok = False
            if not ok:
                raise ApiError(403, "forbidden", "跨站请求被拒绝。")

    # ---------- 入口分发 ----------
    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_POST(self):
        self._dispatch("POST")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_OPTIONS(self):
        # 不提供 CORS：明确拒绝跨域预检，不返回任何 Allow-Origin。
        self._api_error(405, "method_not_allowed", "不支持跨域请求。")

    def _dispatch(self, method):
        try:
            path = urlsplit(self.path).path
        except Exception:
            self._send(400, "text/plain; charset=utf-8", "400 Bad Request")
            return
        if path == PREFIX:
            # 入口地址不带尾斜杠时必须 301 到带斜杠版本：否则页面内相对路径
            # （assets/site.css 等）会解析成 /app/assets/...，样式与脚本全部 404。
            if method in ("GET", "HEAD"):
                q = urlsplit(self.path).query
                loc = PREFIX + "/" + (("?" + q) if q else "")
                self._send(301, "text/plain; charset=utf-8", "Moved Permanently",
                           extra_headers={"Location": loc})
            else:
                self._api_error(405, "method_not_allowed", "不支持的请求方法。")
            return
        if path.startswith(PREFIX + "/"):
            sub = path[len(PREFIX):]
        else:
            sub = path
        try:
            if sub == "/api/children" or sub.startswith("/api/"):
                self._handle_api(method, sub)
                return
            if method in ("GET", "HEAD"):
                self._serve_static(sub, method)
                return
            self._api_error(405, "method_not_allowed", "不支持的请求方法。")
        except ApiError as e:
            self._api_error(e.status, e.code, e.message)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # 不把内部细节返回给前端
            self.log_message("internal error: %r", e)
            try:
                self._api_error(500, "internal_error", "服务内部错误。")
            except Exception:
                pass

    # ---------- API ----------
    def _handle_api(self, method, sub):
        if sub != "/api/children":
            raise ApiError(404, "not_found", "接口不存在。")
        uid = self._gateway_uid()
        if not uid:
            # 只信任统一网关转发的头；没有或非法 = 未授权，绝不降级到共享/匿名身份。
            self.close_connection = True
            raise ApiError(401, "unauthorized", "未识别到飞牛登录用户。")
        if method == "GET":
            self._api_get(uid)
        elif method == "PUT":
            self._require_same_origin_mutation()
            self._api_put(uid)
        elif method == "DELETE":
            self._require_same_origin_mutation()
            self._api_delete(uid)
        else:
            self._api_error(405, "method_not_allowed", "不支持的请求方法。")

    def _api_get(self, uid):
        with STORE_LOCK:
            doc = read_archive(uid)
        if doc is None:
            self._json(200, {"ok": True, "exists": False, "revision": 0})
            return
        self._json(200, {
            "ok": True,
            "exists": True,
            "revision": doc["revision"],
            "updatedAt": doc["updatedAt"],
            "profiles": doc["profiles"],
            "records": doc["records"],
        })

    def _read_json_body(self):
        te = self.headers.get("Transfer-Encoding")
        if te:
            raise ApiError(411, "length_required", "请求体必须提供 Content-Length。")
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            raise ApiError(411, "length_required", "缺少 Content-Length。")
        try:
            n = int(raw_len)
        except ValueError:
            raise ApiError(400, "bad_request", "Content-Length 非法。")
        if n < 0 or n > MAX_BODY:
            raise ApiError(413, "too_large", "档案超过 10 MB 上限。")
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json":
            raise ApiError(415, "unsupported_media_type", "只接受 application/json。")
        data = self.rfile.read(n)
        if len(data) != n:
            raise ApiError(400, "bad_request", "请求体不完整。")
        try:
            body = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "bad_json", "请求体不是有效 JSON。")
        if not isinstance(body, dict):
            raise ApiError(400, "bad_json", "请求体格式不正确。")
        return body

    def _api_put(self, uid):
        body = self._read_json_body()
        if set(body.keys()) - {"baseRevision", "profiles", "records"}:
            raise ApiError(400, "invalid_archive", "请求包含未授权的数据字段。")
        if "profiles" not in body or "records" not in body:
            raise ApiError(400, "invalid_archive", "缺少档案数据。")
        base = body.get("baseRevision")
        if isinstance(base, bool) or not isinstance(base, int) or base < 0:
            raise ApiError(400, "bad_request", "baseRevision 非法。")
        validate_archive(body["profiles"], body["records"])
        with STORE_LOCK:
            current = read_archive(uid)
            current_rev = current["revision"] if current else 0
            if base != current_rev:
                resp = {
                    "ok": False,
                    "code": "conflict",
                    "error": "服务器上的档案已被更新，请先合并。",
                    "revision": current_rev,
                }
                if current:
                    resp.update({
                        "updatedAt": current["updatedAt"],
                        "profiles": current["profiles"],
                        "records": current["records"],
                    })
                self._json(409, resp)
                return
            new_rev = current_rev + 1
            updated_at = write_archive_atomic(uid, body["profiles"], body["records"], new_rev)
        self._json(200, {"ok": True, "revision": new_rev, "updatedAt": updated_at})

    def _api_delete(self, uid):
        with STORE_LOCK:
            path = archive_path(uid)
            deleted = False
            try:
                os.unlink(path)
                deleted = True
            except FileNotFoundError:
                pass
            except OSError:
                raise ApiError(500, "storage_error", "删除档案副本失败。")
            # 顺手清掉可能残留的本 uid 临时文件
            try:
                for name in os.listdir(ARCHIVE_DIR):
                    if name.startswith(".children-%s.json.tmp." % uid):
                        try:
                            os.unlink(os.path.join(ARCHIVE_DIR, name))
                        except OSError:
                            pass
            except OSError:
                pass
        self._json(200, {"ok": True, "deleted": deleted})

    # ---------- 静态文件 ----------
    def _serve_static(self, sub, method):
        try:
            rel = unquote(sub, errors="strict")
        except Exception:
            raise ApiError(400, "bad_path", "非法请求路径。")
        if "\x00" in rel or "\\" in rel:
            raise ApiError(400, "bad_path", "非法请求路径。")
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise ApiError(400, "bad_path", "非法请求路径。")
        fs = os.path.join(WWW_DIR, *parts) if parts else WWW_DIR
        if os.path.isdir(fs):
            if not rel.endswith("/"):
                try:
                    sp = urlsplit(self.path)
                    loc = sp.path + "/" + (("?" + sp.query) if sp.query else "")
                except Exception:
                    loc = rel + "/"
                self._send(301, "text/plain; charset=utf-8", "Moved Permanently",
                           extra_headers={"Location": loc})
                return
            fs = os.path.join(fs, "index.html")
        real = os.path.realpath(fs)
        if not (real == WWW_DIR or real.startswith(WWW_DIR + os.sep)):
            raise ApiError(403, "forbidden", "禁止访问。")
        if not os.path.isfile(real):
            self._send(404, "text/plain; charset=utf-8",
                       "404 Not Found: %s" % rel)
            return
        ext = os.path.splitext(real)[1].lower()
        ctype = MIME.get(ext, "application/octet-stream")
        if ext in (".html", ".htm", ".css", ".js", ".mjs"):
            cache = "no-cache"
        elif ext == ".json":
            cache = "public, max-age=3600"
        else:
            cache = "public, max-age=86400" if ext in (
                ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".woff2") else "public, max-age=3600"
        try:
            size = os.path.getsize(real)
            f = open(real, "rb")
        except OSError:
            self._send(404, "text/plain; charset=utf-8", "404 Not Found: %s" % rel)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            if method != "HEAD":
                while True:
                    chunk = f.read(64 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            f.close()
            self.close_connection = True


def main():
    if not os.path.isdir(WWW_DIR):
        sys.stderr.write("FATAL: WWW_DIR 不存在: %s\n" % WWW_DIR)
        return 1
    ensure_archive_dir()
    sock_dir = os.path.dirname(os.path.abspath(SOCKET_PATH))
    if not os.path.isdir(sock_dir):
        sys.stderr.write("FATAL: Socket 目录不存在: %s\n" % sock_dir)
        return 1
    old_umask = os.umask(0o177)  # 新建 socket/临时文件默认 0600
    try:
        if os.path.exists(SOCKET_PATH) or os.path.islink(SOCKET_PATH):
            os.unlink(SOCKET_PATH)
        srv = Server(SOCKET_PATH, Handler)
        try:
            os.chmod(SOCKET_PATH, 0o600)
        except OSError:
            pass
    finally:
        os.umask(old_umask)

    stopping = threading.Event()

    def on_signal(signum, frame):
        if stopping.is_set():
            return
        stopping.set()
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    sys.stdout.write("%s cnmath-local server listening on unix:%s (www=%s, data=%s)\n" % (
        now_iso(), SOCKET_PATH, WWW_DIR, ARCHIVE_DIR))
    sys.stdout.flush()
    try:
        srv.serve_forever(poll_interval=0.2)
    finally:
        try:
            srv.server_close()
        except Exception:
            pass
        try:
            if os.path.exists(SOCKET_PATH):
                os.unlink(SOCKET_PATH)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
