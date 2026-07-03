import sqlite3
import smtplib
import cv2
import numpy as np
import speech_recognition as sr
import pyttsx3
import threading
import time
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import pickle
from datetime import datetime
import base64
import tkinter as tk
from tkinter import scrolledtext, ttk
import re
import imaplib
import email
from email.header import decode_header
from dotenv import load_dotenv  # ✅ FIX 13: Load credentials from .env instead of hardcoding

# -------------------- Email Configuration --------------------
load_dotenv()  # ✅ FIX 13: Reads the .env file sitting next to this script

SENDER_EMAIL = os.getenv("SENDER_EMAIL")
SENDER_PASSWORD = os.getenv("SENDER_PASSWORD")

RECEIVER_EMAIL = os.getenv("RECEIVER_EMAIL")
RECEIVER_PASSWORD = os.getenv("RECEIVER_PASSWORD")

# ✅ FIX 13b: Fail fast with a clear message instead of weird SMTP/IMAP errors later
if not all([SENDER_EMAIL, SENDER_PASSWORD, RECEIVER_EMAIL, RECEIVER_PASSWORD]):
    raise RuntimeError(
        "Missing email credentials. Make sure a .env file exists next to main.py "
        "with SENDER_EMAIL, SENDER_PASSWORD, RECEIVER_EMAIL, RECEIVER_PASSWORD set."
    )

# Initialize text-to-speech engine
tts_engine = pyttsx3.init()
tts_engine.setProperty('rate', 160)

# TTS lock — pyttsx3 is NOT thread-safe; use lock before every speak call
tts_lock = threading.Lock()

# Initialize speech recognition
recognizer = sr.Recognizer()
recognizer.energy_threshold = 300
recognizer.dynamic_energy_threshold = True
recognizer.pause_threshold = 0.8

# Global variables
current_user = None
gui_root = None
status_text = None
emails_text = None
message_text = None
inbox_text = None

# Use threading.Event instead of a plain bool for thread-safe flag
email_fetch_event = threading.Event()

# ✅ FIX 14: Session-based tracking to prevent duplicate background fetch loops
# stacking up after repeated login/logout cycles
fetch_session_lock = threading.Lock()
current_fetch_session_id = 0


