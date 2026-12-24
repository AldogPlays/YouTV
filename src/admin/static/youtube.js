import {api} from './api.js';

export function youtube(panel, onChange = () => {}) {
    panel.innerHTML = `<p role="status"></p>
        <form hidden>
            <p>Export cookies for youtube.com only in Netscape format. This file grants
            account access. Keep it private. Public downloads work signed out.</p>
            <label>YouTube cookies.txt (256 KiB maximum)
                <input type="file" accept=".txt" required></label>
            <div class="actions">
                <button type="submit">Upload cookies.txt</button>
                <button type="button" class="secondary">Test connection</button>
                <button type="button" class="secondary">Disconnect</button>
            </div>
        </form>
        <div role="alert"></div>`;
    const form = panel.querySelector('form');
    const input = form.querySelector('input');
    const [upload, test, disconnect] = form.querySelectorAll('button');
    const status = panel.querySelector('[role=status]');
    const error = panel.querySelector('[role=alert]');

    async function update(action) {
        const previous = status.textContent;
        status.textContent = 'Checking YouTube session…';
        error.textContent = '';
        for (const control of form.elements) control.disabled = true;
        try {
            const body = action ? {action} : undefined;
            if (action === 'upload') {
                const file = input.files[0];
                if (file.size > 256 * 1024) throw new Error('Choose a file up to 256 KiB.');
                body.cookies = await file.text();
            }
            const {state, checked, maintenance} = await api('/api/youtube', body);
            const absent = state === 'disconnected';
            const text = {connected: 'Connected', disconnected: 'Signed out',
                expired: 'Session expired. Replace cookies.txt to reconnect.',
                unavailable: 'Could not verify YouTube. Public downloads continue.'};
            const refresh = {active: 'Automatic refresh active',
                retrying: 'Automatic refresh will retry in about an hour',
                stopped: 'Automatic refresh stopped'};
            status.textContent = text[state] + (maintenance ? ' · ' + refresh[maintenance] : '')
                + (checked
                ? ' · Last checked ' + new Date(checked * 1000).toLocaleString() : '');
            upload.textContent = absent ? 'Upload cookies.txt' : 'Replace cookies.txt';
            test.hidden = disconnect.hidden = absent;
            form.hidden = false;
            form.reset();
            onChange(state === 'connected');
        } catch (problem) {
            status.textContent = previous;
            error.textContent = problem.message;
        } finally {
            for (const control of form.elements) control.disabled = false;
        }
    }
    form.onsubmit = event => {
        event.preventDefault();
        update('upload');
    };
    test.onclick = () => update('test');
    disconnect.onclick = () => update('disconnect');
    update();
}
