import {api} from './api.js';

function element(tag, text) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    return el;
}

const labels = {
    pause: 'Pause', resume: 'Resume', cancel: 'Cancel', retry: 'Retry now',
    prioritize: 'High priority', normal: 'Normal priority'
};

function poolRow(item, target) {
    const row = element('article');
    const name = element('div', item.number + ' · ' + item.name);
    const hours = item.unique_ms / 3600000;
    const detail = element('div', item.playable + (item.playable === 1 ? ' Episode' : ' Episodes'));
    const progress = element('div', target
        ? hours.toLocaleString(undefined, {maximumFractionDigits: 2}) + ' / ' + target + ' h'
        : item.playable + ' / 3 ready');
    const bar = element('progress');
    bar.setAttribute('aria-label', item.name + (target ? ' unique programming hours' : ' Episodes ready'));
    bar.max = target || 3;
    bar.value = target ? hours : item.playable;
    progress.append(bar);
    row.append(name, detail, progress);
    return row;
}

function sourceRow(item, update) {
    const row = element('article');
    const source = element('div', item.source);
    const date = value => new Date(value * 1000).toLocaleString();
    source.append(element('small', 'Last successful refresh · ' + (item.last ? date(item.last) : 'Never')));
    const next = element('div', item.requested ? 'Requested' : 'Next · ' + (item.next ? date(item.next) : 'Due'));
    const button = element('button', 'Refresh now');
    button.disabled = item.requested;
    button.onclick = () => update({action: 'refresh', source: item.source});
    row.append(source, next, button);
    return row;
}

function jobRow(job, update) {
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
        detail.textContent = job.retry ? 'Retry ' + new Date(job.retry * 1000).toLocaleString() : 'Manual retry';
    }
    if (job.retries) detail.append(element('small', 'Retries · ' + job.retries));
    if (job.priority) episode.append(element('small', 'High priority'));
    row.append(episode, state, detail);
    if (job.actions.length) {
        const actions = element('div');
        actions.className = 'controls';
        for (const action of job.actions) {
            const button = element('button', labels[action]);
            button.className = 'secondary';
            button.onclick = () => update({action, id: job.id});
            actions.append(button);
        }
        row.append(actions);
    }
    return row;
}

export const downloadLinks = [['queue', 'Queue', '↓'], ['history', 'History', '↶'], ['failures', 'Failures', '⚠']];

export async function downloads(view, {target: selected = 'queue', tools}) {
    const list = element('div');
    const error = element('div');
    error.setAttribute('role', 'alert');
    view.className = 'downloads';
    const sources = element('section');
    const pools = element('section');
    view.append(error, list, pools, sources);
    let data;
    const buttons = {};
    function render() {
        for (const [key, button] of Object.entries(buttons)) {
            button.setAttribute('aria-pressed', key === selected);
            button.lastElementChild.textContent = button.dataset.title + ' (' + data[key].length + ')';
        }
        const {channels, target_hours} = data.population;
        pools.replaceChildren(element('h2', target_hours ? 'Unique programming hours' : 'Rolling cache'),
            element('small', target_hours ? 'Each playable Episode counts once. Repeats in the guide add no time.'
                : 'Current Episode, next Episode and one backup. Older downloads stay until published Airings finish.'),
            ...channels.map(channel => poolRow(channel, target_hours)));
        pools.hidden = !channels.length;
        const jobs = data[selected];
        list.replaceChildren(...jobs.map(job => jobRow(job, update)));
        sources.replaceChildren(element('h2', 'Source refreshes'),
            ...data.sources.map(source => sourceRow(source, update)));
        if (!data.sources.length) sources.append(element('p', 'No enabled Sources.'));
        if (!jobs.length) list.append(element('p', {
            queue: 'No downloads queued.', history: 'No download history.', failures: 'No failures.'
        }[selected]));
    }
    for (const [key, title, icon] of downloadLinks) {
        const button = element('button');
        button.append(element('span', icon), element('small', title));
        button.dataset.title = title;
        button.onclick = () => {
            location.hash = 'downloads/' + key;
        };
        buttons[key] = button;
        tools.append(button);
    }
    let generation = 0;
    let timer;
    async function update(body) {
        if (!view.isConnected) return;
        clearTimeout(timer);
        const request = ++generation;
        try {
            const result = await api('/api/downloads', body);
            result.population = await api('/api/population');
            if (request !== generation) return;
            error.textContent = '';
            if (JSON.stringify(data) !== JSON.stringify(result)) {
                data = result;
                render();
            }
        } catch (err) {
            if (request === generation) error.textContent = err.message;
        }
        if (view.isConnected && request === generation) timer = setTimeout(update, 2000);
    }
    await update();
}
