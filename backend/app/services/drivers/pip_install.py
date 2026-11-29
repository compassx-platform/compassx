"""Shell fragments for installing Python packages inside an app container."""

# glibc reads /etc/gai.conf. A higher precedence for IPv4-mapped addresses
# makes getaddrinfo return IPv4 first. Clusters that blackhole IPv6 otherwise
# make pip wait out its timeout on pypi.org and report that no versions exist.
PREFER_IPV4 = (
    "(grep -q 'precedence ::ffff:0:0/96' /etc/gai.conf 2>/dev/null "
    "|| echo 'precedence ::ffff:0:0/96  100' >> /etc/gai.conf || true)"
)

PIP = "pip install --no-cache-dir --timeout 60 --retries 5"


def pip_install(args: str, tolerate_failure: bool = False) -> str:
    """Return a shell command that prefers IPv4, then installs packages."""
    command = f"{PREFER_IPV4} && {PIP} {args}"
    if tolerate_failure:
        return f"({command} || true)"
    return command