# -------------------- GUI Setup --------------------
def init_gui():
    global gui_root, status_text, emails_text, message_text, inbox_text

    gui_root = tk.Tk()
    gui_root.title("🎤 Voice Email System - Send & Receive")
    gui_root.geometry("1200x900")
    gui_root.configure(bg='#1e1e2e')

    style = ttk.Style()
    style.theme_use('clam')
    style.configure('TFrame', background='#1e1e2e')
    style.configure('TLabel', background='#1e1e2e', foreground='#cdd6f4', font=('Arial', 10))

    header_frame = tk.Frame(gui_root, bg='#313244', height=90, relief='raised', bd=2)
    header_frame.pack(fill='x', padx=12, pady=8)
    header_frame.pack_propagate(False)

    tk.Label(header_frame, text="🎤 AI Voice Email System - Send & Receive",
             font=('Arial', 20, 'bold'), fg='#f5c2e7', bg='#313244',
             padx=20, pady=15).pack(expand=True)

    tk.Label(header_frame, text="Voice Controlled Email Management with Face Recognition & Inbox",
             font=('Arial', 11), fg='#bac2de', bg='#313244').pack()

    # Status section
    status_frame = tk.Frame(gui_root, bg='#1e1e2e')
    status_frame.pack(fill='x', padx=12, pady=8)

    tk.Label(status_frame, text="📊 SYSTEM STATUS",
             font=('Arial', 13, 'bold'), fg='#cba6f7', bg='#1e1e2e',
             padx=10, pady=5).pack(anchor='w')

    status_card = tk.Frame(status_frame, bg='#313244', relief='ridge', bd=1)
    status_card.pack(fill='x', pady=5)

    status_text = scrolledtext.ScrolledText(status_card, height=4,
                                            font=('Consolas', 10),
                                            bg='#1e1e2e', fg='#a6e3a1',
                                            insertbackground='#f5c2e7',
                                            wrap='word', padx=15, pady=10,
                                            relief='flat')
    status_text.pack(fill='x', padx=2, pady=2)
    status_text.config(state='disabled')

    # Three-column layout
    content_frame = tk.Frame(gui_root, bg='#1e1e2e')
    content_frame.pack(fill='both', expand=True, padx=12, pady=8)

    # Left — Compose
    left_frame = tk.Frame(content_frame, bg='#1e1e2e')
    left_frame.pack(side='left', fill='both', expand=True, padx=(0, 8))

    tk.Label(left_frame, text="📝 COMPOSE MESSAGE",
             font=('Arial', 14, 'bold'), fg='#f9e2af', bg='#1e1e2e',
             padx=10, pady=8).pack(anchor='w')

    message_card = tk.Frame(left_frame, bg='#313244', relief='ridge', bd=1)
    message_card.pack(fill='both', expand=True)

    message_text = scrolledtext.ScrolledText(message_card,
                                             font=('Arial', 11),
                                             bg='#1e1e2e', fg='#89dceb',
                                             insertbackground='white',
                                             height=15, padx=15, pady=15,
                                             wrap='word')
    message_text.pack(fill='both', expand=True, padx=2, pady=2)
    message_text.config(state='disabled')

    # Middle — Sent emails
    middle_frame = tk.Frame(content_frame, bg='#1e1e2e')
    middle_frame.pack(side='left', fill='both', expand=True, padx=8)

    tk.Label(middle_frame, text="📧 SENT EMAILS",
             font=('Arial', 14, 'bold'), fg='#f9e2af', bg='#1e1e2e',
             padx=10, pady=8).pack(anchor='w')

    emails_card = tk.Frame(middle_frame, bg='#313244', relief='ridge', bd=1)
    emails_card.pack(fill='both', expand=True)

    emails_text = scrolledtext.ScrolledText(emails_card,
                                            font=('Consolas', 9),
                                            bg='#1e1e2e', fg='#fab387',
                                            insertbackground='white',
                                            padx=15, pady=15, wrap='word')
    emails_text.pack(fill='both', expand=True, padx=2, pady=2)
    emails_text.config(state='disabled')

    # Right — Inbox
    right_frame = tk.Frame(content_frame, bg='#1e1e2e')
    right_frame.pack(side='right', fill='both', expand=True, padx=(8, 0))

    tk.Label(right_frame, text="📬 INBOX EMAILS",
             font=('Arial', 14, 'bold'), fg='#f9e2af', bg='#1e1e2e',
             padx=10, pady=8).pack(anchor='w')

    inbox_card = tk.Frame(right_frame, bg='#313244', relief='ridge', bd=1)
    inbox_card.pack(fill='both', expand=True)

    inbox_text = scrolledtext.ScrolledText(inbox_card,
                                           font=('Consolas', 9),
                                           bg='#1e1e2e', fg='#94e2d5',
                                           insertbackground='white',
                                           padx=15, pady=15, wrap='word')
    inbox_text.pack(fill='both', expand=True, padx=2, pady=2)
    inbox_text.config(state='disabled')

    # Voice indicator
    voice_frame = tk.Frame(gui_root, bg='#1e1e2e')
    voice_frame.pack(fill='x', padx=12, pady=10)

    tk.Label(voice_frame,
             text="🎤 VOICE MODE ACTIVE - Speak Commands Clearly",
             font=('Arial', 13, 'bold'), fg='#f38ba8', bg='#313244',
             padx=20, pady=12, relief='raised', bd=2).pack(fill='x')

    # Footer
    footer_frame = tk.Frame(gui_root, bg='#313244', height=30)
    footer_frame.pack(fill='x', padx=12, pady=5)
    footer_frame.pack_propagate(False)

    tk.Label(footer_frame,
             text="🚀 AI Voice Email System v3.0 | Send & Receive • Secure • Fast • Intelligent",
             font=('Arial', 9), fg='#a6adc8', bg='#313244').pack(expand=True)

    update_status("System initialized successfully! 🎉")
    update_status("Say 'login', 'register', or 'exit' to begin...")

    return gui_root


# All GUI update functions use gui_root.after(0, ...) so they are
# always executed on the main thread — tkinter is NOT thread-safe.

def update_status(message):
    """Thread-safe status update"""
    def _update():
        if status_text is None:
            return
        status_text.config(state='normal')
        timestamp = datetime.now().strftime("%H:%M:%S")
        if any(k in message.lower() for k in ["success", "welcome"]) or "✅" in message:
            emoji = "✅"
        elif any(k in message.lower() for k in ["error", "fail"]) or "❌" in message:
            emoji = "❌"
        elif "listen" in message.lower() or "speak" in message.lower():
            emoji = "🎤"
        elif "email" in message.lower():
            emoji = "📧"
        elif "face" in message.lower():
            emoji = "👤"
        elif "inbox" in message.lower() or "fetch" in message.lower():
            emoji = "📬"
        else:
            emoji = "🔹"
        status_text.insert('end', f"{emoji} [{timestamp}] {message}\n")
        status_text.see('end')
        status_text.config(state='disabled')

    if gui_root:
        gui_root.after(0, _update)


