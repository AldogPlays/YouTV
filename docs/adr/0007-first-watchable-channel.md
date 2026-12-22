# Start with one channel that runs unattended

YouTV should make it easy to turn on the TV and relax. For the first release, prefer reliable playback and sensible defaults over scheduling precision. This decision narrows [weighted programming](0004-weighted-programming.md) and [programming units](0006-programming-units.md). Neither advanced model is a prerequisite for playback.

## First playback test

Run YouTV and ErsatzTV Next in Docker Compose on the laptop. Use yt-dlp to fetch a few short videos from one configured playlist into a shared media directory. Schedule the local files back-to-back using their measured durations. Generate ErsatzTV Next playout and XMLTV listings from the same schedule. Connect Jellyfin on TrueNAS to the laptop's LAN-reachable M3U and XMLTV endpoints.

The test passes when Jellyfin displays the guide, joins the current episode in progress, crosses an episode boundary without intervention, and rejoins at the correct position after being closed. Verify that transcoding stops after the idle timeout. Use local copies for this test to isolate playback from download latency.

## Minimum useful release

- Start with one channel and support multiple independently configured channels in the same file. Each has its own sources, freshness preference, schedule and guide. Refresh automatically and persist video IDs, metadata, the schedule and airing history across restarts.
- Give recent releases a modest advantage during shuffle, avoiding immediate repeats and varying creators when alternatives exist. Play episodes in full. Extend the schedule and guide automatically without reshuffling published airings.
- Keep a small, size-limited local pool. Protect current and upcoming files from eviction. If a download fails, keep playing from the pool and retry later. Stop fetching when the pool is ready. A failed source refresh must leave the last playable lineup intact.
- Treat videos as independent by default. Group obvious matches such as the same creator and title with explicit “Part 1 of 2” and “Part 2 of 2” markers. Numbering alone is insufficient. Allow manual grouping and ungrouping by video ID. Play known groups together in order when all files are ready. Skip an unavailable group without blocking the channel.

Test unattended use by restarting the stack and interrupting source access while cached episodes remain. The household should still be able to tune in without repairing the schedule or reviewing metadata.

## Revisit after watching

Use actual viewing problems to decide what earns its complexity. Repetition may justify stronger airtime balancing. Missed releases may justify premiere windows. Excess bandwidth may justify smarter prefetching. Test cold tune-in latency before relying on uncached media.

Defer full catalogue backfill, permanent archives, themed blocks, serialization, configurable curves, deficit accounting, simulations, behavioural learning, branding and a web administration interface. Keep viewing behaviour out of programming decisions throughout.

[ADR 0008](0008-share-catalogue-and-cache.md) brings gradual catalogue backfill and shared caching into scope after the two-channel playback test.
