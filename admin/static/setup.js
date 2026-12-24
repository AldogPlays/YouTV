import {channels} from './channels.js';
import {youtube} from "./youtube.js";
import {api} from './api.js';

const endpoint = '/api/onboarding';

export async function setup(view) {
    let state = await api(endpoint);
    if (state.step === 'done' && !location.hash) {
        location.replace('#dashboard');
        return;
    }
    view.className = 'wizard';

    async function save(step, preferences) {
        const buttons = view.querySelectorAll('button:enabled');
        buttons.forEach(button => button.disabled = true);
        try {
            state = await api(endpoint, {step, preferences});
            if (step === 'done') location.hash = 'dashboard';
            else draw();
        } catch (error) {
            view.querySelector('[role=alert]').textContent = error.message;
            buttons.forEach(button => button.disabled = false);
        }
    }

    function draw() {
        const step = state.step === 'done' ? 'jellyfin' : state.step;
        const steps = ['storage', 'youtube', 'channels', 'jellyfin'];
        view.classList.toggle('setup-channels', step === 'channels');
        view.innerHTML = `<small>Step ${steps.indexOf(step) + 1} of ${steps.length}</small>
            <div class="stage"></div><div role="alert"></div><div class="actions"></div>`;
        const stage = view.querySelector('.stage');
        function action(label, target, secondary = false) {
            const button = document.createElement('button');
            button.textContent = label;
            if (secondary) button.className = 'secondary';
            button.onclick = () => save(target);
            view.querySelector('.actions').append(button);
            return button;
        }
        if (step === 'storage') {
            storageForm(stage, state, values => save('youtube', values));
        } else if (step === 'youtube') {
            stage.innerHTML = `<h2>YouTube sign-in is optional</h2>
                <p>Public videos work without signing in. Restricted videos may require a YouTube
                session. You can manage your connection later in <a href="#settings">Settings</a>.</p>`;
            action('Back', 'storage', true);
            action('Skip sign-in', 'channels');
            const next = view.querySelector('.actions').lastElementChild;
            const panel = document.createElement('section');
            stage.append(panel);
            youtube(panel, connected => next.textContent = connected ? 'Continue' : 'Skip sign-in');
        } else if (step === 'channels') {
            stage.innerHTML = `<h2>Set up a Channel</h2>
                <p>YouTV publishes the guide automatically when the first Episode is ready.
                Track progress in <a href="#downloads">Downloads</a>.</p>
                <div></div>`;
            action('Back', 'youtube', true);
            const next = action('Continue to Jellyfin', 'jellyfin');
            const show = progress(stage, state.availability, next);
            const editor = stage.querySelector('div');
            channels(editor, undefined, show).catch(error => {
                editor.textContent = error.message;
            });
        } else {
            jellyfin(stage, state.feed_port);
            progress(stage, state.availability);
            action('Back', state.channels.length ? 'youtube' : 'channels', true);
            action('Finish setup', 'done');
        }
    }
    draw();
}

