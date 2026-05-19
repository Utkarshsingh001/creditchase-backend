import json
import os
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

from database import (
    init_db,
    save_submission,
    list_users_summary,
    list_submissions_by_phone,
    get_submission_detail,
)
from bureau_guides import BUREAU_GUIDES
from pdf_parser import extract_text_from_pdf
from ai_analyzer import analyze_report, analyze_manual, ai_status
from s3_storage import is_s3_enabled, upload_report_pdf, get_presigned_url
from admin_auth import verify_login, create_token, require_admin

load_dotenv()

_cors = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000")
app = Flask(__name__)
CORS(app, origins=[o.strip() for o in _cors.split(",") if o.strip()])

init_db()


def _public_analysis(analysis: dict) -> dict:
    """Strip internal fields from user-facing API."""
    return {k: v for k, v in analysis.items() if not k.startswith("_")}


@app.get("/api/health")
def health():
    ai = ai_status()
    return jsonify({
        "status": "ok",
        "s3_enabled": is_s3_enabled(),
        "s3_bucket": os.getenv("S3_BUCKET_NAME") if is_s3_enabled() else None,
        "ai": ai,
    })


@app.get("/api/ai/status")
def ai_status_route():
    """Check if Gemini AI verdicts are available."""
    return jsonify(ai_status())


@app.get("/api/bureaus")
def list_bureaus():
    return jsonify({"bureaus": BUREAU_GUIDES})


@app.get("/api/bureaus/<bureau_id>")
def get_bureau(bureau_id):
    guide = BUREAU_GUIDES.get(bureau_id.lower())
    if not guide:
        return jsonify({"detail": "Bureau not found"}), 404
    return jsonify({"id": bureau_id.lower(), **guide})


@app.post("/api/analyze/pdf")
def analyze_pdf():
    name = (request.form.get("name") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    bureau = request.form.get("bureau") or ""

    if not name or not phone:
        return jsonify({"detail": "Name and phone are required"}), 400
    phone_clean = "".join(c for c in phone if c.isdigit())
    if len(phone_clean) < 10:
        return jsonify({"detail": "Enter a valid 10-digit phone number"}), 400

    if "file" not in request.files:
        return jsonify({"detail": "PDF file is required"}), 400

    file = request.files["file"]
    original_filename = file.filename or "report.pdf"
    if not original_filename.lower().endswith(".pdf"):
        return jsonify({"detail": "Only PDF files are accepted"}), 400

    content = file.read()
    if len(content) > 10 * 1024 * 1024:
        return jsonify({"detail": "File must be under 10MB"}), 400

    try:
        report_text = extract_text_from_pdf(content)
    except Exception:
        return jsonify({"detail": "Could not read PDF. Try manual entry."}), 400

    if len(report_text.strip()) < 50:
        return jsonify({
            "detail": "Could not extract enough text from PDF. Use manual entry."
        }), 422

    s3_key = None
    s3_bucket = None
    if is_s3_enabled():
        try:
            uploaded = upload_report_pdf(content, phone_clean, original_filename)
            s3_key = uploaded["s3_key"]
            s3_bucket = uploaded["bucket"]
        except Exception as e:
            if os.getenv("S3_REQUIRED", "").lower() in ("1", "true", "yes"):
                return jsonify({"detail": str(e)}), 502
            # optional S3: continue without file storage

    try:
        analysis = analyze_report(report_text, name, bureau)
    except json.JSONDecodeError:
        return jsonify({"detail": "AI returned invalid response. Try again."}), 502
    except Exception as e:
        return jsonify({"detail": f"Analysis failed: {e}"}), 502

    sub_id = save_submission(
        name,
        phone_clean,
        bureau,
        "pdf",
        report_text[:5000],
        json.dumps(analysis),
        s3_key=s3_key,
        s3_bucket=s3_bucket,
        original_filename=original_filename,
    )

    return jsonify({
        "submission_id": sub_id,
        "analysis": _public_analysis(analysis),
    })


@app.post("/api/analyze/manual")
def analyze_manual_route():
    name = (request.form.get("name") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    bureau = request.form.get("bureau") or ""

    if not name or not phone:
        return jsonify({"detail": "Name and phone are required"}), 400

    phone_clean = "".join(c for c in phone if c.isdigit())

    data = {
        "score": request.form.get("score", ""),
        "bureau": bureau,
        "late_payments": request.form.get("late_payments", "no"),
        "utilization": request.form.get("utilization", ""),
        "enquiries": request.form.get("enquiries", ""),
        "notes": request.form.get("notes", ""),
    }
    report_text = json.dumps(data)

    try:
        analysis = analyze_manual(data, name)
    except json.JSONDecodeError:
        return jsonify({"detail": "AI returned invalid response. Try again."}), 502
    except Exception as e:
        return jsonify({"detail": f"Analysis failed: {e}"}), 502

    sub_id = save_submission(
        name,
        phone_clean,
        bureau,
        "manual",
        report_text,
        json.dumps(analysis),
    )
    return jsonify({
        "submission_id": sub_id,
        "analysis": _public_analysis(analysis),
    })


# --- Admin CRM ---

@app.post("/api/admin/login")
def admin_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    passcode = (data.get("passcode") or "").strip()
    if not verify_login(username, passcode):
        return jsonify({"detail": "Invalid username or passcode"}), 401
    return jsonify({"token": create_token(username), "username": username})


@app.get("/api/admin/users")
@require_admin
def admin_list_users():
    users = list_users_summary()
    return jsonify({
        "users": users,
        "total": len(users),
        "s3_enabled": is_s3_enabled(),
    })


@app.get("/api/admin/users/<phone>")
@require_admin
def admin_user_detail(phone):
    submissions = list_submissions_by_phone(phone)
    if not submissions:
        return jsonify({"detail": "User not found"}), 404
    for s in submissions:
        if s.get("s3_key"):
            s["pdf_download_url"] = get_presigned_url(s["s3_key"])
    return jsonify({
        "phone": submissions[0]["phone"],
        "name": submissions[0]["name"],
        "submissions": submissions,
        "s3_enabled": is_s3_enabled(),
    })


@app.get("/api/admin/submissions/<int:submission_id>")
@require_admin
def admin_submission_detail(submission_id):
    detail = get_submission_detail(submission_id)
    if not detail:
        return jsonify({"detail": "Submission not found"}), 404
    if detail.get("s3_key"):
        detail["pdf_download_url"] = get_presigned_url(detail["s3_key"])
    return jsonify(detail)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, debug=True)
