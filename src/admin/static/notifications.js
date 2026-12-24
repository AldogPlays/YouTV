import {api} from './api.js';

const endpoint = '/api/notifications';

export function notifications(view) {
    const panel = document.createElement('details');
    const summary = document.createElement('summary');
    const list = document.createElement('div');
    panel.append(summary, list);
    view.prepend(panel);
    async function refresh() {
        if (!view.isConnected) return;
        try {
            const {active, resolved, delivery_failed} = await api(endpoint);
            const current = Object.values(active);
            summary.textContent = 'Notifications · ' + current.length + ' active';
            if (delivery_failed) summary.textContent += ' · Discord delivery failed';
            list.replaceChildren();
            if (!current.length && !resolved.length) list.textContent = 'No incidents recorded.';
            for (const item of [...current, ...resolved]) {
                const row = document.createElement('article');
                const label = document.createElement('b');
                label.textContent = item.ended ? 'Resolved' : 'Active';
                if (!item.ended) label.className = 'warning';
                const when = document.createElement('small');
                when.textContent = new Date((item.ended || item.since) * 1000).toLocaleString();
                row.append(item.message, label, when);
                list.append(row);
            }
        } catch (error) {
            summary.textContent = 'Notifications unavailable. ' + error.message;
        }
        setTimeout(refresh, 60000);
    }
    refresh();
}

export function discord(view) {
    view.innerHTML = `<p>Send incident and recovery alerts to Discord. Alerts include Channel numbers.
        Connecting sends any active incidents immediately.</p>
        <form><label>Discord webhook URL<input type="password" name="webhook" autocomplete="off" required></label>
        <div class="actions"><button>Connect</button><button type="button" class="secondary" hidden>Disconnect</button></div>
        </form><p role="status"></p><div role="alert"></div>`;
    const form = view.querySelector('form');
    const connect = form.querySelector('button');
    const disconnect = form.querySelector('.secondary');
    const error = view.querySelector('[role=alert]');
    async function update(body) {
        error.textContent = '';
        connect.disabled = disconnect.disabled = true;
        try {
            const {enabled, delivery_failed} = await api(endpoint, body);
            connect.textContent = enabled ? 'Replace webhook' : 'Connect';
            disconnect.hidden = !enabled;
            view.querySelector('[role=status]').textContent = enabled ? 'Discord alerts enabled.' : 'Discord alerts off.';
            if (delivery_failed) error.textContent = 'Delivery failed. Check the webhook. YouTV will retry automatically.';
        } catch (err) {
            error.textContent = err.message;
        } finally {
            connect.disabled = disconnect.disabled = false;
        }
    }
    form.onsubmit = event => {
        event.preventDefault();
        const webhook = form.elements.webhook.value.trim();
        form.reset();
        update({action: 'connect', webhook});
    };
    disconnect.onclick = () => update({action: 'disconnect'});
    update();
}
