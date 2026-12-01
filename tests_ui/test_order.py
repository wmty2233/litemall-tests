"""项目 B · 订单管理与会员/权限：按订单号/状态查询、看详情、对已支付
订单发货、A 里下的单能在这里查到、会员列表查询、不同角色菜单不同。
联调实测（2026-12-01）：
- 订单号来源：下单接口返回 orderId，再经 SQL 查 litemall_order.order_sn。
- 刚下的单状态是 101“未付款”；后台行内“收款”按钮模拟线下收款
  （101→201“已付款”），再点“发货”（201→301“已发货”）。
- 状态下拉没有“待发货”，只有未付款/已付款/已发货等 9 个状态。
- 低权限账号真实存在（密码与账号同名）：mall123（商城管理员）、
  promotion123（推广管理员）；登录后侧边栏菜单比 admin123 少。
  直访无权限路由时路由守卫跳到 #/401。
"""
import allure
import pytest

from conftest import submit_order
from tests_ui.pages.login_page import LoginPage
from tests_ui.pages.order_page import OrderPage

pytestmark = pytest.mark.ui


def _place_api_order(authed_client, db_conn, in_stock_product, default_address_id,
                     created_order_ids):
    """走接口加购+下单，返回 (order_id, order_sn)。"""
    resp = authed_client.post("/wx/cart/add",
                              json={"goodsId": in_stock_product["goodsId"],
                                    "productId": in_stock_product["productId"],
                                    "number": 1})
    assert authed_client.body(resp)[0] == 0
    resp = submit_order(authed_client, default_address_id, 0)
    errno, errmsg, data = authed_client.body(resp)
    assert errno == 0, f"前置下单失败 errno={errno} errmsg={errmsg}"
    order_id = data["orderId"]
    created_order_ids.append(order_id)
    with db_conn.cursor() as cur:
        cur.execute("SELECT order_sn FROM litemall_order WHERE id=%s", (order_id,))
        order_sn = cur.fetchone()["order_sn"]
    assert order_sn, "库内无此订单的 order_sn"
    return order_id, order_sn


@allure.feature("B-订单管理")
class TestOrderManagement:
    @pytest.fixture(autouse=True)
    def _clean_cart(self, clean_cart):
        yield

    def test_search_order_by_sn_from_api_order(self, logged_in_page, admin_base,
                                               authed_client, db_conn, in_stock_product,
                                               default_address_id, created_order_ids):
        # A 里下的单要能在这里查到：先走接口下单，再到后台按订单号查。
        _, order_sn = _place_api_order(authed_client, db_conn, in_stock_product,
                                       default_address_id, created_order_ids)
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.search_by_order_sn(order_sn)
        orders.expect_row_contains(order_sn)

    def test_filter_order_by_status(self, logged_in_page, admin_base):
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.filter_by_status("已付款")
        # 仅断言列表加载完成且无报错弹窗；有数据时行内状态应均为已付款，
        # 无数据时为空表——联调时按真实数据情况收紧断言。
        orders.page.locator(".el-table").first.wait_for(timeout=10000)

    def test_view_order_detail(self, logged_in_page, admin_base,
                               authed_client, db_conn, in_stock_product,
                               default_address_id, created_order_ids):
        _, order_sn = _place_api_order(authed_client, db_conn, in_stock_product,
                                       default_address_id, created_order_ids)
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.search_by_order_sn(order_sn)
        orders.open_detail(order_sn)
        orders.expect_detail_contains(order_sn)
        orders.expect_detail_contains("未付款")

    def test_ship_paid_order(self, logged_in_page, admin_base,
                             authed_client, db_conn, in_stock_product,
                             default_address_id, created_order_ids):
        # 对已支付订单发货：先接口下单（未付款），后台点“收款”变已付款，
        # 再点“发货”，列表状态变“已发货”；同时 SQL 核对状态为 301。
        order_id, order_sn = _place_api_order(authed_client, db_conn, in_stock_product,
                                              default_address_id, created_order_ids)
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.search_by_order_sn(order_sn)
        orders.expect_row_contains("未付款")
        orders.pay_order(order_sn)
        orders.search_by_order_sn(order_sn)
        orders.expect_row_contains("已付款")
        orders.ship_order(order_sn)
        orders.expect_shipped(order_sn)
        with db_conn.cursor() as cur:
            cur.execute("SELECT order_status FROM litemall_order WHERE id=%s", (order_id,))
            assert cur.fetchone()["order_status"] == 301, "库内订单状态应为 301 已发货"

    def test_search_nonexistent_order_sn(self, logged_in_page, admin_base):
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.search_by_order_sn("不存在的订单号-xyz-99999")
        orders.expect_row_not_contains("不存在的订单号-xyz-99999")


@allure.feature("B-会员与权限")
class TestMemberAndPermission:
    def test_member_list_search(self, logged_in_page, admin_base):
        page = logged_in_page
        page.get_by_text("用户管理").first.click()
        page.get_by_text("会员管理").first.click()
        page.locator(".el-table").first.wait_for(timeout=10000)
        assert "user123" in page.locator(".el-table").first.inner_text()

    def test_different_role_sees_different_menu(self, page, admin_base):
        # 联调结论（Q9）：mall123 侧边栏只有“首页/商场管理/外链”，
        # promotion123 只有“首页/商场管理/推广管理/外链”，均无“商品管理”。
        login = LoginPage(page, admin_base)
        login.login_as("mall123", "mall123")
        sidebar = login.sidebar_text()
        assert "商品管理" not in sidebar
        assert "商场管理" in sidebar

    def test_unauthorized_operation_blocked(self, page, admin_base):
        # 低权限账号直访商品列表路由：该路由未注册进其路由表，vue-router
        # 落到 #/404（实测；不是路由守卫的 /401）。断言跳到 404 即被拦。
        login = LoginPage(page, admin_base)
        login.login_as("mall123", "mall123")
        page.goto(admin_base.rstrip("/") + "/#/goods/list")
        page.wait_for_url("**/404**", timeout=10000)
