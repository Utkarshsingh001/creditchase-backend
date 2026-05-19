# AWS S3 setup for Credit Roast Show PDFs

## What happens when S3 is enabled

1. User uploads PDF on public site → file goes to **S3** + metadata in SQLite
2. Admin opens user/submission → **Download PDF** link (secure, expires in 1 hour)

## What you need to give / put in `backend/.env`

```env
AWS_ACCESS_KEY_ID=AKIA................
AWS_SECRET_ACCESS_KEY=................................
AWS_REGION=ap-south-1
S3_BUCKET_NAME=your-bucket-name-here
S3_REPORTS_PREFIX=reports/
```

Optional:
```env
S3_REQUIRED=true
```
If `true`, roast fails when S3 upload fails. Default: roast still works, PDF just not saved.

---

## AWS Console steps (one-time)

### 1. Create S3 bucket

1. AWS Console → **S3** → **Create bucket**
2. **Bucket name:** e.g. `credit-roast-reports-prod` (globally unique)
3. **Region:** `Asia Pacific (Mumbai) ap-south-1` (or your choice — must match `AWS_REGION`)
4. **Block all public access:** ON (keep private — we use signed download links)
5. **Bucket versioning:** optional
6. Create bucket

### 2. Create IAM user (programmatic access)

1. **IAM** → **Users** → **Create user**
2. Name: `credit-roast-s3`
3. **Attach policies directly** → **Create policy** (JSON):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::YOUR-BUCKET-NAME/reports/*"
    }
  ]
}
```

Replace `YOUR-BUCKET-NAME` with your bucket name.

4. Attach that policy to the user
5. **Security credentials** → **Create access key** → **Application running outside AWS**
6. Copy **Access key ID** and **Secret access key** (shown once)

### 3. Add to `.env` and restart

```bash
cd backend
# paste keys into .env
source venv/bin/activate
python main.py
```

### 4. Verify

```bash
curl http://localhost:8000/api/health
```

Should show `"s3_enabled": true`.

Upload a test PDF on the public site, then check Admin → user → **Download PDF**.

---

## File path in S3

```
reports/2026/05/9876543210_abc123def456_cibil_report.pdf
```

---

## Cost (rough)

- 100 PDFs/month × 2 MB ≈ 200 MB storage → under **$1/month**
- Free tier covers early usage

---

## Security

- Bucket stays **private**
- Admin downloads use **presigned URLs** (expire in 1 hour)
- Do not commit `.env` to git
