import {size} from "./size.js";
import {api} from './api.js';
import {storageForm} from './setup.js';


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

export async function storage(panel, bind) {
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
    usage(summary, state);
    storageForm(editor, state, save, false);
    editor.oninput = () => { status.textContent = ''; };
    let usageRevision = 0;
    const commit = bind(editor.querySelector('form'), path, state.preferences, async changes => {
        if (!('cache_gib' in changes)) return;
        try {
            const revision = ++usageRevision;
            const latest = await api(path);
            if (revision === usageRevision) usage(summary, latest);
        } catch (err) {
            error.textContent = err.message;
        }
    });

    async function save() {
        const button = editor.querySelector('[type=submit]');
        button.disabled = true;
        status.textContent = 'Saving…';
        error.textContent = '';
        try {
            const {data, message} = await commit('Storage settings saved. Changes apply on the next scheduler cycle.');
            usageRevision++;
            usage(summary, data);
            status.textContent = message;
        } catch (err) {
            error.textContent = err.message;
            status.textContent = '';
        } finally {
            button.disabled = false;
        }
    }
}
