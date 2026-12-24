import {preference} from './ui-preferences.js';
import {api} from './api.js';
import {mark} from './branding.js';
import {channels, states} from './channels.js';

export const channelLinks = [['new', 'Add New'], ['editor', 'Channel Editor']];

const sorts = {
    Number: (a, b) => a.number - b.number,
    Name: (a, b) => a.name.localeCompare(b.name),
    Playable: (a, b) => b.playable - a.playable,
};

function node(tag, text) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    return el;
}

function channelLink(channel) {
    const link = node('a');
    link.href = '#channels/' + channel.number;
    return link;
}

function badge(channel) {
    const status = node('span', states[channel.state]);
    status.dataset.state = channel.state;
    status.title = channel.cause;
    return status;
}

function poster(channel) {
    const art = node('div');
    art.className = 'poster';
    art.style.setProperty('--hue', (channel.number % 360) * 137 % 360);
    art.append(mark(channel), node('b', channel.number));
    return art;
}

function programme(channel, guide) {
    const info = node('div');
    info.className = 'programme';
    const published = guide?.channels.get(channel.number);
    // Never relabel a published Airing as a renamed or replacement Channel.
    if (!published || published.name !== channel.name || channel.state !== 'on-air') {
        info.textContent = '—';
        return info;
    }
    const now = guide.now + (Date.now() - guide.received) / 1000;
    const airing = published.airings.find(item => item.finish > now);
    if (airing) {
        info.textContent = (airing.start <= now ? 'Now · ' : 'Next · ') + airing.title;
        if (airing.creator) info.append(node('small', airing.creator));
    } else info.textContent = '—';
    return info;
}

function card(channel, overview, guide) {
    const link = channelLink(channel);
    const cover = node('div');
    cover.append(poster(channel), badge(channel));
    const caption = node('div');
    caption.append(node('strong', channel.name));
    const count = channel.sources.length;
    const summary = channel.playable + ' playable';
    if (overview) {
        caption.append(node('small', [channel.group || 'YouTV', channel.height ? channel.height + 'p' : 'Default quality',
            count + (count === 1 ? ' Source' : ' Sources'), summary].join(' · ')));
        if (channel.description) caption.append(node('p', channel.description));
        caption.append(node('p', channel.cause));
        if (channel.state === 'on-air') caption.append(programme(channel, guide));
    } else {
        caption.append(node('small', summary));
    }
    link.append(cover, caption);
    return link;
}

function table(items, guide) {
    const table = node('table');
    const header = table.createTHead().insertRow();
    for (const title of ['#', 'Channel', 'Status', 'Group', 'Target', 'Sources', 'Playable', 'TV Guide']) {
        header.append(node('th', title));
    }
    const body = table.createTBody();
    for (const channel of items) {
        const row = body.insertRow();
        const link = channelLink(channel);
        link.append(mark(channel), channel.name);
        for (const cell of [channel.number, link, badge(channel), channel.group || 'YouTV',
            channel.height ? channel.height + 'p' : 'Default', channel.sources.length, channel.playable]) {
            row.insertCell().append(cell);
        }
        const airing = row.insertCell();
        airing.className = 'programme';
        airing.append(programme(channel, guide));
    }
    return table;
}

function choice(tools, label, path, options, initial) {
    const wrap = node('label');
    wrap.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
    wrap.append(label + ' ▾');
    const select = node('select');
    select.setAttribute('aria-label', label);
    for (const [key, title] of Object.entries(options)) select.add(new Option(title, key));
    if (Object.hasOwn(options, initial)) select.value = initial;
    wrap.append(select);
    tools.append(wrap);
    return select;
}

