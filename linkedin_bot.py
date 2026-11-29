"""
LinkedIn Easy Apply Automation Bot
Uses Selenium to automate LinkedIn job applications
"""

import json
import time
import os
import sys
import logging
import traceback
from pathlib import Path
from typing import Optional

from selenium import webdriver # type: ignore
from selenium.webdriver.common.by import By # type: ignore
from selenium.webdriver.common.keys import Keys # type: ignore
from selenium.webdriver.chrome.service import Service # type: ignore
from selenium.webdriver.chrome.options import Options # type: ignore
from selenium.webdriver.support.ui import WebDriverWait, Select # type: ignore
from selenium.webdriver.support import expected_conditions as EC # type: ignore
from selenium.common.exceptions import ( # type: ignore
    TimeoutException, NoSuchElementException, ElementNotInteractableException,
    StaleElementReferenceException
)
from webdriver_manager.chrome import ChromeDriverManager # type: ignore

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('linkedin_bot.log', mode='a')
    ]
)
logger = logging.getLogger(__name__)


class LinkedInBot:
    def __init__(self, profile: dict, status_callback=None):
        self.profile = profile
        self.filters = {}
        self.status_callback = status_callback or (lambda msg, level="info": None)
        self.driver: webdriver.Chrome = None # type: ignore
        self.wait: WebDriverWait = None # type: ignore
        self.applied_jobs = []
        self.failed_jobs = []
        self.skipped_jobs = []

    def emit(self, message: str, level: str = "info"):
        logger.info(f"[{level.upper()}] {message}")
        self.status_callback(message, level)

    def setup_driver(self):
        """Initialize Chrome WebDriver"""
        driver = self.driver
        if driver is not None:
            try:
                _ = driver.current_url
                self.emit("Browser already running")
                return
            except:
                self.emit("Browser stale, restarting...")
                try:
                    driver.quit()
                except:
                    pass
                self.driver = None

        self.emit("🚀 Starting Chrome browser...")
        try:
            options = Options()
            options.add_argument("--start-maximized")
            options.add_argument("--window-size=1920,1080")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            options.add_argument("--disable-notifications")

            # User data dir to persist session & cookies across runs
            user_data = self.profile.get("chrome_profile_path", "")
            if not user_data or not os.path.exists(user_data):
                user_data = os.path.abspath(os.path.join(os.path.dirname(__file__), ".chrome_profile"))
                os.makedirs(user_data, exist_ok=True)
            options.add_argument(f"--user-data-dir={user_data}")

            new_driver = None
            try:
                # 1. Try Selenium's built-in manager
                new_driver = webdriver.Chrome(options=options)
            except Exception as e_builtin:
                logger.warning(f"Selenium Manager failed: {e_builtin}. Trying ChromeDriverManager fallback...")
                try:
                    driver_path = ChromeDriverManager().install()
                    if not driver_path.endswith("chromedriver"):
                        driver_dir = os.path.dirname(driver_path)
                        cd_path = os.path.join(driver_dir, "chromedriver")
                        if os.path.exists(cd_path):
                            driver_path = cd_path
                    if os.path.exists(driver_path):
                        os.chmod(driver_path, 0o755)
                        service = Service(executable_path=driver_path)
                        new_driver = webdriver.Chrome(service=service, options=options)
                    else:
                        raise e_builtin
                except Exception as e_wdm:
                    logger.warning(f"ChromeDriverManager failed: {e_wdm}")
                    raise e_builtin

            if new_driver is None:
                raise Exception("WebDriver initialization returned None")
            
            self.driver = new_driver
            try:
                new_driver.maximize_window()
            except:
                pass
            self.wait = WebDriverWait(new_driver, 15)
            self.emit("✅ Chrome browser launched successfully", "success")
        except Exception as e:
            self.emit(f"❌ Failed to launch Chrome: {str(e)}", "error")
            self.driver = None
            self.wait = None
            raise

    def _find_email_field(self):
        driver: webdriver.Chrome = self.driver # type: ignore
        selectors = [
            (By.CSS_SELECTOR, "input[type='email']"),
            (By.CSS_SELECTOR, "input[autocomplete*='username']"),
            (By.ID, "username"),
            (By.ID, "session_key"),
            (By.NAME, "session_key"),
            (By.CSS_SELECTOR, "input#username"),
            (By.CSS_SELECTOR, "input#session_key"),
            (By.CSS_SELECTOR, "input[name='session_key']"),
        ]
        for by, sel in selectors:
            try:
                elems = driver.find_elements(by, sel)
                for el in elems:
                    if el.is_displayed():
                        return el
            except:
                continue
        return None

    def _find_password_field(self):
        driver: webdriver.Chrome = self.driver # type: ignore
        selectors = [
            (By.CSS_SELECTOR, "input[type='password']"),
            (By.ID, "password"),
            (By.ID, "session_password"),
            (By.NAME, "session_password"),
        ]
        for by, sel in selectors:
            try:
                elems = driver.find_elements(by, sel)
                for el in elems:
                    if el.is_displayed():
                        return el
            except:
                continue
        return None

    def login(self):
        """Login to LinkedIn"""
        driver: webdriver.Chrome = self.driver # type: ignore
        wait: WebDriverWait = self.wait # type: ignore
        if driver is None or wait is None:
            self.emit("❌ Browser not initialized", "error")
            return False
            
        self.emit("🔐 Navigating to LinkedIn...")
        driver.get("https://www.linkedin.com/login")
        time.sleep(2)

        # 1. Check if already logged in (e.g. from saved session)
        if any(x in driver.current_url for x in ["feed", "mynetwork", "jobs"]):
            self.emit("✅ Already logged in to LinkedIn!", "success")
            return True

        # 2. Check for Cloudflare / bot challenge or wait for fields
        self.emit("⏳ Checking login page and locating credentials fields...", "info")
        
        email_field = None
        start_time = time.time()
        notified_challenge = False
        while time.time() - start_time < 60:
            current_url = driver.current_url
            if any(x in current_url for x in ["feed", "mynetwork", "jobs"]):
                self.emit("✅ Successfully logged into LinkedIn!", "success")
                return True

            if ("Just a moment" in driver.title or "challenge" in current_url) and not notified_challenge:
                self.emit("⚠️ Cloudflare challenge / security check detected. Please complete it directly in the open Chrome browser window!", "warning")
                notified_challenge = True

            email_field = self._find_email_field()
            if email_field:
                break
            time.sleep(2)

        if not email_field:
            if any(x in driver.current_url for x in ["feed", "mynetwork", "jobs"]):
                self.emit("✅ Successfully logged into LinkedIn!", "success")
                return True
            self.emit("❌ Login fields not found. (If a verification check was shown in Chrome, please complete it).", "error")
            return False

        # 3. Enter credentials
        try:
            self.emit("⌨️ Typing email and password...", "info")
            email_field.clear()
            email_field.send_keys(self.profile["email"])
            time.sleep(0.5)

            password_field = self._find_password_field()
            if not password_field:
                self.emit("❌ Password field not found", "error")
                return False

            password_field.clear()
            password_field.send_keys(self.profile["password"])
            time.sleep(0.5)
            
            self.emit("🖱️ Submitting credentials to sign in...", "info")
            password_field.send_keys(Keys.RETURN)
            time.sleep(1)

            # If still on login page, also try clicking the exact 'Sign in' button explicitly
            if "login" in driver.current_url:
                for btn in driver.find_elements(By.TAG_NAME, "button"):
                    try:
                        txt = btn.text.strip().lower()
                        if txt in ["sign in", "agree & sign in"] and btn.is_displayed():
                            btn.click()
                            break
                    except:
                        continue

            self.emit("⏳ Credentials submitted, checking login status...", "info")
            
            # Wait for login completion, security check, or OTP (up to 180 seconds for user action)
            login_start = time.time()
            notified_checkpoint = False
            while time.time() - login_start < 180:
                time.sleep(2)
                current_url = driver.current_url
                if any(x in current_url for x in ["feed", "mynetwork", "jobs"]):
                    self.emit("✅ Successfully logged into LinkedIn!", "success")
                    return True

                # Check for explicit errors on page
                for err in driver.find_elements(By.CSS_SELECTOR, "#error-for-username, #error-for-password, div[role='alert'], .alert-content"):
                    if err.is_displayed() and err.text.strip():
                        err_text = err.text.strip()
                        self.emit(f"❌ Login error from LinkedIn: {err_text}", "error")
                        return False

                # Check for Security Checkpoint / CAPTCHA / OTP
                page_source_lower = driver.page_source.lower()
                is_checkpoint = ("checkpoint" in current_url or 
                                 "challenge" in current_url or 
                                 "quick security check" in page_source_lower or 
                                 "protect your account" in page_source_lower or
                                 "verification" in page_source_lower)
                if is_checkpoint and not notified_checkpoint:
                    self.emit("⚠️ LinkedIn triggered a 'Quick Security Check' / Verification in Chrome. Please complete it directly in the open Chrome window!", "warning")
                    notified_checkpoint = True

            self.emit("❌ Login timed out. Please complete any verification or 2FA in the browser.", "error")
            return False

        except Exception as e:
            self.emit(f"❌ Login error: {str(e)}", "error")
            return False

    def search_jobs(self, job_title: str, location: str, filters: dict):
        """Search for jobs on LinkedIn"""
        self.filters = filters or {}
        self.emit(f"🔍 Searching for '{job_title}' jobs in '{location}'...")

        # Build search URL
        base_url = "https://www.linkedin.com/jobs/search-results/?"
        search_query = f"{job_title} {location}".strip() if location else job_title
        params = f"keywords={search_query.replace(' ', '%20')}&f_AL=true"

        # Experience level filter
        exp_level = self.filters.get("experience_level", "")
        exp_map = {
            "internship": "1",
            "entry": "2",
            "associate": "3",
            "mid-senior": "4",
            "director": "5",
            "executive": "6"
        }
        if exp_level and exp_level in exp_map:
            params += f"&f_E={exp_map[exp_level]}"

        # Job type filter
        job_type = self.filters.get("job_type", "")
        type_map = {
            "full-time": "F",
            "part-time": "P",
            "contract": "C",
            "temporary": "T",
            "internship": "I",
            "volunteer": "V"
        }
        if job_type and job_type in type_map:
            params += f"&f_JT={type_map[job_type]}"

        # Date posted filter
        date_posted = self.filters.get("date_posted", "")
        date_map = {
            "past_1h": "r3600",
            "past_24h": "r86400",
            "past_week": "r604800",
            "past_month": "r2592000"
        }
        if date_posted and date_posted in date_map:
            params += f"&f_TPR={date_map[date_posted]}"

        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None:
            self.emit("❌ Browser not initialized", "error")
            return False
            
        driver.get(base_url + params)
        self.emit(f"🌐 Loaded: {driver.current_url}")
        self.emit("⏳ Waiting for search results to load...")
        time.sleep(5)  # Give AJAX more time
        
        # Check if no results found
        no_results_selectors = [".jobs-search-no-results-banner", ".jobs-search-two-pane__no-results-banner"]
        for sel in no_results_selectors:
            if driver.find_elements(By.CSS_SELECTOR, sel):
                self.emit("⚠️ LinkedIn reports: No jobs found for this search.", "warning")
                return False

        self.emit(f"✅ Job search results loaded", "success")
        return True

    def _fetch_cards(self):
        """Fetch active job cards on current search results page"""
        if not self.driver: return []
        selectors = [
            "[data-view-name='job-search-job-card']",
            "li[data-occludable-job-id]",
            "div.job-card-container",
            ".jobs-search-results-list__item"
        ]
        seen_texts = set()
        unique_cards = []
        for selector in selectors:
            try:
                elements = self.driver.find_elements(By.CSS_SELECTOR, selector)
                logger.info(f"_fetch_cards checking '{selector}': found {len(elements)} elements")
                for el in elements:
                    try:
                        txt = (el.text or el.get_attribute("innerText") or el.get_attribute("textContent") or "").strip()
                        # Must look like a job card (title/company)
                        if len(txt) > 15:
                            first_line = txt.split('\n')[0].strip() if '\n' in txt else txt[:40]
                            if first_line not in seen_texts:
                                seen_texts.add(first_line)
                                unique_cards.append(el)
                    except:
                        continue
                if unique_cards:
                    logger.info(f"_fetch_cards returning {len(unique_cards)} unique cards from '{selector}'")
                    break
            except Exception as e_sel:
                logger.info(f"_fetch_cards selector '{selector}' error: {e_sel}")
                continue
        return unique_cards

    def get_job_listings(self, max_jobs: int = 20):
        """Collect job listing elements"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return []
        
        self.emit(f"📋 Collecting up to {max_jobs} job listings...")
        
        # Wait for job cards to appear
        job_cards = []
        for _ in range(12):
            job_cards = self._fetch_cards()
            if job_cards:
                break
            time.sleep(1)

        if not job_cards:
            self.emit("⚠️ Could not find job listings on page.", "warning")
            return []

        # Scroll to load more cards
        try:
            scroll_times = 4 if max_jobs <= 15 else (8 if max_jobs <= 30 else 15)
            for _ in range(scroll_times):
                if len(job_cards) >= max_jobs:
                    break
                driver.execute_script("window.scrollBy(0, 800);")
                time.sleep(1)
                found = self._fetch_cards()
                if len(found) > len(job_cards):
                    job_cards = found
        except Exception as e:
            logger.debug(f"Scroll error: {e}")

        self.emit(f"📌 Found {len(job_cards)} job listings", "info")
        return job_cards[:max_jobs]

    def apply_to_job(self, job_card):
        """Click on a job and attempt Easy Apply"""
        driver = self.driver
        if driver is None: return False

        try:
            # Extract basic title and company from card text as fallback
            card_text = ""
            try:
                card_text = job_card.text.strip()
            except:
                pass
            lines = [l.strip() for l in card_text.split('\n') if l.strip()]
            job_title = lines[0] if lines else "Unknown Position"
            company = lines[1] if len(lines) > 1 else "Unknown Company"
            if job_title.lower() in ["promoted", "actively hiring", "easy apply", "viewed"] and len(lines) > 1:
                job_title = lines[1]
                company = lines[2] if len(lines) > 2 else "Unknown Company"

            # Dismiss any lingering previous modal before clicking card
            self._dismiss_modal()

            # Robust click with retry for staleness - click interactive element inside card
            for _ in range(2):
                try:
                    clickable = None
                    try:
                        clickable = job_card.find_element(By.CSS_SELECTOR, "div[role='button']")
                    except:
                        try:
                            clickable = job_card.find_element(By.TAG_NAME, 'a')
                        except:
                            clickable = job_card
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", clickable)
                    time.sleep(0.5)
                    try:
                        driver.execute_script("arguments[0].click();", clickable)
                    except:
                        clickable.click()
                    break
                except StaleElementReferenceException:
                    self.emit("⚠️ Card became stale during click. Trying to pick it again...", "warning")
                    return "stale"
            
            time.sleep(2.5)

            # Extract job details from right-hand details pane
            details_selectors = {
                "title": ["[data-view-name*='title']", "h1.job-details-jobs-unified-top-card__job-title", "h1", "h2.t-24", ".jobs-unified-top-card__job-title"],
                "company": ["[data-view-name*='company']", "a[href*='/company/']", "div.job-details-jobs-unified-top-card__company-name", ".jobs-unified-top-card__company-name", "a.app-aware-link"]
            }
            
            for sel in details_selectors["title"]:
                try:
                    t = driver.find_element(By.CSS_SELECTOR, sel).text.strip()
                    if t and len(t) > 2:
                        job_title = t
                        break
                except: continue

            for sel in details_selectors["company"]:
                try:
                    c = driver.find_element(By.CSS_SELECTOR, sel).text.strip()
                    if c and len(c) > 1:
                        company = c
                        break
                except: continue

            self.emit(f"📌 Viewing: {job_title} at {company}")

            # --- Applicant Count Check ---
            try:
                applicant_text = ""
                count_selectors = [
                    ".jobs-unified-top-card__applicant-count",
                    ".jobs-unified-top-card__subtitle-item",
                    ".jobs-details-premium-insight__content-container span",
                    "span.t-black--light.mt2"
                ]
                
                for sel in count_selectors:
                    try:
                        elements = driver.find_elements(By.CSS_SELECTOR, sel)
                        for el in elements:
                            txt = el.text.strip().lower()
                            if "applicant" in txt:
                                applicant_text = txt
                                break
                        if applicant_text: break
                    except: continue

                if applicant_text:
                    self.emit(f"📊 Applicants: {applicant_text}")
                    if self.filters.get("under_10_applicants"):
                        import re
                        nums = re.findall(r'\d+', applicant_text)
                        if nums:
                            count = int(nums[0])
                            if count > 10 or "over" in applicant_text:
                                self.emit(f"⏭️ Skipping: {job_title} has {applicant_text} (> 10)", "warning")
                                self.skipped_jobs.append({"title": job_title, "company": company, "reason": f"Too many: {applicant_text}"})
                                return False
            except Exception as e:
                logger.debug(f"Applicant check failed: {str(e)}")
            # ------------------------------

            # Look for Easy Apply button
            easy_apply_btn = None
            selectors = [
                "[data-view-name='job-apply-button']",
                "button.jobs-apply-button",
                "button[aria-label*='Easy Apply']",
                ".jobs-apply-button--top-card",
                "button[data-control-name='jobdetails_topcard_inapply']"
            ]

            for selector in selectors:
                try:
                    btns = driver.find_elements(By.CSS_SELECTOR, selector)
                    for btn in btns:
                        if btn.is_displayed():
                            txt = btn.text.strip().lower()
                            aria = (btn.get_attribute("aria-label") or "").lower()
                            if "easy apply" in txt or "easy apply" in aria:
                                easy_apply_btn = btn
                                break
                    if easy_apply_btn: break
                except:
                    continue

            if not easy_apply_btn:
                self.emit(f"⏭️ Skipping (no Easy Apply): {job_title} at {company}", "warning")
                self.skipped_jobs.append({"title": job_title, "company": company, "reason": "No Easy Apply"})
                return False

            self.emit(f"✨ Attempting Easy Apply: {job_title} at {company}")
            try:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", easy_apply_btn)
                time.sleep(0.5)
                easy_apply_btn.click()
            except:
                pass
            time.sleep(1.5)
            if not self._get_modal():
                try:
                    driver.execute_script("arguments[0].click();", easy_apply_btn)
                except:
                    pass
            time.sleep(2)

            # Fill out the application form
            success = self.fill_application_form(job_title, company)

            if success:
                self.applied_jobs.append({"title": job_title, "company": company})
                self.emit(f"✅ Successfully applied: {job_title} at {company}", "success")
            else:
                self.failed_jobs.append({"title": job_title, "company": company, "reason": "Form fill failed"})

            return success

        except Exception as e:
            self.emit(f"❌ Error applying to job: {str(e)}", "error")
            logger.debug(traceback.format_exc())
            return False

    def _get_modal(self):
        """Helper to get currently active apply modal/dialog"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return None
        selectors = [
            "[data-view-name='unified-apply']",
            "[role='dialog']",
            "div.jobs-easy-apply-modal",
            "div.artdeco-modal",
            "div[aria-modal='true']"
        ]
        for sel in selectors:
            try:
                elems = driver.find_elements(By.CSS_SELECTOR, sel)
                for el in elems:
                    if el.is_displayed():
                        return el
                if elems:
                    return elems[0]
            except:
                continue
        return None

    def _dismiss_modal(self):
        """Safely close/dismiss the application modal"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        try:
            for sel in ["button[aria-label*='Dismiss']", "[data-view-name*='dismiss']", "button.artdeco-modal__dismiss"]:
                btns = driver.find_elements(By.CSS_SELECTOR, sel)
                for b in btns:
                    try:
                        driver.execute_script("arguments[0].click();", b)
                        time.sleep(1)
                        for d in driver.find_elements(By.TAG_NAME, "button"):
                            if "discard" in d.text.strip().lower():
                                driver.execute_script("arguments[0].click();", d)
                                break
                        return
                    except:
                        continue
        except:
            pass

    def _scroll_modal(self, modal):
        """Scroll modal container to load all dynamic fields and make them visible"""
        driver = self.driver
        if not driver or not modal: return
        try:
            scrollables = modal.find_elements(
                By.CSS_SELECTOR,
                "[data-testid='lazy-column'], [data-component-type='LazyColumn'], .artdeco-modal__content, div[class*='overflow-y-auto'], div[class*='overflow']"
            )
            container = scrollables[0] if scrollables else modal
            # Smooth scroll down to bottom and back to top to ensure all lazy elements mount
            driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight * 0.4;", container)
            time.sleep(0.3)
            driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight;", container)
            time.sleep(0.3)
            driver.execute_script("arguments[0].scrollTop = 0;", container)
            time.sleep(0.2)
        except:
            pass

    def fill_application_form(self, job_title: str, company: str, max_steps: int = 10):
        """Fill out the Easy Apply multi-step form"""
        step = 0
        if self.driver is None:
            return False
            
        driver: webdriver.Chrome = self.driver # type: ignore

        while step < max_steps:
            if getattr(self, "stopped", False):
                break
            step += 1
            self.emit(f"📝 Filling form step {step} for {job_title}...")
            time.sleep(1)

            # Check if modal is open (wait up to 5 seconds)
            modal = None
            for _ in range(5):
                modal = self._get_modal()
                if modal: break
                time.sleep(1)

            if not modal:
                self.emit("⚠️ Application modal closed unexpectedly", "warning")
                break

            # 1. Scroll container to ensure all elements are rendered
            self._scroll_modal(modal)

            # 2. Fill text inputs
            self._fill_text_fields()

            # 3. Fill phone number
            self._fill_phone_fields()

            # 4. Handle select dropdowns (select Yes on yes/no)
            self._fill_select_fields()

            # 5. Handle radio buttons (select Yes on yes/no)
            self._fill_radio_fields()

            # 6. Handle checkboxes
            self._fill_checkbox_fields()

            # 7. Upload resume if prompted
            self._upload_resume()

            # 8. Scroll to bottom of modal so Next/Review/Submit is in full view
            try:
                scrollables = modal.find_elements(
                    By.CSS_SELECTOR,
                    "[data-testid='lazy-column'], [data-component-type='LazyColumn'], .artdeco-modal__content, div[class*='overflow']"
                )
                container = scrollables[0] if scrollables else modal
                driver.execute_script("arguments[0].scrollTop = arguments[0].scrollHeight;", container)
            except:
                pass
            time.sleep(1)

            # Try to click Next or Submit
            action = self._click_next_or_submit()

            if action == "submitted":
                self.emit(f"🎉 Application SUBMITTED for {job_title} at {company}!", "success")
                time.sleep(2)
                self._dismiss_modal()
                return True
            elif action == "error":
                self.emit(f"❌ Could not proceed with form", "error")
                self._dismiss_modal()
                return False

        return False

    def _fill_text_fields(self):
        """Fill text input fields in the form"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            inputs = modal.find_elements(
                By.CSS_SELECTOR,
                "input[type='text'], input[type='email'], input[type='tel'], input[type='number'], textarea"
            )
            for inp in inputs:
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", inp)
                    label_text = self._get_field_label(inp).lower()
                    current_val = inp.get_attribute("value") or ""

                    if current_val and current_val.strip() and "@" not in current_val:
                        if not any(key in label_text for key in ["phone", "email"]):
                            continue

                    value = self._get_answer_for_field(label_text)
                    if not value and (inp.get_attribute("required") or not current_val):
                        if any(k in label_text for k in ["ctc", "salary", "compensation", "package", "rate"]):
                            value = str(self.profile.get("expected_salary") or "800000")
                        elif any(k in label_text for k in ["notice", "joining", "day"]):
                            value = "15"
                        elif any(k in label_text for k in ["year", "experience", "how many"]):
                            value = str(self.profile.get("years_experience") or "2")
                        else:
                            value = "2"

                    if value:
                        try:
                            inp.clear()
                        except: pass
                        inp.send_keys(Keys.COMMAND + "a")
                        inp.send_keys(Keys.CONTROL + "a")
                        inp.send_keys(Keys.BACKSPACE)
                        inp.send_keys(value)
                        time.sleep(0.2)
                except:
                    continue
        except:
            pass

    def _fill_phone_fields(self):
        """Fill phone number fields"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            phone_inputs = modal.find_elements(
                By.CSS_SELECTOR,
                "input[type='tel'], input[name*='phone'], input[id*='phone']"
            )
            for inp in phone_inputs:
                try:
                    if not inp.get_attribute("value"):
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", inp)
                        inp.clear()
                        inp.send_keys(self.profile.get("phone", ""))
                except:
                    continue
        except:
            pass

    def _fill_select_fields(self):
        """Handle select dropdown fields - pick 'Yes' for Yes/No questions"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            selects = modal.find_elements(By.TAG_NAME, "select")
            for sel in selects:
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", sel)
                    select = Select(sel)
                    label_text = self._get_field_label(sel).lower()
                    options = [o.text for o in select.options]

                    # Priority 1: If Yes/No dropdown, ALWAYS select Yes as requested by user
                    yes_opt = next((o for o in options if o.strip().lower() in ["yes", "true", "i agree", "agree", "authorized"]), None)
                    if yes_opt:
                        select.select_by_visible_text(yes_opt)
                        continue

                    if select.first_selected_option.text.strip() in ["Select an option", "", "-- Select --"]:
                        answer = self._get_select_answer(label_text, options)
                        if answer:
                            select.select_by_visible_text(answer)
                        else:
                            for opt in select.options:
                                if opt.text.strip() and opt.text not in ["Select an option", "-- Select --"]:
                                    select.select_by_visible_text(opt.text)
                                    break
                except:
                    continue
        except:
            pass

    def _fill_radio_fields(self):
        """Handle radio button questions and click 'Yes' for Yes/No questions"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            radios = modal.find_elements(By.CSS_SELECTOR, "input[type='radio']")
            groups = {}
            for r in radios:
                try:
                    name = r.get_attribute("name") or "default"
                    groups.setdefault(name, []).append(r)
                except:
                    continue

            for name, group_radios in groups.items():
                try:
                    if any(r.is_selected() for r in group_radios):
                        continue

                    # Look for the radio that corresponds to "Yes"
                    yes_radio = None
                    for r in group_radios:
                        try:
                            rid = r.get_attribute("id") or ""
                            r_texts = []
                            if rid:
                                for l in modal.find_elements(By.CSS_SELECTOR, f"label[for='{rid}']"):
                                    r_texts.append(l.text)
                            try:
                                r_texts.append(r.find_element(By.XPATH, "..").text)
                            except: pass
                            try:
                                r_texts.append(r.find_element(By.XPATH, "./ancestor::div[contains(@class, 'ekf')][1]").text)
                            except: pass
                            try:
                                r_texts.append(r.find_element(By.XPATH, "./ancestor::*[self::label or @role='radio'][1]").text)
                            except: pass

                            combined = " ".join(r_texts).lower()
                            if "yes" in combined or "true" in combined:
                                yes_radio = r
                                break
                        except:
                            continue

                    # Default to yes_radio if found, otherwise first radio
                    target = yes_radio if yes_radio is not None else group_radios[0]
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target)
                    time.sleep(0.2)
                    try:
                        target.click()
                    except:
                        driver.execute_script("arguments[0].click();", target)
                    time.sleep(0.2)
                except:
                    continue

            # Also check div[role='radio']
            div_radios = modal.find_elements(By.CSS_SELECTOR, "div[role='radio']")
            for dr in div_radios:
                try:
                    is_checked = dr.get_attribute("aria-checked") == "true"
                    if is_checked:
                        continue
                    dr_text = dr.text.lower()
                    aria_lbl = (dr.get_attribute("aria-label") or "").lower()
                    if "yes" in dr_text or "yes" in aria_lbl:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", dr)
                        time.sleep(0.2)
                        try:
                            dr.click()
                        except:
                            driver.execute_script("arguments[0].click();", dr)
                        time.sleep(0.2)
                except:
                    continue
        except:
            pass

    def _fill_checkbox_fields(self):
        """Handle required or consent checkboxes in form"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            checkboxes = modal.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
            for cb in checkboxes:
                try:
                    if not cb.is_displayed():
                        continue
                    is_required = cb.get_attribute("required") or cb.get_attribute("aria-required") == "true"
                    if is_required and not cb.is_selected():
                        try:
                            cb.click()
                        except:
                            driver.execute_script("arguments[0].click();", cb)
                except:
                    continue
        except:
            pass

    def _upload_resume(self):
        """Upload resume if file input is present"""
        resume_path = self.profile.get("resume_path", "")
        if not resume_path or not os.path.exists(resume_path):
            base_name = os.path.basename(str(resume_path).replace("\\", "/"))
            local_uploads = os.path.join(os.path.dirname(__file__), "uploads", base_name)
            if os.path.exists(local_uploads):
                resume_path = local_uploads
            else:
                return

        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return
        modal = self._get_modal() or driver
        try:
            file_inputs = modal.find_elements(By.CSS_SELECTOR, "input[type='file']")
            for file_input in file_inputs:
                try:
                    file_input.send_keys(resume_path)
                    self.emit(f"📎 Resume uploaded: {os.path.basename(resume_path)}", "success")
                    time.sleep(2)
                except:
                    continue
        except:
            pass

    def _get_field_label(self, element) -> str:
        """Get label text for a form element"""
        driver: webdriver.Chrome = self.driver # type: ignore
        if driver is None: return ""
        aria = element.get_attribute("aria-label") or ""
        if aria.strip(): return aria.strip()

        ph = element.get_attribute("placeholder") or ""
        if ph.strip(): return ph.strip()

        try:
            elem_id = element.get_attribute("id")
            if elem_id:
                label = driver.find_element(By.CSS_SELECTOR, f"label[for='{elem_id}']")
                if label.text.strip(): return label.text.strip()
        except:
            pass

        try:
            parent = element.find_element(By.XPATH, "..")
            lbl = parent.find_element(By.TAG_NAME, "label")
            if lbl.text.strip(): return lbl.text.strip()
        except:
            pass

        try:
            container = element.find_element(By.XPATH, "./ancestor::div[contains(@class, 'ekf')][2]")
            lines = [l.strip() for l in container.text.split('\n') if l.strip()]
            if lines: return lines[0]
        except:
            pass

        return ""

    def _get_answer_for_field(self, label: str) -> Optional[str]:
        """Map field labels to profile answers"""
        p = self.profile
        label = label.lower()
        
        # Exact/Contextual matches
        mappings = {
            "first name": p.get("first_name", ""),
            "last name": p.get("last_name", ""),
            "full name": f"{p.get('first_name', '')} {p.get('last_name', '')}",
            "email": p.get("email", ""),
            "phone": p.get("phone", ""),
            "mobile": p.get("phone", ""),
            "city": p.get("city", ""),
            "state": p.get("state", ""),
            "postal": p.get("zip_code", ""),
            "zip": p.get("zip_code", ""),
            "linkedin": p.get("linkedin_url", ""),
            "website": p.get("website", ""),
            "portfolio": p.get("website", ""),
            "github": p.get("github", ""),
            "salary": str(p.get("expected_salary") or "800000"),
            "compensation": str(p.get("expected_salary") or "800000"),
            "ctc": str(p.get("expected_salary") or "800000"),
            "notice period": "15",
            "availability": "Immediate",
            "notice": "15",
            "gpa": str(p.get("gpa", "8.0")),
            "university": "Standard University",
            "college": "Standard College",
            "degree": p.get("education_level", "Bachelor's"),
        }

        # Check compensation / CTC / salary
        if any(x in label for x in ["ctc", "salary", "compensation", "package", "pay", "rate", "remuneration", "fixed"]):
            exp_sal = str(p.get("expected_salary") or "800000")
            if "current" in label and not p.get("expected_salary"):
                return "600000"
            return exp_sal

        # Check for notice period / availability
        if any(x in label for x in ["notice", "availability", "how soon", "joining", "day"]):
            return "15"

        # Check for numeric patterns (experience, years)
        if any(x in label for x in ["years", "experience", "how many"]):
            # Specific skills usually get higher years to pass filters
            if any(skill in label for skill in ["python", "react", "sql", "java", "javascript"]):
                return str(max(3, int(p.get("years_experience", "3"))))
            return str(p.get("years_experience", "2"))
        
        # Check for relocation
        if "relocate" in label:
            return "Yes"

        for key, value in mappings.items():
            if key in label and value:
                return value

        return None

    def _get_select_answer(self, label: str, options: list) -> Optional[str]:
        """Pick best option from dropdown"""
        p = self.profile

        if "country" in label or "location" in label:
            country = p.get("country", "India")
            for opt in options:
                if country.lower() in opt.lower():
                    return opt

        if "experience" in label or "level" in label:
            exp = p.get("experience_level", "entry level")
            for opt in options:
                if exp.lower() in opt.lower():
                    return opt

        if "degree" in label or "education" in label:
            degree = p.get("education_level", "bachelor")
            for opt in options:
                if degree.lower() in opt.lower():
                    return opt

        # Return first non-empty option
        for opt in options:
            if opt.strip() and opt not in ["Select an option", "-- Select --", ""]:
                return opt

        return None

    def _get_yesno_answer(self, label: str) -> str:
        """Answer yes/no questions intelligently"""
        p = self.profile
        label = label.lower()
        
        # Common "Yes" patterns
        yes_patterns = [
            "authorized", "eligible", "citizen", "legal", "right to work",
            "agree", "willing", "available", "open", "certified", "comfortable",
            "completed", "have you", "do you have", "interested", "background check",
            "drug test", "vaccination", "read and understand", "experience", "work"
        ]
        
        # Common "No" patterns
        no_patterns = [
            "require sponsorship", "need sponsorship", "h1b", "visa", "sponsorship required",
            "ever been terminated", "criminal record", "felony"
        ]

        for pattern in no_patterns:
            if pattern in label:
                return "no"
        for pattern in yes_patterns:
            if pattern in label:
                return "yes"

        # Default to yes for most questions as they keep the flow moving
        return "yes"

    def _click_next_or_submit(self) -> str:
        """Click Next or Submit button, return action taken"""
        driver = self.driver
        if driver is None: return "error"
        modal = self._get_modal() or driver

        # 1. Try Submit first
        for btn in modal.find_elements(By.TAG_NAME, "button"):
            try:
                txt = btn.text.strip().lower()
                aria = (btn.get_attribute("aria-label") or "").lower()
                if "submit application" in txt or "submit application" in aria or (txt == "submit" and "review" not in txt):
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                        time.sleep(0.3)
                        driver.execute_script("arguments[0].click();", btn)
                    except:
                        btn.click()
                    time.sleep(2.5)
                    return "submitted"
            except:
                continue

        # 2. Try Review
        for btn in modal.find_elements(By.TAG_NAME, "button"):
            try:
                txt = btn.text.strip().lower()
                aria = (btn.get_attribute("aria-label") or "").lower()
                if "review" in txt or "review" in aria:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                        time.sleep(0.3)
                        driver.execute_script("arguments[0].click();", btn)
                    except:
                        btn.click()
                    time.sleep(2)
                    return "next"
            except:
                continue

        # 3. Try Next or Continue
        for btn in modal.find_elements(By.TAG_NAME, "button"):
            try:
                txt = btn.text.strip().lower()
                aria = (btn.get_attribute("aria-label") or "").lower()
                if txt in ["next", "continue"] or "next" in aria or "continue" in aria:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                        time.sleep(0.3)
                        driver.execute_script("arguments[0].click();", btn)
                    except:
                        btn.click()
                    time.sleep(2)
                    return "next"
            except:
                continue

        return "error"

    def run(self, job_title: str, location: str, filters: dict, max_jobs: int = 20):
        """Main run loop"""
        try:
            self.setup_driver()

            # Search jobs directly (preserves desktop 2-pane search layout)
            self.search_jobs(job_title, location, filters)

            # Check if login is required
            driver = self.driver
            if driver and any(x in driver.current_url for x in ["login", "signup", "authwall"]):
                self.emit("🔐 Authentication required, logging in...", "info")
                if not self.login():
                    self.emit("❌ Login failed. Stopping.", "error")
                    return self.get_stats()
                self.search_jobs(job_title, location, filters)
            else:
                self.emit("✅ Authenticated on search page!", "success")

            job_cards = self.get_job_listings(max_jobs)

            if not job_cards:
                self.emit("⚠️ No job listings found.", "warning")
                return self.get_stats()

            self.emit(f"🚀 Starting to apply to {len(job_cards)} jobs...")
            
            # Use total count and re-fetch to avoid stale elements
            num_jobs = min(len(job_cards), max_jobs)
            
            for i in range(num_jobs):
                if not self.driver:
                    self.emit("❌ Driver lost during processing", "error")
                    break
                    
                self.emit(f"📊 Processing job {i+1}/{num_jobs}...")
                
                # Re-fetch the cards to ensure we have fresh references
                try:
                    fresh_cards = self._fetch_cards()
                except:
                    self.emit("⚠️ Could not re-fetch job cards", "warning")
                    break
                
                if i >= len(fresh_cards):
                    self.emit("⚠️ Job list shortened. Stopping early.", "warning")
                    break
                    
                card = fresh_cards[i]
                try:
                    result = self.apply_to_job(card)
                    if result == "stale":
                        # Try one more time re-fetching
                        continue
                except Exception as e:
                    self.emit(f"❌ Error on job {i+1}: {str(e).splitlines()[0]}", "error")
                
                time.sleep(3)

            self.emit("🏁 Automation complete!", "success")
            stats = self.get_stats()
            self.emit(f"📈 Results: {stats['applied']} applied, {stats['skipped']} skipped, {stats['failed']} failed", "success")
            return stats

        except Exception as e:
            self.emit(f"💥 Fatal error: {str(e)}", "error")
            logger.debug(traceback.format_exc())
            return self.get_stats()
        finally:
            self.cleanup()

    def cleanup(self):
        """Close the browser and cleanup"""
        driver = self.driver
        if driver is not None:
            try:
                self.emit("🔚 Closing browser...")
                time.sleep(1)
                driver.quit() # type: ignore
            except:
                pass
            self.driver = None
            self.wait = None

    def get_stats(self):
        return {
            "applied": len(self.applied_jobs),
            "skipped": len(self.skipped_jobs),
            "failed": len(self.failed_jobs),
            "applied_jobs": self.applied_jobs,
            "failed_jobs": self.failed_jobs,
            "skipped_jobs": self.skipped_jobs,
        }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python linkedin_bot.py <config.json>")
        sys.exit(1)

    with open(sys.argv[1]) as f:
        config = json.load(f)

    def print_status(msg, level="info"):
        print(f"[{level.upper()}] {msg}", flush=True)

    bot = LinkedInBot(config["profile"], status_callback=print_status)
    stats = bot.run(
        job_title=config["search"]["job_title"],
        location=config["search"]["location"],
        filters=config["search"].get("filters", {}),
        max_jobs=config["search"].get("max_jobs", 20)
    )
    print(json.dumps(stats))
