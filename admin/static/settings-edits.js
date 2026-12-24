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

    function sync({form, baseline, updated}, changes, submitted) {
        const shared = {};
        for (const [key, value] of Object.entries(changes)) {
            if (!Object.hasOwn(baseline, key) || baseline[key] === value) continue;
            const field = form.elements[key];
            const previous = submitted ? submitted[key] : baseline[key];
            if (read(field, baseline[key]) === previous) field.value = value;
            baseline[key] = value;
            shared[key] = value;
        }
        if (Object.keys(shared).length) {
            form.dispatchEvent(new Event('input', {bubbles: true}));
            if (!submitted) updated?.(shared);
        }
    }

    return function bind(form, path, values, updated) {
        const panel = {form, baseline: {...values}, updated};
        for (const [key, value] of Object.entries(values)) form.elements[key].value = value;
        // A GET may have started before another panel saved.
        sync(panel, committed);
        panels.push(panel);
        return function save(success) {
            const changes = {};
            for (const [key, saved] of Object.entries(panel.baseline)) {
                const value = read(form.elements[key], saved);
                if (value !== saved) changes[key] = value;
            }
            // Saving unchanged Storage settings acknowledges the initial storage review.
            if (!Object.keys(changes).length && path !== '/api/storage') return {message: 'No changes.'};
            const submitted = {...panel.baseline, ...changes};
            const write = pending.then(async () => {
                const data = await api(path, changes);
                const saved = data.preferences ?? data;
                Object.assign(committed, saved);
                for (const other of panels) sync(other, saved, other === panel ? submitted : null);
                const dirty = Object.entries(panel.baseline).some(([key, value]) => read(form.elements[key], value) !== value);
                return {data, message: dirty ? 'Saved. Newer edits are still unsaved.' : success};
            });
            pending = write.catch(() => {});
            return write;
        };
    };
}
