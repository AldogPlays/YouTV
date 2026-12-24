import {api} from './api.js';

function read(field, saved) {
    if (field.type === 'number') return field.valueAsNumber;
    if (typeof saved === 'number') return Number(field.value);
    if (typeof saved === 'boolean') return field.value === 'true';
    return field.value;
}

// One instance per Settings page. Shared fields have the same names and types
// in each form. Capture edits on submit and publish them only after a successful write.
export function settingsEdits() {
    const panels = [];
    const committed = {};
    let pending = Promise.resolve();

    function sync({form, baseline, updated}, changes, source) {
        const shared = {};
        for (const [key, value] of Object.entries(changes)) {
            if (!Object.hasOwn(baseline, key) || baseline[key] === value) continue;
            const field = form.elements[key];
            if (form !== source && read(field, baseline[key]) === baseline[key]) field.value = value;
            baseline[key] = value;
            shared[key] = value;
        }
        if (form !== source && Object.keys(shared).length) {
            form.dispatchEvent(new Event('input', {bubbles: true}));
            updated?.(shared);
        }
    }

    return function bind(form, path, values, updated) {
        const panel = {form, baseline: {...values}, updated};
        for (const [key, value] of Object.entries(values)) form.elements[key].value = value;
        // A GET may have started before another panel saved.
        sync(panel, committed);
        panels.push(panel);
        return function save() {
            const changes = {};
            for (const [key, saved] of Object.entries(panel.baseline)) {
                const value = read(form.elements[key], saved);
                if (value !== saved) changes[key] = value;
            }
            // Saving unchanged Storage settings acknowledges the initial storage review.
            if (!Object.keys(changes).length && path !== '/api/storage') return null;
            const write = pending.then(async () => {
                const result = await api(path, changes);
                Object.assign(committed, changes);
                for (const other of panels) sync(other, changes, form);
                return result;
            });
            pending = write.catch(() => {});
            return write;
        };
    };
}
