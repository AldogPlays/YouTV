import {settingsEdits} from './settings-edits.js';
import {backups} from './backups.js';
import {discord} from './notifications.js';
import {programming} from './programming.js';
import {storage} from './storage.js';
import {downloadSettings} from './download-settings.js';
import {youtube} from './youtube.js';

const sections = {
    youtube: ['YouTube', panel => youtube(panel)],
    programming: ['Programming defaults', (panel, bind) => programming(panel, {bind})],
    downloads: ['Downloads', downloadSettings],
    storage: ['Storage', storage],
    discord: ['Discord alerts', discord],
    backups: ['Backup and restore', backups],
};

export const settingsLinks = Object.entries(sections).map(([key, [title]]) => [key, title]);

export function settings(view, {target}) {
    const bind = settingsEdits();
    for (const [key, [title, render]] of Object.entries(sections)) {
        if (target && key !== target) continue;
        const section = document.createElement('section');
        section.className = 'wizard';
        const heading = document.createElement('h2');
        heading.textContent = title;
        const panel = document.createElement('div');
        section.append(heading, panel);
        view.append(section);
        render(panel, bind);
    }
}
