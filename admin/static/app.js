import {library} from "./library.js";
import {channels} from './channels.js';
import {settings} from "./settings.js";
import {api} from './api.js';
import {downloads} from './downloads.js';
import {setup} from './setup.js';
import {dashboard} from './dashboard.js';
import {guide} from "./guide.js";

const pages = {dashboard, setup, channels, guide, library, downloads, settings};

async function render() {
    const links = Array.from(document.querySelectorAll('nav a'));
    const wizard = document.querySelector('#setup-link');
    const selected = !location.hash || location.hash === wizard.hash
        ? wizard : links.find(link => link.hash === location.hash) || links[0];
    for (const link of [...links, wizard]) link.removeAttribute('aria-current');
    selected.setAttribute('aria-current', 'page');
    document.querySelector('h1').textContent = selected.textContent;
    document.title = selected.textContent + ' · YouTV';
    const view = document.createElement('section');
    document.querySelector('#content').replaceChildren(view);
    const show = pages[selected.hash.slice(1)];
    try {
        if (show) await show(view);
        else view.textContent = 'Signed in as household administrator.';
    } catch (error) {
        view.textContent = error.message;
    }
}

const form = document.querySelector('#access');
if (form) {
    form.onsubmit = async event => {
        event.preventDefault();
        const button = form.querySelector('button');
        button.disabled = true;
        try {
            await api('/api/' + form.dataset.action, {password: form.elements.password.value});
            location.href = location.pathname;
        } catch (error) {
            form.querySelector('[role=alert]').textContent = error.message;
            button.disabled = false;
        }
    };
} else {
    document.querySelector('#logout').onclick = async () => {
        try {
            await api('/api/logout', {});
            location.href = location.pathname;
        } catch (error) {
            document.querySelector('#content').textContent = error.message;
        }
    };
    const status = document.querySelector('#application');
    async function checkApplication() {
        try {
            const {state, refresh} = await api('/api/application');
            status.dataset.state = state;
            status.textContent = {
                saved: 'Configuration saved. Waiting for the scheduler.',
                pending: 'Configuration pending. Preparing the guide.',
                applied: 'Configuration applied.' + (refresh ? ' Refresh guide data in Jellyfin Live TV.' : ''),
                failed: 'Configuration failed to apply. The scheduler will retry automatically.'
            }[state];
            if (state === 'applied' && refresh) {
                const done = document.createElement('button');
                done.textContent = 'Guide refreshed';
                done.onclick = async () => {
                    try {
                        await api('/api/application', {acknowledge: true});
                        status.textContent = 'Configuration applied.';
                    } catch (error) {
                        status.textContent = error.message;
                    }
                };
                status.append(' ', done);
            }
        } catch (error) {
            status.textContent = error.message;
        }
        setTimeout(checkApplication, 4000);
    }
    checkApplication();
    window.addEventListener('hashchange', render);
    render();
}
