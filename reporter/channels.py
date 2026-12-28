"""Channel definitions: canonical metrics, column synonyms, funnels, benchmarks."""

# Fixed categorical order (validated default palette, light mode). Color follows the channel.
CHANNELS = {
    "email": {
        "label": "Email",
        "color": "#257de0",
        "funnel": ["sent", "delivered", "opens", "clicks", "conversions"],
        "headline": ["sent", "delivered", "opens", "clicks", "conversions", "unsubscribes", "bounces", "revenue"],
        "benchmarks": {"open_rate": 0.21, "ctr": 0.026, "ctor": 0.10, "bounce_rate": 0.02, "unsub_rate": 0.003},
        "hint": "Mailchimp, Brevo, HubSpot, Zoho Campaigns, Klaviyo… campaign or daily exports",
    },
    "whatsapp": {
        "label": "WhatsApp",
        "color": "#f47230",
        "funnel": ["attempted", "sent", "delivered", "reads", "clicks", "replies", "conversions"],
        "headline": ["attempted", "sent", "delivered", "reads", "replies", "clicks", "conversions", "failed", "spend"],
        "benchmarks": {"delivery_rate": 0.95, "read_rate": 0.70, "reply_rate": 0.10},
        "hint": "WATI, Interakt, AiSensy, Gupshup, Meta Business broadcast reports",
    },
    "linkedin": {
        "label": "LinkedIn",
        "color": "#6a4ce2",
        "funnel": ["impressions", "clicks", "leads", "conversions"],
        "headline": ["impressions", "reach", "clicks", "engagements", "leads", "conversions", "spend", "followers"],
        "benchmarks": {"ctr": 0.0044, "engagement_rate": 0.02, "cpc": 6.0, "lead_form_rate": 0.10},
        "hint": "Campaign Manager exports, page analytics + screenshots of creatives and ad sets",
    },
    "ga4": {
        "label": "Google Analytics 4",
        "color": "#00b894",
        "funnel": ["users", "sessions", "engaged_sessions", "conversions"],
        "headline": ["users", "new_users", "sessions", "engaged_sessions", "pageviews", "conversions", "revenue", "avg_engagement_time"],
        "benchmarks": {"engagement_rate": 0.55, "conversion_rate": 0.02},
        "hint": "Explore / report exports (CSV with # header lines is fine)",
    },
    "gsc": {
        "label": "Google Search Console",
        "color": "#f2a600",
        "funnel": ["impressions", "clicks"],
        "headline": ["impressions", "clicks", "position"],
        "benchmarks": {"ctr": 0.03, "position": 10.0},
        "hint": "Performance export: Queries, Pages, Dates, Countries, Devices (CSV/XLSX/ZIP)",
    },
    "bing": {
        "label": "Bing Webmaster",
        "color": "#ee7fac",
        "funnel": ["impressions", "clicks"],
        "headline": ["impressions", "clicks", "position"],
        "benchmarks": {"ctr": 0.03, "position": 10.0},
        "hint": "Search Performance / Keywords / Pages exports",
    },
    "blog": {
        "label": "Blog / Content",
        "color": "#ec4647",
        "funnel": [],
        "headline": ["posts", "seo_score", "word_count", "pageviews", "users", "clicks", "impressions"],
        "benchmarks": {"seo_score": 70.0},
        "hint": "Blog / content exports: posts, SEO scores, word counts, page traffic",
    },
    "other": {
        "label": "Other Reports",
        "color": "#008a17",
        "funnel": ["impressions", "clicks", "leads", "conversions"],
        "headline": ["impressions", "reach", "clicks", "leads", "conversions", "spend", "revenue"],
        "benchmarks": {"ctr": 0.01},
        "hint": "Meta Ads, Google Ads, YouTube, CRM, anything else",
    },
}

CHANNEL_ORDER = list(CHANNELS.keys())

