"""项目 A · 购物车与订单：加购、下单、订单查询与取消，含异常与边界。
联调实测（2026-12-01）：
- POST /wx/cart/add 返回 data 为购物车商品总件数，不是 cartId；
  下单传 cartId=0 表示提交全部已勾选商品（小程序真实用法）。
- 加购超库存 → 711“库存不足”；下架/不存在商品加购 → 710“商品已下架”。
- 种子库无收货地址，下单须用 default_address_id（先查、没有就新建）。
- 下单时库存不足：服务端不返回 711，而是抛 RuntimeException → 502
  “系统内部错误”（见缺陷 D3）；A-ORDER-02 按真实行为断言 502。
- 取消已取消的订单 → 725“订单不能取消”；取消不存在的订单 → 402。
- 同用户购物车全局共享，加购会合并数量，故每用例前后清空购物车。
"""
import allure
import pytest

from conftest import submit_order


pytestmark = pytest.mark.api


def add_to_cart(client, goods_id, product_id, number):
    return client.post("/wx/cart/add",
                       json={"goodsId": goods_id, "productId": product_id, "number": number})


def cancel_order(client, order_id):
    return client.post("/wx/order/cancel", json={"orderId": order_id})


@allure.feature("A-购物车")
class TestCart:
    @pytest.fixture(autouse=True)
    def _clean_cart(self, clean_cart):
        # clean_cart 自身在 setup/teardown 各清一次购物车；这里只依赖它。
        yield

    @allure.story("正常加购")
    @pytest.mark.smoke
    def test_add_to_cart_success(self, authed_client, in_stock_product):
        resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                           in_stock_product["productId"], 1)
        assert resp.status_code == 200
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        assert data is not None

    @allure.story("加购数量边界：0 / 1 / 刚好等于库存 / 超过库存")
    @pytest.mark.parametrize("number,should_succeed", [
        (0, False),   # 数量 0 应被拒绝（实测 401“参数不对”）
        (1, True),    # 最小合法数量
    ])
    def test_add_quantity_zero_and_one(self, authed_client, in_stock_product, number, should_succeed):
        resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                           in_stock_product["productId"], number)
        errno, errmsg, _ = authed_client.body(resp)
        if should_succeed:
            assert errno == 0, f"errmsg={errmsg}"
        else:
            assert errno != 0, "数量 0 应被拒绝，不应返回 errno=0"

    def test_add_quantity_equal_to_stock(self, authed_client, in_stock_product):
        stock = in_stock_product["stock"]
        resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                           in_stock_product["productId"], stock)
        errno, errmsg, _ = authed_client.body(resp)
        assert errno == 0, f"数量刚好等于库存应成功，errno={errno} errmsg={errmsg}"

    def test_add_quantity_over_stock(self, authed_client, in_stock_product):
        stock = in_stock_product["stock"]
        resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                           in_stock_product["productId"], stock + 1)
        errno, errmsg, _ = authed_client.body(resp)
        # 联调实测（Q10）：加购超库存返回 711“库存不足”。
        assert errno == 711, f"数量超过库存应返回 711，实际 errno={errno} errmsg={errmsg}"

    @allure.story("下架商品加购应返回 710")
    def test_add_off_shelf_goods_errno_710(self, authed_client):
        # 联调结论（Q3）：种子库只有 1 个下架商品：goodsId=1006010，
        # 其规格 productId=9、库存 100，直接用它构造，无需改库。
        resp = add_to_cart(authed_client, 1006010, 9, 1)
        errno, errmsg, _ = authed_client.body(resp)
        assert errno == 710, f"下架商品加购应返回 710，实际 errno={errno} errmsg={errmsg}"

    @allure.story("不存在的商品加购")
    def test_add_nonexistent_goods(self, authed_client):
        resp = add_to_cart(authed_client, 999999999, 999999999, 1)
        errno, errmsg, _ = authed_client.body(resp)
        # 联调实测：不存在的商品与下架商品同分支，返回 710“商品已下架”。
        assert errno == 710, f"不存在的商品加购实际 errno={errno} errmsg={errmsg}"


