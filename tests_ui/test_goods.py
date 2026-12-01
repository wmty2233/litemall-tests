"""项目 B · 商品管理：列表搜索、上架/下架切换、分页、新建必填校验、
重名拒绝（611）、编辑后同步。
联调实测（2026-12-01）：
- 上架/下架无开关控件，靠编辑页“是否在售”单选框改；本用例用新建的
  商品做切换，不动种子商品，避免影响 A 用例。
- 新建是独立页面（#/goods/create），必填只有商品编号与商品名称；
  重名时后端 611，前端 MessageBox 提示“商品名已经存在”。
商品名用时间戳后缀避免重名污染；新建商品的清理：后台列表有“删除”
按钮（行内），本轮暂不自动删，见 TESTPLAN Q11。
"""
import time

import allure
import pytest

from tests_ui.pages.goods_page import GoodsPage

pytestmark = pytest.mark.ui


def unique_name(prefix="测试商品"):
    return f"{prefix}-{int(time.time())}"


@allure.feature("B-商品管理")
class TestGoodsList:
    def test_search_by_name(self, logged_in_page, admin_base, in_stock_product):
        # 用 API 已知的有库存商品名做搜索种子（fixture 来自根 conftest）。
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.search_by_name((in_stock_product["name"] or "")[:4])
        goods.expect_row_contains(in_stock_product["name"])

    def test_search_no_result(self, logged_in_page, admin_base):
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.search_by_name("不存在的商品名称-xyz-99999")
        goods.expect_row_not_contains("不存在的商品名称-xyz-99999")

    def test_pagination(self, logged_in_page, admin_base):
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.go_to_page(2)
        goods.page.locator(".el-table").first.wait_for(timeout=10000)

    def test_toggle_off_and_on_sale(self, logged_in_page, admin_base):
        # 新建一个商品，下架（状态变“未售”）再上架（恢复“在售”）。
        name = unique_name("上下架商品")
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.create_goods(name)
        goods.search_by_name(name)
        goods.expect_row_contains(name)
        assert goods.get_row_on_sale_text(name) == "在售"
        goods.set_on_sale(name, False)
        goods.search_by_name(name)
        assert goods.get_row_on_sale_text(name) == "未售"
        goods.set_on_sale(name, True)
        goods.search_by_name(name)
        assert goods.get_row_on_sale_text(name) == "在售"


@allure.feature("B-商品管理")
class TestGoodsCreateEdit:
    def test_create_goods_requires_fields(self, logged_in_page, admin_base):
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.open_create_dialog()
        # 新建页点“上架”不触发表单校验；用 blur 触发必填校验提示。
        goods.trigger_create_validation_error()
        goods.expect_create_validation_error("商品编号不能为空")

    def test_create_goods_success_and_listed(self, logged_in_page, admin_base):
        name = unique_name()
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.create_goods(name)
        goods.search_by_name(name)
        goods.expect_row_contains(name)

    def test_create_duplicate_name_rejected_611(self, logged_in_page, admin_base,
                                                in_stock_product):
        # 重名应被拒绝（对应 errno 611“商品名已经存在”）。用种子商品的真实名称。
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.create_goods(in_stock_product["name"])
        goods.expect_duplicate_name_rejected()

    def test_edit_goods_name_syncs_to_list(self, logged_in_page, admin_base):
        name = unique_name("待编辑商品")
        # 注意：后台搜索是子串匹配，新名不能包含旧名，否则搜旧名仍会命中新名。
        new_name = unique_name("已改商品")
        goods = GoodsPage(logged_in_page, admin_base)
        goods.goto()
        goods.create_goods(name)
        goods.search_by_name(name)
        goods.expect_row_contains(name)
        goods.edit_goods_name(name, new_name)
        goods.search_by_name(new_name)
        goods.expect_row_contains(new_name)
        goods.search_by_name(name)
        goods.expect_row_not_contains(name)
