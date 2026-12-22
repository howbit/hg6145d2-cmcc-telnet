# HG6145D2（中国移动）Telnet 开启/关闭工具

用于一键开启或关闭中国移动定制版烽火 / 吉比特 **HG6145D2** 光猫的临时 Telnet（root）服务。

> 部分地区的移动定制固件在 Web 前端隐藏了 `telnetSwitch_CM.html` 开关菜单：直接访问 `/cgi-bin/telnetenable.cgi` 会提示“无权限”，访问 `/telnet` 会返回 `400 Bad Request`。  
> 本工具通过 `/cgi-bin/ajax` 以超密将 `TelnetUrl` 置为 `1` 并回读确认，随后直接访问 `/cgi-bin/telnetenable.cgi?telnetenable=1&key=<LAN_MAC>` 启动 `telnetd`（已实测此固件不需要 Referer 或 Cookie）。

## 环境要求

- Python 3.10+（无任何第三方依赖，仅使用 Python 标准库）
- 已知该光猫的 **Web 超级管理员账号与密码**（通常账号为 `CMCCAdmin`）
- 已知该光猫的 **LAN MAC 地址**（12 位十六进制）

## 账号与密码说明

请区分以下三套账号密码：

1. **Web 超级管理员（本工具必需）**
   - 账号通常为 `CMCCAdmin`，登录后会话角色为 `login_user=2`（超管），可正常调用 `get_services` / `set_services`。
   - **来源**：不同省份、批次和固件版本各不相同，通常来自光猫出厂预设、运营商下发或装维提供。
2. **Web 普通用户（本工具不需要）**
   - 账号通常为 `user`，对应光猫背面铭牌上的「终端默认配置密码」，登录后会话角色为 `login_user=1`（普通用户）。
   - 该账号权限不足，调用 `get_services` / `set_services` 会被拒绝（返回 `session_valid: 0`），无法用于开启 Telnet。
3. **Telnet / root 登录账号密码**
   - **账号**：`admin`
   - **密码**：`Fh@` + **LAN MAC 后 6 位大写十六进制**（例如 LAN MAC 为 `AA:BB:CC:DD:EE:FF`，则密码为 `Fh@DDEEFF`）
   - 登录成功后即具备 root 权限（`uid=0(root)`）。

## 快速使用

### 方式一：运行 Python 脚本（推荐）

#### 1. 开启 Telnet

终端交互式输入超密（避免密码留在命令历史中）：

```bash
python enable_telnet.py --host 192.168.1.1 --port 80 --mac AA:BB:CC:DD:EE:FF
```

或直接通过命令行传入全部参数（如果管理页在 `8080` 端口，将 `--port` 改为 `8080`）：

```bash
python enable_telnet.py --host 192.168.1.1 --port 8080 --user CMCCAdmin --password "YOUR_SUPER_PASSWORD" --mac AABBCCDDEEFF
```

> 脚本会自动对 `--mac` 去除分隔符并转为大写（`upper()`）：`key` 参数必须是 12 位大写十六进制，Telnet 密码按 LAN MAC 后 6 位大写拼接。

#### 2. 关闭 Telnet

```bash
python enable_telnet.py --host 192.168.1.1 --port 80 --mac AA:BB:CC:DD:EE:FF --disable
```

> **关于关闭门禁**：当 `TelnetUrl=0` 时，直接调用 `telnetenable.cgi?telnetenable=0` 同样会被门禁拦截并返回「无权限」。因此 `--disable` 会按以下三步执行：
> 1. 通过 `get_services` 读取 `TelnetUrl` 并探测 `23` 端口；若 `TelnetUrl=0` 且 `23` 端口未开放，直接报告已是关闭状态并跳过 CGI。
> 2. 否则先确保 `TelnetUrl=1`（若为 `0` 则先写入并回读确认），再调用 `telnetenable.cgi?telnetenable=0&key=<12位大写MAC>` 停止 `telnetd`。
> 3. 将 `TelnetUrl` 写回 `0` 并通过 `get_services` 回读确认，最后验证 `23` 端口已关闭。

#### 参数说明

| 参数 | 简写 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `--host` | `-H` | `192.168.1.1` | 光猫 IP 地址 |
| `--port` | `-P` | `80` | 光猫 Web 管理端口（部分固件为 `8080`） |
| `--user` | `-u` | `CMCCAdmin` | Web 超级管理员账号 |
| `--password` | `-p` | 交互式输入 | Web 超级管理员密码 |
| `--mac` | `-m` | **必填** | 光猫 LAN MAC 地址（支持带冒号或纯 12 位，自动去分隔符转大写） |
| `--disable` | 无 | `False` | 关闭 `telnetd` 并将 `TelnetUrl` 还原为 `0` |
| `--force` | 无 | `False` | 强制重新调用开启 CGI（默认若 `23` 端口已开则跳过） |
| `--telnet-port` | 无 | `23` | 要检测的 Telnet 端口 |
| `--timeout` | 无 | `10.0` | HTTP 请求超时时间（秒） |

### 方式二：浏览器手动开启 / 关闭（无需 Python）

