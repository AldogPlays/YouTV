import {api} from './api.js';

export async function backups(panel) {
    panel.innerHTML = `
        <p>Save a copy off this server. Backups include Channels, Sources, exclusions and defaults.
        Media, history, passwords, cookies and Discord credentials stay on this installation.</p>
        <button>Export configuration</button>
        <p>Restore replaces global settings and matching Channels. Other Channels stay in place.
        A number already used by a different Channel blocks the restore.</p>
        <label>Backup file (JSON, up to 16 MiB)<input type="file" accept=".json,application/json"></label>
        <div class="actions"><button disabled>Restore file</button></div>
        <h3>Previous configurations</h3>
        <p>Up to ten versions are kept locally before changes.</p>
        <div class="fields"><label>Saved version<select></select></label></div>
        <div class="actions"><button disabled>Restore version</button><button>Refresh list</button></div>
        <p role="status"></p><div role="alert"></div>`;
    const [download, upload, revert, refresh] = panel.querySelectorAll('button');
    const input = panel.querySelector('input');
    const select = panel.querySelector('select');
    const error = panel.querySelector('[role=alert]');
    const status = panel.querySelector('[role=status]');

    function run(button, action) {
        button.onclick = async () => {
            error.textContent = '';
            button.disabled = true;
            try {
                await action();
            } catch (err) {
                error.textContent = err.message;
            } finally {
                button.disabled = false;
            }
        };
    }

    run(download, async () => {
        const data = await api('/api/backup');
        const link = document.createElement('a');
        link.download = 'youtv-' + new Date().toISOString().slice(0, 10) + '.json';
        link.href = URL.createObjectURL(new Blob([JSON.stringify(data)], {type: 'application/json'}));
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });

    async function restore(data) {
        if (!confirm('Restore configuration and discard unsaved changes in Settings?')) return;
        const {disconnected} = await api('/api/restore', data);
        status.textContent = 'Configuration restored. ' + (disconnected.length
            ? 'Reconnect optional integrations in Settings if needed — ' + disconnected.join(', ') + '.'
            : 'Local integrations remain connected.');
        alert(status.textContent);
        location.reload();
    }

    input.onchange = () => { upload.disabled = !input.files.length; };
    run(upload, async () => {
        const file = input.files[0];
        if (file.size > 16 * 1024 * 1024) throw new Error('Choose a backup up to 16 MiB.');
        let data;
        try {
            data = JSON.parse(await file.text());
        } catch {
            throw new Error('Choose a valid JSON backup.');
        }
        await restore(data);
    });
    run(revert, async () => restore(await api('/api/backup?id=' + select.value)));
    run(refresh, async () => {
        const rows = await api('/api/backups');
        select.replaceChildren();
        for (const {created, id} of rows) {
            select.add(new Option('#' + id + ' · ' + new Date(created * 1000).toLocaleString(), id));
        }
        if (!rows.length) select.add(new Option('No previous configurations'));
        select.disabled = revert.disabled = !rows.length;
    });
    refresh.click();
}
