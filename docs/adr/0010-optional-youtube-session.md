# Keep YouTube authentication optional and separate from channel settings

Public discovery and downloads should work without an API key or a signed-in account, but some Episodes require age verification. The administrator can upload a YouTube cookie file through the Web UI, and YouTV will maintain the session while YouTube permits it and flag when it needs replacement.

Session cookies grant account access, so keep them out of configuration exports, logs and broadcaster storage. Losing the session must leave public downloads and existing playback available.

Each Channel allows age-restricted Episodes by default. An administrator can exclude them per Channel, even when another Channel has already downloaded a shared Episode. Allowing an Episode still requires YouTube to grant access when downloading it.
