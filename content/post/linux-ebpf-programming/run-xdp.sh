#!/bin/bash
set -e
cd /home/lxj/nslab/ebpf
bpftool btf dump file /sys/kernel/btf/vmlinux format c > vmlinux.h
clang -O2 -g -target bpf -D__TARGET_ARCH_arm64 -I. -Wno-missing-declarations \
      -c xdp_ping.bpf.c -o xdp_ping.bpf.o
echo "== 编译完成"

ip netns exec nslab-b ip link set dev b0 xdp off 2>/dev/null || true
if ip netns exec nslab-b ip link set dev b0 xdp obj xdp_ping.bpf.o sec xdp 2>/dev/null; then
	echo "== 挂载模式 native"
else
	ip netns exec nslab-b ip link set dev b0 xdpgeneric obj xdp_ping.bpf.o sec xdp
	echo "== 挂载模式 generic"
fi
ip netns exec nslab-b ip -d link show b0 | grep -A1 xdp | head -4

echo "== ping"
ip netns exec nslab-a ping -c 3 -W 1 10.77.1.2 || true

echo "== map"
bpftool map dump name stats

ip netns exec nslab-b ip link set dev b0 xdp off
echo "== 已卸载"
