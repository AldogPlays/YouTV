# Limit physical storage across channels

Independent [Channel cache budgets](0008-share-catalogue-and-cache.md) cannot protect a small disk from combined usage or temporary download and merge files. Count each retained file once against a global storage limit and reserve free space on the data volume for temporary work and other applications.

The target for unique programming hours yields to storage limits. If a lower limit conflicts with published Airings, pause new downloads and let protected files leave rotation before reclaiming them.