def update_emails_display(content, clear=False):
    """Thread-safe sent emails display update"""
    def _update():
        if emails_text is None:
            return
        emails_text.config(state='normal')
        if clear:
            emails_text.delete(1.0, 'end')
        formatted = content.replace("EMAILS FOR:", "📋 EMAILS FOR:")
        formatted = formatted.replace("DELETED", "🗑️ DELETED")
        formatted = formatted.replace("Welcome", "👋 Welcome")
        emails_text.insert('end', formatted + '\n')
        emails_text.see('end')
        emails_text.config(state='disabled')

    if gui_root:
        gui_root.after(0, _update)


def update_message_display(content, clear=False):
    """Thread-safe message display update"""
    def _update():
        if message_text is None:
            return
        message_text.config(state='normal')
        if clear:
            message_text.delete(1.0, 'end')
        formatted = content.replace("Message:", "💬 Message:")
        formatted = formatted.replace("Recording", "🎙️ Recording")
        formatted = formatted.replace("EMAIL SENT", "✅ EMAIL SENT")
        formatted = formatted.replace("EMAIL FAILED", "❌ EMAIL FAILED")
        message_text.insert('end', formatted + '\n')
        message_text.see('end')
        message_text.config(state='disabled')

    if gui_root:
        gui_root.after(0, _update)


def update_inbox_display(content, clear=False):
    """Thread-safe inbox display update"""
    def _update():
        if inbox_text is None:
            return
        inbox_text.config(state='normal')
        if clear:
            inbox_text.delete(1.0, 'end')
        formatted = content.replace("INBOX:", "📬 INBOX:")
        formatted = formatted.replace("From:", "👤 From:")
        formatted = formatted.replace("Subject:", "📋 Subject:")
        inbox_text.insert('end', formatted + '\n')
        inbox_text.see('end')
        inbox_text.config(state='disabled')

    if gui_root:
        gui_root.after(0, _update)


# -------------------- Voice Functions --------------------
def speak(text):
    """Thread-safe text-to-speech using tts_lock"""
    print(f"System: {text}")
    update_status(f"Speaking: {text}")
    with tts_lock:
        tts_engine.say(text)
        tts_engine.runAndWait()


def quick_listen(timeout=5, prompt=None):
    if prompt:
        speak(prompt)
    with sr.Microphone() as source:
        try:
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            update_status("🎤 Listening...")
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=timeout)
            text = recognizer.recognize_google(audio).lower().strip()
            print(f"User: {text}")
            update_status(f"User said: {text}")
            return text
        except sr.WaitTimeoutError:
            return ""
        except sr.UnknownValueError:
            return ""
        except Exception as e:
            print(f"Listen error: {e}")
            return ""


def listen_with_retry(timeout=6, max_retries=2, prompt=None):
    for attempt in range(max_retries):
        result = quick_listen(timeout, prompt if attempt == 0 else "Please speak again")
        if result:
            return result
        if attempt < max_retries - 1:
            speak("I didn't catch that.")
    return ""


def record_message():
    speak("Speak your message. Say 'stop' when done.")
    update_message_display("🎤 Recording message...", clear=True)

    full_message = ""
    silence_count = 0
    max_silence = 2

    while silence_count < max_silence:
        text = quick_listen(timeout=8)
        if text:
            if "stop" in text:
                remaining = text.replace("stop", "").strip()
                if remaining:
                    full_message += " " + remaining
                    update_message_display(f"📝 Message: {full_message}")
                break
            full_message += " " + text
            silence_count = 0
            update_message_display(f"📝 Message: {full_message}")
            speak("Got it. Continue or say stop.")
        else:
            silence_count += 1
            if silence_count == 1:
                speak("Still listening...")

    result = full_message.strip()
    if result:
        speak("Message recorded.")
        update_status("Message recorded successfully")
    else:
        speak("No message recorded.")
        update_status("No message was recorded")
    return result