# canonical metric -> list of normalized synonyms (lowercase, alnum + spaces)
METRIC_SYNONYMS = {
    "attempted": ["attempted", "attempts", "total attempted", "messages attempted", "attempted count"],
    "sent": ["sent", "emails sent", "total sent", "recipients", "messages sent", "sends", "audience size", "total recipients", "send count"],
    "delivered": ["delivered", "emails delivered", "successful deliveries", "messages delivered", "delivery count", "delivered count", "total delivered"],
    "opens": ["opens", "unique opens", "opened", "total opens", "open count", "unique open", "unique opened"],
    "reads": ["read", "reads", "read count", "messages read", "seen", "total read"],
    "replies": ["replies", "replied", "responses", "responded", "reply count", "total replies"],
    "clicks": ["clicks", "unique clicks", "clicked", "total clicks", "link clicks", "url clicks", "click count", "button clicks", "clicks all", "outbound clicks", "landing page clicks"],
    "bounces": ["bounces", "bounced", "hard bounces", "total bounces", "bounce count", "soft bounces"],
    "unsubscribes": ["unsubscribes", "unsubscribed", "opt outs", "optouts", "opt out", "unsubscribe count", "blocked"],
    "failed": ["failed", "failures", "undelivered", "failed count", "not delivered"],
    "impressions": ["impressions", "impr", "impr.", "total impressions", "impression"],
    "reach": ["reach", "unique impressions", "members reached", "unique reach"],
    "engagements": ["engagements", "total engagements", "engagement", "interactions", "social actions"],
    "reactions": ["reactions", "likes"],
    "comments": ["comments"],
    "shares": ["shares", "reposts"],
    "followers": ["followers", "follows", "new followers", "follower gain", "followers gained"],
    "leads": ["leads", "lead", "lead form submissions", "leads generated", "form submissions", "lead gen form completions", "lead form completions", "mqls", "mql"],
    "conversions": ["conversions", "conversion", "key events", "keyevents", "goal completions", "total conversions", "purchases", "transactions", "orders", "signups", "sign ups", "registrations", "demos booked", "converted"],
    "spend": ["spend", "amount spent", "cost", "total spent", "spent", "amount spent inr", "amount spent usd", "total spent inr", "total spent usd", "budget spent", "cost inr", "cost usd", "charges"],
    "revenue": ["revenue", "total revenue", "purchase revenue", "sales", "conversion value", "value", "order revenue"],
    "users": ["users", "total users", "active users", "visitors", "unique visitors"],
    "new_users": ["new users", "first time users"],
    "sessions": ["sessions", "visits", "total sessions"],
    "engaged_sessions": ["engaged sessions"],
    "pageviews": ["views", "page views", "pageviews", "screen page views", "views per session"],
    "avg_engagement_time": ["average engagement time", "avg engagement time", "average engagement time per session", "avg session duration", "average session duration",
                            "avg engagement user", "avg engagement time active user", "average engagement time per active user", "avg engagement per user", "average engagement time per user"],
    "events": ["event count", "events", "total events"],
    "posts": ["posts", "blogs", "articles", "total blogs published", "blogs published", "posts published", "number of posts", "total posts"],
    "seo_score": ["seo score", "seo", "rank math score", "yoast score", "avg seo score", "average seo score"],
    "word_count": ["word count", "words", "avg word count", "average word count"],
    "bounce_rate": ["bounce rate"],
    "engagement_rate": ["engagement rate"],
    "ctr": ["ctr", "click through rate", "clickthrough rate", "click rate", "average ctr", "avg ctr", "click through rate ctr"],
    "open_rate": ["open rate", "unique open rate", "opens rate"],
    "position": ["position", "average position", "avg position", "avg. position", "avg pos"],
    "cpc": ["cpc", "average cpc", "avg cpc", "cost per click"],
    "cpm": ["cpm", "average cpm", "cost per 1000 impressions"],
    "cpl": ["cpl", "cost per lead", "cost lead", "cost per result", "cost result", "cost per lead inr"],
}

# Rates that should be averaged / recomputed, never summed
RATE_METRICS = {"bounce_rate", "engagement_rate", "ctr", "open_rate", "position", "cpc", "cpm", "cpl", "avg_engagement_time",
                "seo_score", "word_count"}

# synonyms that are too generic to match inside a longer header (exact match only)
EXACT_ONLY = {"value", "sales", "cost", "seen", "read", "reads", "views", "events", "posts", "words", "seo", "blogs", "articles",
              "converted", "orders", "spent", "follows", "likes", "visits", "sends", "lead", "conversion", "engagement", "impression"}

# Google Analytics events that are collected automatically and are not business conversions
AUTO_EVENTS = {"first_visit", "session_start", "page_view", "user_engagement", "scroll"}

