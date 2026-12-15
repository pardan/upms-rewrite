#!/bin/sh
RTC=/dev/rtc1
[ -e "$RTC" ] || exit 0
chronyc -h 127.0.0.1 waitsync 1 0.5 >/dev/null 2>&1 || exit 0
exec hwclock --systohc --utc -f "$RTC"