# -------------------- Database --------------------
def init_database():
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT NOT NULL,
            face_data BLOB,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS emails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            from_email TEXT NOT NULL,
            to_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            content TEXT NOT NULL,
            sent_status TEXT DEFAULT 'sent',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS sent_emails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            to_email TEXT NOT NULL,
            subject TEXT NOT NULL,
            content TEXT NOT NULL,
            display_name TEXT,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS inbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender TEXT NOT NULL,
            subject TEXT NOT NULL,
            date TEXT NOT NULL,
            body TEXT NOT NULL,
            is_read INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    sample_users = [
        ('john', 'john.doe@gmail.com'),
        ('alice', 'alice.smith@yahoo.com'),
        ('mike', 'mike.jones@outlook.com'),
        ('sara', 'sara.wilson@hotmail.com'),
        ('david', 'david.brown@company.com')
    ]
    for username, em in sample_users:
        cursor.execute("INSERT OR IGNORE INTO users (username, email) VALUES (?, ?)", (username, em))

    sample_emails = [
        (1, 'john.doe@gmail.com', 'project.team@company.com', 'Project Update Meeting',
         'Hi team, we have a project update meeting tomorrow at 10 AM.'),
        (1, 'john.doe@gmail.com', 'client.abc@business.com', 'Proposal Submission',
         'Dear client, please find attached our proposal.'),
        (2, 'alice.smith@yahoo.com', 'marketing@firm.com', 'Campaign Launch',
         'The new marketing campaign is ready for launch next week.'),
        (2, 'alice.smith@yahoo.com', 'design.team@studio.com', 'Design Review',
         'We need to review the new designs for the client presentation.'),
        (3, 'mike.jones@outlook.com', 'developers@tech.com', 'Code Review',
         'The new feature code is ready for review.'),
        (4, 'sara.wilson@hotmail.com', 'finance@accounts.com', 'Invoice Payment',
         'Please process the invoice payment for the supplies.'),
        (5, 'david.brown@company.com', 'sales.team@division.com', 'Sales Targets',
         'Congratulations team! We have exceeded sales targets.'),
    ]
    for user_id, from_email, to_email, subject, content in sample_emails:
        cursor.execute('''
            INSERT OR IGNORE INTO emails (user_id, from_email, to_email, subject, content)
            VALUES (?, ?, ?, ?, ?)
        ''', (user_id, from_email, to_email, subject, content))

    conn.commit()
    conn.close()
    update_status("✅ Database initialized!")


# -------------------- Email Receiving --------------------
def save_email_to_inbox(sender, subject, date, body):
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO inbox (sender, subject, date, body)
        VALUES (?, ?, ?, ?)
    ''', (sender, subject, date, body))
    conn.commit()
    conn.close()


def fetch_emails_from_server():
    try:
        update_status("📬 Checking for new emails...")
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(RECEIVER_EMAIL, RECEIVER_PASSWORD)
        mail.select("inbox")

        status, messages = mail.search(None, 'UNSEEN')
        mail_ids = messages[0].split()
        new_emails_count = 0
        update_status(f"Found {len(mail_ids)} new emails to process")

        for num in mail_ids:
            try:
                status, msg_data = mail.fetch(num, "(RFC822)")
                for response_part in msg_data:
                    if isinstance(response_part, tuple):
                        msg = email.message_from_bytes(response_part[1])

                        subject_header = decode_header(msg["Subject"])
                        subject = ""
                        for part, encoding in subject_header:
                            if isinstance(part, bytes):
                                subject += part.decode(encoding if encoding else 'utf-8', errors='ignore')
                            else:
                                subject += str(part)

                        from_ = msg.get("From", "Unknown Sender")
                        date_ = msg.get("Date", "Unknown Date")

                        body = ""
                        if msg.is_multipart():
                            for part in msg.walk():
                                content_type = part.get_content_type()
                                content_disposition = str(part.get("Content-Disposition"))
                                if "attachment" in content_disposition:
                                    continue
                                if content_type == "text/plain":
                                    body_bytes = part.get_payload(decode=True)
                                    if body_bytes:
                                        body += body_bytes.decode('utf-8', errors='ignore')
                                elif content_type == "text/html" and not body:
                                    body_bytes = part.get_payload(decode=True)
                                    if body_bytes:
                                        html_content = body_bytes.decode('utf-8', errors='ignore')
                                        body = re.sub('<[^<]+?>', '', html_content)
                        else:
                            body_bytes = msg.get_payload(decode=True)
                            if body_bytes:
                                body = body_bytes.decode('utf-8', errors='ignore')

                        body = body.strip() or "[No content]"
                        save_email_to_inbox(from_, subject, date_, body)
                        new_emails_count += 1
                        update_status(f"✅ Saved email: {subject[:50]}...")
                        mail.store(num, '+FLAGS', '\\Seen')

            except Exception as e:
                update_status(f"⚠️ Error processing email: {str(e)}")
                continue

        mail.logout()

        if new_emails_count > 0:
            update_status(f"✅ Successfully fetched {new_emails_count} new emails!")
            if current_user:
                speak(f"You have {new_emails_count} new emails in your inbox!")
        else:
            update_status("📭 No new emails found")

        return new_emails_count

    except Exception as e:
        update_status(f"❌ Email fetch error: {str(e)}")
        return 0


def view_inbox_emails():
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT sender, subject, date, body, is_read
        FROM inbox
        ORDER BY created_at DESC
        LIMIT 20
    ''')
    emails = cursor.fetchall()
    conn.close()

    if not emails:
        update_inbox_display("📭 INBOX IS EMPTY\n\nNo emails found in your inbox.")
        return 0

    display_content = f"📬 INBOX: {len(emails)} RECEIVED EMAILS\n" + "=" * 80 + "\n\n"
    unread_count = 0

    for i, (sender, subject, date, body, is_read) in enumerate(emails, 1):
        status_icon = "📨" if is_read else "📩"
        if not is_read:
            unread_count += 1
        preview = body[:150] + "..." if len(body) > 150 else body
        display_content += f"{status_icon} EMAIL {i}:\n"
        display_content += f"👤 From: {sender}\n"
        display_content += f"📋 Subject: {subject}\n"
        display_content += f"🕒 Date: {date}\n"
        display_content += f"💬 Preview: {preview}\n"
        display_content += "-" * 80 + "\n\n"

    update_inbox_display(display_content)
    return unread_count


