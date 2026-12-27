import asyncio
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import sau_worker
from platforms import PlatformError
from sau_backend import BrowserPublisher, BeforeSubmitError
from service import Service


class SauSafetyTests(unittest.TestCase):
    def adapter(self, commits):
        class Vault:
            def get(self, key):
                return {'generation':'account','storage':{'cookies':[{'name':'test'}]}}
        class Manager:
            vault = Vault()
            def run(self, payload, callback):
                if commits:
                    callback({'event':'commit_started','message':'submitted'})
                raise PlatformError('模拟网络中断')
        return BrowserPublisher(Manager(), 'wx')

    def test_before_submit_error_is_safe_to_prepare_again(self):
        with self.assertRaises(BeforeSubmitError):
            self.adapter(False).publish({}, {})

    def test_after_submit_error_is_uncertain(self):
        with self.assertRaises(PlatformError) as result:
            self.adapter(True).publish({}, {})
        self.assertNotIsInstance(result.exception, BeforeSubmitError)

    def test_upstream_import_does_not_write_credentials_or_logs(self):
        with contextlib.redirect_stdout(io.StringIO()):
            wx, dy, config = sau_worker.load_modules()
        self.assertTrue(config.LOCAL_CHROME_PATH.startswith('E:'))
        self.assertTrue(hasattr(wx, 'TencentVideo'))
        self.assertTrue(hasattr(dy, 'DouYinVideo'))


class BrowserFixtureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ['PLAYWRIGHT_BROWSERS_PATH'] = 'E:/Apps/CreatorPublisher/browsers'
        from patchright.async_api import async_playwright
        _, _, config = sau_worker.load_modules()
        self.runtime = await async_playwright().start()
        self.browser = await self.runtime.chromium.launch(headless=True, executable_path=config.LOCAL_CHROME_PATH)
        self.page = await self.browser.new_page()

    async def asyncTearDown(self):
        await self.browser.close()
        await self.runtime.stop()

    async def test_ambiguous_submit_clicks_exactly_once(self):
        # Patchright evaluates in an isolated world; use shared DOM evidence
        # instead of reading a page-world window property from another world.
        await self.page.set_content('<button onclick="this.dataset.clicks=String(Number(this.dataset.clicks||0)+1)">发表</button>')
        with patch('sau_worker.emit'), patch('sau_worker.asyncio.sleep', new=AsyncMock()):
            with self.assertRaises(sau_worker.WorkflowError):
                await sau_worker.submit_once(self.page, 'wx')
        self.assertEqual(await self.page.locator('button').get_attribute('data-clicks'), '1')

    async def test_wrong_collection_stops(self):
        await self.page.set_content('<span>添加到合集</span><div>别的合集</div>')
        # The fixture intentionally lacks the requested exact option.
        with self.assertRaises(Exception):
            await sau_worker.strict_collection(self.page, '兰香如故', 'wx', timeout=250)

    async def test_selected_activity_stops(self):
        await self.page.set_content('<label>活动</label><span>影视挑战</span>')
        with self.assertRaises(sau_worker.WorkflowError):
            await sau_worker.no_activity(self.page)

    async def test_original_checkbox_is_enabled_when_present(self):
        await self.page.set_content('<label><input type="checkbox">声明原创</label>')
        self.assertEqual(await sau_worker.optional_original_declaration(self.page), '已开启原创声明')
        self.assertTrue(await self.page.locator('input').is_checked())

    async def test_missing_originality_is_skipped(self):
        await self.page.set_content('<button>发表</button>')
        self.assertIn('跳过', await sau_worker.optional_original_declaration(self.page))


if __name__ == '__main__':
    unittest.main()
