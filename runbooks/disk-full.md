# Disk full

## Symptoms
- `No space left on device` / `ENOSPC`
- Database refusing writes, log shipping stopped

## Likely causes
- Log files not rotated
- Temp files or old artifacts accumulating
- Volume too small for data growth

## Remediation
1. Find large directories with `du -xh / | sort -h | tail`.
2. Rotate and compress logs, and configure logrotate.
3. Delete old temp files and artifacts.
4. Expand the persistent volume.
