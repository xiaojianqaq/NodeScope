from nodescope.core.models import Node

EXAMPLE = {
    "schema_version": "goecs.unlocktests/v1",
    "results": [
        {
            "name": "ChatGPT",
            "status": "Yes",
            "region": "tw",
            "info": "Web entry",
            "ip_version": "ipv4",
        },
        {"name": "Netflix", "status": "No", "ip_version": "ipv4"},
        {
            "name": "Netflix CDN",
            "status": "No",
            "region": "US",
            "info": "Main Service Unavailable",
            "ip_version": "ipv4",
        },
        {"name": "Gemini", "status": "Timeout", "error": "timeout", "ip_version": "ipv4"},
    ],
    "provider_metadata": [{"name": "unselected"}],
}


# More than one full batch, with a partial final batch for every worker count 2–8.
SYNTHETIC_COUNT = 67


def node(i=1):
    return Node(
        i,
        "=test </script><script>",
        "当前订阅",
        "VLESS",
        {"password": "xxxx-credential", "name": str(i)},
    )
