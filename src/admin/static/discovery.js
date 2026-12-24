import {api} from './api.js';

function button(label, action) {
    const control = document.createElement('button');
    control.className = 'secondary';
    control.textContent = label;
    control.onclick = action;
    return control;
}

export function discovery(container, preview) {
    container.innerHTML = `<form>
        <label>Search YouTube<input type="search" name="search" required maxlength="200"></label>
        <select name="kind" aria-label="Search for">
            <option value="Creator">Creators</option><option value="Playlist">Playlists</option>
        </select>
        <button>Search</button></form><div aria-live="polite"></div>`;
    const form = container.querySelector('form');
    const results = container.querySelector('div');
    form.onsubmit = event => {
        event.preventDefault();
        load({search: form.elements.search.value, kind: form.elements.kind.value});
    };

    function row(item) {
        const line = document.createElement('div');
        line.className = 'channel-actions';
        if (item.thumbnail) {
            const image = document.createElement('img');
            image.alt = '';
            image.loading = 'lazy';
            image.src = item.thumbnail;
            image.onerror = () => image.remove();
            line.append(image);
        }
        const label = document.createElement('span');
        label.textContent = item.name;
        const detail = document.createElement('small');
        detail.textContent = [item.type, item.detail,
            item.duration && Math.ceil(item.duration / 60) + ' min'].filter(Boolean).join(' · ');
        label.append(detail);
        line.append(label);
        if (item.url) {
            line.append(button('Browse', () => load({browse: item.url, kind: 'Video'}, item, results.firstChild)),
                        button('Add', () => preview(item.url)));
        }
        return line;
    }

    async function load(query, source, previous) {
        const page = document.createElement('div');
        results.replaceChildren(page);
        if (source) {
            const header = document.createElement('div');
            header.className = 'channel-actions';
            const name = document.createElement('strong');
            name.textContent = source.name;
            header.append(button('Back', () => results.replaceChildren(previous)), name);
            if (source.type === 'Creator') {
                const playlists = query.kind === 'Playlist';
                name.textContent += playlists ? ' · Playlists' : ' · Uploads';
                header.append(button(playlists ? 'Uploads' : 'Playlists', () =>
                    load({browse: source.url, kind: playlists ? 'Video' : 'Playlist'}, source, previous)));
            }
            header.append(button('Add', () => preview(source.url)));
            page.append(header);
        }
        const status = document.createElement('p');
        page.append(status);
        status.textContent = 'Loading YouTube results…';
        try {
            const items = await api('/api/discovery', query);
            status.textContent = items.length ? '' : 'No results found.';
            if (items.length) status.remove();
            page.append(...items.map(row));
        } catch (error) {
            status.textContent = error.message;
        }
    }
}
