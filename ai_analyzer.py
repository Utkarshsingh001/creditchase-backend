import json
import logging
import os
import re

from roast_engine import roast_report

logger = logging.getLogger(__name__)

try:
    import google.generativeai as genai
except ImportError:
    genai = None

SYSTEM_PROMPT = """You are the host of "Credit Roast Show" — savage but helpful Indian credit roast.
Tone: tech roast. Funny, not cruel. Roast financial choices only.
Return ONLY one JSON object. No markdown. Escape quotes inside strings with backslash.
Keep roasts SHORT (max 2 sentences each). Exactly 4 roasts, exactly 3 redemption_plan items.
Schema:
{"score":number|null,"bureau":"string","health_rating":"Excellent|Good|Fair|Poor","roast_title":"string","verdict":"ALL CAPS","verdict_emoji":"emoji","verdict_line":"string","opening_roast":"string","roasts":[{"target":"string","line":"string"}],"redeeming_quality":"string","redemption_plan":[{"priority":"high|medium|low","title":"string","detail":"string","impact":"string"}],"share_line":"string","score_factors":{"payment_history":"good|fair|poor|unknown","credit_utilization":"good|fair|poor|unknown","credit_age":"good|fair|poor|unknown","enquiries":"good|fair|poor|unknown","credit_mix":"good|fair|poor|unknown"}}
Verdict must match their actual score and report data."""


