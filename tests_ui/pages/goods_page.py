"""项目 B · Page Object：商品管理页。
联调实测（2026-12-01）：
- 列表页 #/goods/list：搜索框 placeholder 为“请输入商品ID/请输入商品
  编号/请输入商品名称”，按钮为“查找”（不是“查询”）；表格列为
  商品ID/名称/图片/分享图/详情/市场售价/当前价格/是否新品/是否热品/
  是否在售/操作，行内按钮只有“查看/编辑/删除”，没有 el-switch；
  “是否在售”是一列文本（在售/未售），上下架靠编辑页的单选框改。
- 新建是独立页面 #/goods/create（不是弹窗）：必填只有商品编号与
  商品名称（前端 rules；后端 validate 同样只强制这两项）；提交按钮
  为“上架”，成功弹 notify“创建成功”并跳回列表；重名时后端返回
  611“商品名已经存在”，前端以 MessageBox.alert（.el-message-box）
  显示“业务错误：商品名已经存在”。
- 编辑是独立页面 #/goods/edit?id=xxx，提交按钮为“更新商品”。
- 商品库存：新建/编辑页“商品库存”表默认一行标准规格（售价 0、数量 0），
  点行内“设置”打开货品对话框（字段：货品售价/货品数量），填好点确定。
定位优先 text/role，少用绝对 XPath；用 Playwright 自动等待，不 sleep。
"""
import time

from playwright.sync_api import Page, TimeoutError, expect


