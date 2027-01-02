# Validation (0.2.0 preview)

The public package is a generalized source release, not the owner's live installation image.

- Offline unit tests cover UART framing, Aqara decoding, pairing state/closure and persistence, authenticated loopback API, Danalock preflight/command/verification failures, and system metrics/actions with mocks.
- Python compilation and Bash syntax checks are performed in CI.
- Hardware evidence from the original installation includes Aqara sensor reports, physical Danalock lock/unlock, Fibaro dimmer control and Heatit thermostat setpoint reporting, system dashboard, and verified backup checksums. Danalock confirmation occasionally failed at the installed location; physical status must be checked.
- No second-hub installation, full restore, or HA integration runtime test was performed on the generalized release. Avoid relying on the lock as the only access path.

Release preparation: 39 offline unit tests passed, all Python files compiled, all shell scripts passed Bash syntax checks, and JSON manifests parsed. These checks do not execute the installers or exercise physical devices.
