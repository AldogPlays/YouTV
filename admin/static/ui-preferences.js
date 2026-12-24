// Browser storage may be denied or full. Preferences must never block navigation.
export function preference(key, value) {
    try {
        const store = key === 'channel' || key === 'channel-sort' ? sessionStorage : localStorage;
        if (value === undefined) return store.getItem(key);
        store.setItem(key, value);
    } catch {
        return null;
    }
}
