import {preference} from './ui-preferences.js';
import {branding, mark} from "./branding.js";
import {programming} from './programming.js';
import {deletion} from './deletion.js';
import {api} from './api.js';
import {sources} from "./sources.js";

const endpoint = '/api/channels';
export const states = {empty: 'Empty', preparing: 'Preparing', 'on-air': 'Published', disabled: 'Disabled', failed: 'Failed'};

function identity(element, channel) {
    const title = document.createElement('strong');
    title.textContent = channel.number + ' · ' + channel.name;
    element.append(mark(channel), title);
}


const sections = [branding, programming, sources, deletion];

export async function channels(view, target) {
    let lineup = await api(endpoint);
    if (!view.isConnected) return;
    const direct = typeof target === 'number';
    let selected = direct ? target : Number(preference('channel'));
    view.className = 'channel-split';
    view.innerHTML = `<section aria-label="Channel selector"><button class="add">+ Add Channel</button>
        <div class="choices"></div></section><section aria-label="Channel inspector"></section>`;
    const choices = view.querySelector('.choices');
    const detail = view.lastElementChild;
    const add = view.querySelector('.add');
    add.onclick = () => edit();

    async function save(body, container) {
        const error = detail.querySelector('[role=alert]');
        const buttons = container.querySelectorAll('button');
        buttons.forEach(button => button.disabled = true);
        try {
            const result = await api(endpoint, body);
            if (!container.isConnected) return;
            lineup = result;
            if (target === 'new') {
                location.replace('#channels/' + body.number);
                return;
            }
            select(body.number, 'Channel saved.');
        } catch (e) {
            error.textContent = e.message;
            buttons.forEach(button => button.disabled = false);
        }
    }

    function edit(channel) {
        detail.innerHTML = `<form><h2>${channel ? 'Edit Channel' : 'New Channel'}</h2>
            <label>Channel number<input type="number" name="number" min="1" max="9007199254740991" required></label>
            <label>Channel name<input name="name" required></label>
            <div role="alert"></div><div class="channel-actions">
            <button>${channel ? 'Save changes' : 'Create Channel'}</button>
            <button type="button" class="secondary">Cancel</button></div></form>`;
        const form = detail.querySelector('form');
        const {number, name} = form.elements;
        if (channel) {
            number.value = channel.number;
            number.readOnly = true;
            name.value = channel.name;
            name.focus();
        } else {
            for (const button of choices.children) button.setAttribute('aria-pressed', 'false');
            number.focus();
        }
        const cancel = form.querySelector('.secondary');
        cancel.hidden = !lineup.length;
        cancel.onclick = () => {
            if (target === 'new') location.hash = 'channels';
            else select(selected);
        };
        form.onsubmit = event => {
            event.preventDefault();
            save({action: channel ? 'rename' : 'create', number: number.valueAsNumber, name: name.value}, form);
        };
    }

    function select(number, message = '') {
        const channel = lineup.find(item => item.number === number) || lineup[0];
        choices.replaceChildren();
        add.hidden = !channel;
        if (!channel) {
            if (direct) location.replace('#channels/new');
            else edit();
            return;
        }
        selected = channel.number;
        if (direct) {
            history.replaceState(null, '', '#channels/' + selected);
        }
        preference('channel', selected);
        for (const item of lineup) {
            const button = document.createElement('button');
            button.setAttribute('aria-pressed', item === channel);
            identity(button, item);
            button.append(document.createElement('small'));
            button.onclick = () => select(item.number);
            choices.append(button);
        }
        detail.innerHTML = `<header><h2></h2><div class="channel-actions">
            <button class="secondary">Edit Channel</button>
            <button class="secondary">${channel.enabled === false ? 'Enable' : 'Disable'}</button>
            </div></header><div role="alert"></div><div role="status"></div><p class="readiness"></p>`;
        identity(detail.querySelector('h2'), channel);
        detail.querySelector('[role=status]').textContent = message;
        const header = detail.querySelector('header');
        const [rename, toggle] = header.querySelectorAll('button');
        rename.onclick = () => edit(channel);
        toggle.onclick = () => save({number: selected, action: channel.enabled === false ? 'enable' : 'disable'}, header);
        updateStatus(lineup);
        async function reload() {
            const result = await api(endpoint);
            if (!header.isConnected) return;
            lineup = result;
            select(selected);
        }
        for (const render of sections) {
            const section = document.createElement('section');
            detail.append(section);
            render(section, channel, reload);
        }
    }

    function updateStatus(rows) {
        const byNumber = new Map(rows.map(row => [row.number, row]));
        lineup.forEach((channel, index) => {
            const status = byNumber.get(channel.number) || channel;
            const count = channel.sources.length;
            const label = choices.children[index].querySelector('small');
            label.textContent = states[status.state] + ' · ' + count + (count === 1 ? ' Source' : ' Sources');
            label.dataset.state = status.state;
            const summary = detail.querySelector('.readiness');
            if (summary && channel.number === selected) {
                summary.textContent = states[status.state] + ' · ' + status.cause + ' · ' + status.playable + ' playable';
            }
        });
    }

    if (target === 'new') {
        view.firstElementChild.hidden = true;
        view.classList.add('new-channel');
        edit();
        return;
    }
    if (direct && !lineup.some(item => item.number === selected)) {
        view.textContent = 'Channel no longer exists.';
        return;
    }
    select(selected);
    async function refresh() {
        if (!view.isConnected) return;
        try {
            updateStatus(await api('/api/availability'));
        } catch (error) {
            const summary = detail.querySelector('.readiness');
            if (summary) summary.textContent = error.message;
        } finally {
            setTimeout(refresh, 5000);
        }
    }
    setTimeout(refresh, 5000);
}
