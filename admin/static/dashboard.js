import {notifications} from "./notifications.js";
import {api} from './api.js';

const date = epoch => new Date(epoch * 1000).toLocaleString();
const label = state => state[0].toUpperCase() + state.slice(1);

function size(bytes) {
    const unit = bytes ? Math.min(4, Math.floor(Math.log2(bytes) / 10)) : 0;
    return Number((bytes / 1024 ** unit).toFixed(2)) + ' ' + ['B', 'KiB', 'MiB', 'GiB', 'TiB'][unit];
}

function node(tag, text, warning = false) {
    const element = document.createElement(tag);
    if (text) element.textContent = text;
    if (warning) element.className = 'warning';
    return element;
}

function link(text, page) {
    const anchor = node('a', text);
    anchor.href = '#' + page;
    return anchor;
}

function heading(text, page, action) {
    const heading = node('h2', text);
    heading.append(link(action, page));
    return heading;
}

function row(...cells) {
    const article = node('article');
    article.append(...cells);
    return article;
}

function overview(health, disk) {
    const {scheduler, published, broadcaster} = health;
    const summary = node('div');
    summary.className = 'overview';
    const instructions = {
        offline: 'Check the broadcaster service and its network connection.',
        unconfigured: 'No broadcaster address configured.',
        idle: 'Waiting for a playable Channel.',
        healthy: 'Playlist available.'
    };
    summary.append(
        row(node('strong', 'Scheduler'),
            node('b', label(scheduler), ['failed', 'stalled'].includes(scheduler)),
            node('small', published ? 'Last publication · ' + date(published) : 'Waiting for first publication.')),
        row(node('strong', 'Broadcaster'), node('b', label(broadcaster), broadcaster === 'offline'),
            node('small', instructions[broadcaster])),
        row(link('Storage', 'settings'),
            node('b', size(disk.physical_bytes) + ' / ' + size(disk.limit_bytes), disk.paused),
            node('small', size(disk.free_bytes) + ' free · ' + size(disk.reserve_bytes) + ' reserve')));
    if (disk.paused || disk.cleanup) {
        summary.append(node('div', [disk.paused, disk.cleanup].filter(Boolean).join(' '), true));
    }
    if (scheduler === 'stalled') {
        summary.append(node('div', 'No publication in two hours. Check the scheduler service and download activity.', true));
    }
    return summary;
}

function render(health, channels, population, disk, jobs) {
    const fragment = document.createDocumentFragment();
    fragment.append(overview(health, disk), heading('Channels', 'channels', 'Manage Channels'));
    if (!channels.length) fragment.append(link('Add your first Channel', 'channels'));
    const counts = new Map(population.channels.map(c => [c.number, c.playable]));
    for (const {number, name, state, cause} of channels) {
        const channel = link(number + ' · ' + name, 'channels');
        channel.onclick = () => sessionStorage.setItem('channel', number);
        const live = health.broadcaster === 'healthy';
        const status = state === 'on-air' ? (live ? 'On air' : 'Published') : label(state);
        const detail = node('div', (counts.get(number) ?? 0) + ' playable');
        detail.append(node('small', cause));
        fragment.append(row(channel, node('b', status, state === 'failed'), detail));
    }

    fragment.append(heading('Recent transfers', 'downloads', 'Manage downloads'));
    const recent = [...jobs.queue, ...jobs.history, ...jobs.failures].sort((a, b) => b.updated - a.updated);
    if (!recent.length) fragment.append(node('small', 'No download activity yet.'));
    const visible = recent.slice(0, 5);
    if (jobs.failures.length && !visible.includes(jobs.failures[0])) visible.push(jobs.failures[0]);
    for (const job of visible) {
        const failed = job.state === 'failed';
        const progress = job.state === 'active' && job.progress != null ? ' · ' + job.progress + '%' : '';
        const title = node('div', job.title || job.video);
        title.append(node('small', 'Channels ' + job.channels.join(', ')));
        fragment.append(row(title, node('b', label(job.state) + progress, failed),
            node('div', failed ? job.failure : date(job.updated), failed)));
    }

    fragment.append(heading('Sources', 'downloads', 'Refresh Sources'));
    if (!jobs.sources.length) fragment.append(node('small', 'No active Sources.'));
    for (const item of jobs.sources) {
        const refresh = node('div', 'Last · ' + (item.last ? date(item.last) : 'Never'));
        const next = item.requested ? 'Requested' : item.next ? date(item.next) : 'Due';
        refresh.append(node('small', 'Next · ' + next));
        fragment.append(row(node('div', item.source), node('b', item.indexed + ' indexed'), refresh));
    }
    return fragment;
}

export async function dashboard(view) {
    view.className = 'dashboard';
    const message = node('div');
    message.setAttribute('role', 'alert');
    const content = node('div');
    view.append(message, content);
    notifications(view);
    async function refresh() {
        if (!view.isConnected) return;
        try {
            const data = await Promise.all(['health', 'availability', 'population', 'storage', 'downloads']
                .map(path => api('/api/' + path)));
            if (!content.contains(document.activeElement)) content.replaceChildren(render(...data));
            message.textContent = '';
        } catch (error) {
            message.textContent = 'Dashboard update failed. ' + error.message;
        }
        setTimeout(refresh, 15000);
    }
    await refresh();
}
