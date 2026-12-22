# Use weighted selection for flexible programming

Deferred by [ADR 0007](0007-first-watchable-channel.md). These ideas are candidates for later evaluation.

Fixed rerun quotas and cooldowns would make repeats predictable and can leave small catalogues with few choices. Reserve designated premiere windows and respect hard constraints, including fixed starts, complete episodes and availability of every required part before a marathon begins. Choose among eligible alternatives at random using configurable curves so freshness fades smoothly and repeat penalties recover faster for new releases.

Track weighted airtime targets over rolling seven-day windows per channel, with separate primetime accounting and support for pooled creator budgets. Consecutive appearances are allowed. Keep premiere and airing histories independent per channel while allowing a network-wide repeat penalty to influence selection.

Use hierarchical selection so a large back catalogue cannot overwhelm new releases by sheer episode count. Apply soft age targets across the channel, with continuous transitions between categories. Start with configurable targets of 30% fresh releases, 25% recent releases, 25% established content and 20% classics. When suitable material is scarce, redistribute airtime to other categories before relaxing repeat avoidance.

By default, prioritise repeat avoidance, then creator fairness, then the channel's age mix, then individual episode preferences. Otherwise a prolific creator could dominate a channel simply by supplying most of its recent releases. Increase penalties progressively as deviations grow so temporary imbalances remain possible. Each channel can adjust the relative importance of these objectives.

Before selection, project each candidate's effect on airtime shares over its full duration, including every part of a consecutive block or marathon. Count protected events toward those shares too. Allow long programmes to overshoot a target, especially in suitable windows, and compensate gradually through subsequent selections. A projected overshoot alone must never disqualify a programme.

Use configurable, smooth duration preferences within programming blocks. In designated long-form windows, reduce the fairness penalty during selection while still counting every minute aired. Gradually increase preference for eligible programmes that have gone disproportionately long without an airing.

Measure overlooked programming units by their airing deficit on each channel. For each eligible opportunity, add the unit's estimated selection probability before the recovery boost to its expected airing count. Compare that count with actual airings over the same period. Increase the boost gradually up to a cap so the boost cannot inflate its own estimate of missed opportunities or guarantee selection.

Apply the same exponential decay to expected and actual airing counts so old imbalances gradually lose influence. Default to a 60-day half-life, configurable per channel. Shorter half-lives suit time-sensitive programming and longer ones suit evergreen content. Preserve complete historical records independently of these decayed counts.

Only a positive deficit earns a recovery boost. Retain and decay any surplus so it offsets future shortfalls, but never use it to lower selection weight below baseline. Recency and repetition penalties already address overexposure.

Guaranteed premieres, manual overrides and other fixed airings add one expected and one actual airing each, leaving the existing deficit or surplus unchanged. Record them in full and apply their duration and timing to creator airtime fairness and recency penalties.
