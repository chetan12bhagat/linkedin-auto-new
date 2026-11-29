# LinkedIn Auto New (Easy Apply Automation Bot) 🚀

An automated LinkedIn Easy Apply bot featuring a full-stack dashboard (Flask + React / Vite). The bot automatically navigates LinkedIn job listings, answers dynamic multi-step form questions (radio buttons, select dropdowns, CTC / compensation, work authorization, experience, phone numbers), uploads resumes, and submits job applications.

---

## ✨ Features

- **Automated LinkedIn Easy Apply**: Automatically searches jobs and completes multi-step application forms.
- **Dynamic Question Answering**: Intelligently responds to common questions (Yes/No, work authorization, experience, salary expectations).
- **Persistent Profile & Session Support**: Reuses Chrome session data to avoid repeated logins and CAPTCHA hurdles.
- **Modern Web Dashboard**: Real-time log streaming, application statistics (applied, skipped, failed), and profile management.
- **Customizable Job Filters**: Filter by keywords, location, experience level, job type, and date posted.

---

## 🛠️ Architecture

- **Backend**: Python 3, Flask, Selenium WebDriver (`server.py`, `linkedin_bot.py`)
- **Frontend**: React, Vite, Lucide Icons, Tailwind CSS (`ui/`)

---

## 🚀 Getting Started

### 1. Prerequisites
- Python 3.9+
- Node.js 18+ and npm
- Google Chrome browser installed

### 2. Backend Setup
```bash
# Clone the repository
git clone https://github.com/chetan12bhagat/linkedin-auto-new.git
cd linkedin-auto-new

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Create your profile configuration
cp profiles.example.json profiles.json
```
Edit `profiles.json` with your details (name, email, password, phone, experience, resume).

### 3. Frontend Setup
```bash
cd ui
npm install
cd ..
```

### 4. Running the Application

You can use the startup script:
```bash
# On macOS / Linux
chmod +x start.sh
./start.sh

# On Windows
START.bat
```

Or run services manually in two terminals:

**Terminal 1 (Flask API Backend - Port 5001):**
```bash
source .venv/bin/activate
python3 server.py
```

**Terminal 2 (React Vite Frontend - Port 5173):**
```bash
cd ui
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) in your browser.

---

## 🛡️ Privacy & Security Note
Never commit your `profiles.json`, `.chrome_profile/`, or `uploads/` to version control. The included `.gitignore` already protects these paths.

---

## 📄 License
MIT License
