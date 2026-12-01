"""公共 fixture：API 客户端、登录 token、DB 连接。
配置全部从环境变量读，默认值见下；不要把真实密码写进代码。

联调实测结论（2026-12-01，见 TESTPLAN.md）：
- POST /wx/cart/add 返回 data 为购物车商品总件数（goodscount），不是 cartId；
  下单用 cartId=0 表示“全部已勾选商品”（小程序真实用法），或从
  GET /wx/cart/index 的 cartList 里取真实 id。
- 种子数据无收货地址（litemall_address 为空），addressId=1 下单报 401；
  default_address_id 会先查、没有就新建一个默认地址再返回其 id。
- 规格库存表名是 litemall_goods_product（不是 litemall_product）。
- 用户 token 为 JWT HS256，密钥见源码 JwtHelper.SECRET="X-Litemall-Token"，
  有效期 2 小时；过期 token 可用同一密钥+过去的 exp 自签构造。
"""
import base64
import hashlib
import hmac
import json
import os
import time

import pytest
import requests

API_BASE = os.getenv("LITEMALL_API_BASE", "http://localhost:8080")
ADMIN_BASE = os.getenv("LITEMALL_ADMIN_BASE", "http://localhost:9527")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_USER = os.getenv("MYSQL_USER", "tester")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "tester123")
MYSQL_DB = os.getenv("MYSQL_DB", "litemall")

USER_USERNAME = os.getenv("LITEMALL_USER", "user123")
USER_PASSWORD = os.getenv("LITEMALL_USER_PASSWORD", "user123")
ADMIN_USERNAME = os.getenv("LITEMALL_ADMIN", "admin123")
ADMIN_PASSWORD = os.getenv("LITEMALL_ADMIN_PASSWORD", "admin123")

# 用户 token 的 JWT 签名密钥（litemall 源码 JwtHelper.SECRET 硬编码值，
# 仅用于联调构造过期/跨用户 token；生产环境密钥不应硬编码）。
JWT_SECRET = "X-Litemall-Token"


