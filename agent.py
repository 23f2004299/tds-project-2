import os
import time
import random
import json
import asyncio
import base64
import mimetypes
import shutil
import subprocess
import tempfile
import re
from typing import Optional, Dict, Any, List
from urllib.parse import urljoin

import httpx
from playwright.async_api import async_playwright, Page
from google import genai
from google.genai import types
from bs4 import BeautifulSoup

from dotenv import load_dotenv

# Load environment variables from .env file (Force override system vars)
load_dotenv(override=True)

# Configure APIs
GENAI_API_KEY = os.environ.get("GEMINI_API_KEY")

class SolverAgent:
    def __init__(self, email: str, secret: str = None, log_callback=None):
        self.email = email.strip()
        self.client = genai.Client(api_key=GENAI_API_KEY)
        
        # Load all available API keys
        self.api_keys = []
        if os.environ.get("GEMINI_API_KEY"):
            self.api_keys.append(os.environ.get("GEMINI_API_KEY"))
        if os.environ.get("GEMINI_API_KEY_2"):
            self.api_keys.append(os.environ.get("GEMINI_API_KEY_2"))
        if os.environ.get("GEMINI_API_KEY_3"):
            self.api_keys.append(os.environ.get("GEMINI_API_KEY_3"))
        if os.environ.get("GEMINI_API_KEY_4"):
            self.api_keys.append(os.environ.get("GEMINI_API_KEY_4"))
        if os.environ.get("GEMINI_API_KEY_5"):
            self.api_keys.append(os.environ.get("GEMINI_API_KEY_5"))
            
        self.current_key_index = 0
        
        if self.api_keys:
            print(f"DEBUG: Loaded {len(self.api_keys)} API Keys.")
            self.client = genai.Client(api_key=self.api_keys[0])
        else:
            print("DEBUG: No API Key found!")
            self.client = None
        
        # Default to 2.5 Pro (User Request)
        self.default_model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        # Use 2.5 Pro (Smart)
        self.smart_model = os.environ.get("GEMINI_SMART_MODEL", "gemini-2.5-flash")
        
        # Student details for the quiz
        self.student_email = self.email
        if self.email == "23f2004299@ds.study.iitm.ac.in":
            self.roll_number = "23f2004299"
        else:
            self.roll_number = self.email.split('@')[0] if '@' in self.email else "23f2004299"
        
        raw_secret = secret or os.environ.get("HF_SECRET", "your_secret_here")
        self.secret = raw_secret.strip() if raw_secret else raw_secret
        self.log_callback = log_callback
        self.max_solved_depth = -1 # Track furthest progress to prevent stale retries
        self.time_limit_exceeded = False # Flag to stop processing on timeout
        
    async def monitor_task_time(self, start_time, url, task_id):
        """Background task to monitor time elapsed for a specific URL task."""
        while True:
            await asyncio.sleep(10) # Update every 10 seconds as requested
            elapsed = time.time() - start_time
            remaining = 180 - elapsed
            
            # Send timer update to UI
            await self.log(f"Timer Update", type="timer", data={"task_id": task_id, "elapsed": elapsed, "remaining": remaining, "url": url})
            
            if elapsed > 180:
                print(f"[TIMER] Task {url}: TIME LIMIT EXCEEDED ({elapsed:.0f}s elapsed).")
                await self.log(f"TIME LIMIT EXCEEDED for {url}! Stopping agent.", type="error")
                self.time_limit_exceeded = True
                break # Stop the timer loop
            elif int(elapsed) % 30 == 0 and int(elapsed) > 0:
                 # Log to history every 30s
                 await self.log(f"Time Check: {elapsed:.0f}s elapsed. {remaining:.0f}s remaining.", type="info")
                
    def rotate_api_key(self):
        """Switches to the next available API key."""
        if len(self.api_keys) <= 1:
            return False
            
        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        new_key = self.api_keys[self.current_key_index]
        self.client = genai.Client(api_key=new_key)
        print(f"DEBUG: Switched to API Key #{self.current_key_index + 1}")
        return True

    async def log(self, message: str, type: str = "info", data: dict = None):
        """Helper to log messages via callback and print to terminal."""
        # Always print to terminal for debugging (except timer to reduce noise)
        if type != "timer":
            print(f"[{type.upper()}] {message}")
        if data:
            print(f"Data: {json.dumps(data, indent=2)}")
            
        # Send to frontend if callback exists
        if self.log_callback:
            await self.log_callback(message, type, data)

    async def scrape_and_download(self, page: Page):
        """Scrapes page text and downloads relevant files."""
        content = await page.content()
        soup = BeautifulSoup(content, 'html.parser')
        page_text = soup.get_text(separator='\n', strip=True)
        
        links = await page.evaluate("""() => {
            return Array.from(document.querySelectorAll('a')).map(a => ({
                href: a.href,
                text: a.innerText
            }));
        }""")
        
        downloaded_files = []
        # Use a fixed directory for agent files so they persist for the code execution
        work_dir = "/tmp/agent_files"
        if os.path.exists(work_dir):
            shutil.rmtree(work_dir)
        os.makedirs(work_dir, exist_ok=True)
        
        extensions = ('.csv', '.pdf', '.zip', '.png', '.jpg', '.jpeg', '.mp3', '.wav', '.xlsx', '.json', '.txt')
        for link in links:
            href = link['href']
            if href.lower().endswith(extensions) or "download" in link['text'].lower():
                try:
                    full_url = urljoin(page.url, href)
                    filename = os.path.basename(full_url.split('?')[0]) or "downloaded_file"
                    filepath = os.path.join(work_dir, filename)
                    
                    async with httpx.AsyncClient() as client:
                        resp = await client.get(full_url)
                        if resp.status_code == 200:
                            with open(filepath, 'wb') as f:
                                f.write(resp.content)
                            
                            file_info = {"path": filepath, "filename": filename}
                            # Add preview for text-based files
                            if filename.lower().endswith(('.csv', '.txt', '.json', '.md', '.py', '.html', '.xml')):
                                try:
                                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                                        head = "".join([next(f) for _ in range(5)])
                                    file_info["preview"] = head
                                except:
                                    pass
                                    
                            downloaded_files.append(file_info)
                            await self.log(f"Downloaded: {filename}", type="info")
                except Exception as e:
                    await self.log(f"Failed to download {href}: {e}", type="warning")
                        
        return page_text, downloaded_files

    async def process_task(self, start_url: str, context=None, browser=None, depth=0, solved_urls=None):
        """
        Main recursive loop to solve the task.
        """
        # Limit recursion depth to prevent infinite loops
        if depth > 10:
            await self.log("Max recursion depth reached.", type="error")
            return

        if solved_urls is None:
            solved_urls = set()

        current_url = start_url
        
        # Check if already solved
        if current_url.split('?')[0] in solved_urls:
             await self.log(f"Visiting already solved URL: {current_url} (Context Mode)", type="info")
             # We do NOT return here, allowing the agent to visit for data extraction.
             # The prompt will handle the "don't solve again" logic.
        
        visited_urls = set()
        
        try:
            # If context is not provided, launch a new browser (root call)
            owner = False
            if not context:
                await self.log("Launching browser...", type="info")
                p = await async_playwright().start()
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context()
                owner = True
    
            # Calculate task_id based on depth (or pass it in)
            task_id = depth + 1
            
            # Log start of task with task_id
            await self.log(f"Processing URL: {current_url}", type="info", data={"task_id": task_id, "url": current_url})
            
            tasks = [] # Initialize tasks list for background tasks (timers, forks)
            visit_counts = {} # Track visit counts to prevent infinite loops
            
            session_history = [] # Accumulate context across different pages/URLs
            
            # Track start time for the current task_id
            task_start_time = time.time()
            last_task_id = task_id
            
            while current_url:
                # Update start time if we moved to a new task_id
                if task_id != last_task_id:
                    task_start_time = time.time()
                    last_task_id = task_id
                
                # Start timer for this task (URL)
                # Use task_start_time to preserve elapsed time across navigations within the same task
                timer_task = asyncio.create_task(self.monitor_task_time(task_start_time, current_url, task_id))
                tasks.append(timer_task)
                # Check for time limit
                if self.time_limit_exceeded:
                    await self.log("Aborting task due to time limit exceeded.", type="error", data={"task_id": task_id})
                    return

                # Check if a deeper task has already succeeded (abort stale retry)
                if self.max_solved_depth > depth:
                    await self.log(f"Aborting task at depth {depth} because depth {self.max_solved_depth} is already solved.", type="warning")
                    return

                await self.log(f"Processing URL: {current_url}", type="step")
                
                # Allow up to 3 visits to the same URL (useful for retries or multi-stage on same page)
                visit_counts[current_url] = visit_counts.get(current_url, 0) + 1
                if visit_counts[current_url] > 3:
                    await self.log(f"Loop detected or too many visits: {current_url}", type="warning")
                    if owner:
                        await browser.close()
                        await p.stop()
                    return
                
                page = None # Initialize page for this iteration
                if not page:
                    page = await context.new_page()
                
                try:
                    await page.goto(current_url, timeout=60000)
                    await page.wait_for_load_state("domcontentloaded")
                    
                    # --- PHASE 1: Interactive Navigation ---
                    # Loop until the LLM says we are ready to solve
                    history, page = await self.navigate_page(page)
                    
                    # Capture screenshot after navigation
                    b64_img = None
                    try:
                        screenshot_bytes = await page.screenshot(type='png')
                        b64_img = base64.b64encode(screenshot_bytes).decode('utf-8')
                        await self.log("Page View", type="screenshot", data={"image": b64_img})
                    except Exception as e:
                        await self.log(f"Screenshot failed: {e}", type="warning")
                    
                    # --- PHASE 2: Solve Task ---
                    # 1. Scrape & Download
                    page_text, downloaded_files = await self.scrape_and_download(page)
                    
                    # Construct context for THIS page
                    current_page_context = f"--- Page: {current_url} ---\n"
                    if history:
                        current_page_context += "\n".join(history) + "\n"
                    current_page_context += page_text
                    
                    # Add to session history
                    session_history.append(current_page_context)
                    
                    # Combine ALL history for the LLM
                    full_context_text = "\n\n========================================\n\n".join(session_history)
                    
                    # 2. Generate Solution
                    # Pass the captured screenshot (if any) to the solution generator
                    solution = await self.generate_solution(full_context_text, downloaded_files, current_url, screenshot_base64=b64_img, solved_urls=solved_urls)
                    
                    if not solution:
                        await self.log("Failed to generate solution.", type="error")
                        break
                    
                    # Log the question for the frontend record
                    question_text = solution.get("question", "Unknown Question")
                    await self.log(f"Question: {question_text}", type="question", data={"question": question_text})
                        
                    # 3. Execute Code
                    await self.log("Executing generated code...", type="info")
                    
                    # Retry loop for code execution
                    code_to_execute = solution['python_code']
                    final_answer = ""
                    
                    for exec_attempt in range(3):
                        result = self.execute_code(code_to_execute)
                        final_answer = result.strip()
                        
                        if "ERROR:" in final_answer:
                            await self.log(f"Code execution failed (Attempt {exec_attempt+1}/3): {final_answer}", type="warning")
                            if exec_attempt < 2:
                                await self.log("Requesting code fix from Gemini...", type="info")
                                fixed_code = await self.fix_code(code_to_execute, final_answer, full_context_text)
                                if fixed_code:
                                    code_to_execute = fixed_code
                                    await self.log("Received fixed code. Retrying...", type="info")
                                else:
                                    await self.log("Failed to generate fixed code.", type="error")
                                    break
                        else:
                            await self.log(f"Result: {final_answer}", type="success")
                            break
                    
                    # Dual Verification Logic
                    direct_answer = solution.get("direct_answer")
                    if direct_answer:
                        await self.log(f"Direct Answer from Gemini: {direct_answer}", type="info")
                        
                        if "ERROR:" in final_answer:
                            await self.log("Code execution failed. Falling back to Direct Answer.", type="warning")
                            final_answer = direct_answer
                        elif final_answer and direct_answer.strip() != final_answer.strip():
                            await self.log(f"Discrepancy detected! Code: '{final_answer}' vs Direct: '{direct_answer}'. Preferring Direct Answer.", type="warning")
                            final_answer = direct_answer
                        else:
                            await self.log("Dual Verification Passed: Code and Direct Answer match.", type="success")
                    
                    if "ERROR:" in final_answer:
                         await self.log("Code execution failed after retries and no direct answer available.", type="error")
                         # Break or continue? If code fails, we can't submit.
                         break
                    
                    # Add result to history so future steps know what we calculated
                    session_history.append(f"--- Code Execution Result for {current_url} ---\n{final_answer}\n")
                    
                    # 4. Submit Answer
                    # 4. Submit Answer OR Navigate
                    submission_url = solution.get('submission_url')
                    navigation_url = solution.get('navigation_url')
                    
                    # Case A: Navigation Requested (e.g. "Add ?email=...")
                    if navigation_url:
                        next_url = urljoin(current_url, navigation_url)
                        await self.log(f"Solution requested navigation to: {next_url}", type="info")
                        current_url = next_url
                        
                        # Cancel current timer before moving to next (to avoid duplicates)
                        if timer_task:
                            timer_task.cancel()
                            
                        # Continue loop to process the new page
                        continue
                    
                    # If LLM decided not to submit (incomplete task) and no navigation, skip submission
                    if not submission_url and not solution.get('submission_payload'):
                        await self.log("Solution generated but submission skipped (incomplete task).", type="warning")
                        # Optionally, we could try to navigate again here, but for now let's just stop to avoid loops
                        # or maybe continue to re-evaluate?
                        # Let's try to find a "Next" button as a fallback?
                        # For now, just break to be safe.
                        break
    
                    if not submission_url:
                         # Fallback: try to find form action
                         submission_url = await self.find_submission_url(page)
                         if not submission_url:
                             submission_url = current_url
                    
                    submission_url = urljoin(current_url, submission_url)
                    
                    # Construct Payload
                    payload_template = solution.get('submission_payload')
                    if not payload_template:
                        # Fallback to default standard format requested by user
                        payload_template = {
                            "email": self.email,
                            "secret": self.secret,
                            "url": current_url,
                            "answer": "<ANSWER>"
                        }
                    
                    final_payload = self.construct_payload(payload_template, final_answer, current_url)
                    
                    # Safety Check: Ensure payload is a dictionary containing the secret
                    if not isinstance(final_payload, dict):
                        await self.log(f"Warning: Generated payload is not a dictionary ({type(final_payload)}). Wrapping in default structure.", type="warning")
                        final_payload = {
                            "email": self.email,
                            "secret": self.secret,
                            "url": current_url,
                            "answer": final_payload
                        }
                    else:
                        # Double-ensure secret is present (construct_payload does this, but being paranoid)
                        final_payload["secret"] = self.secret
                        final_payload["email"] = self.email
                        
                        # FORCE override 'answer' with the calculated/verified final_answer
                        # This ensures that if we switched to 'direct_answer' due to discrepancy,
                        # it actually gets sent, even if the LLM put a hardcoded value in the template.
                        if "answer" in final_payload:
                            final_payload["answer"] = self.try_cast_to_number(final_answer)
                    
                    # FORCE override the URL to be safe, if the key exists
                    if "url" in final_payload:
                        final_payload["url"] = current_url
                    
                    # If answer is empty or error, skip submission
                    if not final_answer or "ERROR:" in final_answer:
                        await self.log(f"Skipping submission due to invalid answer: '{final_answer}'", type="warning")
                        # Break or continue? If we can't solve it, we might need to retry or move on.
                        # For now, let's break to avoid spamming.
                        break
    
                    await self.log(f"Submitting to {submission_url}", type="info", data={"payload": final_payload})
                    
                    # Add submission to history
                    session_history.append(f"--- Submission for {current_url} ---\nPayload: {json.dumps(final_payload)}\n")
                    
                    # We use httpx for submission to avoid page navigation issues, 
                    # unless the page requires a form submit interaction (which is harder).
                    # Assuming API submission for now as per prompt "POST request".
                    async with httpx.AsyncClient() as client:
                        submit_resp = await client.post(submission_url, json=final_payload)
                        try:
                            data = submit_resp.json()
                        except Exception as e:
                            data = {"error": f"Failed to parse JSON response: {submit_resp.text[:200]}...", "details": str(e)}
                        
                        await self.log(f"Submission Response", type="response", data=data)
                        
                        # --- PHASE 3: Recursive Loop & Parallel Retry ---
                        next_url = data.get("url")
                        is_correct = data.get("correct")
                        
                        tasks = []
                        
                        # Update max_solved_depth
                        if depth > self.max_solved_depth:
                            self.max_solved_depth = depth
                        # Case A: Correct -> Move to next URL
                        if is_correct and next_url:
                            # Update max solved depth
                            self.max_solved_depth = max(self.max_solved_depth, depth)
                            
                            # Mark current as solved
                            solved_urls.add(current_url.split('?')[0])
                            
                            # Log success ONLY when actually correct
                            await self.log(f"Task solved successfully! Answer: {final_answer}", type="success", data={"task_id": task_id, "payload": final_payload})
                            
                            current_url = urljoin(current_url, next_url)
                            task_id += 1 # Increment task ID for the next task
                            
                            # Cancel current timer before moving to next
                            if timer_task:
                                timer_task.cancel()
                                
                            # Reset session history for the new task to prevent data leakage
                            session_history = []
                            tasks = []
                                
                            # Continue loop naturally
                            continue
                            
                        # Case B: Wrong but Next URL provided -> Parallel Retry + Next
                        elif not is_correct and next_url:
                            await self.log("Wrong answer, but received next URL. Forking...", type="warning")
                            # 1. Fork for Next URL
                            next_absolute_url = urljoin(current_url, next_url)
                            tasks.append(asyncio.create_task(self.process_task(next_absolute_url, context, browser, depth+1, solved_urls)))
                            
                            # 2. Retry Current URL (if time permits)
                            # Only retry if no deeper task has succeeded yet
                            if self.max_solved_depth <= depth:
                                await self.log("Retrying current task...", type="info")
                                
                                # Construct detailed feedback
                                feedback_msg = f"Previous answer was wrong. Server response: {json.dumps(data)}"
                                
                                # Use full_context_text to ensure LLM sees the original question/context
                                retry_success = await self.retry_task(page, full_context_text, downloaded_files, submission_url, payload_template, feedback=feedback_msg, current_url=current_url, depth=depth)
                                if retry_success:
                                    await self.log("Retry successful (locally).", type="success")
                            else:
                                await self.log("Skipping retry because deeper task succeeded.", type="info")
                            
                            # Wait for the forked task
                            if tasks:
                                await asyncio.gather(*tasks)
                            
                            # Break this loop as we handed off to the fork
                            break
    
                        # Case C: Correct, No URL -> Done
                        elif is_correct:
                            await self.log("Task completed successfully.", type="success")
                            break
                            
                        # Case D: Wrong, No URL -> Retry
                        else:
                            await self.log("Wrong answer. Retrying...", type="warning")
                            # Retry logic
                            feedback_msg = f"Previous answer was wrong. Server response: {json.dumps(data)}"
                            if data.get("reason") == "Secret mismatch":
                                feedback_msg += "\n\nHINT: 'Secret mismatch' likely means the value you scraped and submitted as the 'answer' is INCORRECT. Verify the scraping URL (did you handle query params?) and the extraction logic."
                            
                            retry_data = await self.retry_task(page, full_context_text, downloaded_files, submission_url, payload_template, feedback=feedback_msg, current_url=current_url)
                            
                            if retry_data and retry_data.get("correct"):
                                await self.log("Retry successful (locally).", type="success")
                                
                                # Handle next URL from retry response
                                next_url = retry_data.get("url")
                                if next_url:
                                    current_url = urljoin(current_url, next_url)
                                    task_id += 1 # Increment task ID for the next task
                                    # Cancel current timer before moving to next
                                    if timer_task:
                                        timer_task.cancel()
                                    
                                    # Reset session history for the new task to prevent data leakage
                                    session_history = []
                                    tasks = []
                                    
                                    continue
                                else:
                                    # Success, no next URL -> Done
                                    if timer_task:
                                        timer_task.cancel()
                                    break
                            else:
                                break
                                    
                except Exception as e:
                    await self.log(f"Error processing page {current_url}: {e}", type="error")
                    break
                finally:
                    if page:
                        await page.close()
    
            if owner:
                await browser.close()
                await p.stop()
        finally:
            # Cancel timer
            if timer_task:
                timer_task.cancel()
                try:
                    await timer_task
                except asyncio.CancelledError:
                    pass



    async def navigate_page(self, page: Page):
        """
        Interactively navigates the page until the LLM decides the task is visible.
        Returns (history, current_page).
        """
        max_steps = 5
        history = []
        current_page = page
        print("DEBUG: Entering navigate_page...") # Verify code reload
        
        for _ in range(max_steps):
            try:
                # Capture state
                try:
                    screenshot_bytes = await current_page.screenshot(type='png')
                    b64_img = base64.b64encode(screenshot_bytes).decode('utf-8')
                    await self.log("Page View", type="screenshot", data={"image": b64_img})
                except Exception as e:
                    await self.log(f"Nav screenshot failed: {e}", type="warning")

                interactive_elements = await current_page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('button, a, input, select')).map((el, index) => ({
                        index: index,
                        tagName: el.tagName,
                        text: el.innerText.substring(0, 50),
                        id: el.id,
                        type: el.type
                    }));
                }""")
                
                page_text = await current_page.evaluate("document.body.innerText")
                
                prompt = f"""
                You are navigating a web page to find a data analysis task.
                
                Current Page Text Summary:
                {page_text[:1000]}...
                
                Interactive Elements:
                {json.dumps(interactive_elements[:20])}
                
                Do you see the FULL data task / quiz question and ALL necessary data to solve it?
                - If YES, output "solve".
                - If NO (e.g. you see "Start Quiz", "Next", "Reveal", or only part of the question), output "click" and the element index.
                - If you see a question but need to click to see the data/file, output "click".
                
                Output JSON:
                {{
                    "action": "solve" | "click",
                    "element_index": <int> (if click)
                }}
                """
                
                response = await self.call_gemini(prompt, response_mime_type="application/json", model=self.default_model)
                
                if not response:
                     await self.log("Gemini API failed after retries.", type="error")
                     return history, current_page

                if isinstance(response, dict):
                    decision = response
                else:
                    try:
                        decision = json.loads(response)
                    except:
                        # If not JSON, assume solve (fallback) or log error
                         await self.log(f"Invalid JSON from navigation: {response}", type="warning")
                         return history, current_page
                if decision.get("action") == "solve":
                    await self.log("Ready to solve.", type="info")
                    return history, current_page
                elif decision.get("action") == "click":
                    idx = decision.get("element_index")
                    await self.log(f"Clicking element {idx}...", type="action")
                    
                    # Save current page text before navigating away
                    history.append(f"--- Content from previous step ---\n{page_text}")
                    
                    # Track number of pages to detect new tabs
                    initial_pages = len(current_page.context.pages)
                    
                    # Click using JS with error handling for navigation
                    try:
                        await current_page.evaluate(f"document.querySelectorAll('button, a, input, select')[{idx}].click()")
                        
                        # Wait a moment for potential new tab or navigation
                        await asyncio.sleep(2)
                        
                        # Check for new page
                        current_pages = current_page.context.pages
                        if len(current_pages) > initial_pages:
                            new_page = current_pages[-1]
                            await new_page.wait_for_load_state("domcontentloaded")
                            await self.log(f"New tab detected! Switching context to {new_page.url}", type="info")
                            current_page = new_page
                        else:
                            # Wait for potential navigation in same tab
                            try:
                                await current_page.wait_for_load_state("networkidle", timeout=5000)
                            except:
                                pass # Timeout is fine, maybe just a JS update
                                
                    except Exception as e:
                        # If execution context is destroyed, it usually means navigation happened successfully
                        if "Execution context was destroyed" in str(e):
                            await self.log("Navigation triggered (context destroyed). Continuing...", type="info")
                            # Wait a bit for the new page to settle
                            await asyncio.sleep(2)
                            # Return to loop to re-evaluate new page
                            continue 
                        else:
                            await self.log(f"Click error (non-fatal): {e}", type="warning")

            except Exception as e:
                # Check for the context destroyed error here too, just in case it bubbled up
                if "Execution context was destroyed" in str(e):
                     await self.log("Navigation triggered (outer catch). Continuing...", type="info")
                     await asyncio.sleep(2)
                     continue
                
                await self.log(f"Navigation loop error: {e}", type="error")
                return history, current_page
        
        return history, current_page

    # ... (scrape_and_download is now defined above)



    async def generate_solution(self, page_text, downloaded_files, current_url, screenshot_base64=None, solved_urls=None):
        """Generates a Python script to solve the task using the smart model."""
        solved_context = ""
        if solved_urls:
            solved_context = f"""
            ALREADY SOLVED URLs: {list(solved_urls)}
            CRITICAL INSTRUCTION:
            - If the 'Current Page URL' is in the 'ALREADY SOLVED URLs' list:
              1. DO NOT attempt to solve it again.
              2. DO NOT generate a 'submission_payload' for it.
              3. ONLY extract data/answers from this page if a *different* (unsolved) task explicitly asked for it.
              4. Navigate back to the unsolved task URL using 'navigation_url'.
            """

        prompt_text = f"""
        You are an autonomous data analysis agent.
        
        Context:
        - Student Email: {self.email}
        - Roll Number: {self.roll_number}
        - Secret: {self.secret}
        - Current Page URL: {current_url}
        {solved_context}
        
        Page Content (RENDERED VIEW):
        {page_text[:15000]} 
        
        Downloaded Files:
        {json.dumps(downloaded_files)}
        
        {self.get_solution_prompt_template(current_url)}
        """
        
        contents = [prompt_text]
        if screenshot_base64:
            contents.append(types.Part.from_bytes(data=base64.b64decode(screenshot_base64), mime_type="image/png"))
            
        # Attach downloaded files
        if downloaded_files:
            for file_info in downloaded_files:
                try:
                    # Handle both dict (new format) and string (legacy)
                    file_path = file_info['path'] if isinstance(file_info, dict) else file_info
                    
                    if os.path.exists(file_path):
                        mime_type, _ = mimetypes.guess_type(file_path)
                        if not mime_type:
                            mime_type = "application/octet-stream"
                        
                        with open(file_path, "rb") as f:
                            file_data = f.read()
                            
                        contents.append(types.Part.from_bytes(data=file_data, mime_type=mime_type))
                        await self.log(f"Attached file to Gemini: {os.path.basename(file_path)} ({mime_type})", type="info")
                except Exception as e:
                    await self.log(f"Failed to attach file {file_path}: {e}", type="warning")
            
        # Use default model (Flash) for initial attempt to save Pro quota
        try:
            response = await self.call_gemini(contents, response_mime_type="application/json", model=self.default_model)
        except Exception as e:
            await self.log(f"Gemini call with attachments failed: {e}. Retrying without files...", type="warning")
            # Fallback: Try without files
            contents = [prompt_text]
            if screenshot_base64:
                 contents.append(types.Part.from_bytes(data=base64.b64decode(screenshot_base64), mime_type="image/png"))
            response = await self.call_gemini(contents, response_mime_type="application/json", model=self.default_model)
        
        try:
            if isinstance(response, dict):
                return response
            elif isinstance(response, str):
                # Clean up markdown code blocks if present
                cleaned = response.replace("```json", "").replace("```", "").strip()
                return json.loads(cleaned)
            return None
        except Exception as e:
            traceback.print_exc()
            await self.log(f"Error processing task: {e}", type="error", data={"task_id": task_id})
            return None

    def try_cast_to_number(self, s):
        """Attempts to cast string to int or float, preserving leading zeros."""
        if not isinstance(s, str):
            return s
            
        # Don't cast if it has leading zeros (e.g. "0123") unless it's just "0"
        if s.isdigit() and s.startswith("0") and len(s) > 1:
            return s
            
        try:
            return int(s)
        except ValueError:
            try:
                return float(s)
            except ValueError:
                return s

    def construct_payload(self, template, value, current_url):
        """Recursively replaces <ANSWER> and CURRENT_URL in the template."""
        # If template is a string that looks like JSON, try to parse it first
        if isinstance(template, str):
            try:
                # Attempt to parse if it looks like a JSON object
                if template.strip().startswith("{") and template.strip().endswith("}"):
                    parsed = json.loads(template)
                    return self.construct_payload(parsed, value, current_url)
            except:
                pass
            
            # Standard string replacement
            if template == "<ANSWER>":
                # If the template is EXACTLY the placeholder, return the value with inferred type
                # This allows returning numbers (int/float) instead of forcing string
                return self.try_cast_to_number(value)
                
            res = template.replace("<ANSWER>", str(value))
            if current_url:
                res = res.replace("CURRENT_URL", current_url)
            return res
            
        elif isinstance(template, dict):
            # Create a copy to avoid modifying the original template if it's reused
            new_dict = {k: self.construct_payload(v, value, current_url) for k, v in template.items()}
            
            # ALWAYS inject email and secret, even if not present in the template
            # This ensures authentication fields are never missing
            new_dict["email"] = self.email
            new_dict["secret"] = self.secret
            
            if "url" in new_dict and current_url:
                 new_dict["url"] = current_url
                 
            return new_dict
        elif isinstance(template, list):
            return [self.construct_payload(v, value, current_url) for v in template]
        return template

    async def retry_task(self, page, page_text, downloaded_files, submission_url, payload_template, feedback="", current_url="", screenshot_base64=None, depth=0):
        """Retries the task with feedback using the smart model."""
        # Double-check synchronization
        if self.max_solved_depth > depth:
            await self.log(f"Aborting retry at depth {depth} because depth {self.max_solved_depth} is already solved.", type="warning")
            return False

        prompt_text = f"""
        You are an autonomous data analysis agent.
        
        PREVIOUS ATTEMPT FAILED.
        Feedback:
        {feedback}
        
        Task: Analyze the web page content and downloaded files to solve the user's question.
        
        Context:
        - Current Page URL: {current_url}
        
        Page Content (RENDERED VIEW):
        {page_text[:15000]} 
        
        Downloaded Files:
        {json.dumps(downloaded_files)}
        
        {self.get_solution_prompt_template(current_url)}
        """
        
        contents = [prompt_text]
        if screenshot_base64:
            contents.append(types.Part.from_bytes(data=base64.b64decode(screenshot_base64), mime_type="image/png"))
        
        # Use smart model for retry reasoning
        response = await self.call_gemini(contents, response_mime_type="application/json", model=self.smart_model)
        
        if not response:
            return False
            
        try:
            if isinstance(response, dict):
                solution = response
            elif isinstance(response, str):
                cleaned = response.replace("```json", "").replace("```", "").strip()
                solution = json.loads(cleaned)
            else:
                return False
            # ... (rest of retry logic) ...
            await self.log("Executing retry code...", type="info")
            result = self.execute_code(solution['python_code'])
            final_answer = result.strip()
            await self.log(f"Retry Result: {final_answer}", type="success")
            
            final_payload = self.construct_payload(payload_template, final_answer, current_url)
            
            # FORCE override the URL to be safe, if the key exists
            if isinstance(final_payload, dict) and "url" in final_payload:
                final_payload["url"] = current_url
            
            # If answer is empty or error, skip submission
            if not final_answer or "ERROR:" in final_answer:
                await self.log(f"Skipping retry submission due to invalid answer: '{final_answer}'", type="warning")
                return False

            async with httpx.AsyncClient() as client:
                submit_resp = await client.post(submission_url, json=final_payload)
                try:
                    data = submit_resp.json()
                except Exception as e:
                    data = {"error": f"Failed to parse JSON response: {submit_resp.text[:200]}...", "details": str(e)}
                
                await self.log(f"Retry Submission Response", type="response", data=data)
                return data
                
        except Exception as e:
            await self.log(f"Retry failed: {e}", type="error")
            return None

    async def fix_code(self, broken_code, error_message, context_text):
        """Asks Gemini to fix the broken code based on the error."""
        prompt = f"""
        You are an expert Python debugger.
        
        The following code failed to execute:
        ```python
        {broken_code}
        ```
        
        Error Message:
        {error_message}
        
        Context/Data:
        {context_text[:5000]}
        
        Task: Fix the code to handle the error. 
        - If the error is a KeyError, check if the key exists or use .get().
        - If the data format is different than expected, print the data first to debug, or try a more robust extraction method.
        - Return ONLY the fixed Python code in a markdown block.
        """
        
        response = await self.call_gemini(prompt, response_mime_type="text/plain", model=self.smart_model)
        if not response:
            return None
            
        return self.extract_code(response)

    def get_solution_prompt_template(self, current_url=""):
        return f"""
        Task:
        1. Identify the question.
           - If the question asks you to scrape a STATIC page (e.g., "Scrape /foo..."), your Python script CAN fetch that page using `requests` or `httpx`.
           - BUT, if the target page requires INTERACTION (clicking, logging in) or JS RENDERING, DO NOT use Python requests. Instead, output the target URL in the "navigation_url" field of the JSON response. I will navigate there for you.
           - IMPORTANT: Any URLs found in the text are likely RELATIVE (e.g. "/foo"). You MUST convert them to absolute URLs using the Current Page URL ({current_url}) or `urllib.parse.urljoin`.
           - Example: `url = urljoin("{current_url}", "/relative/path")`
        2. Identify the submission URL (absolute URL).
           - Look for "POST the answer to /submit" or similar.
           - If a relative URL is found (e.g., "/submit"), convert it to an absolute URL using the current page's domain.
           - NEVER guess "https://www.google.com/submit". Only use URLs found on the page.
        3. Check if the page specifies a specific JSON format for the submission.
           - If yes, provide the full JSON structure in 'submission_payload' as a JSON OBJECT (not a string) with the placeholder "<ANSWER>" for the calculated value.
           - If no, leave 'submission_payload' empty. I will default to:
             {{
               "email": "{self.email}",
               "secret": "{self.secret}",
               "url": "CURRENT_URL",
               "answer": "<ANSWER>"
             }}
        4. Write a Python script to calculate the answer. The script MUST print the answer to stdout (e.g. `print(answer)`). If nothing is printed, the task fails.
           - **Available Libraries**: You have access to the following pre-installed libraries:
             `requests`, `httpx`, `pandas`, `numpy`, `scipy`, `sklearn`, `statsmodels`, `patsy`, `numexpr`, `sympy`, `matplotlib`, `seaborn`, `altair`, `pyglet`, `pillow` (PIL), `cv2` (opencv-python), `skimage` (scikit-image), `bs4` (BeautifulSoup), `geopy`, `yfinance`, `pubchempy`, `nltk`, `networkx`, `rdkit`, `formulaic`.
           - CRITICAL: The "Page Content" provided above is the RENDERED browser view (JS executed). 
           - If the answer is visible in the "Page Content", DO NOT use `requests.get(current_url)` in your script, because `requests` fetches raw HTML and will MISS dynamic content.
           - Instead, simply print the value you see in the text (e.g. `print("found_value")`).
           - Only use `requests` if you need to fetch a DIFFERENT page or a file.
           - **Variables**: If the question mentions a "cutoff", "limit", "id", or "category", you MUST find this value in the "Page Content" text and use it in your script. Do NOT guess.
        5. VERIFY COMPLETENESS:
           - If you cannot solve the question fully (e.g. missing data, need to navigate more), set "submission_url" to null and "submission_payload" to null.
           - **Navigation**: If the question asks you to "Go to /foo" or "Add ?email=...", output the FULL target URL in "navigation_url". I will navigate there for you.
        
        Output Format (JSON):
        {{
            "question": "The extracted question text",
            "variables": {{ "cutoff": "found value", ... }},
            "direct_answer": "Optional: The answer you calculated directly from the attachments/text (if possible)",
            "python_code": "...",
            "submission_url": "...",
            "submission_payload": {{...}},
            "navigation_url": "Optional: URL to navigate to if task is not finished"
        }}
        """

    async def find_submission_url(self, page):
        forms = await page.evaluate("""() => {
            return Array.from(document.querySelectorAll('form')).map(f => f.action);
        }""")
        return forms[0] if forms else None

    def extract_code(self, text: str) -> str:
        match = re.search(r'```python\n(.*?)\n```', text, re.DOTALL)
        if match:
            return match.group(1)
        return text 

    def execute_code(self, code: str) -> str:
        try:
            result = subprocess.run(
                ["python3", "-c", code],
                capture_output=True,
                text=True,
                timeout=30
            )
            if result.returncode != 0:
                return f"ERROR: Execution failed. Stderr: {result.stderr}"
            
            output = result.stdout.strip()
            if not output:
                return "ERROR: No output printed to stdout."
                
            return output
        except Exception as e:
            return f"ERROR: Execution exception: {e}"

    async def call_gemini(self, prompt, response_mime_type="text/plain", model=None):
        """Helper to call Gemini API with error handling."""
        print(f"DEBUG: call_gemini invoked with model={model}") # Verify code reload
        model_name = model or self.default_model
        
        # Unwrap list if it's just a single text string
        final_contents = prompt
        if isinstance(prompt, list) and len(prompt) == 1 and isinstance(prompt[0], str):
            final_contents = prompt[0]
            
        max_retries = 10 
        base_delay = 10
        
        current_model = model_name
        
        for attempt in range(max_retries):
            try:
                response = await asyncio.to_thread(
                    self.client.models.generate_content,
                    model=current_model,
                    contents=final_contents,
                    config=types.GenerateContentConfig(
                        response_mime_type=response_mime_type,
                        temperature=0.1,
                        safety_settings=[
                            types.SafetySetting(
                                category="HARM_CATEGORY_HATE_SPEECH",
                                threshold="BLOCK_NONE"
                            ),
                            types.SafetySetting(
                                category="HARM_CATEGORY_DANGEROUS_CONTENT",
                                threshold="BLOCK_NONE"
                            ),
                            types.SafetySetting(
                                category="HARM_CATEGORY_HARASSMENT",
                                threshold="BLOCK_NONE"
                            ),
                            types.SafetySetting(
                                category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                                threshold="BLOCK_NONE"
                            ),
                        ]
                    )
                )
                # Validate response
                if not response.candidates:
                    raise Exception("No candidates returned (Blocked?)")
                
                finish_reason = response.candidates[0].finish_reason
                if str(finish_reason) != "FinishReason.STOP":
                     print(f"DEBUG: Finish Reason: {finish_reason}")
                
                # DEBUG: Print raw text to see what's actually happening
                raw_text = response.text
                # print(f"DEBUG: Raw Response Text: {raw_text[:200]}...") # Optional: Uncomment for deep debug
                
                result = None
                if response_mime_type == "application/json":
                    try:
                        result = response.parsed
                    except:
                        pass
                    
                    # Fallback: Try parsing text manually if SDK parsing failed
                    if not result and raw_text:
                        try:
                            cleaned = raw_text.replace("```json", "").replace("```", "").strip()
                            result = json.loads(cleaned)
                        except Exception as e:
                            print(f"DEBUG: Manual JSON parse failed: {e}")
                else:
                    result = raw_text
                
                if not result and not raw_text:
                    print(f"DEBUG: Empty result from {current_model}. Finish Reason: {finish_reason}")
                    raise Exception(f"Empty response from model. Finish Reason: {finish_reason}")
                
                # If we have raw text but failed to parse JSON, return text (better than crashing)
                # The caller (navigate_page) might handle it or fail, but at least we see it.
                if not result:
                     print("DEBUG: JSON parsing failed but got text. Returning raw text.")
                     return raw_text
                     
                return result
                
            except Exception as e:
                error_msg = str(e)
                await self.log(f"DEBUG: Full Gemini Error: {repr(e)}", type="error") # Visible in UI
                
                # Handle Overload/RateLimit
                if "429" in error_msg or "503" in error_msg or "Overloaded" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
                    # Attempt to rotate API key first
                    if self.rotate_api_key():
                        await self.log(f"Rate Limit hit. Switching to API Key #{self.current_key_index + 1} and retrying...", type="info")
                        continue

                    # SMART FALLBACK: If we are on 2.5 Pro and hit rate limit (and no keys left/rotation didn't help), switch to Flash
                    if "2.5" in current_model:
                         print("CRITICAL DEBUG: Rate Limit on 2.5 Pro. Switching to 2.0 Flash IMMEDIATELY.")
                         await self.log("Rate Limit on 2.5 Pro. Switching to 2.0 Flash IMMEDIATELY.", type="warning")
                         return await self.call_gemini(prompt, response_mime_type, model="gemini-2.5-flash")

                    delay = base_delay * (1.5 ** attempt) + random.uniform(0, 2)
                    await self.log(f"Rate limit/Overload ({current_model}). Retrying in {delay:.1f}s...", type="warning")
                    await asyncio.sleep(delay)
                    continue
                
                # For other errors, break
                print(f"CRITICAL DEBUG: Gemini Error: {e}") # Force print to stdout
                await self.log(f"Gemini Error: {e}", type="error")
                break
                
        # If we are here, it means retries failed or we broke out due to error
        # Fallback to 2.0 Flash if we were using 2.5 Pro
        if "2.5" in model_name:
            print("CRITICAL DEBUG: Falling back to gemini-2.0-flash...")
            await self.log("Falling back to gemini-2.0-flash...", type="warning")
            return await self.call_gemini(prompt, response_mime_type, model="gemini-2.5-flash")
            
        return None

if __name__ == "__main__":
    pass
