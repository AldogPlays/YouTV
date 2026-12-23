import {api} from './api.js';
import {downloads} from './downloads.js';

import {dashboard} from './dashboard.js';

const pages = {dashboard, downloads};

async function render() {
    const links = Array.from(document.querySelectorAll('nav a'));
    const selected = links.find(link => link.hash === location.hash) || links[0];
    for (const link of links) link.removeAttribute('aria-current');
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
            location.reload();
        } catch (error) {
            form.querySelector('[role=alert]').textContent = error.message;
            button.disabled = false;
        }
    };
} else {
    document.querySelector('#logout').onclick = async () => {
        try {
            await api('/api/logout', {});
            location.reload();
        } catch (error) {
            document.querySelector('#content').textContent = error.message;
        }
    };
    window.addEventListener('hashchange', render);
    render();
}