def extract_name_from_email(email_string):
    match = re.search(r'([^<]+)<([^>]+)>', email_string)
    if match:
        name = match.group(1).strip().replace('"', '').replace("'", "")
        return name if name else match.group(2)
    return email_string


def clean_text_for_speech(text):
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[^\w\s.,!?\-]', '', text)
    return text.strip()


def read_inbox_emails_voice():
    unread_count = view_inbox_emails()
    if unread_count == 0:
        speak("You have no new emails in your inbox.")
        return

    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT sender, subject, body
        FROM inbox
        WHERE is_read = 0
        ORDER BY created_at DESC
    ''')
    unread_emails = cursor.fetchall()
    conn.close()

    speak(f"You have {unread_count} unread emails. Reading them now.")

    for i, (sender, subject, body) in enumerate(unread_emails, 1):
        speak(f"Email {i} from {extract_name_from_email(sender)}")
        speak(f"Subject: {subject}")
        clean_body = clean_text_for_speech(body)
        if len(clean_body) > 200:
            clean_body = clean_body[:200] + "..."
        speak(f"Message: {clean_body}")
        if i < len(unread_emails):
            speak("Next email...")
            time.sleep(1)

    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('UPDATE inbox SET is_read = 1 WHERE is_read = 0')
    conn.commit()
    conn.close()
    speak("All emails have been marked as read.")


# -------------------- Background Email Fetching --------------------
def start_email_fetching():
    """✅ FIX 14: Session-ID based start so old loops from a previous
    login can never keep running (or double up) after a fresh login."""
    global current_fetch_session_id

    with fetch_session_lock:
        current_fetch_session_id += 1
        my_session = current_fetch_session_id

    email_fetch_event.set()

    def fetch_loop(session_id):
        while email_fetch_event.is_set() and session_id == current_fetch_session_id:
            try:
                new_emails = fetch_emails_from_server()
                if new_emails > 0 and current_user:
                    speak(f"You have {new_emails} new emails!")
            except Exception as e:
                update_status(f"⚠️ Background fetch error: {str(e)}")

            # Sleep in small chunks so a logout is noticed within ~1s instead of
            # waiting up to 60s for the full sleep to finish.
            for _ in range(60):
                if not (email_fetch_event.is_set() and session_id == current_fetch_session_id):
                    break
                time.sleep(1)

    fetch_thread = threading.Thread(target=fetch_loop, args=(my_session,), daemon=True)
    fetch_thread.start()
    update_status("🔄 Background email fetching started")


def stop_email_fetching():
    """✅ FIX 14: Bumping the session id invalidates any in-flight loop
    immediately, even if it's mid-sleep."""
    global current_fetch_session_id
    with fetch_session_lock:
        current_fetch_session_id += 1
    email_fetch_event.clear()
    update_status("🛑 Background email fetching stopped")


# -------------------- Email Sending --------------------
def send_real_email(receiver_email, subject, content, display_name=None):
    try:
        msg = MIMEMultipart()
        msg['From'] = f"{display_name} <{SENDER_EMAIL}>" if display_name else "Voice Email System"
        msg['To'] = receiver_email
        msg['Subject'] = subject
        msg.attach(MIMEText(content, 'plain'))

        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.send_message(msg)
        server.quit()

        log_email_to_database(receiver_email, subject, content, display_name)
        update_status(f"✅ Email sent to: {receiver_email}")
        return True

    except Exception as e:
        update_status(f"❌ Email failed: {str(e)}")
        return False


def log_email_to_database(receiver_email, subject, content, display_name):
    try:
        conn = sqlite3.connect('voice_email.db', check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO sent_emails (to_email, subject, content, display_name, sent_at)
            VALUES (?, ?, ?, ?, ?)
        ''', (receiver_email, subject, content, display_name or "Voice Email System", datetime.now()))
        conn.commit()
        conn.close()
    except Exception as e:
        update_status(f"⚠️ DB log error: {str(e)}")


# -------------------- Database Helpers --------------------
def get_all_users():
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT username, email FROM users")
    users = cursor.fetchall()
    conn.close()
    return users


