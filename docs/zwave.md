# Z-Wave

The ZGM130S radio responded to the Z-Wave Serial API at /dev/ttyS1; version 7.11 was observed. The owner's setup ran Z-Wave JS UI 11.28.1 and was able to initialize the controller and list nodes. Inclusion of a new physical device and restore to another controller were not tested.

Ensure the radio is powered/available and no other program is using the UART. Keep the existing network if present. Never factory reset it simply to test the port.

Example for a clean host, using the known container version; verify the image provides ARM64 support and sufficient disk space before pulling. Do not run this if a container or existing settings already exist.

```bash
sudo mkdir -p /opt/zwave-js-ui/store
sudo docker run -d --name zwave-js-ui --restart unless-stopped \
  --device=/dev/ttyS1:/dev/zwave \
  -p 127.0.0.1:8091:8091 -p 127.0.0.1:3000:3000 \
  -v /opt/zwave-js-ui/store:/usr/src/app/store \
  zwavejs/zwave-js-ui:11.28.1
```

From your workstation, tunnel to the UI using SSH:

```bash
ssh -N -L 8091:127.0.0.1:8091 USER@YOUR_HUB
```

Open http://localhost:8091, configure the serial device /dev/zwave, configure security keys privately (preserve old keys if joining an existing network) and enable the WebSocket server. In Home Assistant Container, add Z-Wave and connect to ws://127.0.0.1:3000. Keep both ports bound to loopback.

Use Z-Wave JS UI's documented controller NVM backup feature where supported; store it securely off-device. This repository does not contain NVM data or any network security key.
