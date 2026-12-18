# Upstream dependency timeouts

## Symptoms
- "timeout calling" / `ReadTimeout` / `504 Gateway Timeout` errors to a downstream service
- Circuit breaker opening
- Retry storms: request volume to the upstream multiplies

## Likely causes
- The upstream service is degraded or deploying
- Network policy or DNS change
- Timeouts set longer than the caller's own deadline, causing cascading failures

## Remediation
1. Check the upstream service's status page and dashboards.
2. Make sure retries use exponential backoff with jitter and a retry budget.
3. Enable or tighten the circuit breaker so failures are fast.
4. Serve cached or degraded responses where the product allows it.