def get_emails_by_user(username):
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT from_email, to_email, subject, content, emails.created_at
        FROM emails
        JOIN users ON emails.user_id = users.id
        WHERE users.username = ?
        ORDER BY emails.created_at DESC
    ''', (username,))
    emails = cursor.fetchall()
    conn.close()
    return emails


def get_emails_by_subject(username, subject_keyword):
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        SELECT from_email, to_email, subject, content, emails.created_at
        FROM emails
        JOIN users ON emails.user_id = users.id
        WHERE users.username = ? AND subject LIKE ?
        ORDER BY emails.created_at DESC
    ''', (username, f'%{subject_keyword}%'))
    emails = cursor.fetchall()
    conn.close()
    return emails


def delete_emails_by_subject(username, subject_keyword):
    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute('''
        DELETE FROM emails
        WHERE user_id IN (SELECT id FROM users WHERE username = ?)
        AND subject LIKE ?
    ''', (username, f'%{subject_keyword}%'))
    deleted_count = cursor.rowcount
    conn.commit()
    conn.close()
    return deleted_count


# -------------------- Face Recognition --------------------
def capture_face(username, max_attempts=3):
    for attempt in range(max_attempts):
        speak(f"Look at camera. Attempt {attempt + 1} of {max_attempts}")
        update_status(f"Face capture attempt {attempt + 1}")
        time.sleep(1)

        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            speak("Camera error.")
            return None

        time.sleep(1)
        ret, frame = cap.read()
        cap.release()

        if not ret:
            speak("Capture failed.")
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

        if face_cascade.empty():
            speak("Face detector not available.")
            return None

        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))

        if len(faces) > 0:
            faces = sorted(faces, key=lambda x: x[2] * x[3], reverse=True)
            x, y, w, h = faces[0]
            face_roi = cv2.resize(gray[y:y + h, x:x + w], (100, 100))
            face_bytes = pickle.dumps(face_roi)
            cv2.imwrite(f"{username}_face.jpg", face_roi)
            speak("Face captured successfully!")
            return face_bytes
        else:
            speak("No face detected. Please ensure good lighting.")

    speak("Face capture failed after multiple attempts.")
    return None


def recognize_face():
    speak("Starting face recognition. Please look at the camera.")
    update_status("Face recognition in progress...")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        speak("Camera error.")
        return None

    time.sleep(1)
    ret, frame = cap.read()
    cap.release()

    if not ret:
        speak("Failed to capture image.")
        return None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

    if face_cascade.empty():
        speak("Face detector error.")
        return None

    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))

    if len(faces) == 0:
        speak("No face detected. Please try again.")
        return None

    faces = sorted(faces, key=lambda x: x[2] * x[3], reverse=True)
    x, y, w, h = faces[0]
    current_face = cv2.resize(gray[y:y + h, x:x + w], (100, 100))

    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT username, face_data FROM users WHERE face_data IS NOT NULL")
    users = cursor.fetchall()
    conn.close()

    if not users:
        speak("No registered users with face data.")
        return None

    best_match = None
    best_score = float('inf')
    match_threshold = 1000

    for username, face_bytes in users:
        try:
            if face_bytes is None:
                continue
            stored_face = pickle.loads(face_bytes)
            if stored_face.shape != current_face.shape:
                stored_face = cv2.resize(stored_face, (100, 100))
            score = np.mean(np.abs(current_face.astype(float) - stored_face.astype(float)))
            if score < best_score and score < match_threshold:
                best_score = score
                best_match = username
        except Exception:
            continue

    if best_match:
        update_status(f"✅ Face recognized as: {best_match}")
        return best_match
    else:
        speak("Face not recognized. Please try registration.")
        return None


# -------------------- User Registration & Login --------------------
def register_user():
    speak("Starting registration process.")
    update_status("User registration started...")

    username = listen_with_retry(prompt="Please speak your username", timeout=6)
    if not username:
        speak("Registration cancelled.")
        return

    username = re.sub(r'[^a-zA-Z0-9]', '', username.lower())
    if not username:
        speak("Invalid username.")
        return

    conn = sqlite3.connect('voice_email.db', check_same_thread=False)
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
    if cursor.fetchone():
        speak("Username already taken.")
        conn.close()
        return

    speak("Please speak your email address")
    email_input = listen_with_retry(timeout=8)
    if not email_input:
        speak("Registration cancelled.")
        conn.close()
        return

    user_email = ''.join(filter(lambda x: x.isalnum() or x in ['@', '.', '-', '_'], email_input))
    if '@' not in user_email:
        user_email += '@gmail.com'

    speak("Now we will capture your face for login.")
    face_data = capture_face(username)

    if not face_data:
        speak("Face registration failed.")
        conn.close()
        return

    try:
        cursor.execute("INSERT INTO users (username, email, face_data) VALUES (?, ?, ?)",
                       (username, user_email, face_data))
        conn.commit()

        def send_welcome_async(target_email, uname):
            success = send_real_email(
                target_email,
                "Welcome to Voice Email System",
                f"Dear {uname}, welcome to Voice Email System! Your account has been created.",
                uname
            )
            if not success:
                update_status(f"⚠️ Welcome email failed to send to {target_email}")

        threading.Thread(target=send_welcome_async, args=(user_email, username), daemon=True).start()

        speak(f"Registration successful! Welcome {username}!")
        update_status(f"User {username} registered successfully!")

    except Exception as e:
        speak("Registration failed.")
        update_status(f"Registration error: {str(e)}")
    finally:
        conn.close()


