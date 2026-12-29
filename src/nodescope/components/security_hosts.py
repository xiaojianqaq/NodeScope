"""Destinations used by the pinned oneclickvirt securityCheck build."""

IDENTITY = ("ipinfo.io", "geoip.maxmind.com", "speed.cloudflare.com", "api.ip.sb")
DATABASES = (
    "scamalytics.com",
    "www.virustotal.com",
    "api.abuseipdb.com",
    "api.ip2location.io",
    "ip-api.com",
    "ipwhois.io",
    "api.ipregistry.co",
    "api.ipdata.co",
    "db-ip.com",
    "api.ipapi.is",
    "ipapi.com",
    "api-bdc.net",
    "www.ipqualityscore.com",
    "ipinfo.dkly.net",
    "check.getipintel.net",
    "ipfighter.com",
    "iplist.fraudlogix.com",
    "botvshuman.spiritlhl.net",
)
# The same table is used at image build time and by the host. The guest has
# no DNS server. There is deliberately no translation for counters or DNSBLs.
HOSTS = (*IDENTITY, *DATABASES, "bgp.tools", "bgp.he.net", "api.hackertarget.com")
