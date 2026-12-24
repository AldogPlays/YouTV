import {api} from './api.js';

export function mark(channel, logo = channel.logo) {
    const badge = document.createElement('span');
    badge.className = 'channel-mark';
    badge.setAttribute('aria-hidden', 'true');
    badge.textContent = channel.name.trim().split(/\s+/).slice(0, 2).map(word => [...word][0]).join('').toUpperCase();
    if (logo) {
        const image = new Image();
        image.alt = '';
        image.onload = () => badge.replaceChildren(image);
        image.src = 'data:image/png;base64,' + logo;
    }
    return badge;
}

async function readLogo(file) {
    if (file.size > 65536) throw Error();
    const header = new DataView(await file.slice(0, 24).arrayBuffer());
    if (header.getUint32(0) !== 0x89504e47 || header.getUint32(4) !== 0x0d0a1a0a ||
        header.getUint32(16) > 512 || header.getUint32(20) > 512) throw Error();
    // Convert indexed and greyscale artwork to static RGBA before sending.
    const image = await createImageBitmap(file);
    const canvas = document.createElement('canvas');
    canvas.width = image.width;
    canvas.height = image.height;
    canvas.getContext('2d').drawImage(image, 0, 0);
    image.close();
    const png = canvas.toDataURL('image/png').split(',')[1];
    if (!png || atob(png).length > 65536) throw Error();
    return png;
}

export function branding(section, channel, reload) {
    section.className = 'branding';
    section.innerHTML = `<details><summary></summary>
        <form>
            <label>Group<input name="group" maxlength="80" placeholder="YouTV"></label>
            <label>Description in YouTV<textarea name="description" rows="3" maxlength="1000"></textarea></label>
            <label>Logo · PNG up to 512 × 512 pixels and 64 KiB<input type="file" accept="image/png"></label>
            <div class="channel-actions"><button type="button" class="secondary">Remove logo</button></div>
            <p>Jellyfin receives the group in M3U and the logo in both feeds. Refresh guide data after changes apply.</p>
            <div role="alert"></div><button>Save branding</button>
        </form></details>`;
    section.querySelector('summary').textContent = 'Branding · ' + (channel.group || 'YouTV');
    const form = section.querySelector('form');
    const {group, description} = form.elements;
    group.value = channel.group || '';
    description.value = channel.description || '';
    const file = form.querySelector('[type=file]');
    const [remove, save] = form.querySelectorAll('button');
    const error = form.querySelector('[role=alert]');
    let logo;
    function preview(value) {
        logo = value;
        remove.parentElement.replaceChildren(mark(channel, logo), remove);
        remove.hidden = !(logo === undefined ? channel.logo : logo);
        error.textContent = '';
    }
    preview();
    remove.onclick = () => {
        file.value = '';
        preview(null);
    };
    file.onchange = async () => {
        if (!file.files.length) return;
        save.disabled = remove.disabled = file.disabled = true;
        try {
            preview(await readLogo(file.files[0]));
        } catch {
            file.value = '';
            error.textContent = 'Choose a valid PNG within the size limits. The preview is unchanged.';
        } finally {
            save.disabled = remove.disabled = file.disabled = false;
        }
    };
    form.onsubmit = async event => {
        event.preventDefault();
        save.disabled = true;
        try {
            await api('/api/channels', {action: 'branding', number: channel.number, logo,
                group: group.value.trim(), description: description.value.trim()});
            if (section.isConnected) await reload();
        } catch (e) {
            error.textContent = e.message;
            save.disabled = false;
        }
    };
}
