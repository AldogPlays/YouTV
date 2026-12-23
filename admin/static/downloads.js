import {api} from './api.js';

function element(tag, text) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    return el;
}

function jobRow(job) {
    const row = element('article');
    const episode = element('div');
    episode.append(element('strong', job.title || job.video),
        element('small', 'Channels ' + job.channels.join(', ')));
    const state = element('div', job.state[0].toUpperCase() + job.state.slice(1));
    if (job.state === 'active') {
        const bar = element('progress');
        bar.max = 100;
        bar.setAttribute('aria-label', 'Download progress');
        if (job.progress != null) {
            bar.value = job.progress;
            state.append(' · ' + job.progress + '%');
        }
        state.append(bar);
        if (job.speed != null) state.append(element('small',
            job.speed < 1048576 ? Math.round(job.speed / 1024) + ' KiB/s' :
                (job.speed / 1048576).toFixed(1) + ' MiB/s'));
    }
    const detail = element('div', new Date(job.updated * 1000).toLocaleString());
    if (job.state === 'failed') {
        state.append(element('small', job.failure));
        detail.textContent = 'Retry ' + new Date(job.retry * 1000).toLocaleString();
    }
    if (job.retries) detail.append(element('small', 'Retries · ' + job.retries));
    row.append(episode, state, detail);
    return row;
}

export async function downloads(view) {
    const tabs = element('div');
    const list = element('div');
    const error = element('div');
    error.setAttribute('role', 'alert');
    view.className = 'downloads';
    view.append(tabs, list, error);
    let selected = 'queue';
    let data;
    const buttons = {};
    function render() {
        for (const [key, button] of Object.entries(buttons)) {
            button.className = key === selected ? '' : 'secondary';
            button.setAttribute('aria-pressed', key === selected);
            button.textContent = button.dataset.title + ' (' + data[key].length + ')';
        }
        const jobs = data[selected];
        list.replaceChildren(...jobs.map(jobRow));
        if (!jobs.length) list.append(element('p', {
            queue: 'No downloads queued.', history: 'No completed downloads.', failures: 'No failures.'
        }[selected]));
    }
    for (const title of ['Queue', 'History', 'Failures']) {
        const key = title.toLowerCase();
        const button = element('button', title);
        button.dataset.title = title;
        button.onclick = () => {
            selected = key;
            if (data) render();
        };
        buttons[key] = button;
        tabs.append(button);
    }
    async function update() {
        if (!view.isConnected) return;
        try {
            data = await api('/api/downloads');
            error.textContent = '';
            render();
        } catch (err) {
            error.textContent = err.message;
        }
        if (view.isConnected) setTimeout(update, 2000);
    }
    await update();
}
