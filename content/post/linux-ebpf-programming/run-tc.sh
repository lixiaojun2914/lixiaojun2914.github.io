#!/bin/bash
set -e
cd /home/lxj/nslab/ebpf
clang -O2 -g -target bpf -D__TARGET_ARCH_arm64 -I. -Wno-missing-declarations \
      -c tc_ping.bpf.c -o tc_ping.bpf.o
echo "== 编译完成"
ip netns exec nslab-b tc qdisc add dev b0 clsact
ip netns exec nslab-b tc filter add dev b0 egress bpf da obj tc_ping.bpf.o sec tc
echo "== filter 已挂"
ip netns exec nslab-b tc filter show dev b0 egress | head -4
echo "== nslab-b 向 nslab-a ping"
ip netns exec nslab-b ping -c 3 -W 1 10.77.1.1 || true
echo "== map"
bpftool map dump name tc_stats -p
ip netns exec nslab-b tc qdisc del dev b0 clsact
echo "== 已清理"