def _gemini_api_key() -> str:
    return (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()


def ai_status() -> dict:
    api_key = _gemini_api_key()
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    if not api_key:
        return {
            "provider": "gemini",
            "configured": False,
            "available": False,
            "reason": "GEMINI_API_KEY not set in backend/.env",
        }
    if not genai:
        return {
            "provider": "gemini",
            "configured": True,
            "available": False,
            "reason": "google-generativeai not installed — run: pip install google-generativeai",
        }
    return {
        "provider": "gemini",
        "configured": True,
        "available": True,
        "reason": None,
        "model": model,
    }


def _extract_response_text(response) -> str:
    if getattr(response, "text", None):
        return response.text.strip()
    if response.candidates:
        parts = response.candidates[0].content.parts
        return "".join(getattr(p, "text", "") or "" for p in parts).strip()
    return ""


def _repair_json_string(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    start = text.find("{")
    if start == -1:
        return text
    text = text[start:]
    # trailing commas before } ]
    text = re.sub(r",\s*}", "}", text)
    text = re.sub(r",\s*]", "]", text)
    return text


def _close_truncated_json(text: str) -> str:
    """Close braces/brackets if Gemini hit max tokens mid-response."""
    text = _repair_json_string(text)
    stack = []
    in_string = False
    escape = False
    for ch in text:
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            if stack[-1] == ch:
                stack.pop()
    if in_string:
        text += '"'
    text += "".join(reversed(stack))
    return text


def _parse_ai_json(raw: str) -> dict:
    if not raw or not raw.strip():
        raise json.JSONDecodeError("empty response", raw or "", 0)

    candidates = [
        raw,
        _repair_json_string(raw),
        _close_truncated_json(raw),
    ]

    last_err = None
    for text in candidates:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            continue
        chunk = text[start : end + 1]
        try:
            return json.loads(chunk)
        except json.JSONDecodeError as e:
            last_err = e
            try:
                return json.loads(_close_truncated_json(chunk))
            except json.JSONDecodeError as e2:
                last_err = e2

    raise last_err or json.JSONDecodeError("no JSON object found", raw, 0)


def _model_fallback_chain() -> list[str]:
    primary = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash-lite").strip()
    fallbacks = [
        "gemini-2.5-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
    ]
    chain = [primary]
    for m in fallbacks:
        if m not in chain:
            chain.append(m)
    return chain


def _is_quota_error(err: Exception) -> bool:
    s = str(err).lower()
    return "429" in s or "quota" in s or "resource_exhausted" in s


def _call_gemini_once(
    report_text: str, name: str, bureau: str, max_tokens: int, model_name: str
) -> dict:
    api_key = _gemini_api_key()
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(model_name, system_instruction=SYSTEM_PROMPT)
    user_msg = (
        f"Guest name: {name}\nBureau: {bureau or 'auto-detect'}\n\n"
        f"Credit report data:\n{report_text[:8000]}"
    )
    response = model.generate_content(
        user_msg,
        generation_config=genai.types.GenerationConfig(
            temperature=0.7,
            max_output_tokens=max_tokens,
            response_mime_type="application/json",
        ),
    )
    raw = _extract_response_text(response)
    if not raw:
        raise RuntimeError("Gemini returned empty response")

    finish = None
    if response.candidates:
        finish = getattr(response.candidates[0], "finish_reason", None)
        if str(finish) in ("MAX_TOKENS", "FinishReason.MAX_TOKENS"):
            logger.warning("Gemini response truncated (MAX_TOKENS), len=%s", len(raw))

    result = _parse_ai_json(raw)
    result["_source"] = "ai"
    result["_ai_roast"] = True
    result["_ai_provider"] = "gemini"
    result["_ai_model"] = model_name
    return result


def _call_gemini(report_text: str, name: str, bureau: str) -> dict:
    tokens = int(os.getenv("GEMINI_MAX_TOKENS", "8192"))
    last_error = None

    for model_name in _model_fallback_chain():
        try:
            return _call_gemini_once(report_text, name, bureau, tokens, model_name)
        except json.JSONDecodeError as e:
            last_error = e
            logger.warning("JSON parse failed on %s, retrying same model", model_name)
            try:
                return _call_gemini_once(report_text, name, bureau, tokens, model_name)
            except json.JSONDecodeError as e2:
                last_error = e2
                continue
        except Exception as e:
            last_error = e
            if _is_quota_error(e):
                logger.warning("Quota/rate limit on %s, trying next model", model_name)
                continue
            raise

    if last_error:
        raise last_error
    raise RuntimeError("All Gemini models failed")


def _local_fallback(report_text: str, name: str, bureau: str, manual: dict | None, error: str) -> dict:
    result = roast_report(report_text, name, bureau, manual=manual)
    result["_source"] = "local"
    result["_local_roast"] = True
    result["_ai_fallback_reason"] = error
    return result


def _validate_ai_result(data: dict) -> dict:
    """Ensure required fields exist for the UI."""
    required_defaults = {
        "verdict": "ROASTED",
        "verdict_emoji": "🔥",
        "verdict_line": "Your credit file has seen things.",
        "roast_title": "Mystery Guest",
        "opening_roast": "",
        "roasts": [],
        "redemption_plan": [],
        "share_line": "",
    }
    for k, v in required_defaults.items():
        if not data.get(k):
            data[k] = v
    if not data.get("redemption_plan") and data.get("action_items"):
        data["redemption_plan"] = data["action_items"]
    return data


def analyze_report(report_text: str, name: str, bureau: str = "", manual: dict | None = None) -> dict:
    from dotenv import load_dotenv
    load_dotenv(override=True)

    api_key = _gemini_api_key()
    if not api_key or not genai:
        return _local_fallback(
            report_text, name, bureau, manual,
            "No Gemini API key — using built-in roast engine",
        )

    try:
        return _validate_ai_result(_call_gemini(report_text, name, bureau))
    except json.JSONDecodeError as e:
        logger.warning("Gemini returned invalid JSON after retry: %s", e)
        return _local_fallback(
            report_text, name, bureau, manual,
            "AI response was not valid JSON — try again or use Quick confess",
        )
    except Exception as e:
        err = str(e)
        if "API_KEY_INVALID" in err or "invalid api key" in err.lower():
            err = "Invalid Gemini API key — check GEMINI_API_KEY in .env"
        elif "quota" in err.lower() or "RESOURCE_EXHAUSTED" in err:
            err = (
                "Gemini rate limit on all models — wait 1 min and retry, "
                "or set GEMINI_MODEL=gemini-2.5-flash-lite in .env"
            )
        logger.warning("Gemini call failed, using local roast: %s", err)
        return _local_fallback(report_text, name, bureau, manual, err)


def analyze_manual(data: dict, name: str) -> dict:
    text = (
        f"Credit Score: {data.get('score')}\n"
        f"Bureau: {data.get('bureau')}\n"
        f"Late payments: {data.get('late_payments')}\n"
        f"Utilization %: {data.get('utilization')}\n"
        f"Enquiries: {data.get('enquiries')}\n"
        f"Notes: {data.get('notes', '')}"
    )
    return analyze_report(text, name, data.get("bureau", ""), manual=data)
