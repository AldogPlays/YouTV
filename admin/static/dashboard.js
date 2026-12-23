import {api} from './api.js';

export async function dashboard(view) {
    const channels = await api('/api/availability');
    if (!channels.length) {
        view.textContent = 'No Channels yet. Add your first Channel in Channels.';
        return;
    }
    const list = document.createElement('div');
    list.className = 'availability';
    for (const {number, name, state, cause, playable} of channels) {
        const row = document.createElement('div');
        const channel = document.createElement('strong');
        channel.textContent = number + ' · ' + name;
        const status = document.createElement('span');
        status.textContent = state === 'on-air' ? 'On air' : state[0].toUpperCase() + state.slice(1);
        const detail = document.createElement('span');
        detail.textContent = playable ? playable + ' playable · ' + cause : cause;
        row.append(channel, status, detail);
        list.append(row);
    }
    view.replaceChildren(list);
}
