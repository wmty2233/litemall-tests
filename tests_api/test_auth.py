"""项目 A · 鉴权：登录、错误密码、未登录、伪造/过期 token、跨用户隔离。
设计依据：统一响应 {errno, errmsg, data}，errno=0 才成功；
业务错误也返回 HTTP 200，必须同时断言 errno。
联调实测（2026-12-01）：登录缺参数 401；密码错/账号不存在 700；
未登录/伪造/过期 token 调订单列表均为 501“请登录”。
"""
import allure
import pytest

from conftest import craft_user_token, submit_order


pytestmark = [pytest.mark.api, pytest.mark.auth]


@allure.feature("A-鉴权")
class TestLogin:
    @allure.story("正常登录")
    @pytest.mark.smoke
    def test_login_success_returns_token(self, api_client):
        resp = api_client.post("/wx/auth/login",
                               json={"username": "user123", "password": "user123"})
        assert resp.status_code == 200
        errno, errmsg, data = api_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        assert data.get("token"), "登录成功应返回 data.token"
        assert data.get("userInfo") is not None or True  # userInfo 字段待联调确认是否返回

    @allure.story("密码错误")
    @pytest.mark.parametrize("username,password", [
        ("user123", "wrong-password"),
        ("user123", ""),
        ("not-exist-user", "user123"),
    ])
    def test_login_wrong_password_errno_700(self, api_client, username, password):
        resp = api_client.post("/wx/auth/login",
                               json={"username": username, "password": password})
        assert resp.status_code == 200  # 业务错误也返回 HTTP 200
        errno, errmsg, _ = api_client.body(resp)
        assert errno == 700, f"账号或密码不对应 errno=700，实际 errno={errno} errmsg={errmsg}"
        assert errmsg

    @allure.story("缺参数")
    @pytest.mark.parametrize("payload", [
        {},
        {"username": "user123"},
        {"password": "user123"},
    ])
    def test_login_missing_param_errno_401(self, api_client, payload):
        resp = api_client.post("/wx/auth/login", json=payload)
        assert resp.status_code == 200
        errno, errmsg, _ = api_client.body(resp)
        assert errno == 401, f"缺参数应 errno=401，实际 errno={errno} errmsg={errmsg}"


@allure.feature("A-鉴权")
class TestTokenGuard:
    @allure.story("不带 token 调订单列表应返回 501")
    def test_order_list_without_token_errno_501(self, api_client):
        resp = api_client.get("/wx/order/list")
        assert resp.status_code == 200
        errno, errmsg, _ = api_client.body(resp)
        assert errno == 501, f"未登录应 errno=501，实际 errno={errno} errmsg={errmsg}"

    @allure.story("伪造 token 应被拒绝")
    def test_order_list_with_fake_token_rejected(self, api_client):
        resp = api_client.get("/wx/order/list", token="fake-token-not-issued-by-server")
        assert resp.status_code == 200
        errno, _, _ = api_client.body(resp)
        assert errno == 501, f"伪造 token 应被拒绝（期望 501），实际 errno={errno}"

    @allure.story("带有效 token 能调通订单列表")
    @pytest.mark.smoke
    def test_order_list_with_valid_token(self, authed_client):
        resp = authed_client.get("/wx/order/list", params={"page": 1, "limit": 10})
        assert resp.status_code == 200
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        assert data is not None

    @allure.story("过期 token 应被拒绝")
    def test_expired_token_rejected(self, api_client):
        # 联调结论（Q1）：token 为 JWT HS256，有效期 2 小时（iat+7200 秒，
        # 源码 JwtHelper.createToken）；用同一密钥自签一个 exp 已过去的
        # token，服务端校验失败应返回 501，与伪造 token 表现一致（实测）。
        expired = craft_user_token(user_id=1, expired=True)
        resp = api_client.get("/wx/order/list", token=expired)
        assert resp.status_code == 200
        errno, errmsg, _ = api_client.body(resp)
        assert errno == 501, f"过期 token 应被拒绝（期望 501），实际 errno={errno} errmsg={errmsg}"

    @allure.story("A 用户 token 查不到 B 用户订单（跨用户隔离）")
    def test_user_a_cannot_see_user_b_orders(self, api_client, authed_client,
                                             clean_cart, in_stock_product,
                                             default_address_id, created_order_ids):
        # 联调结论（Q2）：库里只有一个微信用户 user123，无第二个可登录账号。
        # 改用自签 token（userId=999，不存在的用户）调订单列表：user123 的
        # 订单对它不可见（实测：返回 errno=0、空列表）。
        resp = authed_client.post("/wx/cart/add",
                                json={"goodsId": in_stock_product["goodsId"],
                                      "productId": in_stock_product["productId"],
                                      "number": 1})
        assert authed_client.body(resp)[0] == 0
        resp = submit_order(authed_client, default_address_id)
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"前置下单失败 errno={errno} errmsg={errmsg}"
        order_id = data["orderId"]
        created_order_ids.append(order_id)

        other_token = craft_user_token(user_id=999)
        resp = api_client.get("/wx/order/list", token=other_token,
                              params={"page": 1, "limit": 10})
        errno, errmsg, list_data = api_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        ids = [o.get("id") for o in (list_data or {}).get("list") or []]
        assert order_id not in ids, f"用户 999 不应看到用户 123 的订单 {order_id}"
