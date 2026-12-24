// Availability describes the last published guide. Only Dashboard also knows broadcaster health.
export const states = {empty: 'Empty', preparing: 'Preparing', 'on-air': 'Published', disabled: 'Disabled', failed: 'Failed'};

export function readiness(row, broadcaster) {
    const published = row.state === 'on-air';
    const label = published && broadcaster === 'healthy' ? 'On air' : states[row.state];
    const summary = [label];
    if (row.playable) summary.push(row.playable + ' playable');
    if (row.cause !== 'Guide published.') summary.push(row.cause);
    return {published, label, cause: row.cause, failed: row.state === 'failed', summary: summary.join(' · ')};
}

export function setupProgress(rows) {
    const ready = rows.find(row => readiness(row).published);
    return {
        published: Boolean(ready),
        message: ready ? ready.name + ' has a published guide. Check broadcaster health on the Dashboard before tuning in.'
            : rows[0]?.cause || 'Waiting for your first Channel.'
    };
}
