# Select programming units and manage media by episode

For the first release, [ADR 0007](0007-first-watchable-channel.md) limits grouping to consecutive playback. Alternative presentations, deficit accounting and serial commitments are deferred.

Giving each part of a marathon an independent chance of selection would favour stories with more parts. Evaluate the ordered group once for selection probability, airing deficit and combined duration. Require every part to be available before marathon playback begins.

Each episode retains its own media, metadata and airing history. Use both unit and episode histories to recognise repeats across presentations, counting the same exposure only once when applying repetition penalties.

Each story gets one selection opportunity and one airing deficit per channel, regardless of how many presentations fit. Check for a viable presentation before admitting the story, then choose the format using the programming context, available time and channel preferences. Once a serial begins, preserve its continuity across subsequent installments.

Casual viewers should be able to finish a continuous story in one sitting. Play its parts back-to-back by default, even for long stories. If the whole story cannot fit, seek another window. Numbering alone never establishes continuity. Rotate self-contained episodes independently, default to independent episodes when evidence is ambiguous, and allow manual overrides.

Serialization requires explicit opt-in. When a serial starts, reserve future windows in order at the intended cadence. This commitment outranks ordinary weighted selection. Reschedule installments displaced by higher-priority events and allow manual interruption, rescheduling or cancellation. Count the initial selection once toward the story's airing deficit. Committed installments are deficit-neutral and each counts fully toward creator airtime.
