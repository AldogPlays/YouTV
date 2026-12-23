import {api} from './api.js';

const endpoint = '/api/channels/deletion';

function size(bytes) {
    const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
    let unit = 0;
    while (bytes >= 1024 && unit < units.length - 1) {
        bytes /= 1024;
        unit++;
    }
    return bytes.toLocaleString(undefined, {maximumFractionDigits: 2}) + ' ' + units[unit];
}

export function deletion(section, channel, reload) {
    const number = channel.number;
    section.className = 'deletion';
    section.innerHTML = '<button class="secondary">Delete Channel</button><div role="alert"></div>';
    const open = section.querySelector('button');
    open.onclick = async () => {
        open.disabled = true;
        try {
            const impact = await api(endpoint, {number});
            if (!section.isConnected) return;
            section.innerHTML = `<h3></h3><p></p>
                <label><input type="checkbox" checked> Release exclusive media</label>
                <label><input type="checkbox"> Permanently erase Airing history</label>
                <p>Shared files stay available. Cleanup waits for published Airings to finish.
                Keeping history reserves this Channel number.</p>
                <div class="channel-actions"><button class="secondary">Cancel</button>
                <button>Confirm deletion</button></div><div role="alert"></div>`;
            section.querySelector('h3').textContent = 'Delete ' + number + ' · ' + impact.name + '?';
            section.querySelector('p').textContent = [
                impact.sources + (impact.sources === 1 ? ' Source' : ' Sources'),
                impact.episodes + (impact.episodes === 1 ? ' stored Episode' : ' stored Episodes'),
                size(impact.exclusive_bytes) + ' recoverable'
            ].join(' · ');
            const [release, erase] = section.querySelectorAll('input');
            const [cancel, confirm] = section.querySelectorAll('button');
            cancel.focus();
            cancel.onclick = () => {
                deletion(section, channel, reload);
                section.querySelector('button').focus();
            };
            confirm.onclick = async () => {
                cancel.disabled = confirm.disabled = true;
                try {
                    await api(endpoint, {number, confirm: impact.token, release: release.checked, erase: erase.checked});
                    if (section.isConnected) await reload();
                } catch (error) {
                    section.querySelector('[role=alert]').textContent = error.message;
                    cancel.disabled = false;
                }
            };
        } catch (error) {
            section.querySelector('[role=alert]').textContent = error.message;
            open.disabled = false;
        }
    };
}
