"""Weak-subject detection, resource matching, and 7-day study plan generator."""
import datetime as dt
from typing import List, Dict, Any, Optional


def detect_weak_areas(
    assessments: List[Dict[str, Any]],
    exam_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Identify weak subjects and topics ranked by urgency score."""
    if not assessments:
        return []

    days_to_exam = 30
    if exam_date:
        try:
            d = dt.date.fromisoformat(str(exam_date)[:10])
            days_to_exam = max(1, (d - dt.date.today()).days)
        except ValueError:
            days_to_exam = 30

    topic_map: Dict[tuple, list] = {}
    for a in assessments:
        mx = float(a.get("max_score") or 10)
        sc = float(a.get("score") or 0)
        pct = (sc / mx * 100.0) if mx > 0 else 0.0
        key = (a["subject"], a["topic"])
        topic_map.setdefault(key, []).append(
            {
                "pct": pct,
                "date": str(a.get("assessment_date") or ""),
                "study_minutes": float(a.get("study_minutes") or 0),
            }
        )

    weak_areas = []
    for (subject, topic), rows in topic_map.items():
        rows_sorted = sorted(rows, key=lambda r: r["date"])
        avg_pct = sum(r["pct"] for r in rows_sorted) / len(rows_sorted)
        latest_pct = rows_sorted[-1]["pct"]
        trend = (rows_sorted[-1]["pct"] - rows_sorted[0]["pct"]) if len(rows_sorted) > 1 else 0.0

        # Urgency increases as score drops below 75%, if trend is negative, and as exam nears
        gap = max(0.0, 78.0 - (0.65 * latest_pct + 0.35 * avg_pct))
        exam_boost = 1.25 if days_to_exam <= 14 else 1.1 if days_to_exam <= 30 else 1.0
        urgency = round(gap * exam_boost + (max(0.0, -trend) * 0.3), 1)

        if latest_pct < 75.0 or avg_pct < 72.0:
            priority = "high" if latest_pct < 55.0 else "medium" if latest_pct < 68.0 else "low"
            weak_areas.append(
                {
                    "subject": subject,
                    "topic": topic,
                    "avg_score": round(avg_pct, 1),
                    "latest_score": round(latest_pct, 1),
                    "trend": round(trend, 1),
                    "attempts": len(rows_sorted),
                    "priority": priority,
                    "urgency": urgency,
                    "recommended_action": _action_for_score(topic, latest_pct),
                    "duration_mins": 45 if priority == "high" else 35 if priority == "medium" else 25,
                }
            )

    weak_areas.sort(key=lambda x: (-x["urgency"], x["latest_score"]))
    return weak_areas


def _action_for_score(topic: str, score: float) -> str:
    if score < 50:
        return f"Rebuild core foundations in {topic} with guided video walkthroughs and 5 solved examples."
    if score < 65:
        return f"Review key patterns in {topic}, summarize common pitfalls, and complete a 10-question practice drill."
    return f"Do a timed revision sprint on {topic} and retake a mini-quiz to push mastery above 80%."


def match_resources(
    weak_areas: List[Dict[str, Any]],
    catalog: List[Dict[str, Any]],
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """Rank curated learning resources by relevance to the student's weak subjects & topics."""
    if not catalog:
        return []

    if not weak_areas:
        return [
            {**r, "match_score": 70, "match_reason": "Recommended core enrichment"}
            for r in catalog[:limit]
        ]

    scored = []
    for res in catalog:
        res_sub = str(res.get("subject", "")).lower()
        res_top = str(res.get("topic", "")).lower()
        res_tags = str(res.get("tags", "")).lower()
        res_title = str(res.get("title", "")).lower()
        best_score = 0.0
        best_reason = ""

        for wa in weak_areas:
            wa_sub = wa["subject"].lower()
            wa_top = wa["topic"].lower()
            pts = 0.0
            if wa_sub in res_sub or res_sub in wa_sub:
                pts += 45.0
            else:
                # Partial token overlap on subject
                sub_tokens = set(wa_sub.replace("-", " ").split())
                if sub_tokens & set(res_sub.split()):
                    pts += 25.0

            top_tokens = [t for t in wa_top.replace("-", " ").split() if len(t) > 2]
            if wa_top in res_top or res_top in wa_top:
                pts += 45.0
            elif any(tok in res_top or tok in res_tags or tok in res_title for tok in top_tokens):
                pts += 30.0

            # Difficulty alignment
            diff = str(res.get("difficulty", "")).lower()
            if wa["latest_score"] < 55 and diff == "beginner":
                pts += 12.0
            elif 55 <= wa["latest_score"] < 72 and diff == "intermediate":
                pts += 10.0
            elif wa["latest_score"] >= 72 and diff == "advanced":
                pts += 8.0

            pts += min(15.0, wa["urgency"] * 0.25)

            if pts > best_score:
                best_score = pts
                best_reason = f"Targets weak topic: {wa['subject']} · {wa['topic']} ({wa['latest_score']}%)"

        if best_score > 15:
            scored.append(
                {
                    **res,
                    "match_score": min(99, int(round(best_score))),
                    "match_reason": best_reason,
                }
            )

    scored.sort(key=lambda x: (-x["match_score"], x.get("duration_mins", 30)))
    return scored[:limit]


def generate_7_day_plan(
    student: Dict[str, Any],
    assessments: List[Dict[str, Any]],
    catalog: List[Dict[str, Any]],
    start_date: Optional[dt.date] = None,
) -> List[Dict[str, Any]]:
    """Build a personalized 7-day study improvement schedule with spaced repetition."""
    start = start_date or dt.date.today()
    weak = detect_weak_areas(assessments, student.get("exam_date"))
    matched_res = match_resources(weak, catalog, limit=12)

    # Fallback topics if student has no weak areas or no assessments yet
    if not weak:
        subjects = sorted({a["subject"] for a in assessments}) or ["Data Structures", "DBMS", "Python"]
        weak = [
            {
                "subject": sub,
                "topic": "Core Mastery & Timed Practice",
                "avg_score": 82.0,
                "latest_score": 82.0,
                "priority": "low",
                "duration_mins": 30,
                "recommended_action": f"Complete an advanced timed drill in {sub} to lock in exam speed.",
            }
            for sub in subjects
        ]

    day_themes = [
        ("Foundation Reset", "Concept mastery & guided notes"),
        ("Active Practice", "Worked examples & problem set"),
        ("Deep Dive Lab", "Hands-on drills on core weaknesses"),
        ("Spaced Recall", "Flash review + mini checkpoint quiz"),
        ("Speed & Accuracy", "Timed exam-style practice questions"),
        ("Error Clinic", "Revisit missed problems & edge cases"),
        ("Mock Assessment", "Full timed self-test & reflection"),
    ]

    plan = []
    for idx in range(7):
        day_date = start + dt.timedelta(days=idx)
        focus = weak[idx % len(weak)]
        theme_title, theme_sub = day_themes[idx]

        # Match the best resource for this specific subject/topic
        res = _pick_resource_for(focus["subject"], focus["topic"], matched_res or catalog, idx)

        plan.append(
            {
                "day_number": idx + 1,
                "day_label": day_date.strftime("%a, %b %d"),
                "scheduled_date": day_date.isoformat(),
                "theme": theme_title,
                "subject": focus["subject"],
                "topic": focus["topic"],
                "title": f"{theme_title}: {focus['subject']} — {focus['topic']}",
                "description": f"{theme_sub}. {focus['recommended_action']}",
                "duration_mins": focus["duration_mins"] if idx < 6 else 45,
                "priority": focus["priority"],
                "resource_id": res["id"] if res else None,
                "resource_title": res["title"] if res else None,
                "resource_url": res["url"] if res else None,
                "resource_type": res["type"] if res else None,
            }
        )
    return plan


def _pick_resource_for(subject: str, topic: str, resources: List[Dict[str, Any]], offset: int):
    if not resources:
        return None
    sub_l = subject.lower()
    top_l = topic.lower()
    exact = [
        r for r in resources
        if sub_l in str(r.get("subject", "")).lower() and top_l in str(r.get("topic", "")).lower()
    ]
    if exact:
        return exact[offset % len(exact)]
    sub_match = [r for r in resources if sub_l in str(r.get("subject", "")).lower()]
    if sub_match:
        return sub_match[offset % len(sub_match)]
    return resources[offset % len(resources)]
