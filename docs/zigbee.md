# Zigbee bridge

The retained EFR32MG12 firmware uses a custom 0xAA-framed serial protocol, not EZSP. This preview uses an existing operational network; setting up a blank coordinator is not supported. No firmware flashing or factory reset.

## Setup

After a fresh install, edit the root-only /etc/futurehome-reborn/zigbee.env before starting the service. Leave both generated credentials unchanged. All device slots default to unset.

```ini
AQARA_WEATHER_SLOTS=
AQARA_BUTTON_ID=
DANALOCK_EUI=
DANALOCK_SLOT=
```

For existing Aqara devices, use only confirmed decimal internal slots. The weather list is comma-separated; the button has one slot. Initial legacy slots are registered on first start; editing the list after registry creation is not a migration. Do not remove the registry or reuse a slot without checking identity. New weather devices require a join announcement and a matching lumi.weather model. Automatic remapping is not supported.

```bash
sudo systemctl start futurehome-zigbee
sudo journalctl -u futurehome-zigbee -b --no-pager
```

The init helper pulses the radio reset GPIO once per host boot. Add Futurehome Zigbee in HA after restarting HA; the integration reads the private token from its config folder. Identity and readings are kept separately; readings are volatile and expire after 6 hours (battery: 24 hours). A sleeping sensor may take time to report after restart. Legacy /aqara/N and /aqara (slot 1) remain available on loopback for compatibility. Do not expose them or the authenticated management API to other hosts.

## Pairing

Use the integration's Start pairing (60 seconds), Stop pairing and Pairing status entities; verify exact IDs in HA. Restrict access to trusted administrators. Pair only when present, with a backed-up coordinator and the target sensor ready. Confirm the network actually closes. If closure is not confirmed, the service retries closure and the pending marker is retained for recovery. No generic network creation or device removal is provided.

For legacy manual commissioning and T1 button configuration, use the included pair.py only with the bridge stopped, no other UART owner, and a confirmed closed network. See its --help. Verify the button model and slot before enabling. Use the local webhook example in homeassistant/examples; never commit the generated webhook ID.

## Danalock V3-BTZBE (experimental, opt-in)

One explicitly configured lock, endpoint 1. Pair through the known manufacturer and coordinator procedure; secure pairing/install-code provisioning is not implemented by this package. Enter the verified full 16-hex EUI and decimal coordinator slot locally, not in Git. Never use an install code as an EUI. The bridge validates the full identity and model, fresh state, and blocks motor commands on identity collisions. It performs readback and does not automatically resend a motor command. An uncertain response is not proof of a successful or failed physical operation. The original installation demonstrated lock, unlock, state and battery but sometimes lost confirmation at its final placement.

Keep the door open during tests, retain physical access, and avoid conflicting BLE automations. Do not treat this prototype as the only access path. Automatic relock can also affect confirmation. If HA reports an unconfirmed operation, check the physical lock before retrying. Do not disable security or extend timeouts merely to hide failures. Do not enable this on an unverified installation.

Use HA's lock entity and battery/last-seen sensors after checking their actual IDs. A UI unlock confirmation is recommended. No arbitrary lock discovery, generic Zigbee integration or firmware changes are provided.

A [pairing dashboard example](../homeassistant/examples/zigbee-manager.yaml) is included. Verify the entity IDs and restrict the dashboard to administrators.
