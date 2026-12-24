export function filters(channel, url, submit) {
    const editor = document.createElement('details');
    editor.innerHTML = `<summary>Advanced filters</summary>
        <form>
            <div class="formats">
                <label><input type="checkbox" name="videos"> Regular videos</label>
                <label><input type="checkbox" name="shorts"> Shorts</label>
                <label><input type="checkbox" name="streams"> Archived livestreams</label>
            </div>
            <label>Minimum seconds<input type="number" name="min_seconds" min="0"></label>
            <label>Maximum seconds<input type="number" name="max_seconds" min="0"></label>
            <label>Uploaded from (UTC)<input type="date" name="from_date"></label>
            <label>Uploaded through (UTC)<input type="date" name="to_date"></label>
            <label>Include any title keyword<input name="include" placeholder="Comma-separated"></label>
            <label>Exclude any title keyword<input name="exclude" placeholder="Comma-separated"></label>
            <button>Save filters</button>
        </form>`;
    const form = editor.querySelector('form');
    const saved = channel.filters?.[url] || {};
    for (const input of form.querySelectorAll('input')) {
        const value = saved[input.name];
        if (input.type === 'checkbox') input.checked = value ?? (input.name === 'videos');
        else input.value = Array.isArray(value) ? value.join(', ') : value ?? '';
    }
    form.onsubmit = event => {
        event.preventDefault();
        const rules = {};
        for (const input of form.querySelectorAll('input')) {
            if (input.type === 'checkbox') rules[input.name] = input.checked;
            else if (!input.value) continue;
            else if (input.type === 'number') rules[input.name] = input.valueAsNumber;
            else if (input.type === 'date') rules[input.name] = input.value;
            else rules[input.name] = input.value.split(',').map(s => s.trim()).filter(Boolean);
        }
        submit({action: 'filters', url, filters: rules});
    };
    return editor;
}
