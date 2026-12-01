"""项目 B · 端到端核对（A+B 贯通）：
后台上架一个新商品（B）→ 接口查商品列表确认用户端能查到（A）
→ 接口加购物车并下单（A）→ SQL 查订单表确认落库、查库存确认扣减
→ 回后台订单管理：收款变已付款、按订单号查到并发货（B）
→ 接口查订单状态确认已发货。
联调实测（2026-12-01）：刚下的单是 101“未付款”，须先点后台
“收款”变 201“已付款”才能发货；规格库存表是 litemall_goods_product；
下单用 cartId=0（全部已勾选商品），地址用 default_address_id。
全程一个用例串起，任一步失败即整体失败，便于定位断点。
"""
import time

import allure
import pytest

from conftest import submit_order
from tests_ui.pages.goods_page import GoodsPage
from tests_ui.pages.order_page import OrderPage

pytestmark = [pytest.mark.ui, pytest.mark.e2e]


def _add_to_cart(client, goods_id, product_id, number):
    return client.post("/wx/cart/add",
                       json={"goodsId": goods_id, "productId": product_id, "number": number})


@allure.feature("端到端 A+B")
@pytest.mark.smoke
def test_e2e_publish_order_ship(logged_in_page, admin_base, authed_client, db_conn,
                                clean_cart, default_address_id, created_order_ids):
    goods_name = f"端到端商品-{int(time.time())}"

    with allure.step("1. 后台上架一个新商品（B）"):
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.create_goods(goods_name)
        goods.search_by_name(goods_name)
        goods.expect_row_contains(goods_name)

    with allure.step("2. 接口查商品列表确认用户端能查到（A）"):
        resp = authed_client.get("/wx/goods/list",
                                 params={"keyword": goods_name, "page": 1, "limit": 10})
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        matches = [g for g in data["list"] if g.get("name") == goods_name]
        assert matches, f"用户端列表查不到刚上架的商品 {goods_name}"
        goods_id = matches[0]["id"]

    with allure.step("3. 接口查详情取有库存规格，加购物车并下单（A）"):
        resp = authed_client.get("/wx/goods/detail", params={"id": goods_id})
        errno, errmsg, detail = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        products = [p for p in detail.get("productList") or [] if p.get("number", 0) > 0]
        assert products, "新商品无有库存规格（上架时库存字段待联调确认）"
        product = products[0]
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product["id"],))
            stock_before = cur.fetchone()["number"]
        resp = _add_to_cart(authed_client, goods_id, product["id"], 1)
        errno, errmsg, cart_data = authed_client.body(resp)
        assert errno == 0, f"加购失败 errno={errno} errmsg={errmsg}"
        resp = submit_order(authed_client, default_address_id, 0)
        errno, errmsg, order_data = authed_client.body(resp)
        assert errno == 0, f"下单失败 errno={errno} errmsg={errmsg}"
        order_id = order_data["orderId"]
        created_order_ids.append(order_id)

    with allure.step("4. SQL 查订单表确认落库、查库存确认扣减"):
        with db_conn.cursor() as cur:
            cur.execute("SELECT id, order_sn, order_status FROM litemall_order WHERE id=%s",
                        (order_id,))
            row = cur.fetchone()
            assert row is not None, f"litemall_order 无此订单 id={order_id}"
            order_sn = row["order_sn"]
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product["id"],))
            stock_after = cur.fetchone()["number"]
        assert stock_after == stock_before - 1, \
            f"库存应扣减 1：下单前 {stock_before}，下单后 {stock_after}"

    with allure.step("5. 回后台订单管理：收款变已付款，按订单号查到并发货（B）"):
        orders = OrderPage(logged_in_page, admin_base)
        orders.goto()
        orders.search_by_order_sn(order_sn)
        orders.expect_row_contains(order_sn)
        orders.expect_row_contains("未付款")
        orders.pay_order(order_sn)
        orders.search_by_order_sn(order_sn)
        orders.expect_row_contains("已付款")
        orders.ship_order(order_sn)
        orders.expect_shipped(order_sn)

    with allure.step("6. 接口查订单状态确认已发货"):
        resp = authed_client.get("/wx/order/list", params={"page": 1, "limit": 10})
        errno, errmsg, list_data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        mine = [o for o in list_data.get("list") or [] if o.get("id") == order_id]
        assert mine, "接口订单列表查不到该订单"
        assert mine[0].get("orderStatusText") == "已发货", \
            f"接口订单状态应为已发货，实际 {mine[0].get('orderStatusText')}"