def craft_user_token(user_id, expired=False):
    """自签一个与服务端同格式的用户 token。expired=True 时 exp 取过去，
    服务端校验失败应返回 501（实测通过）。"""
    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    now = int(time.time())
    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"},
                            separators=(",", ":")).encode())
    payload = b64(json.dumps(
        {"sub": "this is litemall token", "aud": "MINIAPP", "iss": "LITEMALL",
         "exp": now - 3600 if expired else now + 7200,
         "userId": user_id, "iat": now - 7200 if expired else now},
        separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode()
    sig = b64(hmac.new(JWT_SECRET.encode(), signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"

API_BASE = os.getenv("LITEMALL_API_BASE", "http://localhost:8080")
ADMIN_BASE = os.getenv("LITEMALL_ADMIN_BASE", "http://localhost:9527")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_USER = os.getenv("MYSQL_USER", "tester")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "tester123")
MYSQL_DB = os.getenv("MYSQL_DB", "litemall")

USER_USERNAME = os.getenv("LITEMALL_USER", "user123")
USER_PASSWORD = os.getenv("LITEMALL_USER_PASSWORD", "user123")
ADMIN_USERNAME = os.getenv("LITEMALL_ADMIN", "admin123")
ADMIN_PASSWORD = os.getenv("LITEMALL_ADMIN_PASSWORD", "admin123")


class ApiClient:
    """薄封装：只做 base_url 拼接 + token 头 + 统一响应解析。"""

    def __init__(self, base_url=API_BASE, token=None, token_header="X-Litemall-Token"):
        self.base_url = base_url.rstrip("/")
        self.token_header = token_header
        self.token = token

    def _headers(self, token=None):
        headers = {}
        t = token if token is not None else self.token
        if t:
            headers[self.token_header] = t
        return headers

    def get(self, path, token=None, **kwargs):
        kwargs.setdefault("timeout", 10)
        return requests.get(self.base_url + path, headers=self._headers(token), **kwargs)

    def post(self, path, json=None, token=None, **kwargs):
        kwargs.setdefault("timeout", 10)
        return requests.post(self.base_url + path, json=json or {},
                             headers=self._headers(token), **kwargs)

    @staticmethod
    def body(resp):
        """返回 (errno, errmsg, data)。业务错误也返回 HTTP 200，
        所以调用方必须断言 errno，不能只断言 status_code。"""
        payload = resp.json()
        return payload.get("errno"), payload.get("errmsg"), payload.get("data")


@pytest.fixture(scope="session")
def default_address_id(authed_client):
    """收货地址 id：种子库无地址，下单前需先建一个默认地址。
    先查列表复用已有地址，没有则 POST /wx/address/save 新建。"""
    resp = authed_client.get("/wx/address/list")
    errno, _, data = ApiClient.body(resp)
    assert errno == 0
    addr_list = (data or {}).get("list") or []
    if addr_list:
        return addr_list[0]["id"]
    resp = authed_client.post("/wx/address/save", json={
        "name": "测试", "province": "上海市", "city": "上海市",
        "county": "浦东新区", "addressDetail": "测试路1号",
        "areaCode": "310115", "postalCode": "200000",
        "tel": "13800000000", "isDefault": True})
    errno, errmsg, data = ApiClient.body(resp)
    assert errno == 0, f"新建收货地址失败 errno={errno} errmsg={errmsg}"
    assert isinstance(data, int), f"新建地址返回非 id：{data}"
    return data


@pytest.fixture
def clean_cart(authed_client):
    """每个用例前清空 user123 的购物车（同用户购物车全局共享，
    加购会合并数量，不清会影响数量边界与 cartId=0 下单的结果）。"""
    clear_cart(authed_client)
    yield
    clear_cart(authed_client)


def clear_cart(client):
    """清空当前登录用户的购物车：GET /wx/cart/index 取 productIds，
    POST /wx/cart/delete 批量删。"""
    try:
        resp = client.get("/wx/cart/index")
        _, _, data = ApiClient.body(resp)
        cart_list = (data or {}).get("cartList") or []
        product_ids = [c.get("productId") for c in cart_list if c.get("productId")]
        if product_ids:
            client.post("/wx/cart/delete", json={"productIds": product_ids})
    except Exception:
        pass


def submit_order(client, address_id, cart_id=0, coupon_id=0):
    """下单。cartId=0 表示提交全部已勾选购物车商品（小程序真实用法；
    /wx/cart/add 返回的是商品总件数，不是 cartId，不能直接当 cartId 用）。"""
    return client.post("/wx/order/submit",
                       json={"cartId": cart_id, "addressId": address_id,
                             "couponId": coupon_id})


@pytest.fixture(scope="session")
def api_base():
    return API_BASE


@pytest.fixture(scope="session")
def admin_base():
    return ADMIN_BASE


@pytest.fixture(scope="session")
def api_client():
    return ApiClient(API_BASE)


@pytest.fixture(scope="session")
def user_token(api_client):
    """用户端登录一次，session 内复用 token。假设：token 在一次
    pytest 全量运行内不过期；若联调发现过期时间很短，改为
    function 级 fixture 或在 501 时重新登录。"""
    resp = api_client.post("/wx/auth/login",
                           json={"username": USER_USERNAME, "password": USER_PASSWORD})
    assert resp.status_code == 200, f"登录接口 HTTP 异常: {resp.status_code} {resp.text[:500]}"
    errno, errmsg, data = ApiClient.body(resp)
    assert errno == 0, f"登录失败 errno={errno} errmsg={errmsg}"
    assert data and data.get("token"), "登录返回缺少 data.token"
    return data["token"]


@pytest.fixture(scope="session")
def authed_client(api_client, user_token):
    return ApiClient(API_BASE, token=user_token)


@pytest.fixture
def db_conn():
    """MySQL 连接。pymysql 在环境准备步骤安装；数据库名 litemall。
    联调时若账号/权限不同，改环境变量，不改代码。
    autocommit=True：同一连接内多次 SELECT 才能看到接口侧刚提交的
    库存/订单变化（否则 REPEATABLE READ 下第二次读到的是旧快照）。"""
    import pymysql
    conn = pymysql.connect(host=MYSQL_HOST, user=MYSQL_USER, password=MYSQL_PASSWORD,
                           database=MYSQL_DB, charset="utf8mb4",
                           cursorclass=pymysql.cursors.DictCursor,
                           autocommit=True)
    yield conn
    conn.close()


@pytest.fixture
def in_stock_product(authed_client):
    """动态取一个有库存的商品：先调商品列表，不硬编码商品 ID。
    返回 dict: {goodsId, productId, stock, name}。
    假设：/wx/goods/list 返回 data.list，元素含 id、name；
    /wx/goods/detail 返回 data.productList，元素含 id、number（库存）。
    若列表为空或全部无库存，测试 skip（联调时确认种子数据）。"""
    resp = authed_client.get("/wx/goods/list", params={"page": 1, "limit": 20})
    assert resp.status_code == 200
    errno, errmsg, data = ApiClient.body(resp)
    assert errno == 0, f"商品列表失败 errno={errno} errmsg={errmsg}"
    goods_list = (data or {}).get("list") or []
    assert goods_list, "商品列表为空，无法取有库存商品（检查种子数据）"
    for goods in goods_list:
        detail = authed_client.get("/wx/goods/detail", params={"id": goods["id"]})
        if detail.status_code != 200:
            continue
        d_errno, _, d_data = ApiClient.body(detail)
        if d_errno != 0 or not d_data:
            continue
        for product in (d_data.get("productList") or []):
            if (product.get("number") or 0) > 0:
                return {"goodsId": goods["id"], "productId": product["id"],
                        "stock": product["number"], "name": goods.get("name")}
    pytest.skip("列表中没有有库存的商品，无法执行依赖库存的用例")


@pytest.fixture
def created_order_ids(authed_client):
    """收集本用例创建的订单 id，teardown 时逐个调取消接口清理。
    用例内：created_order_ids.append(order_id) 即可。"""
    ids = []
    yield ids
    for order_id in ids:
        try:
            authed_client.post("/wx/order/cancel", json={"orderId": order_id})
        except Exception:
            pass


def cancel_order(client, order_id):
    """供用例直接调用的取消订单辅助（与 fixture 清理同一接口）。"""
    resp = client.post("/wx/order/cancel", json={"orderId": order_id})
    return resp
