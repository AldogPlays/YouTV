import {api} from './api.js';

const halfHour = 1800;
const pixels = seconds => seconds / 10;
const time = new Intl.DateTimeFormat(undefined, {hour: '2-digit', minute: '2-digit'});
const date = new Intl.DateTimeFormat(undefined, {weekday: 'short', month: 'short', day: 'numeric'});
const clock = seconds => time.format(seconds * 1000);
const stamp = seconds => date.format(seconds * 1000) + ' · ' + clock(seconds);

function add(parent, tag, text = '') {
    const element = document.createElement(tag);
    element.textContent = text;
    parent.append(element);
    return element;
}

function details(dialog, channel, airing) {
    dialog.replaceChildren();
    const close = add(dialog, 'button', 'Close');
    close.className = 'secondary';
    close.onclick = () => dialog.close();
    add(dialog, 'strong', channel.number + ' · ' + channel.name);
    add(dialog, 'h2', airing.title).id = 'programme-title';
    if (airing.thumbnail) {
        const image = add(dialog, 'img');
        image.alt = '';
        image.onerror = () => image.remove();
        image.src = airing.thumbnail;
    }
    add(dialog, 'b', airing.creator || 'Unknown Creator');
    if (airing.planned) add(dialog, 'p', 'Planned from the Catalogue. Timing and availability may change.');
    const seconds = Math.round(airing.finish - airing.start);
    const duration = Math.floor(seconds / 60) + ' min' + (seconds % 60 ? ' ' + seconds % 60 + ' sec' : '');
    add(dialog, 'p', stamp(airing.start) + ' – ' + clock(airing.finish) + ' · ' + duration);
    add(dialog, 'p', airing.description || 'No description available.');
    const link = add(dialog, 'a', 'View original on YouTube ↗');
    link.href = airing.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    dialog.showModal();
}

export async function guide(view, {tools}) {
    view.className = 'tv-guide';
    const jump = add(tools, 'button');
    add(jump, 'span', '◷');
    jump.append('Now');
    jump.hidden = true;
    const current = add(tools, 'strong');
    const filter = add(tools, 'select');
    filter.className = 'tool-filter';
    filter.setAttribute('aria-label', 'Filter TV Guide');
    filter.add(new Option('All', 'all'));
    filter.add(new Option('Airing now', 'now'));
    filter.add(new Option('Upcoming', 'next'));
    const error = add(view, 'p');
    error.setAttribute('role', 'alert');
    const timeline = add(view, 'div');
    timeline.setAttribute('aria-label', 'Timeline');
    timeline.className = 'timeline';
    const dialog = add(view, 'dialog');
    dialog.setAttribute('aria-labelledby', 'programme-title');

    let origin, now, received, marker;
    const cells = new Map();
    function tick() {
        const instant = now + (Date.now() - received) / 1000;
        current.textContent = stamp(instant);
        if (!marker) return;
        marker.style.left = pixels(instant - origin) + 'px';
        for (const [button, airing] of cells) {
            if (airing.start <= instant && instant < airing.finish) button.setAttribute('aria-current', 'time');
            else button.removeAttribute('aria-current');
        }
    }

    let published;
    filter.onchange = () => { if (published) render(published); };
    function render(data) {
        const previous = origin;
        const focus = document.activeElement.dataset.airing;
        const left = timeline.scrollLeft;
        const top = timeline.scrollTop;
        const instant = now + (Date.now() - received) / 1000;
        const channels = data.channels.filter(channel => {
            const live = channel.airings.some(a => a.start <= instant && instant < a.finish);
            return filter.value === 'all' || (filter.value === 'now' ? live : !live);
        });
        origin = Math.floor(instant / halfHour) * halfHour;
        cells.clear();
        timeline.replaceChildren();
        marker = null;
        jump.onclick = null;
        jump.hidden = !channels.length;
        if (!channels.length) {
            add(timeline, 'p', data.channels.length ? 'No matching Channels.' : 'No published Airings. The guide will update when a Channel is ready.');
            return;
        }
        const end = Math.max(...channels.map(c => c.airings.at(-1).finish));
        const board = add(timeline, 'div');
        board.style.setProperty('--span', pixels(end - origin) + 'px');
        const header = add(board, 'header');
        add(header, 'strong', 'Channel');
        const axis = add(header, 'div');
        for (let at = origin; at < end; at += halfHour) {
            const label = add(axis, 'span', stamp(at));
            label.style.left = pixels(at - origin) + 'px';
        }
        for (const channel of channels) {
            const row = add(board, 'div');
            const name = channel.number + ' · ' + channel.name;
            add(row, 'strong', name).title = name;
            const track = add(row, 'div');
            for (const airing of channel.airings) {
                const button = add(track, 'button');
                const start = Math.max(airing.start, origin);
                button.dataset.airing = channel.id + "/" + airing.start;
                button.style.left = pixels(start - origin) + 'px';
                button.style.width = pixels(airing.finish - start) + 'px';
                button.title = name + ' · ' + clock(airing.start) + ' – ' + clock(airing.finish) + ' · ' + airing.title;
                button.setAttribute('aria-label', button.title);
                add(button, 'b', airing.title);
                add(button, 'small', (airing.planned ? 'Planned · ' : '') + (airing.creator || 'Unknown Creator'));
                button.onclick = () => details(dialog, channel, airing);
                cells.set(button, airing);
                if (focus === button.dataset.airing) button.focus({preventScroll: true});
            }
        }
        marker = add(board, 'i');
        jump.onclick = () => timeline.scrollLeft = parseFloat(marker.style.left) - 18;
        timeline.scrollLeft = previous ? left - pixels(origin - previous) : 0;
        timeline.scrollTop = top;
    }

    async function refresh() {
        if (!view.isConnected) return;
        try {
            const data = await api('/api/guide');
            if (!dialog.open) {
                published = data;
                now = data.now;
                received = Date.now();
                render(data);
            }
            error.textContent = '';
        } catch (e) {
            error.textContent = e.message;
        }
        setTimeout(refresh, 60000);
    }
    await refresh();
    function update() {
        if (!view.isConnected) return;
        if (now !== undefined) tick();
        setTimeout(update, 1000);
    }
    update();
}
