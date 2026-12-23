import {api} from './api.js';

const endpoint = '/api/programming';

export async function programming(panel, channel, reload) {
    panel.classList.add('programming');
    let defaults;
    try {
        defaults = await api(endpoint);
    } catch (error) {
        panel.textContent = error.message;
        return;
    }
    if (!panel.isConnected) return;
    let host = panel;
    if (channel) {
        const values = {...defaults, ...channel};
        host = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = `Programming · ${values.freshness}× · ${values.height}p · ${values.cache_gib} GiB`;
        host.append(summary);
        panel.append(host);
    }
    const form = document.createElement('form');
    form.innerHTML = `<p>${channel ? 'Clear a field to use the default from Settings.'
        : 'These defaults apply to every Channel without an override.'}</p>
        <div class="program-fields">
          <label>Freshness (×)<input type="number" name="freshness" min="1" max="10" step="any"></label>
          <label>Broadcast target<select name="height">
            <option value="720">720p</option><option value="1080">1080p</option>
          </select></label>
          <label>Cache budget (GiB)<input type="number" name="cache_gib" min="0" max="10000" step="any"></label>
        </div>
        <p>Freshness gives new releases extra weight that halves each week. At 1× all ages have equal weight.
        Repeat avoidance and Creator variety still apply. Published Airings stay in the rolling 24-hour guide.</p>
        <p>The broadcast target applies when transcoding. Compatible streams can pass through at their original
        resolution. Set download quality separately in Settings → Downloads.</p>
        <div role="alert"></div><button>${channel ? 'Save programming' : 'Save defaults'}</button>
        <span role="status"></span>`;
    host.append(form);
    const fields = form.elements;
    const keys = Object.keys(defaults);
    const baseline = {...(channel || defaults)};
    if (channel) {
        fields.height.prepend(new Option(`Default · ${defaults.height}p`, ''));
        for (const key of ['cache_gib', 'freshness']) fields[key].placeholder = `Default · ${defaults[key]}`;
    } else {
        const listener = new AbortController();
        window.addEventListener('hashchange', () => listener.abort(), {once: true});
        window.addEventListener('budgetchange', event => {
            fields.cache_gib.value = baseline.cache_gib = event.detail;
        }, {signal: listener.signal});
    }
    for (const key of keys) {
        fields[key].value = baseline[key] ?? '';
        fields[key].required = !channel;
    }
    const status = form.querySelector('[role=status]');
    const error = form.querySelector('[role=alert]');
    form.oninput = () => status.textContent = error.textContent = '';
    form.onsubmit = async event => {
        event.preventDefault();
        const changes = {};
        for (const key of keys) {
            const value = fields[key].value === '' ? null : Number(fields[key].value);
            if (value !== (baseline[key] ?? null)) changes[key] = value;
        }
        if (!Object.keys(changes).length) {
            status.textContent = 'No changes.';
            return;
        }
        const button = form.querySelector('button');
        button.disabled = true;
        try {
            const saved = await api(endpoint, channel ? {number: channel.number, ...changes} : changes);
            if (!panel.isConnected) return;
            if (channel) return await reload();
            Object.assign(baseline, changes);
            if ('cache_gib' in changes) window.dispatchEvent(new CustomEvent('budgetchange', {detail: saved.cache_gib}));
            status.textContent = 'Defaults saved.';
        } catch (e) {
            error.textContent = e.message;
        } finally {
            button.disabled = false;
        }
    };
}
