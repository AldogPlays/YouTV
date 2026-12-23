import {api} from './api.js';

export function shareTransfers(panel, changes) {
    const detail = {};
    for (const key of ['concurrency', 'bandwidth_mib']) {
        if (key in changes) detail[key] = changes[key];
    }
    if (Object.keys(detail).length) panel.dispatchEvent(new CustomEvent('transferschange', {bubbles: true, detail}));
}

export async function downloadSettings(panel) {
    const path = '/api/download-settings';
    panel.innerHTML = `<form hidden>
        <div class="fields">
            <label>Concurrent transfers<input name="concurrency" type="number" min="1" max="32" required></label>
            <label>Total MiB/s (0 for unlimited)<input name="bandwidth_mib" type="number" min="0" max="1000000" step="any" required></label>
            <label>Maximum quality<select name="quality">
                <option value="480">480p</option><option value="720">720p</option>
                <option value="1080">1080p</option><option value="1440">1440p</option>
                <option value="2160">2160p</option>
            </select></label>
            <label>Refresh Sources every (hours)<input name="scan_hours" type="number" min="1" max="168" required></label>
            <label>Unique programming hours per Channel<input name="target_hours" type="number" min="1" max="8760" required></label>
            <label>Retry failed downloads<select name="auto_retry">
                <option value="true">Automatically</option><option value="false">Manually</option>
            </select></label>
        </div>
        <p>Channels can play after one Episode. Filling stops at the target or when space or eligible Episodes run out. The guide still covers 24 hours using repeats.</p>
        <p>Bandwidth is split evenly among configured slots. Download quality is independent of broadcast targets. Compatible streams can pass through at their original resolution.</p>
        <div class="fields">
            <label>Start (UTC)<input name="window_start" type="time"></label>
            <label>End (UTC)<input name="window_end" type="time"></label>
        </div>
        <p>Leave both times blank for all-day downloads. Windows can cross midnight. Active transfers can finish after the window closes.</p>
        <button>Save download settings</button>
    </form><p role="status"></p><div role="alert"></div>`;
    const form = panel.querySelector('form');
    const status = panel.querySelector('[role=status]');
    const error = panel.querySelector('[role=alert]');
    const button = form.querySelector('button');
    let values;
    try {
        values = await api(path);
        for (const [key, value] of Object.entries(values)) form.elements[key].value = value;
        form.hidden = false;
    } catch (err) {
        error.textContent = err.message;
        return;
    }
    panel.parentElement.parentElement.addEventListener('transferschange', event => {
        if (event.target === panel) return;
        for (const [key, value] of Object.entries(event.detail)) {
            values[key] = form.elements[key].value = value;
        }
    });
    form.oninput = () => { status.textContent = ''; };
    form.onsubmit = async event => {
        event.preventDefault();
        const body = Object.fromEntries(new FormData(form));
        for (const key of ['concurrency', 'bandwidth_mib', 'quality', 'scan_hours', 'target_hours']) body[key] = Number(body[key]);
        body.auto_retry = body.auto_retry === 'true';
        button.disabled = true;
        error.textContent = '';
        status.textContent = 'Saving…';
        try {
            const changes = Object.fromEntries(Object.entries(body).filter(([k, v]) => values[k] !== v));
            await api(path, changes);
            Object.assign(values, changes);
            shareTransfers(panel, changes);
            status.textContent = 'Download settings saved. Changes apply on the next scheduler cycle.';
        } catch (err) {
            error.textContent = err.message;
            status.textContent = '';
        } finally {
            button.disabled = false;
        }
    };
}