#### 开启步骤
1. 在浏览器中用 `CMCCAdmin` 及超密登录光猫 Web 后台（例如 `http://192.168.1.1/` 或 `http://192.168.1.1:8080/`），停留在主页面 `main_CM.html`。
2. 按 `F12` 打开开发者工具，切换到 **Console（控制台）**，粘贴执行以解锁开关：
   ```javascript
   XHR.post("set_services", { action: "TelnetUrl", TelnetUrl: "1" }, function(r) {
     console.log(r);
   });
   ```
   > 页面自带的 `XHR.post` 会先重新 `GET get_login_user` 取得新 `sessionid` 再 POST，所以控制台里无需手动传 `sessionid`。
3. 当 `TelnetUrl=1` 生效后，直接在浏览器地址栏访问以下链接即可启动 `telnetd`（无需 Referer 与 Cookie，将 `AABBCCDDEEFF` 替换为 12 位大写 LAN MAC）：
   ```text
   http://192.168.1.1/cgi-bin/telnetenable.cgi?telnetenable=1&key=AABBCCDDEEFF
   ```
   页面返回 `telnet开启` 即表示成功。

#### 关闭步骤
1. 若当前 `TelnetUrl` 已经为 `0` 且 `23` 端口未开放，则无需操作（此时直接访问 `telnetenable=0` 会返回「无权限」）。
2. 若 `23` 端口仍开放，先确保 `TelnetUrl=1`，再访问 `http://192.168.1.1/cgi-bin/telnetenable.cgi?telnetenable=0&key=AABBCCDDEEFF`，返回 `telnet关闭` 后 `23` 端口会立即关闭。
3. 在已登录超密的页面控制台执行 `XHR.post("set_services", { action: "TelnetUrl", TelnetUrl: "0" }, function(r) { console.log(r); });` 将门禁还原为 `0` 并通过 `get_services` 回读确认。

## 连接 Telnet

开启后使用系统自带客户端或 PuTTY / MobaXterm 连接：

```bash
telnet 192.168.1.1
```

输入账号 `admin` 和密码 `Fh@<LAN MAC 后6位大写>` 即可进入 root shell。

## 工作原理

1. **获取登录用 `sessionid`**：请求 `GET /cgi-bin/ajax?ajaxmethod=get_login_user`。
2. **超密登录**：请求 `POST /cgi-bin/ajax`，**所有参数必须放在 POST body 中（`ajaxmethod` 不能放在 URL query 中）**：
   - `ajaxmethod=do_login`
   - `username=<超管账号>`
   - `password=<Base64 编码密码>`
   - `page=1`
   - `sessionid=<第 1 步获取的 sessionid>`
   - 判定值：`login_result=0` 表示成功，`4` 表示失败。
   - 注意：**`do_login` 响应体里的 `login_user` 恒为 `0`，不要用它来判断权限**；必须在建立会话后再次 `GET get_login_user`，其中的 `login_user` 才会变为 `2`（超管）或 `1`（普通用户）。
3. **重新获取 `sessionid` 并写入配置**：**每次 POST 前都必须重新 `GET get_login_user` 获取新的 `sessionid`**（若沿用旧 `sessionid`，接口会返回 `session_valid: 0` 或空 `{}`）。随后向 `POST /cgi-bin/ajax` 提交 `ajaxmethod=set_services`、`action=TelnetUrl`、`TelnetUrl=1` 及新的 `sessionid`。
4. **回读确认**：调用 `GET /cgi-bin/ajax?ajaxmethod=get_services`，确认返回中 `services.TelnetUrl == "1"`，再调用 CGI。
5. **拉起 `telnetd`**：请求 `GET /cgi-bin/telnetenable.cgi?telnetenable=1&key=<12位大写MAC>`（`TelnetUrl=1` 时不要求 Referer 和 Cookie），随后探测 `23` 端口。

### 常见问题排障对照

- **CGI 返回「无权限」**：`TelnetUrl` 门禁未通过（开启前未置 `1` 并回读确认，或关闭时 `TelnetUrl` 已是 `0`）。
- **CGI 返回「操作错误」**：缺少或非法的 `key` 参数。
- **CGI 返回「telnet开启」但 `23` 端口仍不通**：通常 `0.5~1` 秒后才启动完成，短暂重试探测即可（脚本已内置轮询等待）。

## 注意事项与免责声明

- **避免重复调用导致进程堆积**：每次调用 `telnetenable.cgi?telnetenable=1` 都会新拉起一个 `telnetd` 进程，重复执行会造成多进程堆积。本脚本默认在开启前先探测 `23` 端口，若已开放则跳过 CGI；`--force` 仅在确认 `23` 端口已开但服务异常、需要重启 `telnetd` 时使用（会多拉一个进程）。
- **如何关闭与重启行为**：
  - 使用 `--disable` 参数或按“确保 `TelnetUrl=1` → `telnetenable=0` → `TelnetUrl=0` 并回读”三步操作，可立即关闭 `23` 端口并还原开关。
  - 光猫重启后 `TelnetUrl` 与 `telnetd` 都会自动回到 `0`，重启后需重新执行完整工具流程，不能只单独调用 CGI。
- **已实测版本与兼容性**：
  - 实测环境：`HG6145D2` / 硬件 `WKE2.094.443` / 软件 `RP0303a` / `Linux 4.1.52 armv7l`
  - 仅适用于明文 `/cgi-bin/ajax`（`do_login` + `set_services`）的移动版固件；其它省份固件、电信版（`/login.cgi` + AES 登录）均未验证。
- **合规声明**：本项目仅供学习研究及个人合法维护自有网络设备使用，请勿用于任何未经授权的设备访问。

## License

[MIT](LICENSE)
