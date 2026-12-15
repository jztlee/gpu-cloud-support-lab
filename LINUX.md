# Linux troubleshooting cheat sheet

One line per command: what it shows, and when a support engineer reaches for it.
Run these on the node. In the workshop that's `docker exec -it workshop-control-plane bash`.
For a deeper walk through the memory commands, see [training/memory-cheatsheet.md](training/memory-cheatsheet.md).

## Memory

| Command | What it shows | When I reach for it |
|---|---|---|
| `free -h` | Total, used and **available** RAM and swap | First check when a pod is OOMKilled or a node feels slow: is the node short, or just one container? |
| `cat /proc/meminfo` | The kernel's raw memory counters that `free` reads | When I need one exact number, like `MemAvailable` or `Committed_AS` |
| `top` / `htop` | Live processes sorted by CPU or memory (`top -o %MEM`). `htop` is friendlier but often not installed (it is not on kind nodes) | To find which process is eating memory or CPU right now |
| `vmstat 1 5` | Five one-second samples of memory, swap (`si`/`so`) and CPU wait (`wa`) | To see if the node is swapping or stuck on I/O, not just a single snapshot |

## Disk

| Command | What it shows | When I reach for it |
|---|---|---|
| `df -h` | Used and free space per filesystem | Pods evicted, images won't pull, "no space left on device": check `/` and `/var` first |
| `du -sh /var/log/* \| sort -h` | Size of each item in a folder | After `df` shows a full disk, to find what filled it |

## Processes

| Command | What it shows | When I reach for it |
|---|---|---|
| `ps aux` | Every process with its user, CPU, memory and command | To check a process is running at all, or find its PID |
| `kill <PID>` / `kill -9 <PID>` | Sends SIGTERM (ask to stop) or SIGKILL (force stop) | To stop a hung process; try plain `kill` first. Exit code 137 = 128 + 9 = killed by SIGKILL |
| `systemctl status kubelet` | Whether a service is running, since when, and its last log lines | Node NotReady: first thing I check is whether kubelet and containerd are active |

## Logs

| Command | What it shows | When I reach for it |
|---|---|---|
| `journalctl --since "10 min ago"` | All system logs in a time window | When I know roughly when the problem started |
| `journalctl -u kubelet` | Logs of one service | Pods not starting, node NotReady, image or volume mount errors |
| `tail -f <file>` | New lines of a log file as they're written | Watching a log live while I reproduce the problem |
| `dmesg -T \| grep -i oom` | Kernel messages, including OOM kills and hardware errors | Container died with 137 and no app error; on GPU nodes also `grep -i xid` |

## Networking

| Command | What it shows | When I reach for it |
|---|---|---|
| `ss -tulpn` | Listening TCP/UDP ports and the process that owns each | "Connection refused": is anything listening on that port? |
| `ip a` | Network interfaces and their IP addresses | Checking the node has the IP and interface I expect |
| `curl -v http://<host>:<port>` | Makes a request and prints connect, TLS and HTTP details | Testing a service end to end from where the customer's traffic starts |
| `dig <name>` | DNS answer for a name, and which server answered | "Could not resolve host": is DNS the problem? Not installed on kind nodes or most pods; use `nslookup` or `getent hosts <name>` there |

## Permissions

| Command | What it shows | When I reach for it |
|---|---|---|
| `ls -l` | Owner, group and read/write/execute bits for each file | "Permission denied": who owns the file and who may read it? |
| `chmod 640 <file>` | Changes the permission bits | Giving a user or group the access they need, and no more |
| `chown user:group <file>` | Changes the owner and group | A file was created by root and the app user can't read it (common with mounted volumes) |
