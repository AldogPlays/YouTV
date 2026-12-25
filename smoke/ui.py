"""Browser regressions against the production HTTPS listener and disposable data."""
import os
import socket
import time
import unittest
from unittest.mock import patch

import configuration
from smoke.browser import Browser
from tests.test_downloads import TransferFixture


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

    def test_only_dashboard_can_confirm_on_air(self):
        self.publish()
        with patch('admin.health.broadcaster', return_value='healthy'):
            browser = self.browser(360)
            browser.visit('dashboard', 'On air')
            self.assertEqual(browser.content().count('On air'), 2)
            browser.visit('channels/101', '1 playable')
            self.assertNotIn('On air', browser.content())
            self.assertIn('Published', browser.content())

    def test_invalid_channel_never_opens_a_different_editor(self):
        browser = self.browser()
        browser.visit('channels/101', 'Edit Channel')
        for number in ['0', '999', 'invalid', '101/extra', '01', '9007199254740992']:
            browser.visit('channels/' + number, 'Channel no longer exists.')
            self.assertNotIn('Edit Channel', browser.content())
            browser.visit('channels', '101')

    def test_stale_selection_and_cancel(self):
        browser = self.browser(360)
        browser.js("sessionStorage.setItem('channel', '999')")
        browser.visit('channels/editor', 'Edit Channel')
        self.assertIn('101 · 101', browser.content())
        browser.choose('Switch Channel', '102 · 102')
        browser.click('+ Add Channel')
        browser.click('Cancel')
        browser.until("document.querySelector('#content h2')?.innerText.includes('102 · 102')")
        self.assertEqual(browser.js('location.hash'), '#channels/editor')
        browser.visit('channels/new', 'Create Channel')
        browser.click('Cancel')
        browser.until("location.hash === '#channels' && !!document.querySelector('.lineup')")
        browser.visit('channels/editor', 'Edit Channel')
        self.assertIn('102 · 102', browser.content())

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
        browser.click('Delete Channel')
        browser.click('Confirm deletion')
        browser.until("document.body.innerText.includes('Create Channel')")
        self.assertEqual(browser.js('location.hash'), '#setup')

    def test_setup_keeps_publication_when_cancelling_add(self):
        configuration.settings(self.data, 'preferences', {'step': 'channels'})
        browser = self.browser(360)
        browser.visit('setup', 'Edit Channel')
        self.publish()
        browser.until("document.body.innerText.includes('has a published guide')")
        browser.click('+ Add Channel')
        browser.click('Cancel')
        self.assertIn('has a published guide', browser.content())
        self.assertFalse(browser.js("document.querySelector('.wizard > .actions button:last-child').disabled"))

    def test_storage_reconciles_another_administrators_save(self):
        first = self.browser()
        first.visit('settings', 'Save storage settings')
        second = self.browser()
        second.visit('settings/storage', 'Save storage settings')
        second.fill('global_gib', '75')
        second.fill('concurrency', '5')
        second.click('Save storage settings')
        second.until("document.body.innerText.includes('Storage settings saved')")
        first.fill('reserve_gib', '11')
        first.click('Save storage settings')
        first.until("document.body.innerText.includes('Storage settings saved')")
        self.assertEqual(first.js("document.querySelector('[name=global_gib]').value"), '75')
        self.assertEqual(first.js("document.querySelector('[name=scan_hours]').form.elements.concurrency.value"), '5')

    def test_failed_settings_save_does_not_publish_changes(self):
        browser = self.browser()
        browser.visit('settings', 'Save download settings')
        browser.until("document.body.innerText.includes('Save storage settings')")
        browser.js("document.querySelector('[name=scan_hours]').form.elements.concurrency.value = 4")
        browser.fill('window_start', '09:00')
        browser.click('Save download settings')
        browser.until("document.body.innerText.includes('Choose different start and end times')")
        storage_value = "document.querySelector('[name=global_gib]').form.elements.concurrency.value"
        self.assertEqual(browser.js(storage_value), '1')
        browser.fill('window_end', '11:00')
        browser.click('Save download settings')
        browser.until("document.body.innerText.includes('Download settings saved')")
        self.assertEqual(browser.js(storage_value), '4')
        browser.visit('settings/programming', 'Save defaults')
        browser.click('Save defaults')
        browser.until("document.body.innerText.includes('No changes.')")

    def test_storage_keeps_edits_made_during_save(self):
        browser = self.browser()
        browser.visit('settings/storage', 'Save storage settings')
        with browser.hold_response('POST', '/api/storage') as wait_for_response:
            browser.fill('global_gib', '60')
            browser.click('Save storage settings')
            wait_for_response()
            browser.fill('global_gib', '30')
        browser.until("document.body.innerText.includes('Newer edits are still unsaved')")
        limit = "document.querySelector('[name=global_gib]').value"
        self.assertEqual(browser.js(limit), '30')
        browser.click('Save storage settings')
        browser.until("document.body.innerText.includes('Storage settings saved')")
        browser.visit('settings', 'Save storage settings')
        self.assertEqual(browser.js(limit), '30')

    def test_late_settings_response_cannot_undo_a_save(self):
        browser = self.browser()
        with browser.hold_response('GET', '/api/programming') as wait_for_response:
            browser.visit('settings', 'Save storage settings')
            wait_for_response()
            browser.fill('cache_gib', '19')
            browser.click('Save storage settings')
            browser.until("document.body.innerText.includes('Storage settings saved')")
        browser.until("document.body.innerText.includes('Save defaults')")
        self.assertEqual(browser.js("document.querySelector('[name=freshness]').form.elements.cache_gib.value"), '19')

    def test_switch_to_rolling_cache_after_upgrade(self):
        self.request('/api/download-settings', dict(target_hours=24), self.cookie)
        browser = self.browser(360)
        browser.visit('settings/downloads', 'Save download settings')
        browser.click('Use rolling cache')
        browser.click('Save download settings')
        browser.until("document.body.innerText.includes('Download settings saved')")
        browser.visit('downloads', 'Rolling cache')
        self.assertIn('0 / 3 ready', browser.content())
        browser.visit('settings/downloads', 'Save download settings')
        self.assertEqual(browser.js("document.querySelector('[name=target_hours]').value"), '0')

    def test_overlapping_storage_and_download_saves(self):
        browser = self.browser()
        browser.visit('settings', 'Save storage settings')
        browser.until("document.body.innerText.includes('Save download settings')")
        storage = "document.querySelector('[name=global_gib]').form.elements"
        downloads = "document.querySelector('[name=target_hours]').form.elements"
        with browser.hold_response('POST', '/api/storage') as wait_for_response:
            browser.js(f"{storage}.concurrency.value = 3")
            browser.js(f"{storage}.bandwidth_mib.value = 12")
            browser.click('Save storage settings')
            wait_for_response()
            browser.js(f"{downloads}.concurrency.value = 5")
            browser.click('Save download settings')
        browser.until("document.body.innerText.includes('Download settings saved')")
        browser.until("document.querySelector('[name=global_gib]').form.querySelector('[type=submit]')?.disabled === false")
        self.assertEqual(browser.js(f"{storage}.concurrency.value"), '5')
        limits = f"[{downloads}.concurrency.value, {downloads}.bandwidth_mib.value]"
        self.assertEqual(browser.js(limits), ['5', '12'])
        browser.visit('settings/downloads', 'Save download settings')
        self.assertEqual(browser.js(limits), ['5', '12'])

    def test_channel_cache_budget_override_and_inheritance(self):
        browser = self.browser()

        def save_budget(value, expected):
            browser.js("document.querySelector('.programming details').open = true")
            browser.fill('cache_gib', value)
            browser.click('Save programming')
            browser.until(f"document.querySelector('.programming summary')?.innerText.includes('{expected} GiB')")

        browser.visit('channels/101', 'Programming ·')
        save_budget('26', 26)
        browser.visit('settings/programming', 'Save defaults')
        browser.fill('cache_gib', '13')
        browser.click('Save defaults')
        browser.until("document.body.innerText.includes('Defaults saved')")
        browser.visit('settings/storage', 'Save storage settings')
        self.assertIn('101 — 0 B of 26 GiB', browser.content())
        self.assertIn('102 — 0 B of 13 GiB', browser.content())
        browser.visit('channels/101', '26 GiB')
        save_budget('', 13)

    def test_settings_keep_drafts_and_share_saved_limits(self):
        browser = self.browser()
        browser.visit('settings', 'Save storage settings')
        browser.until("document.body.innerText.includes('Save download settings') && document.body.innerText.includes('Save defaults')")
        browser.js("""(() => {
            window.storageFields = document.querySelector('[name=global_gib]').form.elements;
            window.downloadFields = document.querySelector('[name=scan_hours]').form.elements;
            window.defaults = document.querySelector('[name=freshness]').form.elements;
            storageFields.concurrency.value = 3;
            storageFields.global_gib.value = 60;
            downloadFields.concurrency.value = 2;
            downloadFields.bandwidth_mib.value = 9;
        })()""")
        browser.click('Save download settings')
        browser.until("document.body.innerText.includes('Download settings saved')")
        self.assertEqual(browser.js("[storageFields.concurrency.value, storageFields.bandwidth_mib.value, storageFields.global_gib.value]"),
                         ['3', '9', '60'])
        browser.js("storageFields.cache_gib.value = 17")
        browser.click('Save storage settings')
        browser.until("document.body.innerText.includes('Storage settings saved')")
        self.assertEqual(browser.js("[downloadFields.concurrency.value, defaults.cache_gib.value]"), ['3', '17'])
        browser.js("defaults.cache_gib.value = 22")
        browser.click('Save defaults')
        browser.until("document.body.innerText.includes('Defaults saved')")
        self.assertEqual(browser.js("storageFields.cache_gib.value"), '22')
        browser.visit('settings/storage', 'Save storage settings')
        self.assertEqual(browser.js("document.querySelector('[name=cache_gib]').value"), '22')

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
