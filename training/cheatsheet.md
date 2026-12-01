# Lab cheat sheet: the simple commands

Replace `NS` with the namespace (`atlas-ai`, `meridian-intelligence`, `vector-research`) and `POD`, `NODE`, `DEPLOY` with names you saw.

## Lab
| Command | What it does |
|---|---|
| `./lab next --guided` | New ticket, walked through with Claude |
| `./lab redo` | Same ticket again, solo |
| `./lab next` | New ticket, solo |
| `./lab ticket` | Show the ticket again |
| `./lab hint` | Next hint |
| `./lab verify` | Is it fixed? |
| `./lab submit` | Close the ticket |
| `./lab score` | Your progress |

## 1. Look: what's broken?
```
kubectl get pods -n NS -o wide
kubectl get deploy -n NS
kubectl get nodes
kubectl get events -n NS --sort-by=.lastTimestamp
```

## 2. Why: read the Events at the bottom
```
kubectl describe pod POD -n NS
kubectl describe deploy DEPLOY -n NS
```

## 3. App: did it crash?
```
kubectl logs POD -n NS
kubectl logs POD -n NS --previous
```

## 4. Nodes and GPUs
```
kubectl get nodes -L nvidia.com/gpu.product
kubectl describe node NODE
```

## 5. Network and storage
```
kubectl get svc,endpoints -n NS
kubectl get networkpolicy -n NS
kubectl get pvc -n NS
```

## 6. Permissions and limits
```
kubectl get resourcequota -n NS
kubectl describe resourcequota -n NS
kubectl auth can-i get configmaps -n NS --as=system:serviceaccount:NS:SA-NAME
```

## 7. Common fixes
```
kubectl edit deploy DEPLOY -n NS
kubectl edit configmap NAME -n NS
kubectl scale deploy DEPLOY -n NS --replicas=N
kubectl rollout restart deploy DEPLOY -n NS
kubectl cordon NODE
kubectl uncordon NODE
kubectl drain NODE --ignore-daemonsets --delete-emptydir-data
```

## 8. Real Linux node (SSM)
```
kubectl get node NODE -o wide
aws ssm start-session --profile platform-admin --target i-XXXX
sudo systemctl status kubelet
sudo journalctl -u kubelet -n 50
top    free -h    df -h
```

## Readability
- `get ... -o wide` shows more columns.
- `describe ... | less`: type `/Events` to jump there, `q` to quit.
- `k9s` gives a live dashboard (`brew install k9s`).
