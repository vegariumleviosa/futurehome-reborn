#!/bin/bash
set -e

# Wait for the Zigbee bridge to become ready
for i in $(seq 1 20); do
    if curl -fsS --max-time 1 \
        http://127.0.0.1:8768/aqara > /dev/null; then
        break
    fi
    sleep 1
done

curl -fsS --max-time 1 \
    http://127.0.0.1:8768/aqara > /dev/null


# Pulse radio reset only once per boot
MARKER=/run/futurehome-zigbee-initialized

if [ -f "$MARKER" ]; then
    echo "Zigbee radio already initialized - skipping reset"
    exit 0
fi

read -r CHIP LINE <<< "$(gpiofind 'EFR32MG12 nRESET [GPIO1_A0]')"

# 500 ms open-drain reset pulse
gpioset --mode=time --usec=500000 \
    --drive=open-drain "$CHIP" "$LINE=0"

# Release the reset line
gpioget "$CHIP" "$LINE"

sleep 5

touch "$MARKER"
echo "Futurehome Zigbee initialization complete"
