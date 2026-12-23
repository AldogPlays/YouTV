import {shareTransfers} from './download-settings.js';
import {api} from './api.js';
import {storageForm} from './setup.js';

function size(bytes) {
    const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
    let index = 0;
    while (bytes >= 1024 && index < units.length - 1) {
        bytes /= 1024;
        index++;
    }
    return Number(bytes.toFixed(2)) + ' ' + units[index];
}

function usage(panel, state) {
    panel.innerHTML = `<strong></strong><p></p><div role="status"></div><ul></ul>`;
    panel.querySelector('strong').textContent =
        `${size(state.physical_bytes)} of ${size(state.limit_bytes)} used · ${size(state.saved_bytes)} saved by sharing`;
    panel.querySelector('p').textContent = 'Shared Episodes count once on disk and fully against each Channel’s budget.';
    panel.querySelector('[role=status]').textContent =
        [state.paused && 'New downloads paused. ' + state.paused, state.cleanup].filter(Boolean).join(' ');
    for (const channel of state.channels) {
        const row = document.createElement('li');
        row.textContent = `${channel.number} · ${channel.name} — ${size(channel.used_bytes)} of ${size(channel.budget_bytes)}`;
        panel.querySelector('ul').append(row);
    }
}

export async function storage(panel) {
    const path = '/api/storage';
    panel.innerHTML = '<div></div><section></section><p role="status"></p><div role="alert"></div>';
    const summary = panel.querySelector('div');
    const editor = panel.querySelector('section');
    const status = panel.querySelector('[role=status]');
    const error = panel.querySelector('[role=alert]');
    let state;
    try {
        state = await api(path);
    } catch (err) {
        error.textContent = err.message;
        return;
    }
    if (!panel.isConnected) return;
    const settings = panel.parentElement.parentElement;
    function render() {
        usage(summary, state);
        storageForm(editor, state, save, false);
        editor.oninput = () => { status.textContent = ''; };
    }
    function update(values) {
        const form = editor.querySelector('form');
        for (const [key, value] of Object.entries(values)) {
            form.elements[key].value = value;
            state.preferences[key] = value;
        }
        form.dispatchEvent(new Event('input', {bubbles: true}));
    }
    render();
    settings.addEventListener('transferschange', event => {
        if (event.target === panel) return;
        update(event.detail);
    });
    async function budgetChanged(event) {
        if (state.preferences.cache_gib === event.detail) return;
        update({cache_gib: event.detail});
        try {
            usage(summary, await api(path));
        } catch (err) {
            error.textContent = err.message;
        }
    }
    window.addEventListener('budgetchange', budgetChanged);
    window.addEventListener('hashchange', () => window.removeEventListener('budgetchange', budgetChanged), {once: true});

    async function save(values) {
        const button = editor.querySelector('[type=submit]');
        button.disabled = true;
        status.textContent = 'Saving…';
        error.textContent = '';
        try {
            const changes = Object.fromEntries(Object.entries(values).filter(([k, v]) => state.preferences[k] !== v));
            state = await api(path, changes);
            render();
            shareTransfers(panel, changes);
            if ('cache_gib' in changes) window.dispatchEvent(new CustomEvent('budgetchange', {detail: changes.cache_gib}));
            status.textContent = 'Storage settings saved. Changes apply on the next scheduler cycle.';
        } catch (err) {
            error.textContent = err.message;
            status.textContent = '';
            button.disabled = false;
        }
    }
}
