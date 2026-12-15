#!/bin/sh
# DS3231 on i2c-3 at 0x68 shows up as /dev/rtc1 (rtc0 is the SoC clock), as in legacy rc.local.
ADAPTER=/sys/class/i2c-adapter/i2c-3
RTC=/dev/rtc1

if [ -d "$ADAPTER" ] && [ ! -e "$ADAPTER/3-0068" ]; then
    echo ds3231 0x68 > "$ADAPTER/new_device" || echo "ds3231 registration failed"
fi
for _ in 1 2 3 4 5; do
    [ -e "$RTC" ] && break
    sleep 1
done
if [ -e "$RTC" ]; then
    hwclock --hctosys --utc -f "$RTC" || echo "reading $RTC failed"
else
    echo "no $RTC; system clock unchanged"
fi
exit 0
