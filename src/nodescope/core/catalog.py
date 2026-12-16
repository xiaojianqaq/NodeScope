"""Public identifiers shared by UI, CLI and component adapters."""

ENGINE = "UnlockTests v0.0.60"
MODULES = {
    "securityCheck": "securityCheck · IP 风控及 DNS 黑名单",
    "portchecker": "邮件服务连通性",
    "speedtest": "就近上传和下载测速（耗流量）",
    "basics": "系统及 IP 基础信息",
    "backtrace": "三网线路 · 本机出发",
    "nt3": "三网逐跳 · 本机出发",
}
GROUPS = {
    0: "跨国平台",
    10: "台湾",
    11: "香港",
    12: "日本",
    13: "韩国",
    14: "北美",
    15: "南美",
    16: "欧洲",
    17: "非洲",
    18: "大洋洲",
    19: "体育",
    20: "全部平台",
    21: "AI",
    22: "东南亚",
}
GLOBE = (
    "Apple BilibiliAnime Bing Claude Copilot Coze DeepSeek DisneyPlus Dola Gemini GoogleSearch "
    "GooglePlayStore Grok IQiYi Instagram Kimi KOCOWA MathsSpot MetaAI MistralAI Netflix NetflixCDN "
    "OneTrust OpenAI ParamountPlus PerplexityAI Poe PrimeVideo Reddit SonyLiv Sora Spotify Steam "
    "TVBAnywhere TikTok ViuCom WeTV WikipediaEditable X Youtube YoutubeCDN"
).split()
DEFAULT = list(GLOBE)
LABEL = {
    "BilibiliAnime": "Bilibili Anime",
    "Bing": "BingSearch",
    "DisneyPlus": "Disney+",
    "Copilot": "Microsoft Copilot",
    "Dola": "Dola AI",
    "MistralAI": "Mistral AI",
    "PerplexityAI": "Perplexity AI",
    "GooglePlayStore": "Google Play Store",
    "Instagram": "Instagram Licensed Audio",
    "OpenAI": "ChatGPT",
    "NetflixCDN": "Netflix CDN",
    "ParamountPlus": "ParamountPlus",
    "PrimeVideo": "Amazon Prime Video",
    "Spotify": "Spotify Registration",
    "Steam": "Steam Store",
    "TVBAnywhere": "TVBAnywhere+",
    "ViuCom": "Viu.com",
    "WikipediaEditable": "Wikipedia Editability",
    "X": "X (formerly Twitter)",
    "Youtube": "YouTube Region",
    "YoutubeCDN": "YouTube CDN",
}
