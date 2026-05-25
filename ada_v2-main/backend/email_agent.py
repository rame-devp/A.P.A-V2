import os
import asyncio
import imaplib
import smtplib
import email
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

class EmailAgent:
    def __init__(self, imap_server=None, smtp_server=None, email_address=None, password=None):
        self.imap_server = imap_server or os.getenv("EMAIL_IMAP_SERVER", "imap.gmail.com")
        self.smtp_server = smtp_server or os.getenv("EMAIL_SMTP_SERVER", "smtp.gmail.com")
        self.email_address = email_address or os.getenv("EMAIL_ADDRESS")
        self.password = password or os.getenv("EMAIL_PASSWORD")
        self.connected = False

    def _connect_sync(self):
        """Synchronous connection test — always run via asyncio.to_thread."""
        if not all([self.email_address, self.password]):
            return {"error": "Email credentials not configured. Set EMAIL_ADDRESS and EMAIL_PASSWORD in .env or via Settings."}
        try:
            imap = imaplib.IMAP4_SSL(self.imap_server)
            imap.login(self.email_address, self.password)
            imap.logout()
            smtp = smtplib.SMTP_SSL(self.smtp_server, 465)
            smtp.login(self.email_address, self.password)
            smtp.quit()
            self.connected = True
            return {"success": True, "message": "Connected to email servers successfully."}
        except Exception as e:
            self.connected = False
            return {"error": f"Failed to connect: {str(e)}"}

    async def connect(self):
        """Async connection test — wraps blocking I/O in a thread."""
        return await asyncio.to_thread(self._connect_sync)

    def _fetch_emails_sync(self, limit=10, search_criteria="ALL", sort_by_priority=True):
        """Blocking email fetch — run via asyncio.to_thread."""
        if not all([self.email_address, self.password]):
            return {"error": "Email credentials not configured."}
        try:
            imap = imaplib.IMAP4_SSL(self.imap_server)
            imap.login(self.email_address, self.password)
            imap.select("inbox")
            status, messages = imap.search(None, search_criteria)
            if status != "OK":
                imap.logout()
                return {"error": "Failed to search emails."}
            email_ids = messages[0].split()[-limit:]
            emails_list = []
            for eid in reversed(email_ids):
                status, msg_data = imap.fetch(eid, "(RFC822)")
                if status == "OK":
                    parsed_email = email.message_from_bytes(msg_data[0][1])
                    emails_list.append({
                        "id": eid.decode(),
                        "from": parsed_email.get("From"),
                        "to": parsed_email.get("To"),
                        "subject": parsed_email.get("Subject"),
                        "date": parsed_email.get("Date"),
                        "priority": self._detect_priority(parsed_email),
                        "body_preview": self._get_body_preview(parsed_email, 200)
                    })
            imap.logout()
            if sort_by_priority:
                priority_order = {"urgent": 0, "normal": 1, "low": 2}
                emails_list.sort(key=lambda x: priority_order.get(x["priority"], 1))
            return {"emails": emails_list, "count": len(emails_list)}
        except Exception as e:
            return {"error": f"Failed to read emails: {str(e)}"}

    async def read_emails(self, limit=10, search_criteria="ALL", sort_by_priority=True):
        """Reads emails from the inbox — non-blocking."""
        return await asyncio.to_thread(self._fetch_emails_sync, limit, search_criteria, sort_by_priority)

    def _send_email_sync(self, to, subject, body, priority="normal", cc=None, bcc=None):
        """Blocking email send — run via asyncio.to_thread."""
        if not all([self.email_address, self.password]):
            return {"error": "Email credentials not configured."}
        try:
            msg = MIMEMultipart()
            msg["From"] = self.email_address
            msg["To"] = to
            msg["Subject"] = subject
            if priority.lower() in ["high", "urgent"]:
                msg["X-Priority"] = "1 (Highest)"
                msg["X-MSMail-Priority"] = "High"
                msg["Importance"] = "High"
                if "[URGENT]" not in subject.upper():
                    msg["Subject"] = f"[URGENT] {subject}"
            elif priority.lower() == "low":
                msg["X-Priority"] = "5 (Lowest)"
                msg["Importance"] = "Low"
            if cc:
                msg["Cc"] = cc
            if bcc:
                msg["Bcc"] = bcc
            msg.attach(MIMEText(body, "plain"))
            smtp = smtplib.SMTP_SSL(self.smtp_server, 465)
            smtp.login(self.email_address, self.password)
            recipients = [to]
            if cc:
                recipients.extend(cc.split(","))
            if bcc:
                recipients.extend(bcc.split(","))
            smtp.sendmail(self.email_address, recipients, msg.as_string())
            smtp.quit()
            return {"success": True, "message": f"Email sent to {to} with {priority} priority."}
        except Exception as e:
            return {"error": f"Failed to send email: {str(e)}"}

    async def send_email(self, to, subject, body, priority="normal", cc=None, bcc=None):
        """Sends an email — non-blocking."""
        return await asyncio.to_thread(self._send_email_sync, to, subject, body, priority, cc, bcc)

    def _detect_priority(self, msg):
        """Detects email priority from headers only — avoids subject false-positives."""
        x_priority = msg.get("X-Priority", "")
        importance = (msg.get("Importance") or "").lower()
        x_ms = (msg.get("X-MSMail-Priority") or "").lower()
        if x_priority.startswith("1") or importance == "high" or x_ms == "high":
            return "urgent"
        if x_priority.startswith("5") or importance == "low":
            return "low"
        return "normal"

    def _get_body_preview(self, msg, max_length=200):
        """Extracts a plain text preview of the email body."""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        text = payload.decode("utf-8", errors="ignore").strip()
                        return text[:max_length] + ("..." if len(text) > max_length else "")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                text = payload.decode("utf-8", errors="ignore").strip()
                return text[:max_length] + ("..." if len(text) > max_length else "")
        return "No preview available."

    def _fetch_today_sync(self, limit=20):
        """Blocking today's email fetch — run via asyncio.to_thread."""
        if not all([self.email_address, self.password]):
            return {"error": "Email credentials not configured."}
        today_str = datetime.now().strftime("%d-%b-%Y")
        search_criteria = f'(ON "{today_str}")'
        print(f"[EMAIL AGENT] Fetching today's emails: {search_criteria}")
        try:
            imap = imaplib.IMAP4_SSL(self.imap_server)
            imap.login(self.email_address, self.password)
            imap.select("inbox")
            status, messages = imap.search(None, search_criteria)
            if status != "OK":
                imap.logout()
                return {"error": "Failed to search emails for today."}
            email_ids = messages[0].split()[-limit:]
            emails_list = []
            for eid in reversed(email_ids):
                status, msg_data = imap.fetch(eid, "(RFC822)")
                if status == "OK":
                    parsed_email = email.message_from_bytes(msg_data[0][1])
                    emails_list.append({
                        "id": eid.decode(),
                        "from": parsed_email.get("From"),
                        "subject": parsed_email.get("Subject"),
                        "date": parsed_email.get("Date"),
                        "priority": self._detect_priority(parsed_email),
                        "body_preview": self._get_body_preview(parsed_email, 250)
                    })
            imap.logout()
            return {"emails": emails_list, "count": len(emails_list)}
        except Exception as e:
            return {"error": f"Failed to fetch today's emails: {str(e)}"}

    async def fetch_today_emails(self, limit=20):
        """Fetches emails received today — non-blocking."""
        return await asyncio.to_thread(self._fetch_today_sync, limit)
