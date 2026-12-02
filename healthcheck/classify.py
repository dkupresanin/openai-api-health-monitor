"""Turn a raw HTTP outcome into a support-friendly category.

Every failed check is given a category, whether it is worth retrying,
and a one-line hint pointing to the matching section of RUNBOOK.md.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Classification:
    category: str      # short machine-friendly name, e.g. "rate_limited"
    retryable: bool    # is it worth trying the same request again?
    hint: str          # first thing a support engineer should check


OK = Classification("ok", False, "Healthy response.")

# Status code -> classification. Anything not listed falls back below.
_BY_STATUS = {
    400: Classification("bad_request", False,
                        "Request is malformed or the model name is wrong. See RUNBOOK: Bad request."),
    401: Classification("auth_error", False,
                        "API key is missing, revoked or mistyped. See RUNBOOK: Authentication."),
    403: Classification("permission_denied", False,
                        "Key is valid but lacks access (project, region or model). See RUNBOOK: Permissions."),
    404: Classification("not_found", False,
                        "Endpoint or model does not exist for this account. See RUNBOOK: Not found."),
    408: Classification("timeout", True,
                        "Server-side request timeout. See RUNBOOK: Timeouts."),
    429: Classification("rate_limited", True,
                        "Rate limit or quota reached; back off and check usage limits. See RUNBOOK: Rate limits."),
}


def classify(status: int | None, error: str | None = None) -> Classification:
    """Classify one check result.

    status -- HTTP status code, or None if no response arrived at all
    error  -- low-level error name when status is None (e.g. "timeout", "dns")
    """
    if status is None:
        if error == "timeout":
            return Classification("timeout", True,
                                  "No response within the timeout. See RUNBOOK: Timeouts.")
        return Classification("network_error", True,
                              "Could not reach the API (DNS, proxy, TLS or firewall). See RUNBOOK: Network.")

    if 200 <= status < 300:
        return OK
    if status in _BY_STATUS:
        return _BY_STATUS[status]
    if status >= 500:
        return Classification("server_error", True,
                              "Error on the provider side; check the status page. See RUNBOOK: Server errors.")
    return Classification("client_error", False,
                          f"Unexpected HTTP {status}. See RUNBOOK: Bad request.")
