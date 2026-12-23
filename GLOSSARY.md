# YouTV

YouTV turns videos from selected YouTube creators into scheduled television channels so viewers can tune in without scrolling through a feed.

## Language

**Creator**:
A person or group whose YouTube videos are a source of programming for YouTV.
_Avoid_: Channel

**Channel**:
A user-defined TV service with one shared household schedule. Its programming can draw from **Creators** and individual playlists, subject to content filters.
_Avoid_: YouTube channel, feed

**Source**:
A **Creator**'s uploads or a YouTube playlist selected to supply **Episodes** to a **Channel**. Several channels can draw from the same source.

**Airtime**:
The amount of time a **Channel** devotes to programming from a **Creator**.
_Avoid_: Video count

**Airtime budget**:
A target share of a **Channel**'s **Airtime** for a **Creator**, a group of related YouTube channels or a **Content age category**.

**Content age category**:
A grouping of episodes by age, such as fresh releases, recent releases, established content or classics. An episode can belong partly to two categories as it ages.

**Primetime**:
The hours a **Channel** designates for its featured evening programming.

**Episode**:
An individual video with its own metadata and **Airing** history, even when shown as part of a larger programme.

**Programming unit**:
One independently selectable programme consisting of one or more ordered **Episodes**. A **Multipart story** is one unit across all its **Presentations**.

**Presentation**:
The way a **Programming unit** is divided into showings, such as a single **Marathon** or a sequence of weekly installments.

**Airing**:
One scheduled showing of a programme on a **Channel**, whether or not anyone tunes in.

**Programming block**:
A period of a **Channel**'s schedule set aside for a particular kind of programming, such as a weekly movie night.

**Premiere**:
The scheduled debut of an episode designated as new on a particular **Channel**. The same episode can premiere independently on another **Channel**.
_Avoid_: YouTube Premiere

**Rerun**:
A repeat **Airing** of a previously broadcast episode.

**General rotation**:
The pool of episodes eligible for ordinary scheduling, including historical imports and episodes that have had their **Premiere**.

**Freshness**:
The temporary scheduling preference a new release receives, which fades toward the usual baseline.

**Evergreen episode**:
An episode that remains relevant long after publication.

**Airing deficit**:
The amount by which expected **Airings** of a **Programming unit** on a **Channel** exceed actual airings over the same period.

**Airing surplus**:
The amount by which actual **Airings** of a **Programming unit** on a **Channel** exceed expected airings over the same period.

**Multipart story**:
A continuous narrative spanning multiple **Episodes** that depend on earlier parts for context, such as a two-part Rust movie.

**Episodic series**:
A collection of related **Episodes** that can be enjoyed independently, even when numbered, such as SovietWomble’s Bullshittery.

**Series commitment**:
A **Channel**'s obligation to continue a **Multipart story** in order across separate showings once an opt-in serial begins.

**Marathon**:
A run of consecutive episodes, such as all parts of a **Multipart story** in order.

**Station bumper**:
A short clip identifying a **Channel** between programmes.

**Catalogue**:
The persistent record of discovered videos, including those without a locally stored copy.

**Archive**:
The collection of videos chosen for permanent local retention.

**Media pool**:
The set of locally available **Episodes** assigned to a **Channel**. Several channels can share an episode.

**Cache budget**:
The maximum combined size of the downloaded videos in a **Channel**'s **Media pool**. A shared **Episode** counts toward each participating channel's budget.

**Global storage limit**:
The maximum space available for retained video files across all **Channels**. A shared **Episode** counts once toward this limit.

**Unique programming hours**:
The total running time of distinct **Episodes** eligible to air from a **Channel**'s **Media pool**. Repeat **Airings** add no time.