def login_user(attempt=1, max_attempts=3):
    """Attempt counter prevents infinite recursion"""
    if attempt > max_attempts:
        speak("Too many failed login attempts. Returning to main menu.")
        return None

    speak("Starting face recognition login.")
    username = recognize_face()

    if username:
        speak(f"Welcome back {username}!")
        update_status(f"✅ Login successful! Welcome {username}")
        return username
    else:
        speak("Login failed. Would you like to try again?")
        retry = listen_with_retry(timeout=5)
        if "yes" in retry:
            return login_user(attempt + 1, max_attempts)
        else:
            speak("Login cancelled.")
            return None


# -------------------- Email Operations --------------------
def read_emails_flow():
    users = get_all_users()
    if not users:
        speak("No users found in database.")
        return

    speak(f"You have {len(users)} users. The users are: {', '.join([u[0] for u in users])}")
    username = listen_with_retry(prompt="Which user's emails would you like to read? Say the username.", timeout=6)
    if not username:
        speak("No username provided.")
        return

    matched_user = next((u[0] for u in users if username.lower() in u[0].lower()), None)
    if not matched_user:
        speak(f"User {username} not found.")
        return

    emails = get_emails_by_user(matched_user)
    if not emails:
        speak(f"No emails found for {matched_user}.")
        update_emails_display(f"No emails found for user: {matched_user}")
        return

    speak(f"{matched_user} has {len(emails)} emails. Reading all emails.")
    display_content = f"📧 EMAILS FOR: {matched_user.upper()} ({len(emails)} emails)\n" + "=" * 80 + "\n\n"

    for i, (from_email, to_email, subject, content, created_at) in enumerate(emails, 1):
        display_content += f"EMAIL {i}:\nFrom: {from_email}\nTo: {to_email}\nSubject: {subject}\nTime: {created_at}\nContent: {content}\n" + "-" * 80 + "\n\n"
        speak(f"Email {i}: From {from_email} to {to_email}")
        speak(f"Subject: {subject}")
        speak(f"Message: {content}")
        if i < len(emails):
            speak("Next email...")
            time.sleep(1)

    update_emails_display(display_content)
    speak("All emails read.")


def delete_emails_flow():
    users = get_all_users()
    if not users:
        speak("No users found in database.")
        return

    speak(f"You have {len(users)} users. The users are: {', '.join([u[0] for u in users])}")
    username = listen_with_retry(prompt="Which user's emails would you like to delete from? Say the username.", timeout=6)
    if not username:
        speak("No username provided.")
        return

    matched_user = next((u[0] for u in users if username.lower() in u[0].lower()), None)
    if not matched_user:
        speak(f"User {username} not found.")
        return

    subject_keyword = listen_with_retry(
        prompt="Which emails to delete? Say the subject or part of the subject.", timeout=7)
    if not subject_keyword:
        speak("No subject provided.")
        return

    emails_to_delete = get_emails_by_subject(matched_user, subject_keyword)
    if not emails_to_delete:
        speak(f"No emails found for {matched_user} with subject containing '{subject_keyword}'.")
        return

    speak(f"Found {len(emails_to_delete)} emails. Here are the subjects:")
    for i, (_, _, subject, _, _) in enumerate(emails_to_delete, 1):
        speak(f"Email {i}: {subject}")

    confirm = listen_with_retry(
        prompt="Are you sure you want to delete these emails? Say yes to confirm or no to cancel.", timeout=5)

    if confirm and "yes" in confirm:
        deleted_count = delete_emails_by_subject(matched_user, subject_keyword)
        speak(f"Deleted {deleted_count} emails for {matched_user}.")
        update_status(f"🗑️ Deleted {deleted_count} emails for {matched_user}")
        update_emails_display(f"🗑️ DELETED EMAILS FOR: {matched_user}\nSubject filter: '{subject_keyword}'\nTotal deleted: {deleted_count}")
    else:
        speak("Deletion cancelled.")
        update_status("Email deletion cancelled")


