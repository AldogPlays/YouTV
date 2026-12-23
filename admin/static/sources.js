import {api} from './api.js';

export function sources(section, channel, reload) {
    section.className = 'sources';
    section.innerHTML = `<h3>Sources</h3><div></div>
        <form><label>Creator or playlist URL
            <input name="url" type="url" required placeholder="https://www.youtube.com/@creator"></label>
            <button>Preview</button></form>
        <div role="status"></div><div role="alert"></div>`;
    const list = section.querySelector('div');
    const form = section.querySelector('form');
    const result = section.querySelector('[role=status]');
    const error = section.querySelector('[role=alert]');
    const input = form.elements.url;

    async function submit(fields) {
        error.textContent = '';
        const controls = section.querySelectorAll('input, button');
        controls.forEach(control => control.disabled = true);
        try {
            const data = await api('/api/sources', {number: channel.number, ...fields});
            if (!section.isConnected) return;
            if (fields.action === 'preview') showPreview(data);
            else await reload();
        } catch (e) {
            error.textContent = e.message;
        } finally {
            controls.forEach(control => control.disabled = false);
        }
    }

    function showPreview(data) {
        const row = document.createElement('div');
        row.className = 'channel-actions';
        if (data.thumbnail) {
            const image = document.createElement('img');
            image.alt = '';
            image.src = data.thumbnail;
            image.onerror = () => image.remove();
            row.append(image);
        }
        const title = document.createElement('strong');
        title.textContent = data.type + ' · ' + data.name;
        const add = document.createElement('button');
        add.textContent = 'Add Source';
        add.onclick = () => submit({action: 'add', token: data.token});
        row.append(title, add);
        result.replaceChildren(row);
    }

    if (!channel.sources.length) list.textContent = 'No Sources assigned.';
    for (const url of channel.sources) {
        const row = document.createElement('div');
        row.className = 'channel-actions';
        const label = document.createElement('span');
        label.textContent = url;
        const remove = document.createElement('button');
        remove.className = 'secondary';
        remove.textContent = 'Remove';
        remove.setAttribute('aria-label', 'Remove ' + url);
        remove.onclick = () => submit({action: 'remove', url});
        row.append(label, remove);
        list.append(row);
    }
    input.oninput = () => result.replaceChildren();
    form.onsubmit = event => {
        event.preventDefault();
        result.replaceChildren();
        submit({action: 'preview', url: input.value.trim()});
    };
}
