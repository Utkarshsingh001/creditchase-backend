"""Local Credit Roast Show — no API key needed. Rule-based sarcasm + real advice."""
import re
import random


def _parse_score(text: str, manual_score: str = "") -> int | None:
    if manual_score:
        try:
            s = int(re.sub(r"\D", "", manual_score))
            if 300 <= s <= 900:
                return s
        except ValueError:
            pass
    patterns = [
        r"cibil\s*score[:\s]*(\d{3})",
        r"credit\s*score[:\s]*(\d{3})",
        r"score[:\s]*(\d{3})",
        r"\b([6-8]\d{2})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            s = int(m.group(1))
            if 300 <= s <= 900:
                return s
    return None


def _parse_util(text: str, manual: str = "") -> float | None:
    if manual:
        try:
            return float(re.sub(r"[^\d.]", "", manual))
        except ValueError:
            pass
    m = re.search(r"utili[sz]ation[:\s]*(\d{1,3})", text, re.I)
    if m:
        return float(m.group(1))
    return None


def _has_late(text: str, manual: str = "no") -> bool:
    if manual.lower() in ("yes", "true", "1"):
        return True
    return bool(re.search(r"overdue|default|dpd|late payment|written.?off|settled", text, re.I))


def _parse_enquiries(text: str, manual: str = "") -> int | None:
    if manual:
        try:
            return int(re.sub(r"\D", "", manual))
        except ValueError:
            pass
    m = re.search(r"enquir(?:y|ies)[:\s]*(\d+)", text, re.I)
    if m:
        return int(m.group(1))
    return None


def _verdict(score: int | None, util: float | None, late: bool, enquiries: int | None) -> tuple[str, str, str]:
    if score is None:
        return "MYSTERY GUEST", "🎭", "We couldn't read your score. The bureau PDF is playing hard to get."
    if score >= 750 and not late and (util is None or util < 30):
        return "CREDIT LEGEND", "👑", "Banks fight over you. Don't let it go to your head."
    if score >= 700:
        return "RESPECTABLY BORING", "😎", "You're the person loan officers actually like. Mildly insufferable."
    if score >= 650:
        return "WORK IN PROGRESS", "🔧", "Not a disaster. Not a flex either. Classic millennial credit."
    if score >= 600 or late or (util and util > 50):
        return "BANK'S NIGHTMARE", "😬", "You'll get approved… eventually… with terms that hurt."
    return "FINANCIALLY HAUNTED", "💀", "Your credit report needs an exorcism, not a loan."


def _roast_title(score: int | None, late: bool, util: float | None) -> str:
    titles = []
    if score and score >= 780:
        titles = ["The 'Banks Slide Into My DMs' VIP", "Credit Score Influencer (Unpaid)"]
    elif score and score >= 700:
        titles = ["The Responsible Adult (Suspicious)", "EMI's Favourite Child"]
    elif late:
        titles = ["Captain 'I'll Pay Next Month'", "The DPD Collector"]
    elif util and util > 70:
        titles = ["Maxed-Out Maestro", "Credit Limit's Worst Enemy"]
    elif util and util > 40:
        titles = ["The 90% Utilization Enthusiast", "Swipe First, Think Never"]
    elif score and score < 600:
        titles = ["Loan Rejection Speedrunner", "CIBIL's Cautionary Tale"]
    else:
        titles = ["The 'Minimum Due' Philosopher", "Average Indian Credit Enjoyer"]
    return random.choice(titles)


def roast_report(
    report_text: str,
    name: str,
    bureau: str = "",
    manual: dict | None = None,
) -> dict:
    manual = manual or {}
    score = _parse_score(report_text, manual.get("score", ""))
    util = _parse_util(report_text, manual.get("utilization", ""))
    late = _has_late(report_text, manual.get("late_payments", "no"))
    enquiries = _parse_enquiries(report_text, manual.get("enquiries", ""))

    verdict, emoji, verdict_line = _verdict(score, util, late, enquiries)
    title = _roast_title(score, late, util)
    first = name.split()[0] if name else "Champ"

    roasts = []

    if score is not None:
        if score >= 750:
            roasts.append({
                "target": "Your score",
                "line": f"{score}? Banks are literally competing to lend you money. Please stop flexing at family dinners.",
            })
        elif score >= 700:
            roasts.append({
                "target": "Your score",
                "line": f"Score {score} — solid. You're the friend everyone asks for guarantor. Charge them rent for that privilege.",
            })
        elif score >= 650:
            roasts.append({
                "target": "Your score",
                "line": f"{score} is the credit equivalent of 'it's complicated.' Banks see you and whisper 'maybe.'",
            })
        else:
            roasts.append({
                "target": "Your score",
                "line": f"A {score} walks into a bank. The bank doesn't laugh — it just sends a rejection SMS in 4 seconds flat.",
            })
    else:
        roasts.append({
            "target": "Your score",
            "line": "We squinted at your PDF like it's a Rorschach test. Upload clearer data or use manual entry, detective.",
        })

    if late:
        roasts.append({
            "target": "Payment history",
            "line": "Late payments on your report? Your calendar and your bank account are not on speaking terms.",
        })
    elif score and score < 700:
        roasts.append({
            "target": "Payment history",
            "line": "No obvious defaults — good. Your score still looks like it survived a minor car crash though.",
        })

    if util is not None:
        if util > 70:
            roasts.append({
                "target": "Credit utilization",
                "line": f"{util}% utilization? Your credit card thinks it's a debit card. It is not. Put it down.",
            })
        elif util > 40:
            roasts.append({
                "target": "Credit utilization",
                "line": f"Using {util}% of your limit. Banks see 'desperate.' You see 'cash flow.' Banks are right.",
            })
        else:
            roasts.append({
                "target": "Credit utilization",
                "line": f"{util}% utilization — adult behaviour detected. Rare. Document this moment.",
            })

    if enquiries is not None:
        if enquiries >= 5:
            roasts.append({
                "target": "Hard enquiries",
                "line": f"{enquiries} hard enquiries? You applied for credit like it's a BOGO sale. Each one dinged your score.",
            })
        elif enquiries >= 2:
            roasts.append({
                "target": "Hard enquiries",
                "line": f"{enquiries} enquiries — curious about loans or just collecting rejection letters?",
            })

    if bureau:
        roasts.append({
            "target": bureau.upper(),
            "line": f"Report from {bureau.upper()}. Same drama, different logo. Bureau beef is a personality trait now.",
        })

    opening = random.choice([
        f"Ladies and gentlemen, put your hands together for {first} — walking into our Credit Roast Show!",
        f"{first}, you uploaded your report like you're ready for truth. Spoiler: we're not holding back.",
        f"Tonight's victim—I mean guest—{first}. Let's see what {bureau or 'the bureau'} thinks of your life choices.",
    ])

    redeeming = random.choice([
        "You showed up. That's more than 40% of Indians who've never checked their score. Respect.",
        "At least you're not ignoring it. Denial is a full-time job you didn't apply for.",
        "The fact you want to fix this means you're already ahead of 'I'll deal with it after Diwali' guy.",
    ])

    redemption = []
    if late:
        redemption.append({
            "priority": "high",
            "title": "Stop the bleeding — zero late payments for 12 months",
            "detail": "Set UPI auto-pay on every EMI and card minimum. One miss = score party over.",
            "impact": "Payment history is ~35% of CIBIL. This is non-negotiable.",
        })
    if util and util > 30:
        redemption.append({
            "priority": "high",
            "title": f"Slash utilization below 30% (you're at ~{int(util)}%)",
            "detail": "Pay down cards before statement date, or request a limit increase.",
            "impact": "Fastest score boost after fixing late payments.",
        })
    if enquiries and enquiries >= 3:
        redemption.append({
            "priority": "medium",
            "title": "Credit enquiry detox — 6 month freeze",
            "detail": "No new loan/card applications. Let old enquiries age off.",
            "impact": "Each enquiry fades; new ones keep the wound fresh.",
        })
    if score and score < 700:
        redemption.append({
            "priority": "medium",
            "title": "Secured credit card or small consumer loan",
            "detail": "Build positive history if your file is thin or recovering.",
            "impact": "Shows lenders you can handle credit responsibly now.",
        })
    if not redemption:
        redemption.append({
            "priority": "low",
            "title": "Maintain the streak",
            "detail": "Keep utilization low, never miss a due date, check report quarterly.",
            "impact": "You're winning — don't get cocky and apply for 3 cards at once.",
        })

    share = random.choice([
        f"My credit score got roasted harder than my startup pitch. Verdict: {verdict} {emoji}",
        f"Just got destroyed on Credit Roast Show. {verdict} — but I have a redemption plan. 💪",
        f"{first}'s CIBIL walked into a bar. The bar closed. ({verdict})",
    ])

    health = "Excellent" if score and score >= 750 else "Good" if score and score >= 700 else "Fair" if score and score >= 650 else "Poor"

    return {
        "score": score,
        "bureau": (bureau or "Unknown").upper(),
        "health_rating": health,
        "roast_title": title,
        "verdict": verdict,
        "verdict_emoji": emoji,
        "verdict_line": verdict_line,
        "opening_roast": opening,
        "roasts": roasts[:5],
        "redeeming_quality": redeeming,
        "redemption_plan": redemption[:4],
        "share_line": share,
        "score_factors": {
            "payment_history": "poor" if late else ("good" if score and score >= 700 else "fair"),
            "credit_utilization": "poor" if util and util > 50 else ("good" if util and util < 30 else "fair"),
            "credit_age": "unknown",
            "enquiries": "poor" if enquiries and enquiries >= 5 else ("fair" if enquiries and enquiries >= 2 else "good"),
            "credit_mix": "unknown",
        },
        "_local_roast": True,
    }
