import {preference} from './ui-preferences.js';

export const channelLinks = [['new', 'Add Channel'], ['editor', 'Channel Editor']];

// Only explicit numbered links track selection in the URL. Setup stays embedded.
export function channelSelection(target) {
    const creating = target === 'new';
    const direct = target !== undefined && target !== 'editor' && !creating;
    let selected = Number(preference('channel'));

    function choose(lineup, number = selected) {
        const channel = lineup.find(item => item.number === number) || lineup[0];
        if (!channel) {
            if (direct) location.replace('#channels/new');
            return null;
        }
        selected = channel.number;
        preference('channel', selected);
        if (direct) history.replaceState(null, '', '#channels/' + selected);
        return channel;
    }

    return {
        section: creating ? 'new' : 'editor',
        get number() { return selected; },
        open(lineup) {
            if (creating) return null;
            // A missing direct link must never fall back to editing a different Channel.
            if (direct && !lineup.some(item => String(item.number) === target)) {
                throw new Error('Channel no longer exists.');
            }
            return choose(lineup, direct ? Number(target) : selected);
        },
        choose,
        cancel(lineup) {
            if (!creating) return choose(lineup);
            location.hash = 'channels';
        },
        saved(lineup, number) {
            if (!creating) return choose(lineup, number);
            location.replace('#channels/' + number);
        }
    };
}
