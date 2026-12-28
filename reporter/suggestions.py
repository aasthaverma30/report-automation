"""Rule-based expert suggestions – used when Claude is not available (or fails)."""
from __future__ import annotations

from .analysis import fmt_value
from .channels import CHANNELS

PLAYBOOK = {
    ("email", "open_rate"): ("Lift email open rates with subject-line testing and list hygiene",
        ["A/B test 2 subject lines on every send (curiosity vs. benefit), 20% split, winner to the rest",
         "Suppress contacts with no opens in 90 days; run a re-permission campaign for them",
         "Check SPF/DKIM/DMARC and send from a named person, not noreply@",
         "Send at the hour your best campaign was sent"], "Medium", "Quick win"),
    ("email", "ctr"): ("Make every email drive one click",
        ["One primary CTA button above the fold, repeated once at the bottom",
         "Cut copy by 40%; lead with the outcome, not the feature",
         "Personalise the CTA by segment (industry / last page viewed)"], "Medium", "Quick win"),
    ("email", "bounce_rate"): ("Clean the email list before the next send",
        ["Run the list through an email verifier and remove invalid/role addresses",
         "Add double opt-in on forms", "Remove hard bounces automatically after one bounce"], "High", "Quick win"),
    ("whatsapp", "read_rate"): ("Raise WhatsApp read rates with sharper templates and timing",
        ["Rewrite the first line of each template as a personal hook with the recipient's name",
         "Send between 11am–1pm or 6–8pm local time", "Segment broadcasts – stop blasting the full list"], "High", "Quick win"),
    ("whatsapp", "reply_rate"): ("Turn WhatsApp broadcasts into conversations",
        ["Add quick-reply buttons (Yes / Tell me more / Not now)", "Ask a question in the message, not just an offer",
         "Route replies to a human or bot within 5 minutes"], "Medium", "Quick win"),
    ("whatsapp", "delivery_rate"): ("Fix WhatsApp delivery failures",
        ["Remove numbers without explicit opt-in", "Check template quality rating and phone number tier in Meta Business Manager",
         "Validate number formats (country code) before upload"], "High", "Quick win"),
    ("whatsapp", "failed"): ("Fix WhatsApp delivery failures",
        ["Remove numbers without explicit opt-in and numbers that failed twice in a row",
         "Check template quality rating and phone number messaging tier in Meta Business Manager",
         "Validate number formats (country code) before upload; send in smaller batches to new lists"], "High", "Quick win"),
    ("linkedin", "ctr"): ("Refresh LinkedIn creatives to lift CTR",
        ["Pause ads with CTR below 0.35% after 2,000 impressions", "Test a customer-proof creative (stat + logo) vs. product screenshot",
         "Put the core benefit in the first 150 characters of the intro text", "Rotate creatives every 3–4 weeks to beat fatigue"], "High", "Quick win"),
    ("linkedin", "cpc"): ("Bring LinkedIn CPC down with tighter targeting and bidding",
        ["Narrow audiences to 50K–300K members; exclude current customers and employees",
         "Switch to manual/cost-cap bidding at 80% of the suggested bid", "Shift budget to the best-CTR ad set"], "Medium", "Medium"),
    ("linkedin", "lead_form_rate"): ("Convert more LinkedIn clicks into leads",
        ["Use Lead Gen Forms with 3–4 pre-filled fields", "Offer a concrete asset (checklist, benchmark report, demo slot)",
         "Retarget video viewers (50%+) with a lead-form ad"], "High", "Medium"),
    ("ga4", "engagement_rate"): ("Fix landing-page engagement",
        ["Find the 5 highest-traffic pages with the lowest engagement rate and rewrite their first screen",
         "Check mobile page speed (LCP < 2.5s)", "Match ad/email message to the landing-page headline"], "High", "Medium"),
    ("ga4", "conversion_rate"): ("Lift website conversion rate",
        ["Add a clear primary CTA and trust proof (logos, numbers) above the fold on top pages",
         "Shorten forms to the minimum fields", "Mark micro-conversions as key events so you can optimise towards them"], "High", "Medium"),
    ("gsc", "ctr"): ("Rewrite titles and meta descriptions for low-CTR queries",
        ["Rewrite titles for the top 10 high-impression / low-CTR pages with the query in the first 50 characters",
         "Add numbers, year and a benefit to meta descriptions", "Add FAQ/HowTo schema where relevant"], "High", "Quick win"),
    ("gsc", "position"): ("Push striking-distance keywords onto page one",
        ["Expand the content of pages ranking 4–20 to fully answer the query", "Add 3–5 internal links to each from strong pages",
         "Refresh dates and add original data/images"], "High", "Medium"),
    ("bing", "ctr"): ("Optimise for Bing / Copilot visibility",
        ["Submit sitemaps and use IndexNow for faster indexing", "Rewrite titles of high-impression, low-CTR pages",
         "Claim Bing Places and fix structured data errors"], "Medium", "Quick win"),
}


