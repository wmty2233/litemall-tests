"""项目 B · Page Object：订单管理页。
联调实测（2026-12-01）：
- 订单管理在“商场管理”菜单下，路由 #/mall/order；搜索框 placeholder
  为“请输入用户昵称/请输入收货人名称/请输入订单编号”，按钮为“查找”；
  状态下拉（placeholder“请选择订单状态”）选项为：未付款/用户取消/
  系统取消/已付款/申请退款/已退款/已发货/用户收货/系统收货
  （注意：没有“待发货”这个状态）。
- 行内按钮始终是 5 个：详情/删除/收款/发货/退款。
  “收款”打开“订单收款”对话框（订单金额/付款金额，默认相等），
  点确定后 notify“订单收款操作成功”，订单 101 未付款 → 201 已付款。
  “发货”打开“发货”对话框：快递公司为下拉（选项来自快递公司接口，
  如顺丰速运等）+ 快递编号输入框，点确定后 notify“确认发货成功”，
  订单 201 已付款 → 301 已发货。
- 详情打开“订单详情”对话框（.el-dialog），含订单编号/订单状态等。
定位优先 text/role；用 Playwright 自动等待，不 sleep。
"""
from playwright.sync_api import Page, expect


class OrderPage:
    def __init__(self, page: Page, admin_base: str):
        self.page = page
        self.admin_base = admin_base.rstrip("/")

    def goto(self):
        self.page.get_by_text("商场管理").first.click()
        self.page.get_by_text("订单管理").first.click()
        self.page.locator(".el-table").first.wait_for(timeout=10000)

    def _wait_table_reload(self):
        try:
            self.page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            self.page.wait_for_timeout(800)

    def search_by_order_sn(self, order_sn: str):
        self.page.get_by_placeholder("请输入订单编号").fill(order_sn)
        self.page.get_by_role("button", name="查找").click()
        self._wait_table_reload()

    def filter_by_status(self, status_text: str):
        self.page.get_by_placeholder("请选择订单状态").click()
        dropdown = self.page.locator(".el-select-dropdown").last
        dropdown.get_by_text(status_text, exact=True).click()
        self.page.get_by_role("button", name="查找").click()
        self._wait_table_reload()

    def _row(self, order_sn: str):
        return self.page.locator(".el-table__row", has_text=order_sn).first

    def expect_row_contains(self, text: str):
        expect(self.page.locator(".el-table").first).to_contain_text(text)

    def expect_row_not_contains(self, text: str):
        expect(self.page.locator(".el-table").first).not_to_contain_text(text)

    def open_detail(self, order_sn: str):
        row = self._row(order_sn)
        row.wait_for(timeout=10000)
        row.get_by_role("button", name="详情").click()
        dialog = self.page.locator(".el-dialog:visible").first
        dialog.wait_for(timeout=5000)
        expect(dialog).to_contain_text("订单详情")

    def expect_detail_contains(self, text: str):
        expect(self.page.locator(".el-dialog:visible").first).to_contain_text(text)

    def close_detail(self):
        dialog = self.page.locator(".el-dialog:visible").first
        dialog.get_by_role("button", name="取 消").click()

    def pay_order(self, order_sn: str):
        """对未付款订单收款（后台模拟线下收款）：行内点“收款”，
        在“订单收款”对话框点确定，等 notify“订单收款操作成功”。"""
        row = self._row(order_sn)
        row.wait_for(timeout=10000)
        row.get_by_role("button", name="收款").click()
        dialog = self.page.locator(".el-dialog:visible").first
        dialog.wait_for(timeout=5000)
        expect(dialog).to_contain_text("订单收款")
        dialog.get_by_role("button", name="确定").click()
        notify = self.page.locator(".el-notification").first
        notify.wait_for(timeout=5000)
        expect(notify).to_contain_text("订单收款操作成功")
        self._wait_table_reload()

    def ship_order(self, order_sn: str, ship_sn: str = "SF1234567890",
                   ship_channel: str = "顺丰速运"):
        """对已付款订单发货：行内点“发货”，选快递公司、填快递编号，
        点确定，等 notify“确认发货成功”。"""
        row = self._row(order_sn)
        row.wait_for(timeout=10000)
        row.get_by_role("button", name="发货").click()
        dialog = self.page.locator(".el-dialog:visible").first
        dialog.wait_for(timeout=5000)
        expect(dialog).to_contain_text("发货")
        # 快递公司下拉：优先选指定公司，没有则选第一个选项。
        dialog.get_by_placeholder("请选择").click()
        dropdown = self.page.locator(".el-select-dropdown").last
        dropdown.wait_for(timeout=5000)
        options = dropdown.locator(".el-select-dropdown__item")
        if options.count() == 0:
            raise AssertionError("发货对话框快递公司下拉无选项")
        target = dropdown.get_by_text(ship_channel, exact=True)
        if target.count() > 0:
            target.first.click()
        else:
            options.first.click()
        dialog.locator(".el-form-item", has_text="快递编号").first.locator("input").fill(ship_sn)
        dialog.get_by_role("button", name="确定").click()
        notify = self.page.locator(".el-notification").first
        notify.wait_for(timeout=5000)
        expect(notify).to_contain_text("确认发货成功")
        self._wait_table_reload()

    def expect_shipped(self, order_sn: str):
        # 发货后列表该行状态变为“已发货”。
        self.search_by_order_sn(order_sn)
        self.expect_row_contains("已发货")
