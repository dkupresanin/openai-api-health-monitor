# Runbook: OpenAI API failures

What to check, in order, for each error category the monitor reports. Every failed check in the report carries an `x-request-id`; include it whenever you escalate to OpenAI support, because it lets them find the exact request in their logs.

## Authentication (`auth_error`, HTTP 401)

Not retried: the same key will fail again.

1. Confirm `OPENAI_API_KEY` is set in the environment the service actually runs in (container, CI job, service account), not just your shell.
2. Check for whitespace, a truncated key or a key copied from the wrong project.
3. In the OpenAI dashboard, confirm the key still exists and has not been revoked or rotated.
4. If the key belongs to a project, confirm the request goes to that project (organisation and project headers).

## Permissions (`permission_denied`, HTTP 403)

The key works but is not allowed to do this.

1. Check the key's project has access to the model being called.
2. Check for region or country restrictions on the account.
3. Check key permission settings (restricted keys can be limited to certain endpoints).

## Not found (`not_found`, HTTP 404)

1. Check the model name for typos and whether it has been deprecated or retired.
2. Check the endpoint path and API version.
3. Fine-tuned models: confirm the model belongs to the same organisation as the key.

## Bad request (`bad_request`, HTTP 400, or other `client_error`)

1. Read the error message in the response body: it usually names the bad parameter.
2. Check parameter names and limits for the model (for example, token limits).
3. Reproduce with the smallest possible request, then add parameters back one at a time.

## Rate limits (`rate_limited`, HTTP 429)

Retried with backoff. The monitor respects the `Retry-After` header when present.

1. Check the `x-ratelimit-remaining-*` headers in the log to see whether requests or tokens ran out.
2. Distinguish a short burst limit (clears in seconds) from exhausted quota or billing limits (does not clear on its own). Check usage and limits in the dashboard.
3. Look for a traffic spike in the client: a new deployment, a retry storm or a batch job.
4. Mitigate: client-side queueing, exponential backoff with jitter, lower concurrency, or a limit increase request.

## Server errors (`server_error`, HTTP 5xx)

Retried with backoff.

1. Check the OpenAI status page for an ongoing incident.
2. Compare across models and endpoints: is it one model or everything?
3. Collect request IDs, timestamps and the error rate, then escalate to OpenAI support if it is not on the status page.
4. Keep customers updated at a fixed interval, even when there is no news yet.

## Timeouts (`timeout`, HTTP 408 or no response)

Retried with backoff.

1. Check whether latency was rising before the timeouts (latency chart in the report).
2. Long generations can legitimately exceed short timeouts: compare the timeout setting with the expected response size, and consider streaming.
3. Check client-side network: proxy, NAT gateway or connection-pool exhaustion.

## Network (`network_error`, no response)

The request never reached the API.

1. DNS: can the host resolve `api.openai.com`?
2. Proxy and firewall rules: is outbound HTTPS to the API allowed?
3. TLS: corporate proxies that inspect TLS need their CA certificate trusted by the client.
4. Test from the same host with `curl -I https://api.openai.com/v1/models`.

## After an incident

Write a short postmortem: timeline, customer impact, root cause, what detected it, and corrective actions with owners. The monitor's `results.jsonl` gives an exact timeline.
