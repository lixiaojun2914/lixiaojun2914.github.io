// SPDX-License-Identifier: GPL-2.0
/* 端口实验：特权端口、地址粒度冲突、三种复用选项、临时端口、端口耗尽。
 * 用法：sudo ./port-lab <mode>
 *   priv / conflict / reuse / reuseport / ephemeral / exhaust
 */
#include <arpa/inet.h>
#include <errno.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

static int mk_tcp(void)
{
	return socket(AF_INET, SOCK_STREAM, 0);
}

static int bind_to(int fd, const char *ip, int port)
{
	struct sockaddr_in a;

	memset(&a, 0, sizeof(a));
	a.sin_family = AF_INET;
	a.sin_port = htons(port);
	inet_pton(AF_INET, ip, &a.sin_addr);
	return bind(fd, (void *)&a, sizeof(a));
}

static void show(const char *tag, int ret)
{
	int e = errno;

	if (ret == 0)
		printf("%-24s ok\n", tag);
	else
		printf("%-24s %s\n", tag, strerror(e));
}

/* 1. 特权端口：非 root 绑 80 */
static void m_priv(void)
{
	int fd = mk_tcp();

	show("bind 0.0.0.0:80", bind_to(fd, "0.0.0.0", 80));
	close(fd);
}

/* 2. 冲突的粒度是 (地址, 端口)，不是端口 */
static void m_conflict(void)
{
	int a = mk_tcp(), b = mk_tcp(), c = mk_tcp();

	show("bind 127.0.0.1:8080", bind_to(a, "127.0.0.1", 8080));
	show("listen", listen(a, 8));
	show("bind 0.0.0.0:8080", bind_to(b, "0.0.0.0", 8080));
	show("bind 127.0.0.2:8080", bind_to(c, "127.0.0.2", 8080));
	close(a);
	close(b);
	close(c);
}

/* 3. 三种复用组合：裸绑 / REUSEADDR / REUSEPORT */
static void try_pair(const char *name, int opt)
{
	int a = mk_tcp(), b = mk_tcp(), on = 1;

	if (opt)
		setsockopt(a, SOL_SOCKET, opt, &on, sizeof(on));
	if (opt)
		setsockopt(b, SOL_SOCKET, opt, &on, sizeof(on));

	printf("[%s]\n", name);
	show("  first bind", bind_to(a, "127.0.0.1", 8081));
	show("  first listen", listen(a, 8));
	show("  second bind", bind_to(b, "127.0.0.1", 8081));
	if (opt == SO_REUSEPORT)
		show("  second listen", listen(b, 8));
	close(a);
	close(b);
}

static void m_reuse(void)
{
	try_pair("no option", 0);
	try_pair("SO_REUSEADDR", SO_REUSEADDR);
	try_pair("SO_REUSEPORT", SO_REUSEPORT);
}

/* 4. REUSEPORT 的分发：两个进程各 accept 一半 */
static void m_reuseport(void)
{
	int port = 8082, pids[2];
	int i;

	for (i = 0; i < 2; i++) {
		pid_t p = fork();

		if (p == 0) {
			int fd = mk_tcp(), on = 1;

			setsockopt(fd, SOL_SOCKET, SO_REUSEPORT, &on, sizeof(on));
			if (bind_to(fd, "127.0.0.1", port) || listen(fd, 16)) {
				perror("child bind/listen");
				_exit(1);
			}
			printf("child %d listening on %d\n", getpid(), port);
			fflush(stdout);
			for (;;) {
				int c = accept(fd, NULL, NULL);

				if (c < 0)
					break;
				printf("accepted by %d\n", getpid());
				fflush(stdout);
				close(c);
			}
			_exit(0);
		}
		pids[i] = p;
	}
	sleep(1);

	for (i = 0; i < 6; i++) {
		struct sockaddr_in a;
		int s = mk_tcp();

		memset(&a, 0, sizeof(a));
		a.sin_family = AF_INET;
		a.sin_port = htons(port);
		inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
		if (connect(s, (void *)&a, sizeof(a)))
			perror("connect");
		usleep(50000);
		close(s);
	}
	sleep(1);
	for (i = 0; i < 2; i++)
		kill(pids[i], SIGTERM);
	for (i = 0; i < 2; i++)
		wait(NULL);
}

/* 5. 不 bind 时端口从哪来 */
static void m_ephemeral(void)
{
	int srv = mk_tcp(), on = 1, i;

	setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
	if (bind_to(srv, "127.0.0.1", 8083) || listen(srv, 8)) {
		perror("server");
		return;
	}
	for (i = 0; i < 3; i++) {
		struct sockaddr_in a, local;
		socklen_t ll = sizeof(local);
		int s = mk_tcp(), c;

		memset(&a, 0, sizeof(a));
		a.sin_family = AF_INET;
		a.sin_port = htons(8083);
		inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
		if (connect(s, (void *)&a, sizeof(a)))
			perror("connect");
		if (getsockname(s, (void *)&local, &ll))
			perror("getsockname");
		else
			printf("client local port = %u\n", ntohs(local.sin_port));
		c = accept(srv, NULL, NULL);
		if (c >= 0)
			close(c);
		close(s);
	}
	close(srv);
}

/* 6. 临时端口耗尽：同时占用 N 条连接 */
static void m_exhaust(int n)
{
	int srv = mk_tcp(), on = 1, i, ok = 0;
	int *fds = calloc(n, sizeof(int));

	setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
	if (bind_to(srv, "127.0.0.1", 8084) || listen(srv, 128)) {
		perror("server");
		free(fds);
		return;
	}
	for (i = 0; i < n; i++) {
		struct sockaddr_in a;
		int s = mk_tcp();

		memset(&a, 0, sizeof(a));
		a.sin_family = AF_INET;
		a.sin_port = htons(8084);
		inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
		if (connect(s, (void *)&a, sizeof(a))) {
			printf("connect #%d failed: %s\n", i + 1, strerror(errno));
			close(s);
			break;
		}
		fds[ok++] = s;
	}
	printf("established = %d\n", ok);
	for (i = 0; i < ok; i++)
		close(fds[i]);
	free(fds);
	close(srv);
}

int main(int argc, char **argv)
{
	if (argc < 2) {
		fprintf(stderr, "usage: %s priv|conflict|reuse|reuseport|ephemeral|exhaust [n]\n",
			argv[0]);
		return 1;
	}
	if (!strcmp(argv[1], "priv"))
		m_priv();
	else if (!strcmp(argv[1], "conflict"))
		m_conflict();
	else if (!strcmp(argv[1], "reuse"))
		m_reuse();
	else if (!strcmp(argv[1], "reuseport"))
		m_reuseport();
	else if (!strcmp(argv[1], "ephemeral"))
		m_ephemeral();
	else if (!strcmp(argv[1], "exhaust"))
		m_exhaust(argc > 2 ? atoi(argv[2]) : 20);
	else {
		fprintf(stderr, "unknown mode\n");
		return 1;
	}
	return 0;
}
