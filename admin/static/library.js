import {preference} from './ui-preferences.js';
import {api} from './api.js';

function node(tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
}

function episode(item, channels, selected, refresh, alert) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    const title = node('strong', item.title);
    const label = item.status[0].toUpperCase() + item.status.slice(1);
    const size = item.bytes < 1024 ? item.bytes + ' B' : (item.bytes / 1048576).toFixed(2) + ' MiB';
    const scopes = [[null, 'All Channels'], ...channels.map(c => [c.number, c.number + ' · ' + c.name])];
    const excluded = scopes.filter(([n]) => item.excluded.includes(n)).map(([, name]) => name);
    title.append(node('small', item.creator || item.video));
    summary.append(title, node('span', label + (item.bytes ? ' · ' + size : '')));
    if (excluded.length) summary.append(node('em', 'Excluded · ' + excluded.join(', ')));
    details.append(summary);
    if (item.failure) details.append(node('p', item.failure));
    const scope = document.createElement('select');
    scope.setAttribute('aria-label', 'Exclusion scope');
    for (const [number, name] of scopes) scope.add(new Option(name, number ?? ''));
    const action = document.createElement('button');
    const channel = () => scope.value ? Number(scope.value) : null;
    scope.onchange = () => {
        action.textContent = item.excluded.includes(channel()) ? 'Restore' : 'Exclude';
        action.disabled = item.status === "unindexed" && !item.excluded.includes(channel());
    };
    scope.value = selected || item.excluded[0] || '';
    scope.onchange();
    action.onclick = async () => {
        action.disabled = true;
        try {
            await api('/api/library', {video: item.video, channel: channel(),
                excluded: !item.excluded.includes(channel())});
            await refresh();
        } catch (error) {
            alert.textContent = error.message;
            action.disabled = false;
        }
    };
    const controls = document.createElement('div');
    controls.append(scope, action);
    const history = node('ol', 'Loading…');
    details.append(controls, node('p', 'Exclusions affect future selections. Published Airings stay on the guide.'),
        node('strong', 'Airing history'), history);
    details.ontoggle = async () => {
        if (!details.open) return;
        try {
            const {airings} = await api('/api/library?video=' + encodeURIComponent(item.video));
            history.textContent = airings.length ? '' : 'No Airings yet.';
            for (const a of airings) {
                history.append(node('li', 'Channel ' + a.channel + ' · ' + new Date(a.start).toLocaleString()
                    + ' – ' + new Date(a.finish).toLocaleTimeString()));
            }
        } catch (error) {
            history.textContent = error.message;
        }
    };
    return details;
}

export async function library(view, {tools}) {
    view.className = 'catalogue';
    view.innerHTML = `<form>
        <input name="q" type="search" placeholder="Title or Creator" aria-label="Title or Creator">
        <select name="channel" aria-label="Channel"><option value="">All Channels</option></select>
        <select name="source" aria-label="Source"><option value="">All Sources</option></select>
        <select name="availability" aria-label="Availability"><option value="">Any availability</option>
        <option value="indexed">Indexed</option><option value="stored">Stored</option>
        <option value="failed">Failed</option><option value="excluded">Excluded</option></select>
        <button>Search</button><button type="reset" class="secondary">Clear</button>
        </form><p role="alert"></p><section></section><footer></footer>`;
    const form = view.querySelector('form');
    form.id = 'library-search';
    const availability = form.elements.availability;
    availability.setAttribute('form', form.id);
    availability.className = 'tool-filter';
    availability.onchange = () => form.requestSubmit();
    tools.append(availability);
    const list = view.querySelector('section');
    const pager = view.querySelector('footer');
    const alert = view.querySelector('[role=alert]');
    const key = 'library-filters';
    let offset = 0;
    let request = 0;

    async function load(firstPage) {
        const id = ++request;
        const filters = new URLSearchParams(new FormData(form));
        preference(key, filters.toString());
        filters.set('offset', offset);
        try {
            const data = firstPage || await api('/api/library?' + filters);
            if (id !== request) return;
            alert.textContent = '';
            list.replaceChildren(...data.episodes.map(item => episode(item, data.channels, filters.get("channel"), load, alert)));
            if (!list.childElementCount) list.append(node('p', 'No matching Episodes.'));
            pager.replaceChildren();
            function page(text, next) {
                const button = node('button', text);
                button.onclick = () => { offset = next; load(); };
                pager.append(button);
            }
            if (offset) page('Previous', Math.max(0, offset - data.page_size));
            if (data.more) page('Next', offset + data.page_size);
        } catch (error) {
            alert.textContent = error.message;
        }
    }
    const firstPage = await api('/api/library');
    const {channels, sources} = firstPage;
    for (const c of channels) form.elements.channel.add(new Option(c.number + ' · ' + c.name, c.number));
    for (const s of sources) form.elements.source.add(new Option(s.replace(/^https?:\/\/(www\.)?youtube\.com\//, ''), s));
    for (const [name, value] of new URLSearchParams(preference(key) || '')) {
        const field = form.elements.namedItem(name);
        if (field && (field.tagName === 'INPUT' || [...field.options].some(o => o.value === value))) field.value = value;
    }
    form.onsubmit = event => { event.preventDefault(); offset = 0; load(); };
    form.onchange = event => { if (event.target.tagName === 'SELECT') form.requestSubmit(); };
    form.onreset = () => setTimeout(() => form.requestSubmit());
    await load([...new FormData(form).values()].some(Boolean) ? null : firstPage);
}
