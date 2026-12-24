"""Browser regressions against the production HTTPS listener and disposable data."""
import os
import socket
import time
import unittest
from unittest.mock import patch

import configuration
from smoke.browser import Browser
from test_downloads import TransferFixture


class AdminUI(TransferFixture):
    def browser(self, width=1240, **options):
        browser = Browser(width, **options)
        self.addCleanup(browser.close)
        browser.login(self.host, self.password['password'], self.root / 'private/cert.pem')
        return browser

    def publish(self):
        # Keep the port reserved but not listening, independent of household services.
        port = socket.socket()
        self.addCleanup(port.close)
        port.bind(('127.0.0.1', 0))
        self.channels[0]['name'] = 'Technology'
        self.channels[1]['name'] = 'Cinema'
        self.channels.extend(dict(number=i, name=name, sources=[]) for i, name in
                             enumerate(['Wild Earth', 'Music', 'Sports', 'Space'], 103))
        configuration.save(self.data, self.channels)
        self.clock = int(time.time())
        self.generate()
        self.enterContext(patch.dict(os.environ, YOUTV_BROADCASTER="127.0.0.1:%d" % port.getsockname()[1]))

    def test_empty_guide(self):
        browser = self.browser(360)
        browser.visit('guide', 'No published Airings')
        self.assertFalse(browser.js("document.querySelector('#tools button').getClientRects().length"))

    def test_offline_broadcaster(self):
        self.publish()
        browser = self.browser()
        browser.visit('dashboard', 'Offline')
        configuration.settings(self.data, 'preferences', {'step': 'jellyfin'})
        browser.visit('setup', 'published guide')
        self.assertNotIn('is on air', browser.content())
        browser.visit('dashboard', 'Offline')
        self.assertIn('Published', browser.content())
        browser.visit('channels', 'Technology')
        self.assertIn('Published', browser.content())
        self.assertNotIn('On air', browser.content())

    def test_invalid_channel_never_opens_a_different_editor(self):
        browser = self.browser()
        browser.visit('channels/101', 'Edit Channel')
        for number in ['0', '999', 'invalid']:
            browser.visit('channels/' + number, 'Channel no longer exists.')
            self.assertNotIn('Edit Channel', browser.content())
            browser.visit('channels', '101')

    def test_storage_denied(self):
        browser = self.browser(deny_storage=True)
        browser.visit('channels', '101')
        browser.choose('View', 'Table')
        browser.until("document.querySelector('table')?.innerText.includes('101')")
        browser.visit('channels/102', 'Edit Channel')
        browser.visit('library', 'No matching Episodes')

    def test_create_and_delete_last_channel(self):
        configuration.save(self.data, [])
        browser = self.browser()
        browser.visit('channels', 'Add your first Channel')
        browser.click('Add your first Channel')
        browser.fill('number', '700')
        browser.fill('name', 'New station')
        browser.click('Create Channel')
        browser.until("location.hash === '#channels/700' && document.body.innerText.includes('New station')")
        browser.click('Delete Channel')
        browser.click('Confirm deletion')
        browser.until("location.hash === '#channels/new' && !!document.querySelector('input[name=number]')")
        browser.visit('channels', 'Add your first Channel')

    def test_deleting_selected_channel_opens_survivor(self):
        browser = self.browser()
        browser.visit('channels/102', 'Edit Channel')
        browser.click('Delete Channel')
        browser.click('Confirm deletion')
        browser.until("location.hash === '#channels/101' && document.querySelector('#content h2')?.innerText.includes('101')")
        self.assertNotIn('102 · 102', browser.content())

    def test_channel_search_and_switching(self):
        self.publish()
        browser = self.browser(360)
        browser.visit('channels', 'Technology')
        browser.choose('Filter', 'Empty')
        browser.search('Cinema')
        self.assertIn('No matching Channels', browser.content())
        browser.click('Clear filters')
        browser.until("document.querySelector('.lineup-summary').innerText.trim() === '6 Channels'")
        browser.js("document.querySelector('.lineup a').click()")
        browser.until("location.hash === '#channels/101' && !!document.querySelector('.sources')")
        browser.choose('Switch Channel', '103 · Wild Earth')
        browser.until("location.hash === '#channels/103' && document.querySelector('#content h2').innerText.includes('Wild Earth')")
        self.assertTrue(browser.js("document.querySelector('.sources input[name=url]').getBoundingClientRect().bottom < innerHeight"))
        browser.capture('first-source')

    def test_setup_channel_editor(self):
        configuration.save(self.data, [])
        configuration.settings(self.data, 'preferences', {'step': 'channels'})
        browser = self.browser(360)
        browser.visit('setup', 'Create Channel')
        browser.fill('number', '700')
        browser.fill('name', 'Science')
        browser.click('Create Channel')
        browser.until("!!document.querySelector('.sources input[name=url]')")
        self.assertIn('700 · Science', browser.content())
        self.assertNotIn('Waiting for your first Channel', browser.content())
        self.assertTrue(browser.js("document.querySelector('.wizard > .actions button:last-child').disabled"))
        self.assertEqual(browser.js('location.hash'), '#setup')
        browser.capture('setup-channel')

    def test_channel_views(self):
        self.publish()
        for width in (1240, 360):
            with self.subTest(width=width):
                browser = self.browser(width)
                browser.visit('channels', 'Technology')
                browser.until("document.querySelector('[aria-label=View]').selectedOptions[0].text === 'Posters'")
                browser.capture('posters')
                for view in ['Table', 'Overview']:
                    browser.choose('View', view)
                    browser.until("document.querySelector('#content').innerText.includes('A shared Episode')")
                    self.assertEqual(browser.js("!!document.querySelector('table')"), view == 'Table')
                    browser.capture(view.lower())
                browser.choose('Sort', 'Name')
                self.assertLess(browser.content().index('Cinema'), browser.content().index('Technology'))
                browser.choose('Filter', 'Published')
                self.assertNotIn('Music', browser.content())
                browser.search('tech')
                self.assertIn('Technology', browser.content())
                self.assertNotIn('Cinema', browser.content())
                browser.search('102')
                self.assertIn('Cinema', browser.content())
                self.assertNotIn('Technology', browser.content())
                if width == 360:
                    browser.click('Menu')
                    browser.click('TV Guide')
                else:
                    browser.visit('guide', 'A shared Episode')
                browser.until("!!document.querySelector('button[data-airing]')")
                browser.capture('guide')
                for route, visible, name in [
                    ('library', 'A shared Episode', 'library'),
                    ('downloads/history', 'A shared Episode', 'history'),
                    ('settings/storage', 'Save storage settings', 'storage'),
                    ('channels/101', 'Edit Channel', 'editor'),
                    ('dashboard', 'Offline', 'dashboard'),
                ]:
                    browser.visit(route, visible)
                    browser.capture(name)


if __name__ == '__main__':
    unittest.main(verbosity=2)
