# Linux admin drill box: a real Ubuntu with systemd, so systemctl/journalctl/sudo/ip all behave
# like on a server. Runs locally in Docker Desktop. Nothing here touches your Mac or the cluster.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      systemd systemd-sysv dbus sudo vim nano less man-db \
      iproute2 iputils-ping dnsutils curl ca-certificates netcat-openbsd \
      procps psmisc lsof e2fsprogs util-linux gawk sed grep coreutils findutils \
      kmod python3 jq slurm-wlm munge \
    && apt-get clean && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/systemd/system/*.wants/* /lib/systemd/system/multi-user.target.wants/getty* \
    && systemctl mask systemd-logind.service getty.target console-getty.service
RUN echo 'export EDITOR=nano VISUAL=nano SUDO_EDITOR=nano' > /etc/profile.d/editor.sh \
    && echo 'PS1="\[\e[1;32m\]\u@linux-lab\[\e[0m\]:\[\e[1;34m\]\w\[\e[0m\]\$ "' >> /etc/bash.bashrc
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
