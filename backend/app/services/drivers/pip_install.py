"""Shell fragments for installing Python packages inside an app container."""

# glibc reads /etc/gai.conf. A higher precedence for IPv4-mapped addresses
# makes getaddrinfo return IPv4 first. Clusters that blackhole IPv6 otherwise
# make pip wait out its timeout on pypi.org and report that no versions exist.
PREFER_IPV4 = (
    "(grep -q 'precedence ::ffff:0:0/96' /etc/gai.conf 2>/dev/null "
    "|| echo 'precedence ::ffff:0:0/96  100' >> /etc/gai.conf || true)"
)

# Official PyPI is not reachable from every cluster. The mirror hosts the same files.
MIRROR = "https://mirrors.aliyun.com/pypi/simple/"
PRIMARY = "pip install --no-cache-dir --timeout 20 --retries 1"
FALLBACK = f"pip install --no-cache-dir --timeout 60 --retries 3 --index-url {MIRROR}"


def pip_install(args: str, tolerate_failure: bool = False) -> str:
    """Prefer IPv4, try PyPI, then the mirror when PyPI does not answer."""
    command = f"({PREFER_IPV4} && {PRIMARY} {args} || {FALLBACK} {args})"
    if tolerate_failure:
        return f"({command} || true)"
    return command