def send_email_flow():
    speak("Starting email composition.")
    update_status("📧 Email composition started...")

    to_email_input = listen_with_retry(
        prompt="Which email address do you want to send to? Speak the email address.", timeout=8)
    if not to_email_input:
        speak("No recipient email provided.")
        return

    to_email = ''.join(filter(lambda x: x.isalnum() or x in ['@', '.', '-', '_'], to_email_input))
    if '@' not in to_email:
        to_email += '@gmail.com'

    display_name = listen_with_retry(
        prompt="What display name should the receiver see? Speak the name.", timeout=6)
    if not display_name:
        display_name = "Voice Email System"

    subject = listen_with_retry(prompt="Speak the email subject", timeout=7)
    if not subject:
        speak("No subject provided.")
        return

    content = record_message()
    if not content:
        speak("No message content.")
        return

    confirm = listen_with_retry(
        prompt=f"Ready to send email to {to_email} from {display_name}? Say yes to send or no to cancel.",
        timeout=5)

    if confirm and "yes" in confirm:
        success = send_real_email(to_email, subject, content, display_name)
        if success:
            speak("Email sent successfully!")
            update_status(f"✅ Email sent to {to_email} as {display_name}")
            update_message_display(
                f"✅ EMAIL SENT SUCCESSFULLY!\n\nTo: {to_email}\nFrom: {display_name}\nSubject: {subject}\n\nMessage: {content}")
        else:
            speak("Email sending failed.")
            update_message_display(f"❌ EMAIL FAILED!\nTo: {to_email}\nSubject: {subject}")
    else:
        speak("Email cancelled.")
        update_status("Email composition cancelled")


def inbox_operations_flow():
    speak("Inbox operations. You can check new emails, read inbox, or view inbox.")
    while True:
        choice = listen_with_retry(
            prompt="Say: check emails, read inbox, view inbox, or back to menu", timeout=6)
        if not choice:
            continue
        if "check" in choice:
            new_count = fetch_emails_from_server()
            speak(f"Found {new_count} new emails!" if new_count > 0 else "No new emails.")
        elif "read" in choice:
            read_inbox_emails_voice()
        elif "view" in choice:
            unread_count = view_inbox_emails()
            speak(f"Inbox displayed with {unread_count} unread emails." if unread_count > 0 else "Inbox displayed.")
        elif "back" in choice or "menu" in choice:
            speak("Returning to main menu.")
            break
        else:
            speak("Please say check emails, read inbox, view inbox, or back to menu.")


def email_menu(username):
    global current_user
    current_user = username

    update_status(f"Email menu active for user: {username}")
    update_emails_display(
        f"👤 Welcome {username}!\n\nAvailable Commands:\n"
        "• 'send email' - Compose and send new email\n"
        "• 'read emails' - Read sent emails\n"
        "• 'delete emails' - Delete emails by subject\n"
        "• 'inbox' - Check and read received emails\n"
        "• 'logout' - Logout from current session"
    )
    start_email_fetching()

    while True:
        choice = listen_with_retry(
            prompt="Say: send email, read emails, delete emails, inbox, or logout", timeout=6)
        if not choice:
            continue
        if "send" in choice:
            send_email_flow()
        elif "read" in choice and "inbox" not in choice:
            read_emails_flow()
        elif "delete" in choice:
            delete_emails_flow()
        elif "inbox" in choice:
            inbox_operations_flow()
        elif "logout" in choice:
            speak("Logging out. Goodbye!")
            update_status(f"User {username} logged out")
            update_emails_display("👋 Logged out successfully.\n\nSay 'login' or 'register' to continue.")
            stop_email_fetching()
            current_user = None
            break
        else:
            speak("Please say send email, read emails, delete emails, inbox, or logout.")


# -------------------- Main --------------------
def main():
    global gui_root
    gui_root = init_gui()

    def run_voice_system():
        speak("Voice Email System starting!")
        update_status("🚀 System initialization complete!")
        update_status(f"📧 Receiving emails for: {RECEIVER_EMAIL}")
        init_database()

        while True:
            choice = listen_with_retry(prompt="Say 'login', 'register', or 'exit'", timeout=6)
            if not choice:
                continue
            if "login" in choice:
                username = login_user()
                if username:
                    email_menu(username)
            elif "register" in choice:
                register_user()
            elif "exit" in choice:
                speak("Goodbye! System shutting down.")
                update_status("🛑 System shutdown initiated...")
                stop_email_fetching()
                time.sleep(2)
                # ✅ FIX 15: quit() now routed through the main thread via after(),
                # consistent with every other GUI mutation in this app.
                gui_root.after(0, gui_root.quit)
                break
            else:
                speak("Please say login, register, or exit.")

    voice_thread = threading.Thread(target=run_voice_system, daemon=True)
    voice_thread.start()

    gui_root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        speak("System stopped by user.")
        stop_email_fetching()
    except Exception as e:
        print(f"Error: {e}")
        stop_email_fetching()
