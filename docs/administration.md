# HTTPS administration

Before first boot, create a private directory for credentials and TLS keys. Use a separate directory outside the media dataset, writable only by the scheduler user. Set `YOUTV_PRIVATE` in .env to its absolute path. The default is ./private. On TrueNAS use a separate dataset with an equivalent ACL. Keep this directory when migrating or restoring the installation. Losing it reopens first-run setup.

Compose publishes administration on https://127.0.0.1:8410 by default. Set `YOUTV_ADMIN_ADDRESS` to the server's LAN IPv4 address for remote access. Restrict `YOUTV_ADMIN_PORT` (default 8410) to trusted administrator devices before starting the stack. Anyone with access before setup can claim the account. Keep the separate Jellyfin port restricted to the player.

For a trusted certificate, put a PEM certificate chain in cert.pem and its unencrypted private key in key.pem inside the private directory. Otherwise YouTV generates a self-signed pair on first startup. Before accepting a browser warning, compare the SHA-256 fingerprint with the output of this command on the server, replacing ./private if needed.

```sh
openssl x509 -in ./private/cert.pem -noout -fingerprint -sha256
```

Replace the pair before expiry (one year for generated certificates) and restart the scheduler. Verify the new fingerprint after replacement.

Open `https://HOST:8410/` and create the single administrator with a unique password of at least 12 characters. Use the same address to sign in later. Sessions expire after 12 hours or a scheduler restart. Sign out on shared devices.

## Optional YouTube session

Public downloads work signed out. To authorize restricted downloads, use Setup or Settings → YouTube. Export cookies for youtube.com only from a signed-in browser as a Netscape cookies.txt file (up to 256 KiB). Treat this file like a password. Verify the administrator certificate before uploading it.

YouTV checks access to the account’s private Watch Later playlist. A failed upload leaves any existing session unchanged. Use **Test connection** to check it again, **Replace cookies.txt** to reconnect, or **Disconnect** to remove the saved session. In-progress transfers can finish with their existing credentials. Disconnecting does not revoke the session at YouTube. Keep the private directory out of configuration backups and broadcaster mounts.

## Browsing Channels

Open **Channels** to browse the lineup. Use **View** to switch between Posters, Table and Overview. YouTV remembers the view in this browser. **Sort** orders Channels by number, name or playable Episode count. **Filter** narrows the list by readiness. **Refresh** reloads the saved lineup without requesting new downloads.

Press **/** to search by Channel name or number from any page. Select a Channel to manage its branding, programming and Sources. **All Channels** returns to the list. Use **Add New** to create a Channel or **Channel Editor** to switch between Channels while editing.

On smaller screens, use the menu at the top left to reach the other pages. Downloads and Settings expand to show their sections. The two-tone circle in the top bar switches between blue and gold accents.

A **Published** badge means the Channel has a published guide. Check **Dashboard** for broadcaster health. Table and Overview show the current or next scheduled Airing when the published Channel matches the saved name and number.