export async function lineup(view, {target, tools, search}) {
    if (target !== undefined) return channels(view, target);
    tools.innerHTML = `<button><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/></svg>Refresh</button>`;
    for (const [key, title] of channelLinks) {
        const link = node('a');
        link.href = '#channels/' + key;
        link.innerHTML = key === 'new' ? '<span>+</span>' :
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4H4v16h16V10M9 15l1-4L19 2l3 3-9 9z"/></svg>';
        link.append(title);
        tools.append(link);
    }
    const spacer = node('div');
    spacer.className = 'spacer';
    tools.append(spacer);
    const refresh = tools.querySelector('button');
    const mode = choice(tools, 'View', 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
        {posters: 'Posters', table: 'Table', overview: 'Overview'}, preference('channel-view'));
    const sort = choice(tools, 'Sort', 'M5 3v18m-4-4 4 4 4-4M11 5h4M11 12h7M11 19h10',
        {Number: 'Channel number', Name: 'Name', Playable: 'Playable Episodes'}, preference('channel-sort'));
    const filter = choice(tools, 'Filter', 'M2 4h20l-8 9v6l-4 2v-8z', {all: 'All', ...states}, 'all');
    const error = node('div');
    error.setAttribute('role', 'alert');
    const list = node('div');
    view.append(error, list);
    let items, guide;
    let nextGuideRefresh = 0;
    async function updateGuide() {
        if (mode.value === 'posters' || Date.now() < nextGuideRefresh) return;
        nextGuideRefresh = Date.now() + 60000;
        try {
            const data = await api('/api/guide');
            guide = {now: data.now, received: Date.now(),
                channels: new Map(data.channels.map(c => [Number(c.number), c]))};
        } catch {
            // Guide publication can be unavailable while configuration is still editable.
            guide = null;
        }
        if (view.isConnected && mode.value !== 'posters') draw();
    }
    function draw() {
        if (!items) return;
        const focused = list.contains(document.activeElement) && document.activeElement.href;
        const query = search.value.trim().toLowerCase();
        const matches = items.filter(c => (filter.value === 'all' || c.state === filter.value) &&
            (c.number + ' ' + c.name).toLowerCase().includes(query)).sort(sorts[sort.value]);
        list.className = 'lineup ' + mode.value;
        if (!items.length) {
            const add = node('a', 'Add your first Channel');
            add.href = '#channels/new';
            list.replaceChildren(add);
        } else if (!matches.length) {
            list.replaceChildren(node('p', 'No matching Channels.'));
        } else if (mode.value === 'table') {
            list.replaceChildren(table(matches, guide));
        } else {
            list.replaceChildren(...matches.map(c => card(c, mode.value === 'overview', guide)));
        }
        if (focused) [...list.querySelectorAll('a')].find(a => a.href === focused)?.focus({preventScroll: true});
        for (const control of [mode, sort, filter]) {
            control.parentElement.title = control.selectedOptions[0].textContent;
        }
        filter.parentElement.classList.toggle('filtered', filter.value !== 'all');
    }
    mode.onchange = () => { preference('channel-view', mode.value); draw(); updateGuide(); };
    sort.onchange = () => { preference('channel-sort', sort.value); draw(); };
    filter.onchange = draw;
    const controller = new AbortController();
    window.addEventListener('hashchange', () => controller.abort(), {once: true});
    search.addEventListener('input', draw, {signal: controller.signal});

    let timer;
    async function load(full) {
        if (!view.isConnected) return;
        clearTimeout(timer);
        updateGuide();
        refresh.disabled = true;
        try {
            const data = await api(full ? '/api/channels' : '/api/availability');
            if (!view.isConnected) return;
            error.textContent = '';
            if (full) {
                items = data;
            } else {
                const status = new Map(data.map(row => [row.number, row]));
                let changed = false;
                for (const item of items) {
                    const next = status.get(item.number);
                    if (next && ['state', 'playable', 'cause'].some(key => next[key] !== item[key])) {
                        Object.assign(item, next);
                        changed = true;
                    }
                }
                if (!changed) return;
            }
            draw();
        } catch (e) {
            error.textContent = e.message;
        } finally {
            refresh.disabled = false;
            if (view.isConnected) timer = setTimeout(() => load(!items), 5000);
        }
    }
    refresh.onclick = () => load(true);
    await load(true);
}
