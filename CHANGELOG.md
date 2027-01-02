# Changelog

## 0.2.0 — Preview

- Native Futurehome Zigbee HA integration, authenticated local management API and multi-sensor registry.
- Timed commissioning with closure confirmation and persistent recovery marker.
- Experimental Danalock V3-BTZBE lock controls, identity/model checks, battery read and no motor retries. Original installation tested; intermittent radio confirmations remain a known limitation.
- Optional system monitor, backup/reboot/shutdown actions and dashboard example.
- Verified Z-Wave S0 re-inclusion of Fibaro FGD-212 and Heatit thermostat on original hardware; document missing original keys and floor-temperature caveat.
- Generic configuration defaults, no private identifiers, and extra offline tests.
- Preserve existing configurable backup implementation and add Zigbee registry paths.
- No in-place updater, second-hub test or full restore validation.


## 0.1.0 — Preview

- Preserved the original owner-tested BGAPI and custom Zigbee bridge implementation, excluding legacy scanners, private values and development-only diagnostic actions.
- Made BLE source MAC, Zigbee sensor/button slots, camera path and backup volume UUID configurable.
- Added opt-in component installer and non-destructive service disable helper.
- Added experimental Zigbee join and verified-event-mode helper derived from owner-observed serial frames.
- Added English setup, security, backup/recovery and troubleshooting guides, and HA examples.
- Offline frame/decoder and syntax checks only; generalized installation and radio commissioning are awaiting real hardware validation.
