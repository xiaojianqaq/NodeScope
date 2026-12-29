"""Public identifiers shared by UI, CLI and component adapters."""

ENGINE = "UnlockTests v0.0.60"
MODULES = {
    "securityCheck": "本机 IP 纯净度",
    "speedtest": "网速测试",
    "basics": "电脑和网络信息",
    "portchecker": "邮件服务连接",
    "backtrace": "运营商线路",
    "nt3": "沿途路由",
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
