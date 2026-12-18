# Out of memory / OOMKilled pods

## Symptoms
- `OOMKilled` in `kubectl describe pod`, exit code 137
- `java.lang.OutOfMemoryError` or `MemoryError` in logs
- Pods restarting in a loop (CrashLoopBackOff)

## Likely causes
- Memory leak introduced by a recent deploy
- Memory limit too low for the workload
- Unbounded cache or loading a large payload into memory

## Remediation
1. Compare memory usage before and after the last deploy; roll back if the leak is new.
2. Raise the container memory limit as a stopgap.
3. Take a heap dump from a running pod and look for the largest retainers.
4. Put a size bound or TTL on in-process caches.
