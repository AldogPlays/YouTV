import {preference} from './ui-preferences.js';
import {library} from "./library.js";
import {api} from './api.js';
import {downloads, downloadLinks} from './downloads.js';
import {setup} from './setup.js';
import {dashboard} from './dashboard.js';
import {guide} from './guide.js';
import {lineup} from './lineup.js';
import {channelLinks, channelSelection} from './channel-selection.js';
import {channels} from './channels.js';
import {settings, settingsLinks} from './settings.js';

const pages = {dashboard, setup, channels: lineup, guide, library, downloads, settings};
const children = {
    channels: channelLinks,
    downloads: downloadLinks,
    settings: settingsLinks,
};
const search = document.querySelector('#search');
const menu = document.querySelector('#menu');

function toggleMenu(open) {
    document.body.classList.toggle('menu-open', open);
    menu.setAttribute('aria-expanded', open);
}

function navigation() {
    const accent = document.querySelector('#accent');
    function setAccent(gold) {
        document.body.classList.toggle('gold', gold);
        accent.setAttribute('aria-pressed', gold);
    }
    setAccent(preference('accent') === 'gold');
    accent.onclick = () => {
        setAccent(!document.body.classList.contains('gold'));
        preference('accent', document.body.classList.contains('gold') ? 'gold' : 'blue');
    };
    document.querySelector('#help').onclick = () => document.querySelector('#shortcuts').showModal();
    menu.onclick = () => toggleMenu(menu.getAttribute('aria-expanded') !== 'true');
    document.querySelector('nav').onclick = () => toggleMenu(false);
    document.querySelector('main').onpointerdown = () => toggleMenu(false);
    search.oninput = () => {
        if (location.hash !== '#channels') location.hash = 'channels';
        window.scrollTo(0, 0);
    };
    window.addEventListener('keydown', event => {
        if (document.querySelector('dialog[open]')) return;
        if (event.key === 'Escape') {
            toggleMenu(false);
            if (event.target === search && search.value) {
                search.value = '';
                search.dispatchEvent(new Event('input'));
            }
        }
        if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey &&
            !event.target.matches('input, textarea, select') && !event.target.isContentEditable) {
            event.preventDefault();
            search.focus();
            search.select();
        }
    });
}

async function render() {
    const [route, ...parts] = location.hash.slice(1).split('/');
    const key = !route ? 'setup' : Object.hasOwn(pages, route) ? route : 'dashboard';
    const links = children[key] || [];
    const child = key === 'channels' ? parts.join('/') : parts[0];
    const selection = key === 'channels' && child ? channelSelection(child) : null;
    const section = selection?.section ?? child;
    const selected = links.find(([id]) => id === section);
    const current = document.querySelector('nav a[href="#' + key + '"]');
    document.querySelector('nav .subnav')?.remove();
    document.querySelector('nav [aria-current]')?.removeAttribute('aria-current');
    current.setAttribute('aria-current', 'page');
    if (links.length) {
        const group = document.createElement('div');
        group.className = 'subnav';
        for (const [id, title] of links) {
            const link = document.createElement('a');
            link.href = '#' + key + '/' + id;
            link.textContent = title;
            if (id === section || (key === 'downloads' && !selected && id === 'queue')) {
                link.setAttribute('aria-current', 'page');
            }
            group.append(link);
        }
        current.after(group);
    }
    toggleMenu(false);
    const title = selected?.[1] || current.textContent;
    document.querySelector('h1').textContent = title;
    document.title = title + ' · YouTV';
    const tools = document.createElement('div');
    tools.id = 'tools';
    document.querySelector('#tools').replaceWith(tools);
    const view = document.createElement('section');
    document.querySelector('#content').replaceChildren(view);
    if (key !== 'channels') search.value = '';
    window.scrollTo(0, 0);
    try {
        if (selection) {
            tools.innerHTML = '<a href="#channels"><span>←</span>All Channels</a>';
            await channels(view, {selection});
        } else {
            await pages[key](view, {target: selected?.[0], tools, search});
        }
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
    let lastApplication;
    async function checkApplication() {
        try {
            const {state, refresh} = await api('/api/application');
            if (lastApplication?.state === state && lastApplication.refresh === refresh) return;
            lastApplication = {state, refresh};
            status.dataset.state = state;
            status.textContent = {
                saved: 'Configuration saved. Waiting for the scheduler.',
                pending: 'Configuration pending. Preparing the guide.',
                applied: refresh ? 'Refresh guide data in Jellyfin Live TV.' : 'Configuration applied.',
                failed: 'Configuration failed to apply. The scheduler will retry automatically.'
            }[state];
            if (state === 'applied' && refresh) {
                const done = document.createElement('button');
                done.textContent = 'Mark as refreshed';
                done.onclick = async () => {
                    try {
                        await api('/api/application', {acknowledge: true});
                        status.textContent = 'Configuration applied.';
                    } catch (error) {
                        status.textContent = error.message;
                    } finally {
                        lastApplication = null;
                    }
                };
                status.append(' ', done);
            }
        } catch (error) {
            lastApplication = null;
            status.textContent = error.message;
        } finally {
            setTimeout(checkApplication, 4000);
        }
    }
    navigation();
    checkApplication();
    window.addEventListener('hashchange', render);
    render();
}
