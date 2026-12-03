"""Shell fragments for installing Python packages inside an app container."""

# glibc reads /etc/gai.conf. A higher precedence for IPv4-mapped addresses
# makes getaddrinfo return IPv4 first. Clusters that blackhole IPv6 otherwise
# make pip wait out its timeout on pypi.org and report that no versions exist.
PREFER_IPV4 = (
    "(grep -q 'precedence ::ffff:0:0/96' /etc/gai.conf 2>/dev/null "
    "|| echo 'precedence ::ffff:0:0/96  100' >> /etc/gai.conf || true)"
)

# Official PyPI is not reachable from every cluster. The mirror hosts the same files.
# Try the mirror first. A TLS failure to pypi.org otherwise burns every retry
# before the app process is allowed to start.
MIRROR = "https://mirrors.aliyun.com/pypi/simple/"
MIRROR_INSTALL = f"pip install --no-cache-dir --timeout 60 --retries 3 --index-url {MIRROR}"
PYPI_INSTALL = "pip install --no-cache-dir --timeout 20 --retries 1"


def pip_install(args: str, tolerate_failure: bool = False) -> str:
    """Prefer IPv4, install from the mirror, and use PyPI only if the mirror does not answer."""
    command = f"({PREFER_IPV4} && {MIRROR_INSTALL} {args} || {PYPI_INSTALL} {args})"
    if tolerate_failure:
        return f"({command} || true)"
    return command
