# Autonomous Data Analysis Agent

An intelligent agent capable of navigating web pages, scraping data, downloading files, and solving complex data analysis tasks using Google Gemini 2.5 Pro and Python code execution.

## Features
- **Autonomous Navigation**: Uses Playwright to browse, click, and interact with dynamic web pages.
- **Smart Data Extraction**: Scrapes text, tables, and downloads files (CSV, PDF, etc.).
- **Code Execution**: Generates and executes Python code to analyze data (pandas, numpy, sklearn, etc.).
- **Multi-Step Reasoning**: Handles multi-stage tasks, retries on failure, and learns from feedback.
- **Live Dashboard**: Real-time UI showing logs, screenshots, and task progress.
- **API Key Rotation**: Supports up to 5 Gemini API keys for high availability.

## Installation

### Prerequisites
- Python 3.9+
- Google Gemini API Key

### Local Setup
1. **Clone the repository**:
   ```bash
   git clone https://github.com/<your-username>/<repo-name>.git
   cd <repo-name>
   ```

2. **Create a virtual environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```

4. **Configuration**:
   Create a `.env` file in the root directory:
   ```env
   GEMINI_API_KEY=your_primary_key
   GEMINI_API_KEY_2=optional_secondary_key
   # ... up to GEMINI_API_KEY_5
   HF_SECRET=your_local_secret
   ```

## Usage

1. **Start the Server**:
   ```bash
   python -m uvicorn app:app --host 0.0.0.0 --port 7860 --reload
   ```

2. **Access the Dashboard**:
   Open `http://localhost:7860` in your browser.

3. **Run a Task**:
   - Enter your Email and Secret.
   - Enter the starting URL (e.g., the quiz URL).
   - Click "Start Agent".

## Deployment

### Hugging Face Spaces (Docker)
This project is optimized for deployment on Hugging Face Spaces.

1. Create a new Space with **Docker** SDK.
2. Upload the files.
3. Set **Secrets** in Space Settings: `GEMINI_API_KEY`, `HF_SECRET`.
4. The API endpoint will be available at `https://<space-name>.hf.space/agent`.

See [DEPLOYMENT.md](DEPLOYMENT.md) for a detailed guide.

## License
MIT
