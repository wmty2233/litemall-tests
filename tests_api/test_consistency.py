"""项目 A · 数据一致性：接口返回之外，用 SQL 核对订单落库与库存扣减。
联调实测（2026-12-01）：
- 规格库存表是 litemall_goods_product（不是 litemall_product）。
- 下单后库存恰好减 N（N=购买件数）；取消未支付订单后库存恢复（Q5）。
- 下单接口只返回 orderId，金额用 GET /wx/order/detail?orderId=
  的 orderInfo.actualPrice 与库内 actual_price 比对。
"""
import allure
import pytest

from conftest import submit_order


def add_to_cart(client, goods_id, product_id, number):
    return client.post("/wx/cart/add",
                       json={"goodsId": goods_id, "productId": product_id, "number": number})


pytestmark = [pytest.mark.api, pytest.mark.consistency]


def _place_order(authed_client, default_address_id, in_stock_product, number=1):
    """加购 number 件并下单（cartId=0），返回 order_id。"""
    resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                       in_stock_product["productId"], number)
    errno, _, _ = authed_client.body(resp)
    assert errno == 0
    resp = submit_order(authed_client, default_address_id, 0)
    errno, errmsg, data = authed_client.body(resp)
    assert errno == 0, f"下单失败 errno={errno} errmsg={errmsg}"
    return data["orderId"]


@allure.feature("A-数据一致性")
class TestOrderConsistency:
    @pytest.fixture(autouse=True)
    def _clean_cart(self, clean_cart):
        # clean_cart 自身在 setup/teardown 各清一次购物车；这里只依赖它。
        yield

    @allure.story("下单后订单落库：litemall_order + litemall_order_goods")
    @pytest.mark.smoke
    def test_order_persisted_in_db(self, authed_client, db_conn, in_stock_product,
                                   default_address_id, created_order_ids):
        order_id = _place_order(authed_client, default_address_id, in_stock_product)
        created_order_ids.append(order_id)

        with db_conn.cursor() as cur:
            cur.execute("SELECT * FROM litemall_order WHERE id=%s", (order_id,))
            order_row = cur.fetchone()
            assert order_row is not None, f"litemall_order 无此订单 id={order_id}"
            cur.execute("SELECT * FROM litemall_order_goods WHERE order_id=%s", (order_id,))
            goods_rows = cur.fetchall()
            assert goods_rows, "litemall_order_goods 无订单商品行"
            assert any(r.get("goods_id") == in_stock_product["goodsId"]
                       for r in goods_rows)

    @allure.story("下单后库存扣减对得上")
    def test_stock_decreased_after_order(self, authed_client, db_conn, in_stock_product,
                                         default_address_id, created_order_ids):
        product_id = in_stock_product["productId"]
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            row = cur.fetchone()
            assert row is not None, f"litemall_goods_product 无此规格 id={product_id}"
            stock_before = row["number"]
        assert stock_before >= 1, "前置库存不足，无法验证扣减"

        order_id = _place_order(authed_client, default_address_id, in_stock_product)
        created_order_ids.append(order_id)

        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            stock_after = cur.fetchone()["number"]
        assert stock_after == stock_before - 1, \
            f"库存应扣减 1：下单前 {stock_before}，下单后 {stock_after}"

    @allure.story("取消订单后库存恢复")
    def test_stock_after_cancel(self, authed_client, db_conn, in_stock_product,
                                default_address_id):
        # 联调结论（Q5）：取消未支付订单会恢复库存（源码 cancel() 调
        # productService.addStock；实测下单 3 件 100→97，取消后 97→100）。
        product_id = in_stock_product["productId"]
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            stock_before = cur.fetchone()["number"]
        order_id = _place_order(authed_client, default_address_id, in_stock_product)
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            stock_after_order = cur.fetchone()["number"]
        assert stock_after_order == stock_before - 1
        resp = authed_client.post("/wx/order/cancel", json={"orderId": order_id})
        errno, errmsg, _ = authed_client.body(resp)
        assert errno == 0, f"取消失败 errno={errno} errmsg={errmsg}"
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            stock_after_cancel = cur.fetchone()["number"]
        assert stock_after_cancel == stock_before, \
            f"取消后库存应恢复：下单前 {stock_before}，取消后 {stock_after_cancel}"

    @allure.story("接口订单金额与库内 order_price 一致")
    def test_order_amount_matches_db(self, authed_client, db_conn, in_stock_product,
                                     default_address_id, created_order_ids):
        order_id = _place_order(authed_client, default_address_id, in_stock_product)
        created_order_ids.append(order_id)
        resp = authed_client.get("/wx/order/detail", params={"orderId": order_id})
        errno, errmsg, detail = authed_client.body(resp)
        assert errno == 0, f"订单详情失败 errno={errno} errmsg={errmsg}"
        api_actual = float(detail["orderInfo"]["actualPrice"])
        api_order_price = float(detail["orderInfo"]["orderPrice"]) \
            if "orderPrice" in detail["orderInfo"] else None
        with db_conn.cursor() as cur:
            cur.execute("SELECT order_price, actual_price FROM litemall_order WHERE id=%s",
                        (order_id,))
            row = cur.fetchone()
        assert row is not None
        assert float(row["order_price"]) > 0
        assert float(row["actual_price"]) > 0
        assert api_actual == float(row["actual_price"]), \
            f"接口 actualPrice {api_actual} 与库内 {row['actual_price']} 不一致"
        if api_order_price is not None:
            assert api_order_price == float(row["order_price"]), \
                f"接口 orderPrice {api_order_price} 与库内 {row['order_price']} 不一致"
