# Backup and recovery

The backup helper validates the mounted USB UUID and checks available space, stops Home Assistant and optional Z-Wave JS UI containers, archives /opt, /etc, /boot, /usr/local and /root plus existing Zigbee registry paths, records Docker metadata and installed package versions, verifies gzip and SHA-256, then keeps the last seven completed backup directories. Existing backups not matching the expected generated directory naming pattern are not pruned. It attempts to restart containers even on failure; after a crash/power outage, verify them manually. A verified checksum is not a tested restore.

Backup media is **not encrypted**. The archive can contain passwords, tokens, device keys, network details, SSH keys and history. Keep it private, restrict physical access and maintain a separate encrypted off-device copy. The USB backup is not an eMMC image, a full package archive, an OS installer, or a Zigbee/Z-Wave radio NVM backup. The live host outside the two containers is not quiesced.

## Verify without restoring

From a selected completed backup directory:

```bash
sha256sum -c SHA256SUMS
gzip -t config.tar.gz
tar -tzf config.tar.gz
```

Do this in a trusted environment; filenames can contain private details. Restore only into an isolated staging directory on a spare system initially. Do not extract an entire archive into / of a running installation. Review OS-specific files, hardware identities, secret permissions and container metadata; restore compatible component data selectively while its service is stopped. Radio pairing may not transfer to different hardware. No full restore or replacement-radio recovery has been validated.

Run backup only while pairing is idle and no lock or system operation is pending. The Zigbee registry is live and the backup is not a transactionally consistent radio snapshot. Export Z-Wave NVM separately with Z-Wave JS UI and store keys/NVM privately off-device.
