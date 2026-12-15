# Memory cheat sheet: is the box out of RAM?

Run these on a Linux worker shell (SSM session or `kubectl debug node/NODE`). The last one runs from your laptop.

| Command | What it does |
|---|---|
| `free -h` | Memory summary in human units |
| `grep -E 'MemTotal\|MemAvailable' /proc/meminfo` | Raw kernel numbers, in kB |
| `top -o %MEM` | Live process list, biggest memory users first |
| `vmstat 1 5` | Five one-second samples, shows swapping |
| `kubectl top nodes` | Memory use per Kubernetes node |

## 1. `free -h`
```
free -h
```
| Column | Meaning |
|---|---|
| `total` | Installed RAM |
| `used` | In use by processes |
| `free` | Completely untouched (usually small, that's normal) |
| `buff/cache` | Disk cache the kernel can give back when needed |
| `available` | **The one that matters.** What new work can actually get without swapping |

Low `free` is fine. Low `available` is the problem.

## 2. `/proc/meminfo`
```
grep -E 'MemTotal|MemAvailable' /proc/meminfo
```
This is the kernel's own source; `free` just reads and formats it. Values are in kB.

## 3. `top -o %MEM`
```
top -o %MEM
```
Sorts live by memory. Watch `RES`, the real RAM a process holds. Press `q` to quit.

On macOS the flag is different: `top -o mem`.

## 4. `vmstat 1 5`
```
vmstat 1 5
```
Prints 5 samples, one per second. Watch `si` (swap in) and `so` (swap out): anything steadily above 0 means the box is swapping and short on RAM.

## 5. `kubectl top nodes`
```
kubectl top nodes
```
Memory and CPU per node, from the cluster's view. Needs metrics-server installed; without it you get `Metrics API not available`.