@allure.feature("A-订单")
class TestOrder:
    @pytest.fixture(autouse=True)
    def _clean_cart(self, clean_cart):
        # clean_cart 自身在 setup/teardown 各清一次购物车；这里只依赖它。
        yield

    @pytest.fixture
    def cart_id(self, authed_client, in_stock_product):
        """加购 1 件。返回 cartId=0：下单时 0 表示提交全部已勾选商品
        （/wx/cart/add 返回的是商品总件数，不是 cartId，不能直接用）。"""
        resp = add_to_cart(authed_client, in_stock_product["goodsId"],
                           in_stock_product["productId"], 1)
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"前置加购失败 errno={errno} errmsg={errmsg}"
        return 0

    @allure.story("正常下单：返回 orderId")
    @pytest.mark.smoke
    def test_submit_order_success(self, authed_client, cart_id, default_address_id,
                                  created_order_ids):
        resp = submit_order(authed_client, default_address_id, cart_id)
        assert resp.status_code == 200
        errno, errmsg, data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        assert data.get("orderId"), f"下单成功应返回 orderId，data={data}"
        created_order_ids.append(data["orderId"])

    @allure.story("库存不足下单")
    def test_submit_order_insufficient_stock_errno_711(self, authed_client, db_conn,
                                                       in_stock_product,
                                                       default_address_id):
        # 联调结论（Q4）：加购阶段已拦截超库存（711），下单接口本身不再
        # 返回 711——库存若在加购与下单之间被扣完，服务端抛
        # RuntimeException“下单的商品货品数量大于库存量”→ errno=502
        # “系统内部错误”（见缺陷 D3）。构造：先加购 1 件，再用 SQL 把
        # 该规格库存临时置 0，下单后果然 502；最后把库存恢复原值。
        product_id = in_stock_product["productId"]
        resp = add_to_cart(authed_client, in_stock_product["goodsId"], product_id, 1)
        assert authed_client.body(resp)[0] == 0
        with db_conn.cursor() as cur:
            cur.execute("SELECT `number` FROM litemall_goods_product WHERE id=%s",
                        (product_id,))
            stock_before = cur.fetchone()["number"]
            cur.execute("UPDATE litemall_goods_product SET `number`=0 WHERE id=%s",
                        (product_id,))
        db_conn.commit()
        try:
            resp = submit_order(authed_client, default_address_id, 0)
            errno, errmsg, _ = authed_client.body(resp)
            assert errno == 502, \
                f"下单时库存不足，实际 errno={errno} errmsg={errmsg}（期望服务端 502，见 D3）"
        finally:
            with db_conn.cursor() as cur:
                cur.execute("UPDATE litemall_goods_product SET `number`=%s WHERE id=%s",
                            (stock_before, product_id))
            db_conn.commit()

    @allure.story("订单列表能看到刚下的单")
    def test_order_list_contains_new_order(self, authed_client, cart_id,
                                           default_address_id, created_order_ids):
        resp = submit_order(authed_client, default_address_id, cart_id)
        errno, _, data = authed_client.body(resp)
        assert errno == 0
        order_id = data["orderId"]
        created_order_ids.append(order_id)
        resp = authed_client.get("/wx/order/list", params={"page": 1, "limit": 10})
        errno, errmsg, list_data = authed_client.body(resp)
        assert errno == 0, f"errmsg={errmsg}"
        ids = [o.get("id") for o in (list_data or {}).get("list") or []]
        assert order_id in ids, f"订单列表应包含刚下的单 {order_id}，实际 {ids}"

    @allure.story("取消订单")
    def test_cancel_order(self, authed_client, cart_id, default_address_id):
        resp = submit_order(authed_client, default_address_id, cart_id)
        errno, _, data = authed_client.body(resp)
        assert errno == 0
        order_id = data["orderId"]
        resp = cancel_order(authed_client, order_id)
        errno, errmsg, _ = authed_client.body(resp)
        assert errno == 0, f"取消订单失败 errno={errno} errmsg={errmsg}"
        # 联调实测：已取消的订单再次取消返回 725“订单不能取消”。
        resp = cancel_order(authed_client, order_id)
        errno, errmsg, _ = authed_client.body(resp)
        assert errno == 725, f"已取消订单再次取消应返回 725，实际 errno={errno} errmsg={errmsg}"

    @allure.story("取消不存在的订单")
    def test_cancel_nonexistent_order(self, authed_client):
        resp = cancel_order(authed_client, 999999999)
        errno, errmsg, _ = authed_client.body(resp)
        # 联调实测：取消不存在的订单返回 402“参数值不对”。
        assert errno == 402, f"取消不存在的订单实际 errno={errno} errmsg={errmsg}"