def rule_suggestions(results: dict, overview: dict) -> dict:
    cands = []
    for ch, r in results.items():
        for ins in r["insights"]:
            sev = {"critical": 3, "warning": 2, "info": 0.5, "good": 0}.get(ins["severity"], 0)
            if sev == 0:
                continue
            key = (ch, ins.get("metric"))
            pb = PLAYBOOK.get(key)
            if not pb:
                continue
            cands.append((sev, ch, ins, pb))
    cands.sort(key=lambda x: -x[0])
    out, used = [], set()
    for sev, ch, ins, (title, actions, prio, effort) in cands:
        if title in used:
            continue
        used.add(title)
        out.append({"title": title, "channel": CHANNELS[ch]["label"], "priority": "High" if sev >= 3 else prio,
                    "evidence": ins["text"], "actions": actions,
                    "expected_impact": "Closing half the gap to benchmark typically lifts downstream conversions 10–25%.",
                    "effort": effort})
        if len(out) == 5:
            break
    # opportunities from search
    for ch in ("gsc", "bing"):
        r = results.get(ch)
        if len(out) < 5 and r and r["opportunities"] and PLAYBOOK[(ch if ch == "gsc" else "gsc", "position")][0] not in used:
            o = r["opportunities"][:3]
            title, actions, prio, effort = PLAYBOOK[("gsc", "position")]
            used.add(title)
            out.append({"title": title, "channel": r["label"], "priority": prio,
                        "evidence": "Striking-distance items: " + "; ".join(f"“{x['item']}” (pos {x['position']:.1f}, {fmt_value('impressions', x['impressions'])} impr.)" for x in o),
                        "actions": actions, "expected_impact": "Moving from position ~8 to ~3 typically triples CTR for those queries.",
                        "effort": effort})
    generic = [
        ("Build one cross-channel attribution view", "All", "Medium",
         "Channels are reported in separate tools with different definitions of a conversion.",
         ["Add UTM parameters to every email, WhatsApp and LinkedIn link", "Mark leads/demos as GA4 key events",
          "Review this consolidated report weekly with a single owner"], "Lets you move budget to the channel with the lowest cost per lead.", "Medium"),
        ("Re-use winning messages across channels", "All", "Medium",
         "Your best-performing campaign/creative in one channel has not been tested elsewhere.",
         ["Turn the top email subject line into a LinkedIn ad headline and WhatsApp opener",
          "Turn the top-ranking SEO page into a lead-magnet for email and LinkedIn"], "Cheap way to multiply proven messaging.", "Quick win"),
        ("Set monthly targets per funnel stage", "All", "Low",
         "Without targets, it is hard to tell whether a drop is seasonal or a problem.",
         ["Set a target for each funnel stage using this month as the baseline", "Flag any stage that misses by >15%"],
         "Faster reaction to drops.", "Quick win"),
    ]
    for g in generic:
        if len(out) >= 5:
            break
        out.append(dict(zip(["title", "channel", "priority", "evidence", "actions", "expected_impact", "effort"], g)))
    best = overview.get("best_channel")
    return {
        "headline": f"{overview['channel_count']} channel{'s' if overview['channel_count'] != 1 else ''} analysed" + (f" – {best} is pulling the most weight" if best else ""),
        "executive_summary": overview.get("summary_text", ""),
        "suggestions": out[:5], "source": "rules",
    }
