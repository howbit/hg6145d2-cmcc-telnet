#!/usr/bin/env python3
"""
Enable or disable temporary Telnet (root) on FiberHome HG6145D2 (CMCC) ONT.

Workflow (enable):
  1. Check TCP port 23 first; skip CGI if already open to avoid piling up telnetd processes.
  2. GET get_login_user -> sessionid, then POST do_login (all params in POST body).
  3. Re-fetch sessionid via GET get_login_user (verify login_user == 2), then POST set_services (TelnetUrl=1).
  4. Read back via GET get_services to confirm TelnetUrl == "1".
  5. GET /cgi-bin/telnetenable.cgi?telnetenable=1&key=<UPPER_12_HEX_MAC>.
  6. Poll TCP port 23 and print login hint (admin / Fh@<last 6 uppercase hex of MAC>).

Zero third-party dependencies (Python 3.10+ standard library only).
"""

import argparse
import base64
import getpass
import http.cookiejar
import json
import random
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


class HG6145D2Client:
    """Minimal HTTP client for HG6145D2 CMCC /cgi-bin/ajax interface."""

    def __init__(self, host: str, port: int = 80, timeout: float = 10.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.base_url = (
            f"http://{host}" if port == 80 else f"http://{host}:{port}"
        )
        cj = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj)
        )
        self.opener.addheaders = [("User-Agent", "Mozilla/5.0")]

    def ajax_get(self, method: str, params: dict | None = None) -> dict:
        query = {"ajaxmethod": method, "_": str(random.random())}
        if params:
            query.update(params)
        url = f"{self.base_url}/cgi-bin/ajax?{urllib.parse.urlencode(query)}"
        with self.opener.open(url, timeout=self.timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
        return json.loads(text)

    def ajax_post(self, method: str, data: dict) -> dict:
        # Must re-fetch a fresh sessionid before EVERY POST request
        user_info = self.ajax_get("get_login_user")
        session_id = user_info.get("sessionid")
        if not session_id:
            raise RuntimeError(f"未能获取 sessionid，返回内容: {user_info}")

        # ajaxmethod must be placed in POST body, not URL query
        payload = dict(data)
        payload["sessionid"] = session_id
        payload["ajaxmethod"] = method
        payload["_"] = str(random.random())

        body = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/cgi-bin/ajax",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with self.opener.open(req, timeout=self.timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
        return json.loads(text)

    def login(self, username: str, password: str) -> tuple[dict, dict]:
        encoded_password = base64.b64encode(password.encode("utf-8")).decode("ascii")
        login_res = self.ajax_post(
            "do_login",
            {
                "username": username,
                "password": encoded_password,
                "page": "1",
            },
        )
        # Re-read session state (also validates login_user: 2=superadmin, 1=normal user)
        session_info = self.ajax_get("get_login_user")
        return login_res, session_info

    def get_services(self) -> dict:
        return self.ajax_get("get_services")

    def set_telnet_url(self, enabled: bool) -> dict:
        return self.ajax_post(
            "set_services",
            {
                "action": "TelnetUrl",
                "TelnetUrl": "1" if enabled else "0",
            },
        )

    def call_telnetenable_cgi(self, mac_key: str, enable: bool) -> str:
        flag = "1" if enable else "0"
        candidates = [
            f"{self.base_url}/cgi-bin/telnetenable.cgi?telnetenable={flag}&key={mac_key}",
            f"http://{self.host}/cgi-bin/telnetenable.cgi?telnetenable={flag}&key={mac_key}",
        ]
        seen = set()
        last_body = ""
        for url in candidates:
            if url in seen:
                continue
            seen.add(url)
            try:
                with self.opener.open(url, timeout=self.timeout) as resp:
                    last_body = resp.read().decode("utf-8", "replace").strip()
                return last_body
            except Exception as exc:
                print(f"[警告] GET {url} 失败: {exc}", file=sys.stderr)
        return last_body


def normalize_mac(mac: str) -> str:
    """Strip separators and convert to 12 uppercase hex characters."""
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
    if len(cleaned) != 12:
        raise ValueError("MAC 地址格式无效，应包含 12 位十六进制字符（例如 AABBCCDDEEFF）。")
    return cleaned


def is_port_open(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_for_port(host: str, port: int, expect_open: bool, retries: int = 5, interval: float = 0.5) -> bool:
    for _ in range(retries):
        if is_port_open(host, port) == expect_open:
            return True
        time.sleep(interval)
    return is_port_open(host, port) == expect_open


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="开启或关闭移动版烽火/吉比特 HG6145D2 光猫的临时 Telnet 服务。"
    )
    parser.add_argument(
        "-H", "--host", default="192.168.1.1", help="光猫 IP 地址（默认: 192.168.1.1）"
    )
    parser.add_argument(
        "-P", "--port", type=int, default=80, help="光猫 Web 管理端口（默认: 80，部分固件为 8080）"
    )
    parser.add_argument(
        "-u", "--user", default="CMCCAdmin", help="Web 超级管理员账号（默认: CMCCAdmin）"
    )
    parser.add_argument(
        "-p",
        "--password",
        default=None,
        help="Web 超级管理员密码（不指定时将通过终端安全交互输入）",
    )
    parser.add_argument(
        "-m",
        "--mac",
        required=True,
        help="光猫 LAN MAC 地址（支持带冒号/横杠或纯 12 位，脚本会自动去分隔符并转大写）",
    )
    parser.add_argument(
        "--disable",
        action="store_true",
        help="关闭 Telnet：调用 telnetenable=0 停止 telnetd，并将 TelnetUrl 还原为 0",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制调用开启 CGI（即使 23 端口已开放；注意重复调用会堆积 telnetd 进程）",
    )
    parser.add_argument(
        "--telnet-port",
        type=int,
        default=23,
        help="要检测的 Telnet 端口（默认: 23）",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="HTTP 请求超时时间（秒，默认: 10）",
    )
    return parser.parse_args()


def check_login_and_role(client: HG6145D2Client, user: str, password: str) -> bool:
    print(f"[登录] 正在登录 {client.base_url} (账号: {user}) ...")
    login_res, session_info = client.login(user, password)
    login_result = login_res.get("login_result")
    login_user = session_info.get("login_user")
    print(f"       登录响应: login_result={login_result}, 会话角色: login_user={login_user}")

    if login_result != 0:
        hint = "（账号或密码错误）" if login_result == 4 else ""
        print(f"[错误] Web 登录失败{hint}，完整返回: {login_res}", file=sys.stderr)
        return False
    if login_user != 2:
        print(
            "[错误] 当前账号不是超级管理员（login_user!=2，普通用户无法调用 get_services/set_services）。",
            file=sys.stderr,
        )
        return False
    return True


def run_enable(args: argparse.Namespace, mac_key: str, password: str) -> int:
    # Step 0: Check port 23 first to prevent piling up telnetd processes
    if not args.force and is_port_open(args.host, args.telnet_port):
        telnet_pwd = f"Fh@{mac_key[-6:]}"
        print(
            f"[跳过] {args.host}:{args.telnet_port} 已经处于开启状态，"
            "已跳过 CGI 调用以避免堆积多余 telnetd 进程（如需强制执行请加 --force）。"
        )
        print(f"       连接命令: telnet {args.host}")
        print(f"       默认账号: admin")
        print(f"       默认密码: {telnet_pwd}")
        return 0

    client = HG6145D2Client(host=args.host, port=args.port, timeout=args.timeout)

    try:
        if not check_login_and_role(client, args.user, password):
            return 1

        print("[1/4] 正在重新获取 sessionid 并调用 set_services (TelnetUrl=1) ...")
        svc_res = client.set_telnet_url(True)
        if svc_res.get("session_valid") == 0 or not svc_res:
            print(f"[错误] set_services 写入失败，返回: {svc_res}", file=sys.stderr)
            return 1

        print("[2/4] 正在通过 get_services 回读确认 TelnetUrl 状态 ...")
        readback = client.get_services()
        telnet_url_val = readback.get("services", {}).get("TelnetUrl")
        print(f"      回读结果: TelnetUrl={telnet_url_val!r}")
        if telnet_url_val != "1":
            print("[错误] 回读确认失败：TelnetUrl 未变为 '1'，中止调用 CGI。", file=sys.stderr)
            return 1

        print(f"[3/4] 正在调用 /cgi-bin/telnetenable.cgi?telnetenable=1&key={mac_key} ...")
        cgi_res = client.call_telnetenable_cgi(mac_key, enable=True)
        if "无权限" in cgi_res:
            print("[错误] CGI 返回「无权限」，说明 TelnetUrl 门禁未生效。", file=sys.stderr)
            return 1
        if "操作错误" in cgi_res:
            print("[错误] CGI 返回「操作错误」，请检查 12 位大写 MAC (key) 是否正确。", file=sys.stderr)
            return 1
        if "telnet开启" in cgi_res:
            print("      CGI 返回: telnet开启")
        elif cgi_res:
            print(f"      CGI 已响应（长度 {len(cgi_res)} 字节）")
    except urllib.error.URLError as exc:
        print(f"[错误] 无法连接到光猫 Web 服务 ({client.base_url}): {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[错误] 请求执行失败: {exc}", file=sys.stderr)
        return 1

    print(f"[4/4] 正在检测 {args.host}:{args.telnet_port} ...")
    if wait_for_port(args.host, args.telnet_port, expect_open=True, retries=6, interval=0.5):
        telnet_pwd = f"Fh@{mac_key[-6:]}"
        print(f"[成功] {args.host}:{args.telnet_port} 已开启！")
        print(f"       连接命令: telnet {args.host}")
        print(f"       默认账号: admin")
        print(f"       默认密码: {telnet_pwd}")
        return 0

    print(
        f"[失败] {args.host}:{args.telnet_port} 仍未开启，请稍等片刻或确认 MAC 是否为 LAN MAC。",
        file=sys.stderr,
    )
    return 1


def run_disable(args: argparse.Namespace, mac_key: str, password: str) -> int:
    client = HG6145D2Client(host=args.host, port=args.port, timeout=args.timeout)

    try:
        if not check_login_and_role(client, args.user, password):
            return 1

        print("[1/4] 正在通过 get_services 读取 TelnetUrl 并探测端口状态 ...")
        svc_info = client.get_services()
        telnet_url_val = svc_info.get("services", {}).get("TelnetUrl")
        port_open = is_port_open(args.host, args.telnet_port)
        print(f"      当前状态: TelnetUrl={telnet_url_val!r}, 端口 {args.telnet_port}={'OPEN' if port_open else 'CLOSED'}")

        if telnet_url_val == "0" and not port_open:
            print(f"[完成] {args.host}:{args.telnet_port} 已处于关闭状态（TelnetUrl=0 且端口未开放），无需调用 CGI。")
            return 0

        if telnet_url_val != "1":
            print("[2/4] 当前 TelnetUrl!=1，先将其置为 1 并回读确认以通过 CGI 门禁 ...")
            client.set_telnet_url(True)
            rb_open = client.get_services().get("services", {}).get("TelnetUrl")
            print(f"      回读结果: TelnetUrl={rb_open!r}")
            if rb_open != "1":
                print("[错误] 无法将 TelnetUrl 置为 1，中止调用关闭 CGI。", file=sys.stderr)
                return 1
        else:
            print("[2/4] 当前 TelnetUrl 已为 '1'，可直接调用关闭 CGI。")

        print(f"[3/4] 正在调用 /cgi-bin/telnetenable.cgi?telnetenable=0&key={mac_key} ...")
        cgi_res = client.call_telnetenable_cgi(mac_key, enable=False)
        if "无权限" in cgi_res:
            print("[错误] CGI 返回「无权限」，TelnetUrl 门禁未通过。", file=sys.stderr)
            return 1
        if "操作错误" in cgi_res:
            print("[错误] CGI 返回「操作错误」，请检查 12 位大写 MAC (key) 是否正确。", file=sys.stderr)
            return 1
        if "telnet关闭" in cgi_res:
            print("      CGI 返回: telnet关闭")
        elif cgi_res:
            print(f"      CGI 已响应（长度 {len(cgi_res)} 字节）")

        print("[4/4] 正在将 TelnetUrl 还原为 0 并回读确认 ...")
        client.set_telnet_url(False)
        rb_close = client.get_services().get("services", {}).get("TelnetUrl")
        print(f"      回读结果: TelnetUrl={rb_close!r}")
        if rb_close != "0":
            print("[错误] 回读确认失败：TelnetUrl 未成功还原为 '0'。", file=sys.stderr)
            return 1
    except urllib.error.URLError as exc:
        print(f"[错误] 无法连接到光猫 Web 服务 ({client.base_url}): {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[错误] 请求执行失败: {exc}", file=sys.stderr)
        return 1

    if wait_for_port(args.host, args.telnet_port, expect_open=False, retries=4, interval=0.5):
        print(f"[成功] {args.host}:{args.telnet_port} 已关闭，TelnetUrl 已回读确认为 0。")
        return 0

    print(f"[警告] {args.host}:{args.telnet_port} 仍处于开放状态，请检查是否仍有残留 telnetd 进程。", file=sys.stderr)
    return 1


def main() -> int:
    args = parse_args()

    try:
        mac_key = normalize_mac(args.mac)
    except ValueError as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        return 2

    # If enabling and port is already open (and not --force), no password needed
    if not args.disable and not args.force and is_port_open(args.host, args.telnet_port):
        return run_enable(args, mac_key, "")

    password = args.password
    if password is None:
        password = getpass.getpass(f"请输入 {args.user}@{args.host}:{args.port} 的 Web 超密: ")

    if args.disable:
        return run_disable(args, mac_key, password)
    return run_enable(args, mac_key, password)


if __name__ == "__main__":
    sys.exit(main())
