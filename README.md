# litemall A+B 测试项目

开源商城 litemall（GitHub `linlinjava/litemall`）的测试代码：项目 A 测用户端接口（Python + requests + Pytest + Allure），项目 B 测管理后台（Python + Playwright + Page Object）。对应简历《罗嘉兴-上海软件测试实习生-新简历AB-litemall版》里的两个项目。

## 被测系统

- 后端 litemall-all：http://localhost:8080（/wx/\* 用户端 + /admin/\* 管理端）
- 管理后台 litemall-admin：http://localhost:9527（Vue + Element UI）
- 数据库：MySQL，库名 `litemall`
- 演示账号：管理后台 admin123 / admin123（另有低权限 mall123、promotion123，密码与账号同名）；用户端 user123 / user123
- 不在范围：微信支付、微信登录

## 环境准备

- JDK 8（Eclipse Temurin 8）、Maven 3.8.x、MySQL 8.0、Node.js、Python 3.12
- Python 依赖：`pip install -r requirements.txt`（建议用 venv）
- Playwright 浏览器：Chromium headless-shell；启动须传 `executable_path` 与 `--no-sandbox`（见 `tests_ui/conftest.py`）

## litemall 部署步骤

1. 克隆：`git clone https://github.com/linlinjava/litemall.git`
2. 建库导数据（按顺序导入）：
   `litemall-db/sql/litemall_schema.sql` → `litemall_table.sql` → `litemall_data.sql`
3. 构建后端：`export JAVA_HOME=<JDK8 路径>`，`mvn -DskipTests package`
4. 启动后端：`java -jar litemall-all/target/litemall-all-0.1.0-exec.jar`（本机沙箱需加 `-Djava.net.preferIPv6Addresses=true`）
5. 启动管理后台：`cd litemall-admin && npm install && npm run dev`（9527）
6. 验证：`POST /wx/auth/login`（user123/user123）应返回 `errno=0` + token；`GET http://localhost:9527/` 应返回 200。

注意（本机实测）：

- Maven 不读 shell 的 `http_proxy`，需在 `~/.m2/settings.xml` 配出口代理；代理密码每会话轮换，重建时现取现用。
- 沙箱拦截 Java 进程的 IPv4 TCP：Java 启动加 `-Djava.net.preferIPv6Addresses=true`；MySQL 绑定改为 `::`（双栈）。
- 2026-12-01 机器发生更换式重启后，/opt/java8、MySQL、Chromium 等系统级安装丢失（仅 ~/workspace 存活）；重跑前须重装上述组件并重建库，测试代码与 litemall 源码不受影响。

## 怎么跑

```bash
pip install -r requirements.txt
pytest -v                          # 全量，Allure 结果写 reports/allure-results
pytest -m api -v                   # 只跑项目 A（接口）
pytest -m ui -v                    # 只跑项目 B（含 e2e）
pytest -m smoke -v                 # 冒烟：登录 + 列表 + 下单主链路
```

配置全从环境变量读：`LITEMALL_API_BASE`（默认 `http://localhost:8080`）、`LITEMALL_ADMIN_BASE`（默认 `http://localhost:9527`）、`MYSQL_HOST` / `MYSQL_USER` / `MYSQL_PASSWORD` / `MYSQL_DB`（默认 `localhost` / `tester` / `tester123` / `litemall`）。

## 目录结构

- `conftest.py`：ApiClient（X-Litemall-Token + `{errno, errmsg, data}` 解析）、登录 token fixture、DB 连接、动态取有库存商品（不硬编码 ID）、teardown 清理
- `tests_api/`：`test_auth.py`（登录/鉴权）、`test_goods.py`（商品）、`test_cart_order.py`（购物车/订单）、`test_consistency.py`（SQL 核对）
- `tests_ui/pages/`：LoginPage、GoodsPage、OrderPage
- `tests_ui/`：`test_login.py`、`test_goods.py`、`test_order.py`、`test_e2e.py`（六步端到端：后台上架 → 接口下单 → SQL 核对 → 后台收款 → 发货 → 接口确认）

## 结果（2026-12-01 实测）

- 全量 **68/68 通过**（129.32 秒）：A 42/42，B 26/26（含 e2e 1/1）；原 11 个 skip 已全部启用。
- Allure 原始结果在 `reports/allure-results/`（68 个用例结果文件）；本机无 allure 命令行，有 CLI 的机器上可 `allure serve` 查看。

### 发现的缺陷（均已复现）

- **D1**：`POST /wx/order/submit` 传不存在的 cartId → 502（`WxOrderService.java:339` NPE），应为 401/402。
- **D2**：`GET /wx/goods/detail?id=不存在` → 502“系统内部错误”，应为 4xx 业务 errno。
- **D3**：库存被置 0 后下单 → 抛 `RuntimeException` → 502，应为 711（加购阶段已是 711）；因 `@Transactional`，半成品订单回滚，无僵尸单。

### 与设计文档不同的产品既定行为（用例已按实测改）

- 加购返回购物车商品总件数，不是 cartId；下单须传 `cartId=0`。
- `page=99999` 返回最后一页，不是空列表。
- 管理后台登录密码错误返回 605 并附 base64 验证码图。
- 后台订单状态无“待发货”；新建商品页点“上架”不触发前端校验。
