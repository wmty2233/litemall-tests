"""项目 B · Page Object：管理后台登录页（http://localhost:9527）。
联调实测（2026-12-01）：登录路由 #/login；输入框 placeholder 为
“管理员账户/管理员密码”；密码错/账号不存在时后端返回 605
“用户帐号或密码不正确”，前端以 el-notification（标题“失败”）提示，
不是 el-message；空账号/密码提交触发表单校验
（“管理员账户不允许为空/管理员密码不允许为空”，密码 <6 位时
“管理员密码长度应大于6”）；登录成功进 #/dashboard，侧边栏含“首页”。
"""
from playwright.sync_api import Page, expect


class LoginPage:
    URL_PATH = "/#/login"

    def __init__(self, page: Page, admin_base: str):
        self.page = page
        self.admin_base = admin_base.rstrip("/")

    def goto(self):
        self.page.goto(self.admin_base + self.URL_PATH)
        self.page.get_by_placeholder("管理员账户").wait_for()

    def login(self, username: str, password: str):
        self.page.get_by_placeholder("管理员账户").fill(username)
        self.page.get_by_placeholder("管理员密码").fill(password)
        self.page.get_by_role("button", name="登录").click()

    def login_as(self, username: str, password: str):
        self.goto()
        self.login(username, password)
        self.expect_logged_in()

    def login_as_admin(self):
        self.login_as("admin123", "admin123")

    def expect_logged_in(self):
        # 登录成功进入首页：侧边栏菜单含“首页”。
        self.page.get_by_text("首页").first.wait_for(timeout=10000)

    def expect_error_message(self, text: str = "用户帐号或密码不正确"):
        # 登录失败：el-notification，标题“失败”，内容为后端 errmsg。
        locator = self.page.locator(".el-notification").first
        locator.wait_for(timeout=5000)
        if text:
            expect(locator).to_contain_text(text)

    def expect_validation_message(self, text: str = ""):
        # 空账号/密码（或密码过短）提交后，表单下方出现校验提示。
        locator = self.page.locator(".el-form-item__error").first
        locator.wait_for(timeout=5000)
        if text:
            expect(locator).to_contain_text(text)

    def expect_redirected_to_login(self):
        self.page.wait_for_url("**/login**", timeout=10000)

    def sidebar_text(self):
        return self.page.locator(".el-menu").first.inner_text()
