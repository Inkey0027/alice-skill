#!/usr/bin/env bash
# sysinfo.sh — вывод системных показателей в формате ключ=значение.
# Использование: ./sysinfo.sh memory|disk|load|uptime
# Коды возврата: 0 — успех, 1 — данные недоступны, 2 — неизвестная тема.
set -u

topic="${1:-}"

case "$topic" in
memory)
    [ -r /proc/meminfo ] || exit 1
    awk '
    /^MemTotal:/     { total = $2 }
    /^MemAvailable:/ { avail = $2 }
    END {
        if (total == 0 || avail == "") exit 1
        printf "total_mb=%d\nfree_mb=%d\nused_mb=%d\n",
               total / 1024, avail / 1024, (total - avail) / 1024
    }' /proc/meminfo
    ;;
disk)
    # -P: стабильный POSIX-формат, -m: размеры в мегабайтах
    df -Pm / 2>/dev/null | awk '
    NR == 2 {
        printf "total_mb=%d\nused_mb=%d\nfree_mb=%d\npercent=%d\n",
               $2, $3, $4, $5
        ok = 1
    }
    END { if (!ok) exit 1 }'
    [ "${PIPESTATUS[0]}" -eq 0 ] || exit 1
    ;;
load)
    [ -r /proc/loadavg ] || exit 1
    awk '{ printf "load1=%s\nload5=%s\nload15=%s\n", $1, $2, $3 }' /proc/loadavg
    ;;
uptime)
    [ -r /proc/uptime ] || exit 1
    awk '{ printf "seconds=%d\n", $1 }' /proc/uptime
    ;;
*)
    echo "usage: $0 memory|disk|load|uptime" >&2
    exit 2
    ;;
esac