class GoodsPage:
    def __init__(self, page: Page, admin_base: str):
        self.page = page
        self.admin_base = admin_base.rstrip("/")

    # -- 导航 --
    def goto(self):
        self.page.get_by_text("商品管理").first.click()
        self.page.get_by_text("商品列表").first.click()
        self.page.locator(".el-table").first.wait_for(timeout=10000)

    def goto_create(self):
        self.page.goto(self.admin_base + "/#/goods/create")
        self.page.get_by_text("商品名称").first.wait_for(timeout=10000)

    def goto_edit_by_id(self, goods_id):
        self.page.goto(self.admin_base + f"/#/goods/edit?id={goods_id}")
        self.page.get_by_text("商品名称").first.wait_for(timeout=10000)

    # -- 列表 --
    def search_by_name(self, name: str):
        self.page.get_by_placeholder("请输入商品名称").fill(name)
        self.page.get_by_role("button", name="查找").click()
        self._wait_table_reload()

    def search_by_id(self, goods_id: str):
        self.page.get_by_placeholder("请输入商品ID").fill(str(goods_id))
        self.page.get_by_role("button", name="查找").click()
        self._wait_table_reload()

    def _wait_table_reload(self):
        try:
            self.page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            self.page.wait_for_timeout(800)

    def _row(self, goods_name: str):
        return self.page.locator(".el-table__row", has_text=goods_name).first

    def get_goods_id(self, goods_name: str) -> str:
        """行内第 3 列（td[2]）为商品ID。"""
        row = self._row(goods_name)
        row.wait_for(timeout=10000)
        return row.locator("td").nth(2).inner_text().strip()

    def get_row_on_sale_text(self, goods_name: str) -> str:
        """行内“是否在售”列（td[11]）文案：在售/未售。"""
        row = self._row(goods_name)
        row.wait_for(timeout=10000)
        return row.locator("td").nth(11).inner_text().strip()

    def expect_row_contains(self, text: str):
        expect(self.page.locator(".el-table").first).to_contain_text(text)

    def expect_row_not_contains(self, text: str):
        expect(self.page.locator(".el-table").first).not_to_contain_text(text)

    def go_to_page(self, page_number: int):
        self.page.locator(".el-pagination").get_by_text(str(page_number), exact=True).click()
        self._wait_table_reload()

    # -- 上架/下架：编辑页“是否在售”单选框 --
    def set_on_sale(self, goods_name: str, on_sale: bool):
        goods_id = self.get_goods_id(goods_name)
        self.goto_edit_by_id(goods_id)
        form_item = self.page.locator(".el-form-item", has_text="是否在售").first
        form_item.get_by_text("在售" if on_sale else "未售", exact=True).click()
        self.page.get_by_role("button", name="更新商品").click()
        self.page.wait_for_url("**/goods/list**", timeout=10000)
        self.page.locator(".el-table").first.wait_for(timeout=10000)

    def toggle_on_sale(self, goods_name: str):
        """兼容旧接口：按下架再上架恢复原状。"""
        self.set_on_sale(goods_name, False)
        self.set_on_sale(goods_name, True)

    # -- 新建/编辑 --
    def _fill_by_label(self, scope, label: str, value: str):
        scope.locator(".el-form-item", has_text=label).first.locator("input").first.fill(value)

    def _set_product(self, price: str, stock: str):
        """商品库存表行内点“设置”，在货品对话框里填售价与数量。
        注意：页面里有多个 .el-dialog（规格/货品/参数对话框，平时隐藏），
        必须用 :visible 定位当前弹出的那一个。"""
        self.page.get_by_role("button", name="设置").first.click()
        dialog = self.page.locator(".el-dialog:visible").first
        dialog.wait_for(timeout=5000)
        self._fill_by_label(dialog, "货品售价", price)
        self._fill_by_label(dialog, "货品数量", stock)
        dialog.get_by_role("button", name="确定").click()
        self.page.wait_for_timeout(300)

    def create_goods(self, name: str, price: str = "99", stock: str = "100"):
        """新建商品并上架：填商品编号（唯一）+ 商品名称 + 市场售价，
        设置货品售价/库存，点“上架”；成功后回到列表页。"""
        self.goto_create()
        self._fill_by_label(self.page, "商品编号", f"SN{int(time.time())}")
        self._fill_by_label(self.page, "商品名称", name)
        self._fill_by_label(self.page, "市场售价", price)
        self._set_product(price, stock)
        self.page.get_by_role("button", name="上架").click()
        try:
            self.page.wait_for_url("**/goods/list**", timeout=10000)
        except TimeoutError:
            # 提交被拒时（如重名 611）不跳转，改为弹 MessageBox；
            # 此时直接返回，由调用方断言提示内容。
            if self.page.locator(".el-message-box").is_visible():
                return
            raise
        self.page.locator(".el-table").first.wait_for(timeout=10000)

    def open_create_dialog(self):
        """兼容旧接口名：实际是打开新建页面。"""
        self.goto_create()

    def trigger_create_validation_error(self):
        """新建页的“上架”按钮不触发表单校验（直接调接口，空提交时后端
        401、前端弹 MessageBox“业务错误：参数不对”）；必填校验只在字段
        blur 时触发。本方法点进商品编号再点商品名称（使其 blur），
        应出现“商品编号不能为空”的校验提示。"""
        sn_input = self.page.locator(".el-form-item", has_text="商品编号") \
            .first.locator("input").first
        sn_input.click()
        self.page.locator(".el-form-item", has_text="商品名称") \
            .first.locator("input").first.click()

    def expect_create_validation_error(self, text: str = "商品编号不能为空"):
        locator = self.page.locator(".el-form-item__error").first
        locator.wait_for(timeout=5000)
        if text:
            expect(locator).to_contain_text(text)

    def expect_duplicate_name_rejected(self):
        """重名：MessageBox.alert 显示“业务错误：商品名已经存在”。"""
        box = self.page.locator(".el-message-box").first
        box.wait_for(timeout=5000)
        expect(box).to_contain_text("已经存在")
        box.get_by_role("button", name="确定").click()

    def open_edit_dialog(self, goods_name: str):
        goods_id = self.get_goods_id(goods_name)
        self.goto_edit_by_id(goods_id)

    def edit_goods_name(self, old_name: str, new_name: str):
        self.open_edit_dialog(old_name)
        self._fill_by_label(self.page, "商品名称", new_name)
        self.page.get_by_role("button", name="更新商品").click()
        self.page.wait_for_url("**/goods/list**", timeout=10000)
        self.page.locator(".el-table").first.wait_for(timeout=10000)
