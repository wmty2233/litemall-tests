"""UI 测试 fixture：admin_base 来自根 conftest；logged_in_page 为已登录
管理后台的 Page（每用例新建浏览器上下文，互不干扰）。

联调实测（2026-12-01）：pytest-playwright 默认找不到浏览器，必须用
/usr/bin/chromium-headless-shell + --no-sandbox 启动（Chromium 150
headless-shell）。本文件覆盖插件的 page fixture，改用上述方式启动。
"""
import pytest

from tests_ui.pages.login_page import LoginPage


@pytest.fixture
def page(playwright):
    browser = playwright.chromium.launch(
        executable_path="/usr/bin/chromium-headless-shell",
        args=["--no-sandbox"])
    context = browser.new_context()
    pg = context.new_page()
    yield pg
    context.close()
    browser.close()


@pytest.fixture
def logged_in_page(page, admin_base):
    login = LoginPage(page, admin_base)
    login.login_as_admin()
    yield page
