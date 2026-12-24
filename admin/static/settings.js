import {backups} from './backups.js';
import {discord} from './notifications.js';
import {programming} from './programming.js';
import {storage} from './storage.js';
import {downloadSettings} from './download-settings.js';
import {youtube} from './youtube.js';

const sections = {
    youtube: ['YouTube', youtube],
    programming: ['Programming defaults', programming],
    downloads: ['Downloads', downloadSettings],
    storage: ['Storage', storage],
    discord: ['Discord alerts', discord],
    backups: ['Backup and restore', backups],
};

export const settingsLinks = Object.entries(sections).map(([key, [title]]) => [key, title]);

export function settings(view, {target}) {
    for (const [key, [title, render]] of Object.entries(sections)) {
        if (target && key !== target) continue;
        const section = document.createElement('section');
        section.className = 'wizard';
        const heading = document.createElement('h2');
        heading.textContent = title;
        const panel = document.createElement('div');
        section.append(heading, panel);
        view.append(section);
        if (render === storage || render === downloadSettings) render(panel, view);
        else render(panel);
    }
}