export function storageForm(stage, state, submit, setupMode = true) {
    const free = state.free_bytes / 1024 ** 3;
    stage.innerHTML = `${setupMode ? '<h2>Storage and downloads</h2>' : ''}
        <p><strong>${free.toFixed(2)} GiB available</strong> on <code></code></p>
        <p class="existing"></p>
        <form>
            <div class="presets"></div>
            <div class="fields">
                <label>Global storage limit (GiB)<input name="global_gib" min="0.001"></label>
                <label>Default Channel budget (GiB)<input name="cache_gib" min="0.001" max="10000"></label>
                <label>Free-space reserve (GiB)<input name="reserve_gib"></label>
                <label>Concurrent transfers<input name="concurrency" min="1" max="32" step="1"></label>
                <label>Bandwidth (MiB/s, 0 for unlimited)<input name="bandwidth_mib"></label>
            </div>
            <p role="status"></p>
            <button type="submit">${setupMode ? 'Save and continue' : 'Save storage settings'}</button>
        </form>`;
    stage.querySelector('code').textContent = state.location;
    stage.querySelector('.existing').textContent =
        'The default budget applies to Channels without an override. Individual Channel budgets are preserved.';
    if (setupMode && state.channels.length) {
        stage.querySelector('.existing').textContent += ' ' + state.channels.map(channel =>
            `${channel.name} · ${channel.cache_gib} GiB`).join(', ');
    }
    const form = stage.querySelector('form');
    const inputs = [...form.querySelectorAll('input')];
    for (const input of inputs) {
        input.type = 'number';
        input.required = true;
        input.min ||= '0';
        input.max ||= '1000000';
        input.step ||= 'any';
    }
    const values = () => Object.fromEntries(inputs.map(input => [input.name, input.valueAsNumber]));
    const presets = form.querySelector('.presets');
    function review() {
        const current = values();
        for (const button of presets.children) {
            const preset = state.presets[button.textContent];
            button.setAttribute('aria-pressed', inputs.every(i => current[i.name] === preset[i.name]));
        }
        form.querySelector('[role=status]').textContent =
            Math.max(0, current.global_gib - (state.physical_bytes || 0) / 1024 ** 3) + current.reserve_gib > free
                ? 'The limit and reserve exceed available space. Downloads may pause early.' : '';
    }
    function fill(settings) {
        for (const input of inputs) input.value = settings[input.name];
        review();
    }
    for (const [name, preset] of Object.entries(state.presets)) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'secondary';
        button.textContent = name;
        button.onclick = () => fill(preset);
        presets.append(button);
    }
    fill(state.preferences);
    form.oninput = review;
    form.onsubmit = event => {
        event.preventDefault();
        submit(values());
    };
}

function progress(stage, rows, next) {
    const message = document.createElement('p');
    message.setAttribute('role', 'status');
    stage.querySelector('h2').after(message);
    function show(rows) {
        const ready = rows.find(row => row.state === 'on-air');
        message.textContent = ready
            ? ready.name + ' has a published guide. Check broadcaster health on the Dashboard before tuning in.'
            : next ? '' : rows[0]?.cause || 'Waiting for your first Channel.';
        if (next) next.disabled = !ready;
    }
    async function refresh() {
        if (!stage.isConnected) return;
        try {
            show(await api('/api/availability'));
        } catch (error) {
            message.textContent = error.message;
        }
        setTimeout(refresh, 5000);
    }
    show(rows);
    // The embedded editor already refreshes availability and sees saves immediately.
    if (next) return show;
    setTimeout(refresh, 5000);
}

function jellyfin(stage, port) {
    stage.innerHTML = `<h2>Connect Jellyfin</h2>
        <a href="#channels">Manage Channels and Sources</a>
        <p>Once a Channel is playable, open Jellyfin’s Dashboard → Live TV.
        Use a broadcaster address reachable from Jellyfin. Keep these feeds private.</p>
        <label>Broadcaster host<input></label>
        <p>Add an M3U tuner and an XMLTV guide provider using these addresses.</p>
        <div class="feeds"></div>
        <p>Save both, then run Refresh Guide Data in Jellyfin’s Scheduled Tasks.
        Refresh again after changing the lineup.</p>`;
    const host = stage.querySelector('input');
    host.value = location.hostname;
    for (const [label, path] of [['M3U tuner', 'channels.m3u'], ['XMLTV provider', 'xmltv.xml']]) {
        const row = document.createElement('div');
        row.innerHTML = `<label>${label}<input readonly></label><button class="secondary">Copy</button>`;
        const input = row.querySelector('input');
        const button = row.querySelector('button');
        function update() {
            input.value = `http://${host.value.trim()}:${port}/${path}`;
            button.textContent = 'Copy';
        }
        host.addEventListener('input', update);
        update();
        button.setAttribute('aria-label', 'Copy ' + label);
        button.onclick = async () => {
            input.select();
            try {
                await navigator.clipboard.writeText(input.value);
                button.textContent = 'Copied';
            } catch {
                button.textContent = 'Copy selection';
            }
        };
        stage.querySelector('.feeds').append(row);
    }
}