# sheet / file name keywords → channel (used to route multi-channel workbooks)
CHANNEL_KEYWORDS = [
    ("whatsapp", r"whats\s*app|\bwati\b|interakt|aisensy|gupshup|\bwa\b"),
    ("email", r"e-?mail|mailchimp|newsletter|brevo|sendinblue|klaviyo|campaign monitor"),
    ("linkedin", r"linked\s*in"),
    ("gsc", r"search\s*console|\bgsc\b"),
    ("bing", r"\bbing\b"),
    ("ga4", r"\bga4\b|google\s*analytics|website|web\s*analytics"),
    ("blog", r"\bblog|content\b|articles?\b"),
]
CROSS_CHANNEL_RE = r"^(whats\s*app|e-?mail|linked\s*in|blog|website|seo|google analytics|ga4|search console|bing|meta|facebook|instagram|youtube|google ads|sms)\b"

DATE_SYNONYMS = ["date", "day", "send date", "sent date", "sent at", "date sent", "send time", "sent time", "sent on", "publish date",
                 "published", "published date", "publish time", "week", "month",
                 "date range", "time", "period", "start date", "reporting date", "created at", "scheduled at", "broadcast date"]

DIMENSION_SYNONYMS = {
    "campaign": ["campaign", "campaign name", "campaign title", "broadcast", "broadcast name", "email name", "subject",
                 "subject line", "message", "campaign group", "update"],
    "ad": ["ad", "ad name", "ads", "creative", "creative name", "creative ad name", "ad creative", "creative ad", "ad title"],
    "ad_set": ["ad set", "ad set name", "adset", "ad group", "ad group name"],
    "template": ["template", "template name", "message template"],
    "topic": ["topic", "theme", "content pillar"],
    "post": ["post", "post title", "title", "blog title", "article", "article title", "blog post"],
    "category": ["category", "categories", "blog category"],
    "event": ["event name", "event", "event type"],
    "period": ["period"],
    "query": ["query", "top queries", "queries", "keyword", "keywords", "search term", "search query"],
    "page": ["page", "top pages", "pages", "landing page", "page path", "page path and screen class", "url", "page title",
             "page title and screen class", "landing page plus query string"],
    "source": ["source", "session source", "source medium", "session source medium", "first user source",
               "session default channel group", "default channel group", "channel", "medium", "session medium",
               "session primary channel", "session primary channel group", "primary channel group", "channel group",
               "first user primary channel group", "first user default channel group"],
    "country": ["country", "countries", "region", "city", "location"],
    "device": ["device", "devices", "device category", "platform"],
    "audience": ["audience", "segment", "list", "list name", "job function", "seniority", "industry", "company size", "job title"],
}

METRIC_LABELS = {
    "sent": "Sent", "delivered": "Delivered", "opens": "Opens", "reads": "Reads", "replies": "Replies",
    "clicks": "Clicks", "bounces": "Bounces", "unsubscribes": "Unsubscribes", "failed": "Failed",
    "impressions": "Impressions", "reach": "Reach", "engagements": "Engagements", "reactions": "Reactions",
    "comments": "Comments", "shares": "Shares", "followers": "Followers", "leads": "Leads",
    "conversions": "Conversions", "spend": "Spend", "revenue": "Revenue", "users": "Users",
    "new_users": "New users", "sessions": "Sessions", "engaged_sessions": "Engaged sessions",
    "pageviews": "Page views", "avg_engagement_time": "Avg engagement time (s)", "bounce_rate": "Bounce rate",
    "engagement_rate": "Engagement rate", "ctr": "CTR", "open_rate": "Open rate", "position": "Avg position",
    "cpc": "CPC", "cpm": "CPM", "cpl": "CPL", "attempted": "Attempted", "events": "Events", "posts": "Posts",
    "seo_score": "Avg SEO score", "word_count": "Avg word count",
    # derived
    "delivery_rate": "Delivery rate", "read_rate": "Read rate", "reply_rate": "Reply rate", "ctor": "Click-to-open",
    "conversion_rate": "Conversion rate", "unsub_rate": "Unsubscribe rate", "lead_form_rate": "Lead rate (of clicks)",
    "roas": "ROAS", "cost_per_conversion": "Cost / conversion",
}

PERCENT_METRICS = {"bounce_rate", "engagement_rate", "ctr", "open_rate", "delivery_rate", "read_rate", "reply_rate",
                   "ctor", "conversion_rate", "unsub_rate", "lead_form_rate"}
MONEY_METRICS = {"spend", "revenue", "cpc", "cpm", "cpl", "cost_per_conversion"}
LOWER_IS_BETTER = {"bounce_rate", "unsub_rate", "position", "cpc", "cpm", "cpl", "cost_per_conversion", "bounces", "unsubscribes", "failed"}
