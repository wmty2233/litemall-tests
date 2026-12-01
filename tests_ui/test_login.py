"""项目 B · 登录：正确进首页、密码错误、空账号/密码校验、未登录直访内页。
联调实测（2026-12-01）：密码错误时前端弹 el-notification
“失败 / 用户帐号或密码不正确”；空账号/密码提交触发表单校验；
密码少于 6 位触发“管理员密码长度应大于6”。用例只调 Page 方法，
不直接写定位代码。
"""
import allure
import pytest

from tests_ui.pages.login_page import LoginPage

pytestmark = [pytest.mark.ui, pytest.mark.smoke]


@allure.feature("B-登录")
class TestLogin:
    def test_login_success_enters_home(self, page, admin_base):
        login = LoginPage(page, admin_base)
        login.login_as_admin()  # 正确账号进首页（内含 expect_logged_in）

    @pytest.mark.parametrize("username,password", [
        ("admin123", "wrong-password"),
        ("not-exist-admin", "admin123"),
        ("mall123", "wrong-password"),
    ])
    def test_login_wrong_password_shows_error(self, page, admin_base, username, password):
        login = LoginPage(page, admin_base)
        login.goto()
        login.login(username, password)
        # 后端 605“用户帐号或密码不正确”，前端以 el-notification 提示。
        login.expect_error_message("用户帐号或密码不正确")

    @pytest.mark.parametrize("username,password,error_text", [
        ("", "admin123", "管理员账户不允许为空"),
        ("admin123", "", "管理员密码不允许为空"),
        ("", "", "管理员账户不允许为空"),
        ("admin123", "123", "管理员密码长度应大于6"),
    ])
    def test_login_empty_fields_validation(self, page, admin_base, username, password,
                                           error_text):
        login = LoginPage(page, admin_base)
        login.goto()
        login.login(username, password)
        login.expect_validation_message(error_text)

    def test_direct_access_inner_page_redirects_to_login(self, page, admin_base):
        # 未登录直接访问内页应跳回登录页（路由守卫：无 token 时跳登录）。
        page.goto(admin_base.rstrip("/") + "/#/goods/list")
        login = LoginPage(page, admin_base)
        login.expect_redirected_to_login()
