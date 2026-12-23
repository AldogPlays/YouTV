import {backups} from './backups.js';
import {discord} from "./notifications.js";
import {programming} from './programming.js';
import {storage} from './storage.js';
import {downloadSettings} from './download-settings.js';
import {youtube} from './youtube.js';

export function settings(view) {
    const sections = [
        ['YouTube', youtube],
        ['Programming defaults', programming],
        ['Downloads', panel => downloadSettings(panel, view)],
        ['Storage', panel => storage(panel, view)],
        ['Discord alerts', discord],
        ['Backup and restore', backups],
    ];
    for (const [title, render] of sections) {
        const section = document.createElement('section');
        section.className = 'wizard';
        const heading = document.createElement('h2');
        heading.textContent = title;
        const panel = document.createElement('div');
        section.append(heading, panel);
        view.append(section);
        render(panel);
    }
}
